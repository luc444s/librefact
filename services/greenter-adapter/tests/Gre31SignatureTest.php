<?php

declare(strict_types=1);

use Librefact\GreenterAdapter\Gre\Gre31DespatchBuilder;
use Librefact\GreenterAdapter\Gre\Gre31DespatchMapper;
use Librefact\GreenterAdapter\Gre\Gre31SignatureVerifier;
use Librefact\GreenterAdapter\Xml\EmitDocumentXmlSigner;
use PHPUnit\Framework\TestCase;

require_once __DIR__.'/CertificateTestFactory.php';

final class Gre31SignatureTest extends TestCase
{
    private function payload(): array
    {
        return json_decode(
            (string) file_get_contents(__DIR__.'/fixtures/gre31_transportista_minimal.json'),
            true,
            512,
            JSON_THROW_ON_ERROR
        );
    }

    private function certificate(): string
    {
        $fixture = CertificateTestFactory::make();

        return $fixture['certificate_pem'].$fixture['private_key_pem'];
    }

    public function testVerifiesSignatureBeforeCompression(): void
    {
        $xml = (string) (new Gre31DespatchBuilder())->build((new Gre31DespatchMapper())->map($this->payload()));
        self::assertStringNotContainsString('<ds:Signature', $xml);

        $certificate = $this->certificate();
        $signed = (new EmitDocumentXmlSigner())->sign($xml, $certificate);

        self::assertStringContainsString('<ds:Signature', $signed);
        self::assertTrue((new Gre31SignatureVerifier())->verify($signed, $certificate));
    }

    public function testRejectsXmlModifiedAfterSigning(): void
    {
        $certificate = $this->certificate();
        $xml = (string) (new Gre31DespatchBuilder())->build((new Gre31DespatchMapper())->map($this->payload()));
        $signed = (new EmitDocumentXmlSigner())->sign($xml, $certificate);
        $tampered = str_replace('BIEN DE PRUEBA', 'BIEN ALTERADO', $signed);

        self::assertFalse((new Gre31SignatureVerifier())->verify($tampered, $certificate));
    }

    public function testRejectsAnotherCertificate(): void
    {
        $xml = (string) (new Gre31DespatchBuilder())->build((new Gre31DespatchMapper())->map($this->payload()));
        $signed = (new EmitDocumentXmlSigner())->sign($xml, $this->certificate());

        self::assertFalse((new Gre31SignatureVerifier())->verify($signed, $this->certificate()));
    }
}
