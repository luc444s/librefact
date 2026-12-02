<?php declare(strict_types=1);
use Librefact\GreenterAdapter\DebitNote\DebitNoteMapper;
use Librefact\GreenterAdapter\Mapping\EmitDocumentRequestMapper;
use PHPUnit\Framework\TestCase;
final class DebitNoteMapperTest extends TestCase {
  private function payload():array{$p=json_decode(file_get_contents(__DIR__.'/fixtures/emit_invoice_minimal.json'),true,512,JSON_THROW_ON_ERROR);$p['document']['type']='debit_note';$p['document']['serie']='FD01';$p['items']=[['description'=>'Aumento','quantity'=>1,'unit_value'=>10,'igv'=>1.8,'total'=>11.8,'tax_rate'=>18,'tax_affectation_code'=>'10']];$p['totals']=['taxable'=>10,'igv'=>1.8,'total'=>11.8];return $p;}
  public function testMapsDebitNoteCatalog10AndAffectedInvoice():void{$note=(new DebitNoteMapper())->map((new EmitDocumentRequestMapper())->fromPayload($this->payload()),['document_type'=>'01','serie'=>'F001','number'=>9,'reason_code'=>'02','reason'=>'AUMENTO EN EL VALOR']);self::assertSame('08',$note->getTipoDoc());self::assertSame('01',$note->getTipDocAfectado());self::assertSame('F001-9',$note->getNumDocfectado());self::assertSame('02',$note->getCodMotivo());self::assertSame(11.8,$note->getMtoImpVenta());}
}
