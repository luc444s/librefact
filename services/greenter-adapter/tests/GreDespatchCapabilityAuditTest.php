<?php

declare(strict_types=1);

use Greenter\Api\ApiFactory;
use Greenter\Api\GreSender;
use Greenter\Model\Client\Client;
use Greenter\Model\Company\Company;
use Greenter\Model\Despatch\Despatch;
use Greenter\Model\Despatch\DespatchDetail;
use Greenter\Model\Despatch\Direction;
use Greenter\Model\Despatch\Shipment;
use Greenter\Report\Render\QrRender;
use Greenter\Sunat\GRE\Api\CpeApiInterface;
use Greenter\Sunat\GRE\Model\CpeDocument;
use Greenter\Sunat\GRE\Model\CpeResponse;
use Greenter\Sunat\GRE\Model\StatusResponse;
use Greenter\Xml\Builder\DespatchBuilder;
use PHPUnit\Framework\TestCase;

final class GreDespatchCapabilityAuditTest extends TestCase
{
    /** @dataProvider fixtureProvider */
    public function testPublicModelAndBuilderGenerateUbl21ForBothDocumentTypes(string $fixture): void
    {
        $data = json_decode((string) file_get_contents($fixture), true, 512, JSON_THROW_ON_ERROR);
        $document = $this->documentFromFixture($data);
        $xml = (new DespatchBuilder())->build($document);

        self::assertSame($data['tipoDoc'], $document->getTipoDoc());
        self::assertStringContainsString('urn:oasis:names:specification:ubl:schema:xsd:DespatchAdvice-2', $xml);
        self::assertStringContainsString('<cbc:UBLVersionID>2.1</cbc:UBLVersionID>', $xml);
        self::assertStringContainsString('<cbc:ID>'.$data['serie'].'-'.$data['correlativo'].'</cbc:ID>', $xml);
        self::assertMatchesRegularExpression('/<cbc:DespatchAdviceTypeCode[^>]*>'.$data['tipoDoc'].'<\/cbc:DespatchAdviceTypeCode>/', $xml);
        self::assertMatchesRegularExpression('/<cbc:ID[^>]*schemeAgencyName="PE:INEI"[^>]*>'.$data['partidaUbigeo'].'<\/cbc:ID>/', $xml);
        self::assertMatchesRegularExpression('/<cbc:ID[^>]*schemeAgencyName="PE:INEI"[^>]*>'.$data['llegadaUbigeo'].'<\/cbc:ID>/', $xml);
    }

    public static function fixtureProvider(): array
    {
        return [
            'GRE remitente 09' => [__DIR__.'/fixtures/gre_remitente_minimal.json'],
            'GRE transportista 31 (capacidad estructural, no conformidad)' => [__DIR__.'/fixtures/gre_transportista_minimal.json'],
        ];
    }

    public function testPublicRestSurfaceUsesSha256TicketAndStatusSemanticsWithoutNetwork(): void
    {
        self::assertTrue(class_exists(ApiFactory::class));
        $api = new class implements CpeApiInterface {
            public ?CpeDocument $sent = null;
            public function enviarCpe(string $filename, CpeDocument $cpe_document): CpeResponse
            {
                $this->sent = $cpe_document;
                return new CpeResponse(['num_ticket' => 'LOCAL-TICKET']);
            }
            public function consultarEnvio(string $ticket): StatusResponse
            {
                return new StatusResponse(['cod_respuesta' => '98', 'ind_cdr_generado' => '0']);
            }
        };
        $sender = new GreSender($api);
        $sent = $sender->send('20123456789-09-T001-1', '<xml/>');
        $status = $sender->status('LOCAL-TICKET');
        $archive = $api->sent->getArchivo();
        $zip = base64_decode($archive->getArcGreZip(), true);

        self::assertSame('LOCAL-TICKET', $sent->getTicket());
        self::assertSame(hash('sha256', $zip), $archive->getHashZip());
        self::assertSame('98', $status->getCode());
        self::assertSame('98', $status->getError()->getCode());
        self::assertFalse($status->isSuccess());
    }

    public function testPublicQrRendererAcceptsDespatchOffline(): void
    {
        $data = json_decode(
            (string) file_get_contents(__DIR__.'/fixtures/gre_remitente_minimal.json'),
            true,
            512,
            JSON_THROW_ON_ERROR
        );
        $svg = (new QrRender())->getImageDespatch($this->documentFromFixture($data));

        self::assertStringStartsWith('<?xml version="1.0" encoding="UTF-8"?>', $svg);
        self::assertStringContainsString('<svg', $svg);
    }

    private function documentFromFixture(array $data): Despatch
    {
        $company = (new Company())->setRuc($data['emisorRuc'])->setRazonSocial('EMISOR PRUEBA SAC');
        $recipient = (new Client())->setTipoDoc('6')->setNumDoc($data['destinatarioRuc'])->setRznSocial('DESTINATARIO PRUEBA SAC');
        $shipment = (new Shipment())
            ->setCodTraslado($data['motivo'])->setModTraslado($data['modalidad'])
            ->setFecTraslado(new DateTime('2026-12-02'))->setPesoTotal($data['pesoTotal'])
            ->setUndPesoTotal($data['unidadPeso'])
            ->setPartida(new Direction($data['partidaUbigeo'], 'PARTIDA PRUEBA'))
            ->setLlegada(new Direction($data['llegadaUbigeo'], 'LLEGADA PRUEBA'));
        $item = (new DespatchDetail())->setCodigo($data['bien']['codigo'])
            ->setDescripcion($data['bien']['descripcion'])->setCantidad($data['bien']['cantidad'])
            ->setUnidad($data['bien']['unidad']);

        return (new Despatch())->setVersion('2022')->setTipoDoc($data['tipoDoc'])
            ->setSerie($data['serie'])->setCorrelativo($data['correlativo'])
            ->setFechaEmision(new DateTime('2026-12-02'))->setCompany($company)
            ->setDestinatario($recipient)->setEnvio($shipment)->setDetails([$item]);
    }
}
