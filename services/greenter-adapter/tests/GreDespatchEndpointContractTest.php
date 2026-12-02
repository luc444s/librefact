<?php

declare(strict_types=1);

use Greenter\Sunat\GRE\Api\CpeApiInterface;
use Greenter\Sunat\GRE\Model\CpeDocument;
use Greenter\Sunat\GRE\Model\CpeResponse;
use Greenter\Sunat\GRE\Model\StatusResponse;
use Librefact\GreenterAdapter\Gre\GreDespatchStatus;
use Librefact\GreenterAdapter\Gre\GreDespatchTransport;
use Librefact\GreenterAdapter\Http\GreDespatchEndpoint;
use PHPUnit\Framework\TestCase;

require_once __DIR__.'/CertificateTestFactory.php';

final class GreDespatchEndpointContractTest extends TestCase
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

    private function resolver(): object
    {
        $fixture = CertificateTestFactory::make();
        $pem = $fixture['certificate_pem'].$fixture['private_key_pem'];

        return new class($pem) {
            private string $pem;
            public function __construct(string $pem) { $this->pem = $pem; }
            public function resolve(string $ruc): array
            {
                return ['certificate_pem' => $this->pem, 'sol_user' => 'TEST-SOL-USER', 'sol_password' => 'TEST-SOL-PASSWORD', 'source' => 'test'];
            }
        };
    }

    private function api(object $capture): CpeApiInterface
    {
        return new class($capture) implements CpeApiInterface {
            private object $capture;
            public function __construct(object $capture) { $this->capture = $capture; }
            public function enviarCpe(string $filename, CpeDocument $cpe_document): CpeResponse
            {
                $this->capture->sent = ($this->capture->sent ?? 0) + 1;
                return new CpeResponse(['num_ticket' => 'TICKET-SINTETICO-001']);
            }
            public function consultarEnvio(string $ticket): StatusResponse
            {
                $this->capture->consulted = ($this->capture->consulted ?? 0) + 1;
                return new StatusResponse(['cod_respuesta' => '98', 'ind_cdr_generado' => '0']);
            }
        };
    }

    private function endpoint(object $capture): GreDespatchEndpoint
    {
        $api = $this->api($capture);

        return new GreDespatchEndpoint(
            new GreDespatchTransport(null, null, $this->resolver(), null, $api),
            new GreDespatchStatus(null, null, $api)
        );
    }

    public function testEmitRouteReturnsTicketHashesAndInitialState(): void
    {
        $capture = new stdClass();
        $response = $this->endpoint($capture)->handle('POST', '/gre/despatches/emit', $this->payload());

        self::assertSame(200, $response['status_code']);
        self::assertSame('TICKET-SINTETICO-001', $response['body']['ticket']);
        self::assertSame('SENT', $response['body']['transport_status']);
        self::assertSame('PENDING', $response['body']['tax_status']);
        self::assertSame(1, $capture->sent);
        self::assertArrayNotHasKey('cdr_zip_base64', $response['body']);
    }

    public function testTransportista31IsStableAndDoesNotCallSunat(): void
    {
        $payload = $this->payload();
        $payload['document_type'] = '31';
        $payload['series'] = 'V001';
        $capture = new stdClass();
        $response = $this->endpoint($capture)->handle('POST', '/gre/despatches/emit', $payload);

        self::assertSame(409, $response['status_code']);
        self::assertSame('GRE_31_NOT_READY', $response['body']['code']);
        self::assertFalse(isset($capture->sent));
    }

    public function testInvalidPayloadIsRejectedBeforeTransport(): void
    {
        $capture = new stdClass();
        $response = $this->endpoint($capture)->handle('POST', '/gre/despatches/emit', ['document_type' => '09']);

        self::assertSame(400, $response['status_code']);
        self::assertSame('INVALID_REQUEST', $response['body']['code']);
        self::assertFalse(isset($capture->sent));
    }

    public function testStatusRouteConsultsOnlyAndValidatesIdentity(): void
    {
        $capture = new stdClass();
        $endpoint = $this->endpoint($capture);
        $response = $endpoint->handle('POST', '/gre/despatches/status', [
            'ticket' => 'TICKET-SINTETICO-001',
            'issuer_ruc' => '20123456789',
            'environment' => 'BETA',
        ]);
        self::assertSame(200, $response['status_code']);
        self::assertSame('98', $response['body']['code']);
        self::assertSame(0, $capture->sent ?? 0);
        self::assertSame(1, $capture->consulted);

        $invalid = $endpoint->handle('POST', '/gre/despatches/status', ['ticket' => '']);
        self::assertSame(400, $invalid['status_code']);
    }

    public function testUnknownRoutesAndMethodsAreRejected(): void
    {
        $endpoint = $this->endpoint(new stdClass());
        self::assertSame(404, $endpoint->handle('GET', '/gre/despatches/emit', [])['status_code']);
        self::assertSame(404, $endpoint->handle('POST', '/gre/despatches/unknown', [])['status_code']);
    }
}
