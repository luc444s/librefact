<?php

declare(strict_types=1);

/**
 * Ejecuta una validación real contra el sandbox público de Nubefact y guarda
 * evidencia sin secretos en nubefact-sandbox-evidence.json.
 *
 * Uso:
 *   php docs/gre/evidence/run_nubefact_sandbox.php
 */

$root = dirname(__DIR__, 3);
require $root.'/services/greenter-adapter/vendor/autoload.php';
require $root.'/services/greenter-adapter/tests/CertificateTestFactory.php';

use Greenter\Api\ApiFactory;
use Greenter\Api\InMemoryStore;
use Greenter\Sunat\GRE\Api\AuthApi;
use Greenter\Sunat\GRE\Configuration;
use GuzzleHttp\Client;
use Librefact\GreenterAdapter\Gre\GreDespatchStatus;
use Librefact\GreenterAdapter\Gre\GreDespatchTransport;

const RUC = '20161515648';
const AUTH_URL = 'https://gre-test.nubefact.com/v1';
const CPE_URL = 'https://gre-test.nubefact.com/v1';

$client = new Client();
$auth = new AuthApi($client, (new Configuration())->setHost(AUTH_URL));
$factory = new ApiFactory($auth, $client, new InMemoryStore(), CPE_URL);
$api = $factory->create(
    getenv('LIBREFACT_NUBEFACT_CLIENT_ID') ?: 'test-85e5b0ae-255c-4891-a595-0b98c65c9854',
    getenv('LIBREFACT_NUBEFACT_CLIENT_SECRET') ?: 'test-Hty/M6QshYvPgItX2P0+Kw==',
    RUC.'MODDATOS',
    'MODDATOS'
);

$certificate = CertificateTestFactory::make('test-p12-password');
$pem = $certificate['certificate_pem']."\n".$certificate['private_key_pem'];
$resolver = new class($pem) {
    private string $pem;
    public function __construct(string $pem) { $this->pem = $pem; }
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

function payload(string $type, string $series, int $number): array
{
    return [
        'environment' => 'NUBEFACT_SANDBOX',
        'issuer_ruc' => RUC,
        'issuer_name' => 'GREENTER S.A.C.',
        'document_type' => $type,
        'series' => $series,
        'number' => $number,
        'issue_date' => date('Y-m-d'),
        'recipient' => ['doc_type' => '6', 'doc_number' => '20987654321', 'name' => 'DESTINATARIO PRUEBA SAC'],
        'vehicle' => ['plate' => 'ABC123'],
        'driver' => [
            'doc_type' => '1', 'doc_number' => '12345678', 'first_name' => 'JUAN',
            'family_name' => 'PEREZ', 'license' => 'Q12345678',
        ],
        'shipment' => [
            'transfer_code' => '01', 'transfer_mode' => '02', 'transfer_date' => date('Y-m-d'),
            'weight_total' => 1.0, 'weight_unit' => 'KGM',
            'departure' => ['ubigeo' => '150101', 'address' => 'PARTIDA PRUEBA'],
            'arrival' => ['ubigeo' => '150122', 'address' => 'LLEGADA PRUEBA'],
        ],
        'items' => [['code' => 'BIEN-1', 'description' => 'BIEN DE PRUEBA', 'quantity' => 1, 'unit' => 'NIU']],
    ];
}

$transport = new GreDespatchTransport(null, null, $resolver, null, $api);
$statusClient = new GreDespatchStatus(null, null, $api);
$evidence = [
    'environment' => 'NUBEFACT_SANDBOX',
    'auth_url' => AUTH_URL,
    'cpe_url' => CPE_URL,
    'captured_at' => gmdate('c'),
    'documents' => [],
];

foreach ([['31', 'V001'], ['09', 'T001']] as [$type, $series]) {
    $payload = payload($type, $series, random_int(10000000, 99999999));
    if ($type === '31') {
        $payload['sender'] = ['doc_type' => '6', 'doc_number' => '20111111111', 'name' => 'REMITENTE PRUEBA SAC'];
    }
    $sent = $transport->emit($payload);
    if (($sent['success'] ?? false) !== true) {
        fwrite(STDERR, "Send failed for $type: ".json_encode($sent['errors'] ?? [])."\n");
        exit(1);
    }
    $state = [];
    for ($i = 0; $i < 12; $i++) {
        $state = $statusClient->status([
            'ticket' => $sent['ticket'],
            'issuer_ruc' => RUC,
            'environment' => 'NUBEFACT_SANDBOX',
        ]);
        if (($state['code'] ?? null) === '0' || ($state['code'] ?? null) === '99') {
            break;
        }
        sleep(3);
    }
    $evidence['documents'][] = [
        'document_type' => $type,
        'identity' => $type.' '.$series.'-'.$payload['number'],
        'ticket' => $sent['ticket'],
        'xml_hash' => $sent['xml_hash'],
        'zip_hash' => $sent['zip_hash'],
        'transport_status' => $state['transport_status'] ?? null,
        'tax_status' => $state['tax_status'] ?? null,
        'cdr_code' => $state['code'] ?? null,
        'cdr_hash' => $state['cdr_hash'] ?? null,
        'observations' => $state['observations'] ?? [],
    ];
}

file_put_contents(__DIR__.'/nubefact-sandbox-evidence.json', json_encode($evidence, JSON_PRETTY_PRINT | JSON_UNESCAPED_SLASHES)."\n");
echo json_encode($evidence, JSON_PRETTY_PRINT | JSON_UNESCAPED_SLASHES)."\n";
