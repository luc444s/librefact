<?php

declare(strict_types=1);

use Librefact\GreenterAdapter\Gre\GreDespatchMapper;
use Librefact\GreenterAdapter\Gre\GreDespatchXmlBuilder;
use PHPUnit\Framework\TestCase;

require_once __DIR__.'/CertificateTestFactory.php';

final class GreDespatchXmlTest extends TestCase
{
    private function payload(): array
    {
        return json_decode(
            (string) file_get_contents(__DIR__.'/fixtures/gre_despatch_emit_minimal.json'),
            true,
            512,
            JSON_THROW_ON_ERROR
        );
    }

    public function testBuildsUbl21ForRemitente09(): void
    {
        $payload = $this->payload();
        $document = (new GreDespatchMapper())->map($payload);
        $xml = (new GreDespatchXmlBuilder())->build($document);

        self::assertStringContainsString('urn:oasis:names:specification:ubl:schema:xsd:DespatchAdvice-2', $xml);
        self::assertStringContainsString('<cbc:UBLVersionID>2.1</cbc:UBLVersionID>', $xml);
        self::assertStringContainsString('<cbc:ID>T001-1</cbc:ID>', $xml);
        self::assertMatchesRegularExpression('/<cbc:DespatchAdviceTypeCode[^>]*>09<\/cbc:DespatchAdviceTypeCode>/', $xml);
        self::assertStringContainsString('20123456789', $xml);
        self::assertStringContainsString('20987654321', $xml);
    }

    public function testIncludesLoadingTransportEventWhenDeliveryDatePresent(): void
    {
        $payload = $this->payload();
        $payload['shipment']['delivery_date'] = '2026-12-05';
        $document = (new GreDespatchMapper())->map($payload);
        $xml = (new GreDespatchXmlBuilder())->build($document);

        self::assertStringContainsString('<cac:LoadingTransportEvent>', $xml);
        self::assertMatchesRegularExpression(
            '/<cac:LoadingTransportEvent>\s*<cbc:OccurrenceDate>2026-12-05<\/cbc:OccurrenceDate>\s*<\/cac:LoadingTransportEvent>/',
            $xml
        );
    }

    public function testOmitsLoadingTransportEventWithoutDeliveryDate(): void
    {
        $payload = $this->payload();
        $document = (new GreDespatchMapper())->map($payload);
        $xml = (new GreDespatchXmlBuilder())->build($document);

        self::assertStringNotContainsString('<cac:LoadingTransportEvent>', $xml);
    }

    public function testSignsBuiltXmlWithCertificate(): void
    {
        $payload = $this->payload();
        $builder = new GreDespatchXmlBuilder();
        $unsigned = $builder->build((new GreDespatchMapper())->map($payload));
        $fixture = CertificateTestFactory::make();
        $certificate = $fixture['certificate_pem'].$fixture['private_key_pem'];
        $signed = $builder->sign($unsigned, $certificate);

        self::assertStringContainsString('<ds:Signature', $signed);
        self::assertStringContainsString('<ds:X509Certificate>', $signed);
        self::assertSame(64, strlen(hash('sha256', $signed)));
    }
}
