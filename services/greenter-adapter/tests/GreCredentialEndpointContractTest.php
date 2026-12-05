<?php

declare(strict_types=1);

use Librefact\GreenterAdapter\Certificate\CertificateStore;
use Librefact\GreenterAdapter\GreCredential\GreCredentialStore;
use Librefact\GreenterAdapter\Http\GreCredentialEndpoint;
use PHPUnit\Framework\TestCase;

require_once __DIR__ . '/CertificateTestFactory.php';

final class GreCredentialEndpointContractTest extends TestCase
{
    public function testRouterDispatchesGreCredentialPaths(): void
    {
        $root = sys_get_temp_dir() . '/librefact-gre-router-' . bin2hex(random_bytes(6));
        $script = 'putenv("LIBREFACT_GRE_CREDENTIAL_STORE=" . ' . var_export($root, true) . ');'
            . ' $_SERVER["REQUEST_METHOD"] = "GET";'
            . ' $_SERVER["REQUEST_URI"] = "/gre-credentials/20123456789/BETA";'
            . ' require ' . var_export(dirname(__DIR__) . '/router.php', true) . ';';
        $lines = [];
        exec(escapeshellarg(PHP_BINARY) . ' -r ' . escapeshellarg($script), $lines, $exitCode);
        self::assertSame(0, $exitCode, implode("\n", $lines));

        $body = json_decode(implode("\n", $lines), true);
        self::assertIsArray($body);
        self::assertSame(['environment', 'ruc', 'configured', 'updated_at'], array_keys($body));
        self::assertSame('20123456789', $body['ruc']);
        self::assertFalse($body['configured']);
        self::assertDirectoryDoesNotExist($root);
    }

    public function testLifecycleNeverSerializesSecrets(): void
    {
        $root = sys_get_temp_dir() . '/librefact-gre-endpoint-' . bin2hex(random_bytes(6));
        $endpoint = new GreCredentialEndpoint(new GreCredentialStore($root, base64_encode(random_bytes(32))));
        $put = $endpoint->handle('PUT', '/gre-credentials/20123456789/BETA', ['client_id' => 'test-client-id-alpha', 'client_secret' => 'test-client-secret-alpha']);
        self::assertSame(200, $put['status_code']);
        self::assertSame(['environment', 'ruc', 'configured', 'updated_at'], array_keys($put['body']));
        $serialized = json_encode($put['body']);
        self::assertStringNotContainsString('test-client-id-alpha', $serialized);
        self::assertStringNotContainsString('test-client-secret-alpha', $serialized);
        self::assertArrayNotHasKey('client_id', $put['body']);
        self::assertArrayNotHasKey('client_id_hint', $put['body']);
        self::assertArrayNotHasKey('client_secret', $put['body']);

        $stored = (string) file_get_contents($root . '/20123456789/BETA.json');
        $get = $endpoint->handle('GET', '/gre-credentials/20123456789/BETA', []);
        self::assertSame(200, $get['status_code']);
        self::assertSame(['environment', 'ruc', 'configured', 'updated_at'], array_keys($get['body']));
        self::assertStringNotContainsString('test-client-id-alpha', json_encode($get['body']));
        self::assertSame($stored, (string) file_get_contents($root . '/20123456789/BETA.json'));

        self::assertSame(204, $endpoint->handle('DELETE', '/gre-credentials/20123456789/BETA', [])['status_code']);
        self::assertSame(204, $endpoint->handle('DELETE', '/gre-credentials/20123456789/BETA', [])['status_code']);
        @rmdir($root . '/20123456789'); @rmdir($root);
    }

