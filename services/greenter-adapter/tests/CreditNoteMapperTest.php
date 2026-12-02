<?php declare(strict_types=1);
use Librefact\GreenterAdapter\CreditNote\CreditNoteMapper;
use Librefact\GreenterAdapter\Mapping\EmitDocumentRequestMapper;
use PHPUnit\Framework\TestCase;
final class CreditNoteMapperTest extends TestCase {
  private function payload(): array {
    $p=json_decode(file_get_contents(__DIR__.'/fixtures/emit_invoice_minimal.json'),true,512,JSON_THROW_ON_ERROR);
    $p['document']['type']='credit_note'; $p['document']['serie']='FC01';
    return $p;
  }

  public function testMapsTypeAndAffectedInvoice(): void {
    $note=(new CreditNoteMapper())->map((new EmitDocumentRequestMapper())->fromPayload($this->payload()),['document_type'=>'01','serie'=>'F001','number'=>1,'reason_code'=>'01','reason'=>'ANULACION']);
    self::assertSame('07',$note->getTipoDoc()); self::assertSame('01',$note->getTipDocAfectado()); self::assertSame('F001-1',$note->getNumDocfectado()); self::assertSame('01',$note->getCodMotivo());
  }

  public function testMapsPartialReasonWithAdjustedLinesAndTotals(): void {
    $p=$this->payload();
    $p['items']=[['description'=>'Ajuste parcial','quantity'=>1,'unit_value'=>10,'igv'=>1.8,'total'=>11.8]];
    $p['totals']=['taxable'=>10,'igv'=>1.8,'total'=>11.8];
    $note=(new CreditNoteMapper())->map((new EmitDocumentRequestMapper())->fromPayload($p),['document_type'=>'01','serie'=>'F001','number'=>3,'reason_code'=>'09','reason'=>'DISMINUCION']);
    self::assertSame('09',$note->getCodMotivo());
    self::assertSame('DISMINUCION',$note->getDesMotivo());
    self::assertCount(1,$note->getDetails());
    self::assertSame(11.8,$note->getMtoImpVenta());
    self::assertSame(1.8,$note->getMtoIGV());
  }

  public function testMapsPaymentTermsForReason13(): void {
    $p=$this->payload();
    $p['totals']=['taxable'=>0,'igv'=>0,'total'=>0];
    $p['items']=[['description'=>'Cuotas','quantity'=>1,'unit_value'=>0,'igv'=>0,'total'=>0]];
    $note=(new CreditNoteMapper())->map((new EmitDocumentRequestMapper())->fromPayload($p),[
      'document_type'=>'01','serie'=>'F001','number'=>4,'reason_code'=>'13','reason'=>'CUOTAS',
      'payment_terms'=>['installments'=>[['number'=>1,'amount'=>'118.00','due_date'=>'2027-01-15']]],
    ]);
    self::assertSame('13',$note->getCodMotivo());
    self::assertNotNull($note->getFormaPago());
    self::assertCount(1,$note->getCuotas());
    self::assertSame(118.0,$note->getCuotas()[0]->getMonto());
  }
}
