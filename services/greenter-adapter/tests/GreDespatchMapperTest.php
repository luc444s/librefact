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

    public function testRejectsTransportista31WithoutReservingAnything(): void
    {
        $payload = $this->payload();
        $payload['document_type'] = '31';
        $payload['series'] = 'V001';

        $errors = (new GreDespatchMapper())->validate($payload);

        self::assertSame('GRE_31_NOT_READY', $errors[0]['code']);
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