    public function testPreflightRequiresCertificateAndDecryptableCredentials(): void
    {
        $certificateRoot = sys_get_temp_dir() . '/librefact-cert-endpoint-' . bin2hex(random_bytes(6));
        $greRoot = sys_get_temp_dir() . '/librefact-gre-endpoint-' . bin2hex(random_bytes(6));
        $fixture = CertificateTestFactory::make('test-p12-password');
        (new CertificateStore($certificateRoot))->store('20123456789', $fixture['certificate_pem'], [
            'sol_user' => 'test-sol-user',
            'sol_password' => 'test-sol-password',
        ]);
        $endpoint = new GreCredentialEndpoint(
            new GreCredentialStore($greRoot, base64_encode(random_bytes(32))),
            new CertificateStore($certificateRoot)
        );

        $get = $endpoint->handle('GET', '/gre-credentials/20123456789/BETA', []);
        self::assertSame(200, $get['status_code']);
        self::assertFalse($get['body']['configured']);
        self::assertDirectoryDoesNotExist($greRoot);

        $missingCredentials = $endpoint->handle('GET', '/gre-credentials/20123456789/BETA/preflight', []);
        self::assertSame('NOT_READY', $missingCredentials['body']['status']);
        self::assertSame('GRE_CREDENTIALS_NOT_FOUND', $missingCredentials['body']['code']);
        self::assertDirectoryDoesNotExist($greRoot);

        $endpoint->handle('PUT', '/gre-credentials/20123456789/BETA', ['client_id' => 'test-client-id-alpha', 'client_secret' => 'test-client-secret-alpha']);
        $stored = (string) file_get_contents($greRoot . '/20123456789/BETA.json');
        $ready = $endpoint->handle('GET', '/gre-credentials/20123456789/beta/preflight', []);
        self::assertSame(['status' => 'READY', 'code' => 'READY'], $ready['body']);
        self::assertSame($stored, (string) file_get_contents($greRoot . '/20123456789/BETA.json'));

        $missingCertificate = $endpoint->handle('GET', '/gre-credentials/20987654321/BETA/preflight', []);
        self::assertSame('CERTIFICATE_NOT_CONFIGURED', $missingCertificate['body']['code']);

        CertificateTestFactory::removeDirectory($certificateRoot);
        CertificateTestFactory::removeDirectory($greRoot);
    }

    public function testPreflightReturnsStableCodesForInvalidKeyAndCorruptedBlob(): void
    {
        $certificateRoot = sys_get_temp_dir() . '/librefact-cert-endpoint-' . bin2hex(random_bytes(6));
        $greRoot = sys_get_temp_dir() . '/librefact-gre-endpoint-' . bin2hex(random_bytes(6));
        $fixture = CertificateTestFactory::make('test-p12-password');
        (new CertificateStore($certificateRoot))->store('20123456789', $fixture['certificate_pem'], [
            'sol_user' => 'test-sol-user', 'sol_password' => 'test-sol-password',
        ]);

        $validStore = new GreCredentialStore($greRoot, base64_encode(random_bytes(32)));
        $validStore->store('20123456789', 'BETA', 'synthetic-client', 'synthetic-secret');
        $blob = $greRoot . '/20123456789/BETA.json';

        $invalidKey = new GreCredentialEndpoint(new GreCredentialStore($greRoot, 'invalid'), new CertificateStore($certificateRoot));
        self::assertSame('INVALID_SECRET_KEY', $invalidKey->handle('GET', '/gre-credentials/20123456789/BETA/preflight', [])['body']['code']);

        file_put_contents($blob, '{"version":1,"nonce":"invalid","ciphertext":"invalid"}');
        $corrupted = new GreCredentialEndpoint($validStore, new CertificateStore($certificateRoot));
        self::assertSame('GRE_CREDENTIALS_CORRUPTED', $corrupted->handle('GET', '/gre-credentials/20123456789/BETA/preflight', [])['body']['code']);

        CertificateTestFactory::removeDirectory($certificateRoot);
        CertificateTestFactory::removeDirectory($greRoot);
    }

    public function testPreflightRejectsUnreadableAndExpiredCertificates(): void
    {
        $unreadableRoot = sys_get_temp_dir() . '/librefact-cert-endpoint-' . bin2hex(random_bytes(6));
        mkdir($unreadableRoot . '/20123456789', 0700, true);
        file_put_contents($unreadableRoot . '/20123456789/certificate.pem', 'not-a-certificate');
        $endpoint = new GreCredentialEndpoint(
            new GreCredentialStore(sys_get_temp_dir() . '/librefact-gre-endpoint-' . bin2hex(random_bytes(6)), base64_encode(random_bytes(32))),
            new CertificateStore($unreadableRoot)
        );
        $unreadable = $endpoint->handle('GET', '/gre-credentials/20123456789/BETA/preflight', []);
        self::assertSame('NOT_READY', $unreadable['body']['status']);
        self::assertSame('CERTIFICATE_UNREADABLE', $unreadable['body']['code']);
        CertificateTestFactory::removeDirectory($unreadableRoot);

        $expiredRoot = sys_get_temp_dir() . '/librefact-cert-endpoint-' . bin2hex(random_bytes(6));
        $fixture = CertificateTestFactory::make('test-p12-password', 0);
        (new CertificateStore($expiredRoot))->store('20123456789', $fixture['certificate_pem'], [
            'sol_user' => 'test-sol-user',
            'sol_password' => 'test-sol-password',
        ]);
        $expiredEndpoint = new GreCredentialEndpoint(
            new GreCredentialStore(sys_get_temp_dir() . '/librefact-gre-endpoint-' . bin2hex(random_bytes(6)), base64_encode(random_bytes(32))),
            new CertificateStore($expiredRoot)
        );
        $expired = $expiredEndpoint->handle('GET', '/gre-credentials/20123456789/BETA/preflight', []);
        self::assertSame('NOT_READY', $expired['body']['status']);
        self::assertSame('CERTIFICATE_EXPIRED', $expired['body']['code']);
        CertificateTestFactory::removeDirectory($expiredRoot);
    }

