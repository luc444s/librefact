<?php

declare(strict_types=1);

use Greenter\Sunat\GRE\Api\CpeApiInterface;
use Greenter\Sunat\GRE\ApiException;
use Greenter\Sunat\GRE\Model\CpeDocument;
use Greenter\Sunat\GRE\Model\CpeResponse;
use Greenter\Sunat\GRE\Model\StatusResponse;
use Greenter\Sunat\GRE\Model\StatusResponseError;
use Greenter\Zip\ZipFly;
use Librefact\GreenterAdapter\Gre\GreDespatchStatus;
use PHPUnit\Framework\TestCase;

final class GreDespatchStatusTest extends TestCase
{
    private function cdrZip(string $code, string $description, array $notes = []): string
    {
        $noteXml = '';
        foreach ($notes as $note) {
            $noteXml .= '<cbc:Note>'.htmlspecialchars($note, ENT_XML1).'</cbc:Note>';
        }
        $xml = '<?xml version="1.0" encoding="UTF-8"?>'
            .'<ApplicationResponse xmlns="urn:oasis:names:specification:ubl:schema:xsd:ApplicationResponse-2"'
            .' xmlns:cac="urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2"'
            .' xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2">'
            .'<cbc:UBLVersionID>2.1</cbc:UBLVersionID>'
            .$noteXml
            .'<cac:DocumentResponse><cac:Response>'
            .'<cbc:ReferenceID>20123456789-09-T001-1</cbc:ReferenceID>'
            .'<cbc:ResponseCode>'.$code.'</cbc:ResponseCode>'
            .'<cbc:Description>'.htmlspecialchars($description, ENT_XML1).'</cbc:Description>'
            .'</cac:Response></cac:DocumentResponse></ApplicationResponse>';
        $zip = (new ZipFly())->compress('R-20123456789-09-T001-1.xml', $xml);
        if (!is_string($zip)) {
            throw new RuntimeException('cannot build CDR fixture');
        }

        return $zip;
    }

    private function statusApi(array $response, ?string $cdrZip = null): CpeApiInterface
    {
        return new class($response, $cdrZip) implements CpeApiInterface {
            private array $response;
            private ?string $cdrZip;
            public int $sentCalls = 0;
            public int $consultCalls = 0;
            public function __construct(array $response, ?string $cdrZip)
            {
                $this->response = $response;
                $this->cdrZip = $cdrZip;
            }
            public function enviarCpe(string $filename, CpeDocument $cpe_document): CpeResponse
            {
                $this->sentCalls++;
                return new CpeResponse(['num_ticket' => 'SHOULD-NOT-HAPPEN']);
            }
            public function consultarEnvio(string $ticket): StatusResponse
            {
                $this->consultCalls++;
                $data = $this->response;
                if ($this->cdrZip !== null) {
                    $data['arc_cdr'] = base64_encode($this->cdrZip);
                }
                return new StatusResponse($data);
            }
        };
    }

    private function consult(CpeApiInterface $api): array
    {
        return (new GreDespatchStatus(null, null, $api))->status([
            'ticket' => 'TICKET-SINTETICO-001',
            'issuer_ruc' => '20123456789',
            'environment' => 'BETA',
        ]);
    }

    public function testPending98KeepsTaxPendingWithoutCdr(): void
    {
        $api = $this->statusApi(['cod_respuesta' => '98', 'ind_cdr_generado' => '0']);
        $result = $this->consult($api);

        self::assertSame('98', $result['code']);
        self::assertSame('SENT', $result['transport_status']);
        self::assertSame('PENDING', $result['tax_status']);
        self::assertNull($result['cdr_zip_base64']);
        self::assertSame(0, $api->sentCalls);
        self::assertSame(1, $api->consultCalls);
    }

    public function testAcceptedZeroReturnsCdrAndObservations(): void
    {
        $zip = $this->cdrZip('0', 'El proceso terminó satisfactoriamente', ['4093 - OBSERVACION SINTETICA']);
        $api = $this->statusApi(['cod_respuesta' => '0', 'ind_cdr_generado' => '1'], $zip);
        $result = $this->consult($api);

        self::assertSame('0', $result['code']);
        self::assertSame('DELIVERED', $result['transport_status']);
        self::assertSame('ACCEPTED_WITH_OBSERVATIONS', $result['tax_status']);
        self::assertSame(base64_encode($zip), $result['cdr_zip_base64']);
        self::assertSame(hash('sha256', $zip), $result['cdr_hash']);
        self::assertSame(['4093 - OBSERVACION SINTETICA'], $result['observations']);
        self::assertSame(0, $api->sentCalls);
    }

    public function testRejected99MapsToRejectedAndNeverResends(): void
    {
        $error = (new StatusResponseError())->setNumError('99')->setDesError('RECHAZO SINTETICO');
        $api = $this->statusApi(['cod_respuesta' => '99', 'ind_cdr_generado' => '0', 'error' => $error]);
        $result = $this->consult($api);

        self::assertSame('99', $result['code']);
        self::assertSame('REJECTED', $result['tax_status']);
        self::assertSame('DELIVERED', $result['transport_status']);
        self::assertSame(0, $api->sentCalls);
    }

    public function test401RefreshesOnceAndRetriesStatusWithoutSending(): void
    {
        $calls = 0;
        $factory = function () use (&$calls): CpeApiInterface {
            $attempt = ++$calls;

            return new class($attempt) implements CpeApiInterface {
                private int $attempt;
                public int $sentCalls = 0;
                public function __construct(int $attempt) { $this->attempt = $attempt; }
                public function enviarCpe(string $filename, CpeDocument $cpe_document): CpeResponse
                {
                    $this->sentCalls++;
                    throw new \RuntimeException('status must never send');
                }
                public function consultarEnvio(string $ticket): StatusResponse
                {
                    if ($this->attempt === 1) {
                        throw new ApiException('unauthorized', 401, [], null);
                    }
                    return new StatusResponse(['cod_respuesta' => '98', 'ind_cdr_generado' => '0']);
                }
            };
        };
        $resolver = new class {
            public function resolve(string $ruc): array
            {
                return [
                    'certificate_pem' => 'test-certificate',
                    'sol_user' => 'TESTSOL',
                    'sol_password' => 'test-sol-password',
                    'source' => 'test',
                ];
            }
        };
        $status = new GreDespatchStatus($resolver, null, null, $factory);

        $result = $status->status([
            'ticket' => 'TICKET-SINTETICO-001',
            'issuer_ruc' => '20123456789',
            'environment' => 'BETA',
        ]);

        self::assertSame('98', $result['code']);
        self::assertSame('SENT', $result['transport_status']);
        self::assertSame(2, $calls);
    }

    public function testUnknownCodeRequiresManualReview(): void
    {
        $api = $this->statusApi(['cod_respuesta' => '42', 'ind_cdr_generado' => '0']);
        $result = $this->consult($api);

        self::assertSame('42', $result['code']);
        self::assertSame('UNKNOWN', $result['tax_status']);
        self::assertSame('RECONCILING', $result['transport_status']);
        self::assertSame(0, $api->sentCalls);
    }
}
