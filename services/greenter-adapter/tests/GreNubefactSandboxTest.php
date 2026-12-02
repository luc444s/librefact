<?php

declare(strict_types=1);

use Greenter\Api\ApiFactory;
use Greenter\Api\InMemoryStore;
use Greenter\Sunat\GRE\Api\AuthApi;
use Greenter\Sunat\GRE\Configuration;
use GuzzleHttp\Client;
use Librefact\GreenterAdapter\Gre\GreDespatchStatus;
use Librefact\GreenterAdapter\Gre\GreDespatchTransport;
use PHPUnit\Framework\TestCase;

require_once __DIR__.'/CertificateTestFactory.php';

/**
 * Real GRE sandbox validation against Nubefact.
 *
 * Gated by LIBREFACT_GRE_SANDBOX=1. Uses only sandbox credentials and
 * synthetic identities. It never targets SUNAT production.
 */
final class GreNubefactSandboxTest extends TestCase
{
    private const RUC = '20161515648';
    private const AUTH_URL = 'https://gre-test.nubefact.com/v1';
    private const CPE_URL = 'https://gre-test.nubefact.com/v1';

    private function api()
    {
        $client = new Client();
        $auth = new AuthApi($client, (new Configuration())->setHost(self::AUTH_URL));
        $factory = new ApiFactory($auth, $client, new InMemoryStore(), self::CPE_URL);

        return $factory->create(
            getenv('LIBREFACT_NUBEFACT_CLIENT_ID') ?: 'test-85e5b0ae-255c-4891-a595-0b98c65c9854',
            getenv('LIBREFACT_NUBEFACT_CLIENT_SECRET') ?: 'test-Hty/M6QshYvPgItX2P0+Kw==',
            self::RUC.'MODDATOS',
            'MODDATOS'
        );
    }

    private function materialResolver()
    {
        $fixture = CertificateTestFactory::make('test-p12-password');
        $pem = $fixture['certificate_pem']."\n".$fixture['private_key_pem'];

        return new class($pem) {
            private string $pem;

            public function __construct(string $pem)
            {
                $this->pem = $pem;
            }

            public function resolve(string $ruc): array
            {
                return [
                    'certificate_pem' => $this->pem,
                    'sol_user' => 'MODDATOS',
                    'sol_password' => 'MODDATOS',
                    'source' => 'nubefact-sandbox',
                ];
            }
        };
    }

    private function basePayload(string $type, string $series, int $number): array
    {
        return [
            'environment' => 'NUBEFACT_SANDBOX',
            'issuer_ruc' => self::RUC,
            'issuer_name' => 'GREENTER S.A.C.',
            'document_type' => $type,
            'series' => $series,
            'number' => $number,
            'issue_date' => date('Y-m-d'),
            'recipient' => [
                'doc_type' => '6',
                'doc_number' => '20987654321',
                'name' => 'DESTINATARIO PRUEBA SAC',
            ],
            'vehicle' => ['plate' => 'ABC123'],
            'driver' => [
                'doc_type' => '1',
                'doc_number' => '12345678',
                'first_name' => 'JUAN',
                'family_name' => 'PEREZ',
                'license' => 'Q12345678',
            ],
            'shipment' => [
                'transfer_code' => '01',
                'transfer_mode' => '02',
                'transfer_date' => date('Y-m-d'),
                'weight_total' => 1.0,
                'weight_unit' => 'KGM',
                'departure' => ['ubigeo' => '150101', 'address' => 'PARTIDA PRUEBA'],
                'arrival' => ['ubigeo' => '150122', 'address' => 'LLEGADA PRUEBA'],
            ],
            'items' => [
                ['code' => 'BIEN-1', 'description' => 'BIEN DE PRUEBA', 'quantity' => 1, 'unit' => 'NIU'],
            ],
        ];
    }

    private function poll(GreDespatchStatus $status, string $ticket): array
    {
        $state = [];
        for ($i = 0; $i < 12; $i++) {
            $state = $status->status([
                'ticket' => $ticket,
                'issuer_ruc' => self::RUC,
                'environment' => 'NUBEFACT_SANDBOX',
            ]);
            if (($state['tax_status'] ?? null) !== 'PENDING' || ($state['code'] ?? null) === '99') {
                return $state;
            }
            sleep(3);
        }

        return $state;
    }

    public function testGre31SandboxAcceptsAndReturnsCdr(): void
    {
        if (getenv('LIBREFACT_GRE_SANDBOX') !== '1') {
            self::markTestSkipped('Set LIBREFACT_GRE_SANDBOX=1 to run the Nubefact sandbox test.');
        }

        $api = $this->api();
        $transport = new GreDespatchTransport(null, null, $this->materialResolver(), null, $api);
        $payload = $this->basePayload('31', 'V001', random_int(10000000, 99999999));
        $payload['sender'] = [
            'doc_type' => '6',
            'doc_number' => '20111111111',
            'name' => 'REMITENTE PRUEBA SAC',
        ];

        $sent = $transport->emit($payload);
        self::assertTrue($sent['success'], json_encode($sent['errors'] ?? []));
        self::assertNotEmpty($sent['ticket']);
        self::assertNotEmpty($sent['xml_hash']);
        self::assertNotEmpty($sent['zip_hash']);

        $status = new GreDespatchStatus(null, null, $api);
        $state = $this->poll($status, (string) $sent['ticket']);

        self::assertSame('DELIVERED', $state['transport_status'] ?? null, json_encode($state));
        self::assertContains($state['tax_status'] ?? null, ['ACCEPTED', 'ACCEPTED_WITH_OBSERVATIONS'], json_encode($state));
        self::assertSame('0', $state['code'] ?? null, json_encode($state));
        self::assertNotEmpty($state['cdr_zip_base64'] ?? null);
    }

    public function testGre09SandboxAcceptsAndReturnsCdr(): void
    {
        if (getenv('LIBREFACT_GRE_SANDBOX') !== '1') {
            self::markTestSkipped('Set LIBREFACT_GRE_SANDBOX=1 to run the Nubefact sandbox test.');
        }

        $api = $this->api();
        $transport = new GreDespatchTransport(null, null, $this->materialResolver(), null, $api);
        $payload = $this->basePayload('09', 'T001', random_int(10000000, 99999999));

        $sent = $transport->emit($payload);
        self::assertTrue($sent['success'], json_encode($sent['errors'] ?? []));
        self::assertNotEmpty($sent['ticket']);

        $status = new GreDespatchStatus(null, null, $api);
        $state = $this->poll($status, (string) $sent['ticket']);

        self::assertSame('DELIVERED', $state['transport_status'] ?? null, json_encode($state));
        self::assertContains($state['tax_status'] ?? null, ['ACCEPTED', 'ACCEPTED_WITH_OBSERVATIONS'], json_encode($state));
        self::assertSame('0', $state['code'] ?? null, json_encode($state));
        self::assertNotEmpty($state['cdr_zip_base64'] ?? null);
    }
}
