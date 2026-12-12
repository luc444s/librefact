<?php

declare(strict_types=1);

use Librefact\GreenterAdapter\GreCredential\GreCredentialException;
use Librefact\GreenterAdapter\GreCredential\GreCredentialStore;
use PHPUnit\Framework\TestCase;

final class GreCredentialStoreTest extends TestCase
{
    private string $root;
    private string $key;

    protected function setUp(): void
    {
        $this->root = sys_get_temp_dir() . '/librefact-gre-' . bin2hex(random_bytes(6));
        $this->key = base64_encode(random_bytes(32));
    }

    protected function tearDown(): void
    {
        if (!is_dir($this->root)) { return; }
        foreach (glob($this->root . '/*/*') ?: [] as $file) { @unlink($file); }
        foreach (glob($this->root . '/*') ?: [] as $directory) { @rmdir($directory); }
        @rmdir($this->root);
    }

    public function testEncryptsAndSeparatesEnvironmentWithRestrictedModes(): void
    {
        $store = new GreCredentialStore($this->root, $this->key);
        $store->store('20123456789', 'beta', 'test-client-id-alpha', 'test-client-secret-alpha');
        $store->store('20123456789', 'PRODUCTION', 'test-client-id-beta', 'test-client-secret-beta');

        self::assertSame('test-client-id-alpha', $store->resolve('20123456789', 'BETA')['client_id']);
        self::assertSame('test-client-secret-beta', $store->resolve('20123456789', 'PRODUCTION')['client_secret']);
        $raw = (string) file_get_contents($this->root . '/20123456789/BETA.json');
        self::assertStringNotContainsString('test-client-secret-alpha', $raw);
        self::assertStringNotContainsString('test-client-id-alpha', $raw);
        $envelope = json_decode($raw, true);
        self::assertIsArray($envelope);
        $ciphertext = base64_decode((string) $envelope['ciphertext'], true);
        self::assertIsString($ciphertext);
        self::assertStringNotContainsString('test-client-secret-alpha', $ciphertext);
        self::assertStringNotContainsString('test-client-id-alpha', $ciphertext);
        self::assertSame(0700, fileperms($this->root . '/20123456789') & 0777);
        self::assertSame(0600, fileperms($this->root . '/20123456789/BETA.json') & 0777);
    }

    public function testTamperingAndMissingKeyFailClosed(): void
    {
        $store = new GreCredentialStore($this->root, $this->key);
        $store->store('20123456789', 'BETA', 'test-client-id', 'test-client-secret');
        $path = $this->root . '/20123456789/BETA.json';
        $data = json_decode((string) file_get_contents($path), true);
        $data['ciphertext'][3] = $data['ciphertext'][3] === 'A' ? 'B' : 'A';
        file_put_contents($path, json_encode($data));
        try { $store->resolve('20123456789', 'BETA'); self::fail('Tampering must fail'); }
        catch (GreCredentialException $exception) { self::assertSame('GRE_CREDENTIALS_CORRUPTED', $exception->errorCode()); }

        $this->expectException(GreCredentialException::class);
        (new GreCredentialStore($this->root, 'invalid'))->store('20123456789', 'BETA', 'test-client-id', 'test-client-secret');
    }

    public function testMissingOrInvalidKeyFailsClosedWithStableCode(): void
    {
        foreach (['', 'not-base64', base64_encode(str_repeat('x', 16))] as $invalidKey) {
            try {
                (new GreCredentialStore($this->root, $invalidKey))->store('20123456789', 'BETA', 'test-client-id', 'test-client-secret');
                self::fail('A missing or invalid key must fail closed');
            } catch (GreCredentialException $exception) {
                self::assertSame('INVALID_SECRET_KEY', $exception->errorCode());
            }
        }
        self::assertFileDoesNotExist($this->root . '/20123456789/BETA.json');
    }

    public function testMetadataForMissingCredentialsIsSideEffectFree(): void
    {
        $store = new GreCredentialStore($this->root, $this->key);
        $metadata = $store->metadata('20123456789', 'PRODUCTION');

        self::assertSame(['environment', 'ruc', 'configured', 'updated_at'], array_keys($metadata));
        self::assertSame('PRODUCTION', $metadata['environment']);
        self::assertFalse($metadata['configured']);
        self::assertNull($metadata['updated_at']);
        self::assertDirectoryDoesNotExist($this->root);
    }

