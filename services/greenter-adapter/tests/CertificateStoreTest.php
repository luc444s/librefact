<?php

declare(strict_types=1);

use Librefact\GreenterAdapter\Certificate\CertificateException;
use Librefact\GreenterAdapter\Certificate\CertificateStore;
use PHPUnit\Framework\TestCase;

require_once __DIR__ . '/CertificateTestFactory.php';

final class CertificateStoreTest extends TestCase
{
    private string $root = '';

    protected function setUp(): void
    {
        $this->root = CertificateTestFactory::temporaryStoreRoot();
    }

    protected function tearDown(): void
    {
        CertificateTestFactory::removeDirectory($this->root);
    }

    public function testStoresCertificateAndCredentialsWithRestrictedPermissions(): void
    {
        $fixture = CertificateTestFactory::make();
        $store = new CertificateStore($this->root);
        $store->store('20123456789', $fixture['certificate_pem'] . $fixture['private_key_pem'], [
            'sol_user' => 'MODDATOS',
            'sol_password' => 'moddatos',
        ]);

        $rucDirectory = $this->root . '/20123456789';
        self::assertFileExists($rucDirectory . '/certificate.pem');
        self::assertFileExists($rucDirectory . '/credentials.json');
        self::assertSame(0700, fileperms($rucDirectory) & 0777);
        self::assertSame(0600, fileperms($rucDirectory . '/certificate.pem') & 0777);
        self::assertSame(0600, fileperms($rucDirectory . '/credentials.json') & 0777);

        $material = $store->read('20123456789');
        self::assertNotNull($material);
        self::assertSame('MODDATOS', $material['sol_user']);
        self::assertSame('moddatos', $material['sol_password']);
        self::assertStringContainsString('BEGIN PRIVATE KEY', $material['certificate_pem']);

        $metadata = $store->metadata('20123456789');
        self::assertNotNull($metadata);
        self::assertSame($fixture['fingerprint_sha256'], $metadata['fingerprint_sha256']);
        self::assertArrayNotHasKey('sol_password', $metadata);
        self::assertArrayNotHasKey('certificate_pem', $metadata);
    }

    public function testDeleteIsIdempotent(): void
    {
        $fixture = CertificateTestFactory::make();
        $store = new CertificateStore($this->root);
        $store->store('20123456789', $fixture['certificate_pem'], [
            'sol_user' => 'MODDATOS',
            'sol_password' => 'moddatos',
        ]);

        self::assertTrue($store->delete('20123456789'));
        self::assertFalse($store->delete('20123456789'));
        self::assertFalse($store->has('20123456789'));
    }

    public function testRejectsStoreRootInsideRepository(): void
    {
        $this->expectException(CertificateException::class);
        $this->expectExceptionMessage('dentro del repositorio');
        new CertificateStore(dirname(__DIR__) . '/secrets/sunat');
    }

    public function testRejectsRelativeStoreRoot(): void
    {
        $this->expectException(CertificateException::class);
        $this->expectExceptionMessage('ruta absoluta');
        new CertificateStore('relative/secrets');
    }

    public function testRejectsInvalidRuc(): void
    {
        $this->expectException(CertificateException::class);
        $this->expectExceptionMessage('11');
        (new CertificateStore($this->root))->delete('123');
    }
}
