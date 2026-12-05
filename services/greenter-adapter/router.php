<?php

declare(strict_types=1);

require_once __DIR__ . '/vendor/autoload.php';

use Librefact\GreenterAdapter\Http\CertificateEndpoint;
use Librefact\GreenterAdapter\Http\EmitDocumentEndpoint;
use Librefact\GreenterAdapter\Http\GreCredentialEndpoint;
use Librefact\GreenterAdapter\Http\GreDespatchEndpoint;
use Librefact\GreenterAdapter\Http\FiscalAnnulmentEndpoint;
use Librefact\GreenterAdapter\Support\EnvFileLoader;
use Librefact\GreenterAdapter\Support\RequestContext;

$projectRoot = dirname(__DIR__, 2);
EnvFileLoader::load($projectRoot . '/.env');

$runtimeSecrets = getenv('LIBREFACT_RUNTIME_SECRETS_FILE') ?: '/run/librefact/runtime.env';
if (is_file($runtimeSecrets)) {
    foreach (file($runtimeSecrets, FILE_IGNORE_NEW_LINES | FILE_SKIP_EMPTY_LINES) ?: [] as $line) {
        $line = trim($line);
        if ($line === '' || $line[0] === '#' || !str_contains($line, '=')) {
            continue;
        }
        [$key, $value] = explode('=', $line, 2);
        if ($key !== '' && getenv($key) === false) {
            putenv($key . '=' . $value);
        }
    }
}

$tenantHeader = $_SERVER['HTTP_X_LIBREFACT_TENANT'] ?? null;
RequestContext::setTenantId(is_string($tenantHeader) ? $tenantHeader : null);

if (getenv('LIBREFACT_SUNAT_CERT_PATH') === false && getenv('LIBREFACT_SUNAT_CERTIFICATE_PEM_PATH') !== false) {
    putenv('LIBREFACT_SUNAT_CERT_PATH=' . getenv('LIBREFACT_SUNAT_CERTIFICATE_PEM_PATH'));
}

$method = $_SERVER['REQUEST_METHOD'] ?? 'GET';
$path = parse_url($_SERVER['REQUEST_URI'] ?? '/', PHP_URL_PATH);
$payload = json_decode(file_get_contents('php://input'), true) ?? [];

try {
    $isCertificatePath = $path === '/certificates/import' || strpos($path, '/certificates/') === 0;
    $isGreCredentialPath = strpos($path, '/gre-credentials/') === 0;
    $isGreDespatchPath = strpos($path, '/gre/despatches/') === 0;
    $isFiscalAnnulmentPath = strpos($path, '/fiscal-annulments/') === 0;
    if ($isFiscalAnnulmentPath) {
        $endpoint = new FiscalAnnulmentEndpoint();
    } elseif ($isCertificatePath) {
        $endpoint = new CertificateEndpoint();
    } elseif ($isGreCredentialPath) {
        $endpoint = new GreCredentialEndpoint();
    } elseif ($isGreDespatchPath) {
        $endpoint = new GreDespatchEndpoint();
    } else {
        $endpoint = new EmitDocumentEndpoint();
    }
    $result = $endpoint->handle($method, $path, $payload);
    http_response_code($result['status_code']);
    header('Content-Type: application/json');
    if ($result['status_code'] !== 204) {
        echo json_encode($result['body']);
    }
} catch (\Throwable $e) {
    http_response_code(500);
    header('Content-Type: application/json');
    echo json_encode([
        'success' => false,
        'status' => 'error',
        'provider' => 'PE_SUNAT_GREENTER',
        'errors' => [['code' => 'ROUTER_ERROR', 'message' => 'Error interno del adaptador GRE.']],
    ]);
}
