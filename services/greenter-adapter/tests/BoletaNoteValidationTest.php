<?php declare(strict_types=1);

use Librefact\GreenterAdapter\Validation\EmitDocumentPayloadValidator;
use PHPUnit\Framework\TestCase;

final class BoletaNoteValidationTest extends TestCase
{
    /** @return array<string,mixed> */
    private function payload(string $type, string $series): array
    {
        $payload = json_decode(
            file_get_contents(__DIR__.'/fixtures/emit_invoice_minimal.json'),
            true,
            512,
            JSON_THROW_ON_ERROR
        );
        $payload['document']['type'] = $type;
        $payload['document']['serie'] = $series;
        $payload['customer'] = [
            'document_type' => '1',
            'document_number' => '20203030',
            'legal_name' => 'PERSONA BOLETA',
        ];
        $payload['reference'] = [
            'document_type' => '03',
            'serie' => 'B001',
            'number' => 7,
            'reason_code' => $type === 'credit_note' ? '01' : '02',
            'reason' => 'AJUSTE BOLETA',
        ];
        return $payload;
    }

    public function testCreditNoteAgainstBoletaAcceptsDniCustomerAndBSeries(): void
    {
        $errors = (new EmitDocumentPayloadValidator())->validate($this->payload('credit_note', 'B001'));
        self::assertSame([], $errors);
    }

    public function testDebitNoteAgainstBoletaAcceptsDniCustomerAndBSeries(): void
    {
        $errors = (new EmitDocumentPayloadValidator())->validate($this->payload('debit_note', 'B001'));
        self::assertSame([], $errors);
    }

    public function testBoletaNoteRejectsInvoiceSeries(): void
    {
        $errors = (new EmitDocumentPayloadValidator())->validate($this->payload('credit_note', 'F001'));
        self::assertContains('document.serie', array_column($errors, 'field'));
    }
}
