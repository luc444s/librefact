<?php

declare(strict_types=1);

use Librefact\GreenterAdapter\Gre\Gre31Despatch;
use Librefact\GreenterAdapter\Gre\Gre31DespatchBuilder;
use Librefact\GreenterAdapter\Gre\Gre31DespatchMapper;
use Librefact\GreenterAdapter\Gre\Gre31XmlValidator;
use Librefact\GreenterAdapter\Xml\EmitDocumentXmlSigner;
use PHPUnit\Framework\TestCase;

require_once __DIR__.'/CertificateTestFactory.php';

final class Gre31DespatchBuilderTest extends TestCase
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

    private function build(array $payload): string
    {
        $document = (new Gre31DespatchMapper())->map($payload);
        self::assertInstanceOf(Gre31Despatch::class, $document);

        return (string) (new Gre31DespatchBuilder())->build($document);
    }

    public function testEmitsMandatoryRemitenteAndTransportista(): void
    {
        $xml = $this->build($this->payload());

        self::assertStringContainsString('<cbc:DespatchAdviceTypeCode', $xml);
        self::assertStringContainsString('>31</cbc:DespatchAdviceTypeCode>', $xml);
        self::assertStringContainsString('<cac:DespatchParty>', $xml);
        self::assertStringContainsString('20111111111', $xml);
        self::assertStringContainsString('REMITENTE PRUEBA SAC', $xml);
        self::assertStringContainsString('<cac:DespatchSupplierParty>', $xml);
        self::assertStringContainsString('MTC-001', $xml);
        self::assertStringContainsString('AUT-123', $xml);
        self::assertStringContainsString('ABC123', $xml);
        self::assertStringContainsString('Q12345678', $xml);
        self::assertStringContainsString('<cbc:NameCode>7020</cbc:NameCode>', $xml);
        self::assertStringContainsString('<cbc:NameCode>7022</cbc:NameCode>', $xml);
    }

    public function testEmitsConditionalSubcontractorAndPayer(): void
    {
        $payload = $this->payload();
        $payload['shipment']['indicators'][] = 'SUNAT_Envio_IndicadorTrasporteSubcontratado';
        $payload['shipment']['indicators'][] = 'SUNAT_Envio_IndicadorPagadorFlete_Tercero';
        $payload['subcontractor'] = [
            'doc_type' => '6',
            'doc_number' => '20555555555',
            'name' => 'SUBCONTRATISTA PRUEBA SAC',
        ];
        $payload['payer'] = [
            'doc_type' => '6',
            'doc_number' => '20444444444',
            'name' => 'PAGADOR PRUEBA SAC',
        ];

        $xml = $this->build($payload);

        self::assertStringContainsString('<cac:Consignment>', $xml);
        self::assertStringContainsString('<cac:LogisticsOperatorParty>', $xml);
        self::assertStringContainsString('20555555555', $xml);
        self::assertStringContainsString('SUBCONTRATISTA PRUEBA SAC', $xml);
        self::assertStringContainsString('<cac:OriginatorCustomerParty>', $xml);
        self::assertStringContainsString('20444444444', $xml);
        self::assertStringContainsString('PAGADOR PRUEBA SAC', $xml);
        self::assertStringContainsString('<cac:Consignment><cbc:ID>SUNAT_Envio</cbc:ID>', $xml);

        $fixture = CertificateTestFactory::make();
        $signed = (new EmitDocumentXmlSigner())->sign($xml, $fixture['certificate_pem'].$fixture['private_key_pem']);
        self::assertSame([], (new Gre31XmlValidator())->validate($signed));
    }

    public function testEmitsAnnotationLineWithZeroIdOnlyWhenSet(): void
    {
        $payload = $this->payload();
        $payload['annotation'] = 'ANOTACION SINTETICA DE BIENES';

        $xml = $this->build($payload);

        self::assertMatchesRegularExpression('/<cac:DespatchLine><cbc:ID>0<\/cbc:ID>.*?<cbc:Description><!\[CDATA\[ANOTACION SINTETICA DE BIENES\]\]><\/cbc:Description>/s', $xml);
        self::assertStringNotContainsString('<cac:TransportEvent>', $xml);
    }

    public function testNormalizesTransferStartDateWithoutTimezoneShift(): void
    {
        $payload = $this->payload();
        $payload['shipment']['transfer_date'] = '2026-12-02T23:30:00-05:00';

        $xml = $this->build($payload);

        self::assertStringContainsString('<cbc:StartDate>2026-12-02</cbc:StartDate>', $xml);
        self::assertStringNotContainsString('2026-12-03', $xml);
    }

    public function testRejectsUnknownIndicatorsAndMissingConditionalParties(): void
    {
        $payload = $this->payload();
        $payload['shipment']['indicators'][] = 'SUNAT_Envio_IndicadorInventado';
        $payload['shipment']['indicators'][] = 'SUNAT_Envio_IndicadorTrasporteSubcontratado';

        $codes = array_column((new Gre31DespatchMapper())->validate($payload), 'code');

        self::assertContains('INVALID_INDICATOR', $codes);
        self::assertContains('MISSING_SUBCONTRACTOR', $codes);
    }
}
