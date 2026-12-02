<?php

declare(strict_types=1);

use Librefact\GreenterAdapter\Gre\Gre31DespatchBuilder;
use Librefact\GreenterAdapter\Gre\Gre31DespatchMapper;
use Librefact\GreenterAdapter\Gre\Gre31XmlValidator;
use Librefact\GreenterAdapter\Xml\EmitDocumentXmlSigner;
use PHPUnit\Framework\TestCase;

require_once __DIR__.'/CertificateTestFactory.php';

final class Gre31XmlValidationTest extends TestCase
{
    private const NS = [
        'cac' => 'urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2',
        'cbc' => 'urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2',
    ];

    private function payload(): array
    {
        return json_decode(
            (string) file_get_contents(__DIR__.'/fixtures/gre31_transportista_minimal.json'),
            true,
            512,
            JSON_THROW_ON_ERROR
        );
    }

    private function build(array $payload, bool $signed = true): string
    {
        $xml = (string) (new Gre31DespatchBuilder())->build((new Gre31DespatchMapper())->map($payload));
        if (!$signed) {
            return $xml;
        }
        $fixture = CertificateTestFactory::make();
        $certificate = $fixture['certificate_pem'].$fixture['private_key_pem'];

        return (new EmitDocumentXmlSigner())->sign($xml, $certificate);
    }

    private function mutate(string $xml, callable $callback): string
    {
        $document = new DOMDocument();
        $document->loadXML($xml);
        $xpath = new DOMXPath($document);
        foreach (self::NS as $prefix => $uri) {
            $xpath->registerNamespace($prefix, $uri);
        }
        $callback($document, $xpath);

        return (string) $document->saveXML();
    }

    private function codes(string $xml): array
    {
        return array_values(array_unique(array_column((new Gre31XmlValidator())->validate($xml), 'code')));
    }

    public function testSignedXmlPassesOfficialXsdAndContract(): void
    {
        self::assertSame([], (new Gre31XmlValidator())->validate($this->build($this->payload())));
    }

    public function testMissingRemitenteIsRejected(): void
    {
        $xml = $this->mutate($this->build($this->payload()), static function (DOMDocument $document, DOMXPath $xpath): void {
            $node = $xpath->query('//cac:Shipment/cac:Delivery/cac:Despatch/cac:DespatchParty')->item(0);
            $node->parentNode->removeChild($node);
        });

        self::assertContains('MISSING_REMITENTE', $this->codes($xml));
    }

    public function testDuplicateIndicatorIsRejected(): void
    {
        $xml = $this->mutate($this->build($this->payload()), static function (DOMDocument $document, DOMXPath $xpath): void {
            $nodes = $xpath->query('//cac:Shipment/cbc:SpecialInstructions');
            $nodes->item(0)->parentNode->insertBefore($nodes->item(0)->cloneNode(true), $nodes->item(0));
        });

        self::assertContains('DUPLICATE_INDICATOR', $this->codes($xml));
    }

    public function testSubcontractIndicatorWithoutConsignmentIsRejected(): void
    {
        $xml = $this->mutate($this->build($this->payload()), static function (DOMDocument $document, DOMXPath $xpath): void {
            $indicator = $document->createElementNS(
                'urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2',
                'cbc:SpecialInstructions'
            );
            $indicator->textContent = 'SUNAT_Envio_IndicadorTrasporteSubcontratado';
            $last = $xpath->query('//cac:Shipment/cbc:SpecialInstructions')->item(1);
            $last->parentNode->insertBefore($indicator, $last->nextSibling);
        });

        self::assertContains('MISSING_SUBCONTRACTOR', $this->codes($xml));
    }

    public function testPayerIndicatorWithoutPartyIsRejected(): void
    {
        $xml = $this->mutate($this->build($this->payload()), static function (DOMDocument $document, DOMXPath $xpath): void {
            $indicator = $document->createElementNS(
                'urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2',
                'cbc:SpecialInstructions'
            );
            $indicator->textContent = 'SUNAT_Envio_IndicadorPagadorFlete_Tercero';
            $last = $xpath->query('//cac:Shipment/cbc:SpecialInstructions')->item(1);
            $last->parentNode->insertBefore($indicator, $last->nextSibling);
        });

        self::assertContains('MISSING_PAYER', $this->codes($xml));
    }

    public function testAnnotationIsRequiredForRelatedType09(): void
    {
        $payload = $this->payload();
        $payload['related_documents'][0]['type'] = '09';

        self::assertContains('MISSING_ANNOTATION', $this->codes($this->build($payload)));
    }

    public function testZeroWeightAndInvalidPlateAreRejected(): void
    {
        $xml = $this->mutate($this->build($this->payload()), static function (DOMDocument $document, DOMXPath $xpath): void {
            $xpath->query('//cac:Shipment/cbc:GrossWeightMeasure')->item(0)->nodeValue = '0';
            $xpath->query('//cac:TransportHandlingUnit/cac:TransportEquipment/cbc:ID')->item(0)->nodeValue = 'abc-12';
        });
        $codes = $this->codes($xml);

        self::assertContains('INVALID_WEIGHT', $codes);
        self::assertContains('INVALID_PLATE', $codes);
    }
}
