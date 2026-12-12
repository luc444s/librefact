<?php

declare(strict_types=1);

use Librefact\GreenterAdapter\GreAuth\EncryptedFileTokenStore;
use Librefact\GreenterAdapter\GreAuth\GreAuthException;
use Librefact\GreenterAdapter\GreAuth\GreTokenFetcher;
use Librefact\GreenterAdapter\GreAuth\GreTokenProvider;
use Librefact\GreenterAdapter\GreCredential\GreCredentialStore;
use PHPUnit\Framework\TestCase;

final class GreTokenProviderTest extends TestCase
{
    private string $root;
    private string $tokenKey;
    private string $credentialKey;

    protected function setUp(): void
    {
        $this->root = sys_get_temp_dir() . '/librefact-gre-token-' . bin2hex(random_bytes(6));
        $this->tokenKey = base64_encode(random_bytes(32));
        $this->credentialKey = base64_encode(random_bytes(32));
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

    private function credentials(): GreCredentialStore
    {
        return new GreCredentialStore($this->root . '/credentials', $this->credentialKey);
    }

    private function material(): object
    {
        return new class {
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
    }

    private function fetcher(object $counter): GreTokenFetcher
    {
        return new class($counter) implements GreTokenFetcher {
            private object $counter;
            public function __construct(object $counter) { $this->counter = $counter; }
            public function fetch(string $ruc, string $environment, string $clientId, string $clientSecret, string $solUser, string $solPassword): array
            {
                $this->counter->calls++;
                return ['access_token' => 'TEST-TOKEN-' . $this->counter->calls, 'expires_in' => 3600];
            }
        };
    }

    private function capturingFetcher(object $capture): GreTokenFetcher
    {
        return new class($capture) implements GreTokenFetcher {
            private object $capture;
            public function __construct(object $capture) { $this->capture = $capture; }
            public function fetch(string $ruc, string $environment, string $clientId, string $clientSecret, string $solUser, string $solPassword): array
            {
                $this->capture->calls[] = [
                    'ruc' => $ruc,
                    'environment' => $environment,
                    'client_id' => $clientId,
                    'sol_user' => $solUser,
                    'sol_password' => $solPassword,
                ];
                return ['access_token' => 'CAPTURED-TOKEN-' . count($this->capture->calls), 'expires_in' => 3600];
            }
        };
    }

    private function capturingProvider(object $capture, ?object $material = null): GreTokenProvider
    {
        return new GreTokenProvider(
            new EncryptedFileTokenStore($this->root . '/tokens', $this->tokenKey),
            $this->capturingFetcher($capture),
            $this->credentials(),
            $material ?? $this->material(),
            null,
            300
        );
    }

    private function provider(object $counter, ?callable $clock = null, ?int $margin = 300): GreTokenProvider
    {
        return new GreTokenProvider(
            new EncryptedFileTokenStore($this->root . '/tokens', $this->tokenKey),
            $this->fetcher($counter),
            $this->credentials(),
            $this->material(),
            $clock,
            $margin
        );
    }

    private function seed(string $ruc = '20123456789', string $environment = 'BETA', string $suffix = 'one'): void
    {
        $this->credentials()->store($ruc, $environment, 'test-client-id-' . $suffix, 'test-client-secret-' . $suffix);
    }

    public function testPersistsTokenAcrossProviderInstances(): void
    {
        $this->seed();
        $counter = new stdClass();
        $counter->calls = 0;

        $first = $this->provider($counter)->token('tenant-a', '20123456789', 'BETA');
        $second = $this->provider($counter)->token('tenant-a', '20123456789', 'BETA');

        self::assertSame('TEST-TOKEN-1', $first);
        self::assertSame($first, $second);
        self::assertSame(1, $counter->calls);
    }

    public function testUsesRealExpiryWithMarginAndInjectedClock(): void
    {
        $this->seed();
        $counter = new stdClass();
        $counter->calls = 0;
        $now = 1_000_000;
        $provider = $this->provider($counter, static function () use (&$now): int { return $now; }, 3300);

        $provider->token('tenant-a', '20123456789', 'BETA');
        $now += 299;
        self::assertSame('TEST-TOKEN-1', $provider->token('tenant-a', '20123456789', 'BETA'));
        self::assertSame(1, $counter->calls);
        $now += 2;
        self::assertSame('TEST-TOKEN-2', $provider->token('tenant-a', '20123456789', 'BETA'));
        self::assertSame(2, $counter->calls);
    }

    public function testCredentialRotationChangesCacheIdentity(): void
    {
        $this->seed();
        $counter = new stdClass();
        $counter->calls = 0;
        $provider = $this->provider($counter);

        self::assertSame('TEST-TOKEN-1', $provider->token('tenant-a', '20123456789', 'BETA'));
        $this->seed(suffix: 'two');
        self::assertSame('TEST-TOKEN-2', $provider->token('tenant-a', '20123456789', 'BETA'));
        self::assertSame(2, $counter->calls);
    }

    public function testIsolatesTenantRucEnvironmentAndCredentialVersion(): void
    {
        $this->seed('20123456789', 'BETA');
        $this->seed('20123456789', 'PRODUCTION');
        $this->seed('20987654321', 'BETA');
        $counter = new stdClass();
        $counter->calls = 0;
        $provider = $this->provider($counter);

        $provider->token('tenant-a', '20123456789', 'BETA');
        $provider->token('tenant-b', '20123456789', 'BETA');
        $provider->token('tenant-a', '20123456789', 'PRODUCTION');
        $provider->token('tenant-a', '20987654321', 'BETA');
        self::assertSame(4, $counter->calls);

        $joined = implode("\n", $this->tokenFiles());
        self::assertStringContainsString('/tenant-a/20123456789/BETA/', $joined);
        self::assertCount(4, $this->tokenFiles());
    }

    public function testInvalidationForcesFreshToken(): void
    {
        $this->seed();
        $counter = new stdClass();
        $counter->calls = 0;
        $provider = $this->provider($counter);

        $provider->token('tenant-a', '20123456789', 'BETA');
        $provider->invalidate('tenant-a', '20123456789', 'BETA');
        self::assertSame('TEST-TOKEN-2', $provider->token('tenant-a', '20123456789', 'BETA'));
        self::assertSame(2, $counter->calls);
    }

    public function testVerifyForcesFreshTokenAndStoresIt(): void
    {
        $this->seed();
        $counter = new stdClass();
        $counter->calls = 0;
        $provider = $this->provider($counter);

        $provider->token('tenant-a', '20123456789', 'BETA');
        $verified = $provider->verify('tenant-a', '20123456789', 'BETA');
        self::assertArrayHasKey('expires_at', $verified);
        self::assertSame(2, $counter->calls);
        $provider->token('tenant-a', '20123456789', 'BETA');
        self::assertSame(2, $counter->calls);
    }

    public function testVerifyRejectsInvalidCredentialsWithoutStoringToken(): void
    {
        $counter = new stdClass();
        $counter->calls = 0;
        $provider = new GreTokenProvider(
            new EncryptedFileTokenStore($this->root . '/tokens', $this->tokenKey),
            new class implements GreTokenFetcher {
                public function fetch(string $ruc, string $environment, string $clientId, string $clientSecret, string $solUser, string $solPassword): array
                {
                    throw new GreAuthException('INVALID_GRE_CREDENTIALS', 'rejected');
                }
            },
            $this->credentials(),
            $this->material(),
            null,
            300
        );

        $this->expectException(GreAuthException::class);
        try {
            $provider->verify('tenant-a', '20123456789', 'BETA');
        } finally {
            self::assertSame([], $this->tokenFiles());
        }
    }

    public function testSandboxUsesPublicModdatosIdentity(): void
    {
        $this->seed();
        $capture = new stdClass();
        $capture->calls = [];
        $provider = $this->capturingProvider($capture);

        $provider->token('tenant-a', '20123456789', 'NUBEFACT_SANDBOX');
        $provider->token('tenant-a', '20123456789', 'BETA');

        self::assertCount(2, $capture->calls);
        foreach ($capture->calls as $call) {
            self::assertSame('MODDATOS', $call['sol_user']);
            self::assertSame('MODDATOS', $call['sol_password']);
        }
    }

    public function testSandboxDoesNotReadTenantSolCredentials(): void
    {
        $this->seed();
        $capture = new stdClass();
        $capture->calls = [];
        $material = new class {
            public function resolve(string $ruc): array
            {
                throw new \RuntimeException('Tenant SOL credentials must not be read in sandbox.');
            }
        };

        $token = $this->capturingProvider($capture, $material)->token('tenant-a', '20123456789', 'BETA');

        self::assertSame('CAPTURED-TOKEN-1', $token);
        self::assertCount(1, $capture->calls);
        self::assertSame('MODDATOS', $capture->calls[0]['sol_user']);
        self::assertSame('MODDATOS', $capture->calls[0]['sol_password']);
    }

    public function testProductionUsesTenantSolIdentity(): void
    {
        $this->seed('20123456789', 'SUNAT_PRODUCTION');
        $this->seed('20123456789', 'PRODUCTION');
        $capture = new stdClass();
        $capture->calls = [];
        $provider = $this->capturingProvider($capture);

        $provider->token('tenant-a', '20123456789', 'SUNAT_PRODUCTION');
        $provider->token('tenant-a', '20123456789', 'PRODUCTION');

        self::assertCount(2, $capture->calls);
        foreach ($capture->calls as $call) {
            self::assertSame('TESTSOL', $call['sol_user']);
            self::assertSame('test-sol-password', $call['sol_password']);
        }
    }

    public function testVerifyUsesSandboxPublicIdentity(): void
    {
        $this->seed();
        $capture = new stdClass();
        $capture->calls = [];
        $provider = $this->capturingProvider($capture);

        $verified = $provider->verify('tenant-a', '20123456789', 'BETA');

        self::assertArrayHasKey('expires_at', $verified);
        self::assertCount(1, $capture->calls);
        self::assertSame('MODDATOS', $capture->calls[0]['sol_user']);
        self::assertSame('MODDATOS', $capture->calls[0]['sol_password']);
    }

    public function testEncryptedCacheFileDoesNotContainPlaintextToken(): void
    {
        $this->seed();
        $counter = new stdClass();
        $counter->calls = 0;
        $this->provider($counter)->token('tenant-a', '20123456789', 'BETA');
        $files = $this->tokenFiles();
        self::assertCount(1, $files);
        $raw = (string) file_get_contents($files[0]);
        self::assertStringNotContainsString('TEST-TOKEN-1', $raw);
        self::assertStringNotContainsString('test-client-secret-one', $raw);
        self::assertSame(0600, fileperms($files[0]) & 0777);
    }

    public function testCorruptCacheIsDiscardedAndRebuilt(): void
    {
        $this->seed();
        $counter = new stdClass();
        $counter->calls = 0;
        $provider = $this->provider($counter);

        self::assertSame('TEST-TOKEN-1', $provider->token('tenant-a', '20123456789', 'BETA'));
        $files = $this->tokenFiles();
        self::assertCount(1, $files);
        file_put_contents($files[0], '{corrupt');

        self::assertSame('TEST-TOKEN-2', $provider->token('tenant-a', '20123456789', 'BETA'));
        self::assertSame(2, $counter->calls);
    }

    public function testSingleFlightUsesOneFetchAcrossProcesses(): void
    {
        if (!function_exists('pcntl_fork')) {
            self::markTestSkipped('pcntl extension is not available.');
        }
        $this->seed();
        $counterPath = $this->root . '/fetch-count';
        $tokenRoot = $this->root . '/tokens';
        $tokenKey = $this->tokenKey;
        $credentialRoot = $this->root . '/credentials';
        $credentialKey = $this->credentialKey;

        $makeProvider = static function () use ($counterPath, $tokenRoot, $tokenKey, $credentialRoot, $credentialKey): GreTokenProvider {
            $fetcher = new class($counterPath) implements GreTokenFetcher {
                private string $path;
                public function __construct(string $path) { $this->path = $path; }
                public function fetch(string $ruc, string $environment, string $clientId, string $clientSecret, string $solUser, string $solPassword): array
                {
                    usleep(200000);
                    $count = (int) @file_get_contents($this->path);
                    file_put_contents($this->path, (string) ($count + 1));
                    return ['access_token' => 'SINGLE-FLIGHT-TOKEN', 'expires_in' => 3600];
                }
            };
            $material = new class {
                public function resolve(string $ruc): array
                {
                    return ['certificate_pem' => 'test', 'sol_user' => 'TESTSOL', 'sol_password' => 'test-sol-password', 'source' => 'test'];
                }
            };

            return new GreTokenProvider(
                new EncryptedFileTokenStore($tokenRoot, $tokenKey),
                $fetcher,
                new GreCredentialStore($credentialRoot, $credentialKey),
                $material
            );
        };

        $first = pcntl_fork();
        self::assertNotSame(-1, $first);
        if ($first === 0) {
            usleep(50000);
            $makeProvider()->token('tenant-a', '20123456789', 'BETA');
            exit(0);
        }
        $second = pcntl_fork();
        self::assertNotSame(-1, $second);
        if ($second === 0) {
            $makeProvider()->token('tenant-a', '20123456789', 'BETA');
            exit(0);
        }
        pcntl_waitpid($first, $firstStatus);
        pcntl_waitpid($second, $secondStatus);

        self::assertSame(0, pcntl_wexitstatus($firstStatus));
        self::assertSame(0, pcntl_wexitstatus($secondStatus));
        self::assertSame('1', (string) file_get_contents($counterPath));
    }

    /**
     * @return string[]
     */
    private function tokenFiles(): array
    {
        if (!is_dir($this->root . '/tokens')) {
            return [];
        }

        return array_values(array_filter(
            glob($this->root . '/tokens/*/*/*/*.json') ?: [],
            static fn (string $path): bool => is_file($path)
        ));
    }
}
