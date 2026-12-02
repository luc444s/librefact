<?php

declare(strict_types=1);

use Librefact\GreenterAdapter\Certificate\CertificateStore;
use Librefact\GreenterAdapter\Certificate\SigningMaterialResolver;
use PHPUnit\Framework\TestCase;

require_once __DIR__ . '/CertificateTestFactory.php';

final class SigningMaterialResolverTest extends TestCase
{
    private string $root = '';
    /** @var array<string, string|false> */
    private array $previousEnvironment = [];

    protected function setUp(): void
    {
        $this->root = CertificateTestFactory::temporaryStoreRoot();
        foreach (['LIBREFACT_SUNAT_CERT_PATH', 'LIBREFACT_SUNAT_CERT_PEM', 'LIBREFACT_SUNAT_SOL_USER', 'LIBREFACT_SUNAT_SOL_PASSWORD'] as $name) {
            $this->previousEnvironment[$name] = getenv($name);
        }
    }

    protected function tearDown(): void
    {
        CertificateTestFactory::removeDirectory($this->root);
        foreach ($this->previousEnvironment as $name => $value) {
            putenv($value === false ? $name : $name . '=' . $value);
        }
    }

    public function testStoreMaterialWinsOverEnvironment(): void
    {
        $fixture = CertificateTestFactory::make();
        (new CertificateStore($this->root))->store('20123456789', $fixture['certificate_pem'], [
            'sol_user' => 'STOREUSER',
            'sol_password' => 'storepass',
        ]);
        putenv('LIBREFACT_SUNAT_CERT_PEM=ENV-CERT');
        putenv('LIBREFACT_SUNAT_SOL_USER=ENVUSER');
        putenv('LIBREFACT_SUNAT_SOL_PASSWORD=envpass');

        $material = (new SigningMaterialResolver(new CertificateStore($this->root)))->resolve('20123456789');

        self::assertSame('store', $material['source']);
        self::assertSame($fixture['certificate_pem'], $material['certificate_pem']);
        self::assertSame('STOREUSER', $material['sol_user']);
        self::assertSame('storepass', $material['sol_password']);
    }

    public function testStoreMissFallsBackToEnvironment(): void
    {
        putenv('LIBREFACT_SUNAT_CERT_PEM=ENV-CERT-PEM');
        putenv('LIBREFACT_SUNAT_SOL_USER=ENVUSER');
        putenv('LIBREFACT_SUNAT_SOL_PASSWORD=envpass');
        putenv('LIBREFACT_SUNAT_CERT_PATH');

        $material = (new SigningMaterialResolver(new CertificateStore($this->root)))->resolve('20123456789');

        self::assertSame('env', $material['source']);
        self::assertSame('ENV-CERT-PEM', $material['certificate_pem']);
        self::assertSame('ENVUSER', $material['sol_user']);
        self::assertSame('envpass', $material['sol_password']);
    }

    public function testDifferentRucDoesNotReceiveImportedMaterial(): void
    {
        $fixture = CertificateTestFactory::make();
        (new CertificateStore($this->root))->store('20123456789', $fixture['certificate_pem'], [
            'sol_user' => 'STOREUSER',
            'sol_password' => 'storepass',
        ]);
        putenv('LIBREFACT_SUNAT_CERT_PEM=ENV-CERT-PEM');
        putenv('LIBREFACT_SUNAT_CERT_PATH');

        $material = (new SigningMaterialResolver(new CertificateStore($this->root)))->resolve('20999999999');

        self::assertSame('env', $material['source']);
        self::assertSame('ENV-CERT-PEM', $material['certificate_pem']);
    }
}
