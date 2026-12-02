<?php

declare(strict_types=1);

use Greenter\Sunat\GRE\Api\CpeApiInterface;
use Greenter\Sunat\GRE\Model\CpeDocument;
use Greenter\Sunat\GRE\Model\CpeResponse as GreCpeResponse;
use Greenter\Sunat\GRE\Model\StatusResponse as GreStatusResponse;
use Librefact\GreenterAdapter\Gre\Gre31XmlValidator;
use Librefact\GreenterAdapter\Gre\GreDespatchTransport;
use PHPUnit\Framework\TestCase;

require_once __DIR__.'/CertificateTestFactory.php';

final class Gre31TransportTest extends TestCase
{
    private function payload(): array
    {
        return json_decode(
            (string) file_get_contents(__DIR__.'/fixtures/gre31_transportista_minimal.json'),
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

                return new GreCpeResponse(['num_ticket' => 'TICKET-GRE31-SINTETICO']);
            }
            public function consultarEnvio(string $ticket): GreStatusResponse
            {
                $this->capture->consulted = $ticket;

                return new GreStatusResponse(['cod_respuesta' => '98', 'ind_cdr_generado' => '0']);
            }
        };
    }

    public function testEmitsSignedValidated31AndReturnsTicket(): void
    {
        $fixture = CertificateTestFactory::make();
        $certificate = $fixture['certificate_pem'].$fixture['private_key_pem'];
        $capture = new stdClass();
        $transport = new GreDespatchTransport(
            null,
            null,
            $this->resolver($certificate),
            null,
            $this->api($capture)
        );

        $result = $transport->emit($this->payload());

        self::assertTrue($result['success'], (string) json_encode($result['errors'] ?? []));
        self::assertSame('SENT', $result['transport_status']);
        self::assertSame('PENDING', $result['tax_status']);
        self::assertSame('TICKET-GRE31-SINTETICO', $result['ticket']);
        self::assertNull($result['cdr_zip_base64'] ?? null);
        self::assertSame('20123456789-31-V001-1', $capture->sent['filename']);

        $xml = base64_decode((string) $result['xml_base64'], true);
        self::assertStringContainsString('<cac:DespatchParty>', $xml);
        self::assertStringContainsString('<cac:DespatchSupplierParty>', $xml);
        self::assertStringContainsString('<ds:Signature', $xml);
        self::assertSame([], (new Gre31XmlValidator())->validate($xml));

        $zip = base64_decode((string) $result['zip_base64'], true);
        self::assertSame(hash('sha256', $zip), $result['zip_hash']);
        self::assertSame(hash('sha256', $xml), $result['xml_hash']);

        $serialized = json_encode($result, JSON_THROW_ON_ERROR);
        self::assertStringNotContainsString('TEST-SOL-USER', $serialized);
        self::assertStringNotContainsString('TEST-SOL-PASSWORD', $serialized);
    }

    public function testValidationFailureNeverCompressesOrCallsSunat(): void
    {
        $fixture = CertificateTestFactory::make();
        $certificate = $fixture['certificate_pem'].$fixture['private_key_pem'];
        $capture = new stdClass();
        $transport = new GreDespatchTransport(
            null,
            null,
            $this->resolver($certificate),
            null,
            $this->api($capture),
            null,
            new Gre31XmlValidator('/ruta/inexistente/UBL-DespatchAdvice-2.1.xsd')
        );

        $result = $transport->emit($this->payload());

        self::assertFalse($result['success']);
        self::assertSame('VALIDATION_ERROR', $result['code']);
        self::assertNull($result['zip_base64']);
        self::assertFalse(isset($capture->sent));
    }
}
