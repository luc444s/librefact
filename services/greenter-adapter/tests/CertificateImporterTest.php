<?php

declare(strict_types=1);

use Librefact\GreenterAdapter\Certificate\CertificateException;
use Librefact\GreenterAdapter\Certificate\CertificateImporter;
use PHPUnit\Framework\TestCase;

require_once __DIR__ . '/CertificateTestFactory.php';

final class CertificateImporterTest extends TestCase
{
    public function testImportsPkcs12AndReturnsMetadataWithoutPassword(): void
    {
        $fixture = CertificateTestFactory::make('clave-segura');
        $result = (new CertificateImporter())->import($fixture['p12'], 'clave-segura', 'certificado.p12');

        self::assertStringContainsString('BEGIN CERTIFICATE', $result['certificate_pem']);
        self::assertStringContainsString('BEGIN PRIVATE KEY', $result['certificate_pem']);
        self::assertSame($fixture['fingerprint_sha256'], $result['metadata']['fingerprint_sha256']);
        self::assertSame('certificado.p12', $result['metadata']['filename']);
        self::assertArrayNotHasKey('password', $result['metadata']);
        self::assertArrayNotHasKey('p12_base64', $result['metadata']);
        self::assertNotSame('', $result['metadata']['subject']);
        self::assertNotSame('', $result['metadata']['issuer']);
        self::assertNotSame('', $result['metadata']['serial']);
        self::assertNotSame('', $result['metadata']['not_before']);
        self::assertNotSame('', $result['metadata']['not_after']);
    }

    public function testWrongPasswordIsRejectedWithoutRevealingSecret(): void
    {
        $fixture = CertificateTestFactory::make('correcta');

        try {
            (new CertificateImporter())->import($fixture['p12'], 'incorrecta');
            self::fail('Wrong password must be rejected.');
        } catch (CertificateException $exception) {
            self::assertSame('INVALID_P12', $exception->errorCode());
            self::assertStringNotContainsString('correcta', $exception->getMessage());
            self::assertStringNotContainsString($fixture['p12'], $exception->getMessage());
        }
    }

    public function testLegacyRc2Pkcs12IsAccepted(): void
    {
        try {
            $fixture = CertificateTestFactory::makeLegacy('clave-legacy');
        } catch (\RuntimeException $exception) {
            self::markTestSkipped('OpenSSL legacy provider unavailable: ' . $exception->getMessage());
        }

        $result = (new CertificateImporter())->import($fixture['p12'], 'clave-legacy', 'legacy.p12');

        self::assertStringContainsString('BEGIN CERTIFICATE', $result['certificate_pem']);
        self::assertStringContainsString('BEGIN PRIVATE KEY', $result['certificate_pem']);
        self::assertSame($fixture['fingerprint_sha256'], $result['metadata']['fingerprint_sha256']);
        self::assertArrayNotHasKey('password', $result['metadata']);
        self::assertArrayNotHasKey('p12_base64', $result['metadata']);
    }

    public function testWrongPasswordStillRejectedViaLegacy(): void
    {
        try {
            $fixture = CertificateTestFactory::makeLegacy('correcta-legacy');
        } catch (\RuntimeException $exception) {
            self::markTestSkipped('OpenSSL legacy provider unavailable: ' . $exception->getMessage());
        }

        try {
            (new CertificateImporter())->import($fixture['p12'], 'incorrecta');
            self::fail('Wrong password must be rejected for legacy PKCS#12.');
        } catch (CertificateException $exception) {
            self::assertSame('INVALID_P12', $exception->errorCode());
            self::assertStringNotContainsString('correcta-legacy', $exception->getMessage());
            self::assertStringNotContainsString($fixture['p12'], $exception->getMessage());
        }
    }

    public function testExpiredCertificateIsRejected(): void
    {
        $fixture = CertificateTestFactory::make('secreta', -1);

        $this->expectException(CertificateException::class);
        $this->expectExceptionMessage('vencido');
        (new CertificateImporter())->import($fixture['p12'], 'secreta');
    }

    public function testOversizedFileIsRejected(): void
    {
        $this->expectException(CertificateException::class);
        $this->expectExceptionMessage('5 MB');
        (new CertificateImporter())->import(str_repeat('a', CertificateImporter::MAX_BYTES + 1), 'x');
    }

    public function testMissingOpensslThrows(): void
    {
        $importer = new class extends CertificateImporter {
            protected function opensslAvailable(): bool
            {
                return false;
            }
        };

        try {
            $importer->import('binary', 'password');
            self::fail('Missing OpenSSL must be deterministic.');
        } catch (CertificateException $exception) {
            self::assertSame('OPENSSL_UNAVAILABLE', $exception->errorCode());
        }
    }
}
