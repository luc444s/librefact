<?php

declare(strict_types=1);

use Librefact\GreenterAdapter\Certificate\CertificateImporter;
use Librefact\GreenterAdapter\Certificate\CertificateStore;
use Librefact\GreenterAdapter\Certificate\SigningMaterialResolver;
use Librefact\GreenterAdapter\Http\EmitDocumentEndpoint;
use Librefact\GreenterAdapter\Mapping\EmitDocumentRequestMapper;
use Librefact\GreenterAdapter\Xml\EmitDocumentXmlGenerator;
use Librefact\GreenterAdapter\Xml\EmitDocumentXmlSigner;
use PHPUnit\Framework\TestCase;

require_once __DIR__ . '/CertificateTestFactory.php';

final class EmitDocumentEndpointCertificateWiringTest extends TestCase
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

    public function testEndpointResolvesImportedCertificateThroughSigningMaterialResolver(): void
    {
        $fixture = CertificateTestFactory::make('clave');
        $imported = (new CertificateImporter())->import($fixture['p12'], 'clave');
        (new CertificateStore($this->root))->store('20123456789', $imported['certificate_pem'], [
            'sol_user' => 'MODDATOS',
            'sol_password' => 'moddatos',
        ]);

        $endpoint = new EmitDocumentEndpoint(
            new SigningMaterialResolver(new CertificateStore($this->root))
        );
        $material = $endpoint->resolveSigningMaterial('20123456789');
        self::assertSame('store', $material['source']);

        $request = (new EmitDocumentRequestMapper())->fromPayload($this->payload());
        $unsignedXml = (new EmitDocumentXmlGenerator())->generate($request);
        $signedXml = (new EmitDocumentXmlSigner())->sign($unsignedXml, $material['certificate_pem']);

        preg_match('#<ds:X509Certificate>\s*([A-Za-z0-9+/=\s]+)\s*</ds:X509Certificate>#', $signedXml, $matches);
        self::assertNotEmpty($matches);
        $certificateDer = base64_decode(preg_replace('/\s+/', '', $matches[1]), true);
        self::assertNotFalse($certificateDer);
        self::assertSame($fixture['fingerprint_sha256'], hash('sha256', $certificateDer));
    }

    public function testNonAutoExecuteRequestStillReturns202WithoutSigningOrSunat(): void
    {
        $endpoint = new EmitDocumentEndpoint(
            new SigningMaterialResolver(new CertificateStore($this->root))
        );

        $response = $endpoint->handle('POST', '/documents/emit', $this->payload());

        self::assertSame(202, $response['status_code']);
        self::assertSame('received', $response['body']['status']);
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