    public function testReplaceIsAtomicEnoughToLeaveNoTemporaryFilesAndDeleteIsIdempotent(): void
    {
        $store = new GreCredentialStore($this->root, $this->key);
        $store->store('20123456789', 'BETA', 'test-client-id-old', 'test-client-secret-old');
        $store->store('20123456789', 'BETA', 'test-client-id-new', 'test-client-secret-new');
        self::assertSame('test-client-id-new', $store->resolve('20123456789', 'BETA')['client_id']);
        self::assertSame([], glob($this->root . '/20123456789/.tmp-*') ?: []);
        self::assertTrue($store->delete('20123456789', 'BETA'));
        self::assertFalse($store->delete('20123456789', 'BETA'));
    }

    public function testSandboxAndProductionCredentialsAreIsolated(): void
    {
        $store = new GreCredentialStore($this->root, $this->key);
        $store->store('20123456789', 'NUBEFACT_SANDBOX', 'test-sandbox-id', 'test-sandbox-secret');
        $store->store('20123456789', 'SUNAT_PRODUCTION', 'test-production-id', 'test-production-secret');

        self::assertSame('test-sandbox-id', $store->resolve('20123456789', 'NUBEFACT_SANDBOX')['client_id']);
        self::assertSame('test-production-id', $store->resolve('20123456789', 'SUNAT_PRODUCTION')['client_id']);
        self::assertFileExists($this->root . '/20123456789/NUBEFACT_SANDBOX.json');
        self::assertFileExists($this->root . '/20123456789/SUNAT_PRODUCTION.json');
    }

    public function testCredentialsSavedUnderLegacyAliasAreVisibleToCanonicalEnvironment(): void
    {
        $store = new GreCredentialStore($this->root, $this->key);
        $store->store('20123456789', 'BETA', 'alias-id', 'alias-secret');

        self::assertSame('alias-id', $store->resolve('20123456789', 'NUBEFACT_SANDBOX')['client_id']);
        self::assertTrue($store->metadata('20123456789', 'NUBEFACT_SANDBOX')['configured']);
        self::assertFileExists($this->root . '/20123456789/BETA.json');
        self::assertFileDoesNotExist($this->root . '/20123456789/NUBEFACT_SANDBOX.json');
    }

    public function testCredentialsSavedUnderCanonicalEnvironmentSatisfyLegacyKey(): void
    {
        $store = new GreCredentialStore($this->root, $this->key);
        $store->store('20123456789', 'NUBEFACT_SANDBOX', 'sandbox-id', 'sandbox-secret');

        self::assertSame('sandbox-id', $store->resolve('20123456789', 'BETA')['client_id']);
        self::assertSame(
            $store->version('20123456789', 'NUBEFACT_SANDBOX'),
            $store->version('20123456789', 'BETA')
        );
        self::assertTrue($store->metadata('20123456789', 'BETA')['configured']);
    }

    public function testExplicitEntryWinsOverAliasAndDeleteRemovesBothKeys(): void
    {
        $store = new GreCredentialStore($this->root, $this->key);
        $store->store('20123456789', 'NUBEFACT_SANDBOX', 'sandbox-id', 'sandbox-secret');
        $store->store('20123456789', 'BETA', 'beta-id', 'beta-secret');

        self::assertSame('beta-id', $store->resolve('20123456789', 'BETA')['client_id']);
        self::assertSame('sandbox-id', $store->resolve('20123456789', 'NUBEFACT_SANDBOX')['client_id']);
        self::assertTrue($store->delete('20123456789', 'BETA'));
        self::assertFileDoesNotExist($this->root . '/20123456789/BETA.json');
        self::assertFileDoesNotExist($this->root . '/20123456789/NUBEFACT_SANDBOX.json');
        self::assertFalse($store->delete('20123456789', 'BETA'));
    }

    public function testProductionAliasNeverFallsBackToSandbox(): void
    {
        $store = new GreCredentialStore($this->root, $this->key);
        $store->store('20123456789', 'NUBEFACT_SANDBOX', 'sandbox-id', 'sandbox-secret');

        try {
            $store->resolve('20123456789', 'SUNAT_PRODUCTION');
            self::fail('Sandbox credentials must not satisfy production');
        } catch (GreCredentialException $exception) {
            self::assertSame('GRE_CREDENTIALS_NOT_FOUND', $exception->errorCode());
        }
    }
}
