<?php

declare(strict_types=1);

use Librefact\GreenterAdapter\Certificate\CertificateStore;
use Librefact\GreenterAdapter\GreAuth\EncryptedFileTokenStore;
use Librefact\GreenterAdapter\GreAuth\GreAuthException;
use Librefact\GreenterAdapter\GreAuth\GreTokenFetcher;
use Librefact\GreenterAdapter\GreAuth\GreTokenProvider;
use Librefact\GreenterAdapter\GreCredential\GreCredentialStore;
use Librefact\GreenterAdapter\Http\GreCredentialEndpoint;
use PHPUnit\Framework\TestCase;

final class GreCredentialEndpointVerifyTest extends TestCase
{
    private string $root;

    protected function setUp(): void
    {
        $this->root = sys_get_temp_dir() . '/librefact-gre-verify-' . bin2hex(random_bytes(6));
    }

    protected function tearDown(): void
    {
        self::removeDirectory($this->root);
    }

    private static function removeDirectory(string $directory): void
    {
        if (!is_dir($directory)) {
            return;
        }
        foreach (glob($directory . '/*') ?: [] as $entry) {
            if (is_dir($entry)) {
                self::removeDirectory($entry);
            } else {
                @unlink($entry);
            }
        }
        @rmdir($directory);
    }

    private function endpoint(GreTokenFetcher $fetcher): array
    {
        $credentialStore = new GreCredentialStore($this->root . '/credentials', base64_encode(random_bytes(32)));
        $material = new class {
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
        $provider = new GreTokenProvider(
            new EncryptedFileTokenStore($this->root . '/tokens', base64_encode(random_bytes(32))),
            $fetcher,
            $credentialStore,
            $material
        );

        return [
            new GreCredentialEndpoint($credentialStore, new CertificateStore($this->root . '/certificates'), $provider),
            $provider,
        ];
    }

    private function fetcher(object $counter): GreTokenFetcher
    {
        return new class($counter) implements GreTokenFetcher {
            private object $counter;
            public function __construct(object $counter) { $this->counter = $counter; }
            public function fetch(string $ruc, string $environment, string $clientId, string $clientSecret, string $solUser, string $solPassword): array
            {
                $this->counter->calls++;
                return ['access_token' => 'VERIFY-TOKEN-' . $this->counter->calls, 'expires_in' => 3600];
            }
        };
    }

    public function testVerifyReturnsReadyMetadataWithoutSecrets(): void
    {
        $counter = new stdClass();
        $counter->calls = 0;
        [$endpoint] = $this->endpoint($this->fetcher($counter));
        $endpoint->handle('PUT', '/gre-credentials/20123456789/BETA', [
            'tenant_id' => 'tenant-a',
            'client_id' => 'test-client-id-one',
            'client_secret' => 'test-client-secret-one',
        ]);

        $response = $endpoint->handle('POST', '/gre-credentials/20123456789/BETA/verify', ['tenant_id' => 'tenant-a']);

        self::assertSame(200, $response['status_code']);
        self::assertSame('READY', $response['body']['status']);
        self::assertSame('READY', $response['body']['code']);
        self::assertSame('BETA', $response['body']['environment']);
        self::assertSame('20123456789', $response['body']['ruc']);
        self::assertArrayHasKey('expires_at', $response['body']);
        $encoded = json_encode($response, JSON_THROW_ON_ERROR);
        self::assertStringNotContainsString('VERIFY-TOKEN-1', $encoded);
        self::assertStringNotContainsString('test-client-secret', $encoded);
        self::assertStringNotContainsString('TEST-SOL', $encoded);
        self::assertStringNotContainsString('test-sol-password', $encoded);

        $files = $this->tokenFiles();
        self::assertCount(1, $files);
        self::assertStringNotContainsString('VERIFY-TOKEN-1', (string) file_get_contents($files[0]));
    }

    public function testVerifyRejectionReturnsNotReady(): void
    {
        $fetcher = new class implements GreTokenFetcher {
            public function fetch(string $ruc, string $environment, string $clientId, string $clientSecret, string $solUser, string $solPassword): array
            {
                throw new GreAuthException('INVALID_GRE_CREDENTIALS', 'rejected');
            }
        };
        [$endpoint] = $this->endpoint($fetcher);
        $endpoint->handle('PUT', '/gre-credentials/20123456789/BETA', [
            'tenant_id' => 'tenant-a',
            'client_id' => 'test-client-id-one',
            'client_secret' => 'test-client-secret-one',
        ]);

        $response = $endpoint->handle('POST', '/gre-credentials/20123456789/BETA/verify', ['tenant_id' => 'tenant-a']);

        self::assertSame(200, $response['status_code']);
        self::assertSame('NOT_READY', $response['body']['status']);
        self::assertSame('INVALID_GRE_CREDENTIALS', $response['body']['code']);
        self::assertStringNotContainsString('rejected', (string) json_encode($response));
        self::assertSame([], $this->tokenFiles());
    }

    public function testPutRotatesAndInvalidatesAndDeleteClearsCache(): void
    {
        $counter = new stdClass();
        $counter->calls = 0;
        [$endpoint, $provider] = $this->endpoint($this->fetcher($counter));

        $put = $endpoint->handle('PUT', '/gre-credentials/20123456789/BETA', [
            'tenant_id' => 'tenant-a',
            'client_id' => 'test-client-id-one',
            'client_secret' => 'test-client-secret-one',
        ]);
        self::assertSame(200, $put['status_code']);
        $provider->token('tenant-a', '20123456789', 'BETA');
        self::assertCount(1, $this->tokenFiles());

        $put = $endpoint->handle('PUT', '/gre-credentials/20123456789/BETA', [
            'tenant_id' => 'tenant-a',
            'client_id' => 'test-client-id-two',
            'client_secret' => 'test-client-secret-two',
        ]);
        self::assertSame(200, $put['status_code']);
        self::assertSame([], $this->tokenFiles());
        $provider->token('tenant-a', '20123456789', 'BETA');
        self::assertSame(2, $counter->calls);

        $delete = $endpoint->handle('DELETE', '/gre-credentials/20123456789/BETA', ['tenant_id' => 'tenant-a']);
        self::assertSame(204, $delete['status_code']);
        self::assertSame([], $this->tokenFiles());
    }

    public function testTokenCacheIsIsolatedByTenantHeader(): void
    {
        $counter = new stdClass();
        $counter->calls = 0;
        [$endpoint, $provider] = $this->endpoint($this->fetcher($counter));
        $endpoint->handle('PUT', '/gre-credentials/20123456789/BETA', [
            'client_id' => 'test-client-id-one',
            'client_secret' => 'test-client-secret-one',
        ]);

        $first = $endpoint->handle('POST', '/gre-credentials/20123456789/BETA/verify', ['tenant_id' => 'tenant-a']);
        $second = $endpoint->handle('POST', '/gre-credentials/20123456789/BETA/verify', ['tenant_id' => 'tenant-b']);

        self::assertSame('READY', $first['body']['status']);
        self::assertSame('READY', $second['body']['status']);
        self::assertSame(2, $counter->calls);
        $files = $this->tokenFiles();
        self::assertCount(2, $files);
        $joined = implode("\n", $files);
        self::assertStringContainsString('/tenant-a/', $joined);
        self::assertStringContainsString('/tenant-b/', $joined);
    }

    /**
     * @return string[]
     */
    private function tokenFiles(): array
    {
        if (!is_dir($this->root . '/tokens')) {
            return [];
        }

        return array_values(array_filter(glob($this->root . '/tokens/*/*/*/*.json') ?: [], 'is_file'));
    }
}
