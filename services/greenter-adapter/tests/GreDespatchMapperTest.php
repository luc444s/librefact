<?php

declare(strict_types=1);

use Librefact\GreenterAdapter\Gre\GreDespatchMapper;
use PHPUnit\Framework\TestCase;

final class GreDespatchMapperTest extends TestCase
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

    public function testMapsRemitente09PayloadToGreenterModel(): void
    {
        $payload = $this->payload();
        $mapper = new GreDespatchMapper();

        self::assertSame([], $mapper->validate($payload));
        $document = $mapper->map($payload);

        self::assertSame('09', $document->getTipoDoc());
        self::assertSame('T001', $document->getSerie());
        self::assertSame('1', $document->getCorrelativo());
        self::assertSame('20123456789', $document->getCompany()->getRuc());
        self::assertSame('20987654321', $document->getDestinatario()->getNumDoc());
        self::assertSame('01', $document->getEnvio()->getCodTraslado());
        self::assertSame('150101', $document->getEnvio()->getPartida()->getUbigueo());
        self::assertSame('150122', $document->getEnvio()->getLlegada()->getUbigueo());
        self::assertCount(1, $document->getDetails());
        self::assertSame('P001', $document->getDetails()[0]->getCodigo());
    }

    public function testMapsDeliveryDateToFecEntregaBienes(): void
    {
        $payload = $this->payload();
        $payload['shipment']['delivery_date'] = '2026-12-05';

        $document = (new GreDespatchMapper())->map($payload);

        self::assertNotNull($document->getEnvio()->getFecEntregaBienes());
        self::assertSame('2026-12-05', $document->getEnvio()->getFecEntregaBienes()->format('Y-m-d'));
    }

    public function testLeavesFecEntregaBienesEmptyWithoutDeliveryDate(): void
    {
        $payload = $this->payload();

        $document = (new GreDespatchMapper())->map($payload);

        self::assertNull($document->getEnvio()->getFecEntregaBienes());
    }

    public function testMapsCarrierToTransportistaForModalidad01(): void
    {
        $payload = $this->payload();
        $payload['shipment']['transfer_mode'] = '01';
        $payload['carrier'] = [
            'doc_type' => '6',
            'doc_number' => '20512345678',
            'name' => 'TRANSPORTISTA PRUEBA SAC',
            'mtc' => 'MTC-1234',
        ];

        $document = (new GreDespatchMapper())->map($payload);
        $transportista = $document->getEnvio()->getTransportista();

        self::assertNotNull($transportista);
        self::assertSame('6', $transportista->getTipoDoc());
        self::assertSame('20512345678', $transportista->getNumDoc());
        self::assertSame('TRANSPORTISTA PRUEBA SAC', $transportista->getRznSocial());
        self::assertSame('MTC-1234', $transportista->getNroMtc());
    }

    public function testIgnoresCarrierForModalidad02(): void
    {
        $payload = $this->payload();
        $payload['shipment']['transfer_mode'] = '02';
        $payload['carrier'] = [
            'doc_type' => '6',
            'doc_number' => '20512345678',
            'name' => 'TRANSPORTISTA PRUEBA SAC',
            'mtc' => 'MTC-1234',
        ];

        $document = (new GreDespatchMapper())->map($payload);

        self::assertNull($document->getEnvio()->getTransportista());
    }

    public function testKeepsVehicleAndDriverForModalidad02WithCarrier(): void
    {
        $payload = $this->payload();
        $payload['shipment']['transfer_mode'] = '02';
        $payload['vehicle'] = ['plate' => 'ABC444'];
        $payload['driver'] = [
            'doc_type' => '1',
            'doc_number' => '12345678',
            'first_name' => 'JUAN',
            'family_name' => 'PEREZ',
            'license' => 'Q12345678',
        ];
        $payload['carrier'] = [
            'doc_type' => '6',
            'doc_number' => '20512345678',
            'name' => 'TRANSPORTISTA PRUEBA SAC',
        ];

        $document = (new GreDespatchMapper())->map($payload);

        self::assertNull($document->getEnvio()->getTransportista());
        self::assertNotNull($document->getEnvio()->getVehiculo());
        self::assertCount(1, $document->getEnvio()->getChoferes());
    }

    public function testLeavesTransportistaEmptyWithoutCarrier(): void
    {
        $payload = $this->payload();

        $document = (new GreDespatchMapper())->map($payload);

        self::assertNull($document->getEnvio()->getTransportista());
    }

    public function testOmitsVehicleForModalidad01WithoutVehicleIndicators(): void
    {
        $payload = $this->payload();
        $payload['shipment']['transfer_mode'] = '01';
        $payload['vehicle'] = ['plate' => 'ABC444'];

        $document = (new GreDespatchMapper())->map($payload);

        self::assertNull($document->getEnvio()->getVehiculo());
    }

    public function testKeepsVehicleForModalidad02(): void
    {
        $payload = $this->payload();
        $payload['shipment']['transfer_mode'] = '02';
        $payload['vehicle'] = ['plate' => 'ABC444'];

        $document = (new GreDespatchMapper())->map($payload);

        self::assertNotNull($document->getEnvio()->getVehiculo());
        self::assertSame('ABC444', $document->getEnvio()->getVehiculo()->getPlaca());
    }

    /**
     * @dataProvider vehicleIndicatorProvider
     */
    public function testKeepsVehicleForModalidad01WithVehicleIndicator(string $indicator): void
    {
        $payload = $this->payload();
        $payload['shipment']['transfer_mode'] = '01';
        $payload['shipment']['indicators'] = [$indicator];
        $payload['vehicle'] = ['plate' => 'ABC444'];

        $document = (new GreDespatchMapper())->map($payload);

        self::assertNotNull($document->getEnvio()->getVehiculo());
        self::assertSame('ABC444', $document->getEnvio()->getVehiculo()->getPlaca());
    }

    /**
     * @return array<string, array{string}>
     */
    public function vehicleIndicatorProvider(): array
    {
        return [
            'M1L' => ['SUNAT_Envio_IndicadorTrasladoVehiculoM1L'],
            'VehiculoConductoresTransp' => ['SUNAT_Envio_IndicadorVehiculoConductoresTransp'],
        ];
    }

    public function testAcceptsTransportista31OnlyWhenMandatoryNodesExist(): void
    {
        $payload = $this->payload();
        $payload['document_type'] = '31';
        $payload['series'] = 'V001';

        $errors = (new GreDespatchMapper())->validate($payload);
        $codes = array_column($errors, 'code');

        self::assertNotContains('GRE_31_NOT_READY', $codes);
        self::assertContains('INVALID_PARTY', $codes);
        self::assertContains('INVALID_VEHICLE', $codes);
        self::assertContains('INVALID_DRIVER', $codes);
    }

    public function testRejectsIncompleteAndMalformedPayloads(): void
    {
        $mapper = new GreDespatchMapper();
        $payload = $this->payload();
        unset($payload['recipient']);
        $payload['issuer_ruc'] = '123';
        $payload['series'] = 'X001';

        $codes = array_column($mapper->validate($payload), 'code');

        self::assertContains('INVALID_RECIPIENT', $codes);
        self::assertContains('INVALID_ISSUER_RUC', $codes);
        self::assertContains('INVALID_SERIES', $codes);
    }
}
