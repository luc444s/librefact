<?php

declare(strict_types=1);

use Librefact\GreenterAdapter\Certificate\CertificateImporter;
use Librefact\GreenterAdapter\Certificate\CertificateStore;
use Librefact\GreenterAdapter\Certificate\SigningMaterialResolver;
use Librefact\GreenterAdapter\Mapping\EmitDocumentRequestMapper;
use Librefact\GreenterAdapter\Xml\EmitDocumentXmlGenerator;
use Librefact\GreenterAdapter\Xml\EmitDocumentXmlSigner;
use PHPUnit\Framework\TestCase;

require_once __DIR__ . '/CertificateTestFactory.php';

final class CertificateSigningCompositionTest extends TestCase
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

    public function testImportedCertificateIsUsedByFreshResolverAndSignedXml(): void
    {
        $fixture = CertificateTestFactory::make('clave');
        $imported = (new CertificateImporter())->import($fixture['p12'], 'clave');
        (new CertificateStore($this->root))->store('20123456789', $imported['certificate_pem'], [
            'sol_user' => 'MODDATOS',
            'sol_password' => 'moddatos',
        ]);

        $resolver = new SigningMaterialResolver(new CertificateStore($this->root));
        $material = $resolver->resolve('20123456789');
        self::assertSame('store', $material['source']);

        $request = (new EmitDocumentRequestMapper())->fromPayload($this->payload());
        $unsignedXml = (new EmitDocumentXmlGenerator())->generate($request);
        $signedXml = (new EmitDocumentXmlSigner())->sign($unsignedXml, $material['certificate_pem']);

        self::assertMatchesRegularExpression('#<ds:X509Certificate>\s*([A-Za-z0-9+/=\s]+)\s*</ds:X509Certificate>#', $signedXml);
        preg_match('#<ds:X509Certificate>\s*([A-Za-z0-9+/=\s]+)\s*</ds:X509Certificate>#', $signedXml, $matches);
        $certificateDer = base64_decode(preg_replace('/\s+/', '', $matches[1]), true);
        self::assertNotFalse($certificateDer);
        self::assertSame($fixture['fingerprint_sha256'], hash('sha256', $certificateDer));

        self::assertSame('moddatos', $material['sol_password']);
        self::assertSame('MODDATOS', $material['sol_user']);
    }

    public function testStoreMissUsesEnvironmentAndOtherRucDoesNotGetImportedMaterial(): void
    {
        $fixture = CertificateTestFactory::make('clave');
        (new CertificateStore($this->root))->store('20123456789', $fixture['certificate_pem'], [
            'sol_user' => 'STOREUSER',
            'sol_password' => 'storepass',
        ]);
        putenv('LIBREFACT_SUNAT_CERT_PEM=ENV-CERT-PEM');
        putenv('LIBREFACT_SUNAT_CERT_PATH');
        putenv('LIBREFACT_SUNAT_SOL_USER=ENVUSER');
        putenv('LIBREFACT_SUNAT_SOL_PASSWORD=envpass');

        $material = (new SigningMaterialResolver(new CertificateStore($this->root)))->resolve('20999999999');

        self::assertSame('env', $material['source']);
        self::assertSame('ENV-CERT-PEM', $material['certificate_pem']);
        self::assertSame('ENVUSER', $material['sol_user']);
        self::assertSame('envpass', $material['sol_password']);
    }

    /**
     * @return array<string, mixed>
     */
    private function payload(): array
    {
        return json_decode(
            file_get_contents(__DIR__ . '/fixtures/emit_invoice_minimal.json'),
            true,
            512,
            JSON_THROW_ON_ERROR
        );
    }
}