    public function testPreflightRejectsMissingSolUserSeparately(): void
    {
        $response = $this->preflightWithSolCredentials('   ', 'test-sol-password');
        self::assertSame('NOT_READY', $response['body']['status']);
        self::assertSame('SOL_CREDENTIALS_MISSING', $response['body']['code']);
    }

    public function testPreflightRejectsMissingSolPasswordSeparately(): void
    {
        $response = $this->preflightWithSolCredentials('test-sol-user', '');
        self::assertSame('NOT_READY', $response['body']['status']);
        self::assertSame('SOL_CREDENTIALS_MISSING', $response['body']['code']);
    }

    private function preflightWithSolCredentials(string $solUser, string $solPassword): array
    {
        $certificateRoot = sys_get_temp_dir() . '/librefact-cert-endpoint-' . bin2hex(random_bytes(6));
        $fixture = CertificateTestFactory::make('test-p12-password');
        (new CertificateStore($certificateRoot))->store('20123456789', $fixture['certificate_pem'], [
            'sol_user' => $solUser,
            'sol_password' => $solPassword,
        ]);
        $endpoint = new GreCredentialEndpoint(
            new GreCredentialStore(sys_get_temp_dir() . '/librefact-gre-endpoint-' . bin2hex(random_bytes(6)), base64_encode(random_bytes(32))),
            new CertificateStore($certificateRoot)
        );

        try {
            return $endpoint->handle('GET', '/gre-credentials/20123456789/BETA/preflight', []);
        } finally {
            CertificateTestFactory::removeDirectory($certificateRoot);
        }
    }

    public function testPutRejectsBlankCredentialsAndErrorsDoNotEchoInput(): void
    {
        $root = sys_get_temp_dir() . '/librefact-gre-endpoint-' . bin2hex(random_bytes(6));
        $endpoint = new GreCredentialEndpoint(new GreCredentialStore($root, base64_encode(random_bytes(32))));

        foreach ([
            ['client_id' => '', 'client_secret' => 'test-client-secret-alpha'],
            ['client_id' => 'test-client-id-alpha', 'client_secret' => '   '],
        ] as $payload) {
            $response = $endpoint->handle('PUT', '/gre-credentials/20123456789/BETA', $payload);
            self::assertSame(400, $response['status_code']);
            self::assertSame('INVALID_CREDENTIALS', $response['body']['errors'][0]['code']);
            self::assertStringNotContainsString('test-client-id-alpha', json_encode($response));
            self::assertStringNotContainsString('test-client-secret-alpha', json_encode($response));
        }
        self::assertDirectoryDoesNotExist($root);

        $response = $endpoint->handle('PUT', '/gre-credentials/20123456789/OTHER', ['client_id' => 'test-client-id-alpha', 'client_secret' => 'test-client-secret-alpha']);
        self::assertSame(400, $response['status_code']);
        self::assertSame('INVALID_ENVIRONMENT', $response['body']['errors'][0]['code']);
        self::assertStringNotContainsString('test-client-id-alpha', json_encode($response));
        self::assertStringNotContainsString('test-client-secret-alpha', json_encode($response));

        $preflight = $endpoint->handle('GET', '/gre-credentials/20123456789/OTHER/preflight', []);
        self::assertSame('NOT_READY', $preflight['body']['status']);
        self::assertSame('INVALID_ENVIRONMENT', $preflight['body']['code']);
        self::assertDirectoryDoesNotExist($root);
    }
}
