<?php

declare(strict_types=1);

use Greenter\Sunat\GRE\Api\CpeApiInterface;
use Greenter\Sunat\GRE\Model\CpeDocument;
use Greenter\Sunat\GRE\Model\CpeResponse as GreCpeResponse;
use Greenter\Sunat\GRE\Model\StatusResponse as GreStatusResponse;
use Librefact\GreenterAdapter\Gre\GreDespatchTransport;
use PHPUnit\Framework\TestCase;

require_once __DIR__.'/CertificateTestFactory.php';

final class GreDespatchTransportTest extends TestCase
{
    private function payload(): array
    {
        return json_decode(
            (string) file_get_contents(__DIR__.'/fixtures/gre_despatch_emit_minimal.json'),
            true,
            512,
            JSON_THROW_ON_ERROR
        );
    }

    private function resolver(string $certificatePem): object
    {
        return new class($certificatePem) {
            private string $pem;
            public function __construct(string $pem) { $this->pem = $pem; }
            public function resolve(string $ruc): array
            {
                return [
                    'certificate_pem' => $this->pem,
                    'sol_user' => 'TEST-SOL-USER',
                    'sol_password' => 'TEST-SOL-PASSWORD',
                    'source' => 'test',
                ];
            }
        };
    }

    private function api(object $capture): CpeApiInterface
    {
        return new class($capture) implements CpeApiInterface {
            private object $capture;
            public function __construct(object $capture) { $this->capture = $capture; }
            public function enviarCpe(string $filename, CpeDocument $cpe_document): GreCpeResponse
            {
                $this->capture->sent = ['filename' => $filename, 'document' => $cpe_document];
                return new GreCpeResponse(['num_ticket' => 'TICKET-SINTETICO-001']);
            }
            public function consultarEnvio(string $ticket): GreStatusResponse
            {
                $this->capture->consulted = $ticket;
                return new GreStatusResponse(['cod_respuesta' => '98', 'ind_cdr_generado' => '0']);
            }
        };
    }

    public function testEmitsSignedAndCompressedDespatchWithoutCdr(): void
    {
        $fixture = CertificateTestFactory::make();
        $certificate = $fixture['certificate_pem'].$fixture['private_key_pem'];
        $capture = new stdClass();
        $api = $this->api($capture);
        $transport = new GreDespatchTransport(null, null, $this->resolver($certificate), null, $api);

        $result = $transport->emit($this->payload());

        self::assertTrue($result['success']);
        self::assertSame('SENT', $result['transport_status']);
        self::assertSame('PENDING', $result['tax_status']);
        self::assertSame('TICKET-SINTETICO-001', $result['ticket']);
        self::assertNull($result['cdr_zip_base64'] ?? null);
        self::assertSame('20123456789-09-T001-1', $capture->sent['filename']);

        $sentZip = base64_decode((string) $capture->sent['document']->getArchivo()->getArcGreZip(), true);
        self::assertSame(hash('sha256', $sentZip), $result['zip_hash']);
        self::assertSame(hash('sha256', $sentZip), $capture->sent['document']->getArchivo()->getHashZip());
        $xml = base64_decode((string) $result['xml_base64'], true);
        self::assertSame(hash('sha256', $xml), $result['xml_hash']);
        self::assertStringContainsString('<ds:Signature', $xml);

        $serialized = json_encode($result, JSON_THROW_ON_ERROR);
        self::assertStringNotContainsString('TEST-SOL-USER', $serialized);
        self::assertStringNotContainsString('TEST-SOL-PASSWORD', $serialized);
    }

    public function testTransportista31FailsClosedWithoutCallingSunat(): void
    {
        $payload = $this->payload();
        $payload['document_type'] = '31';
        $payload['series'] = 'V001';
        $capture = new stdClass();
        $fixture = CertificateTestFactory::make();
        $transport = new GreDespatchTransport(
            null,
            null,
            $this->resolver($fixture['certificate_pem'].$fixture['private_key_pem']),
            null,
            $this->api($capture)
        );

        $result = $transport->emit($payload);

        self::assertFalse($result['success']);
        self::assertSame('INVALID_REQUEST', $result['code']);
        self::assertFalse(isset($capture->sent));
    }

    public function testProductionIsDisabledWithoutExplicitOptIn(): void
    {
        $payload = $this->payload();
        $payload['environment'] = 'SUNAT_PRODUCTION';
        $capture = new stdClass();
        $fixture = CertificateTestFactory::make();
        $transport = new GreDespatchTransport(
            null,
            null,
            $this->resolver($fixture['certificate_pem'].$fixture['private_key_pem']),
            null,
            $this->api($capture)
        );

        $result = $transport->emit($payload);

        self::assertFalse($result['success']);
        self::assertSame('PRODUCTION_DISABLED', $result['code']);
        self::assertFalse(isset($capture->sent));
    }
}
