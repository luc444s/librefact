<?php declare(strict_types=1);
use Librefact\GreenterAdapter\Http\EmitDocumentEndpoint;
use PHPUnit\Framework\TestCase;
final class CreditNoteTransportTest extends TestCase {
  public function testCreditNoteCanBeAcceptedAtTransportBoundaryWithoutExecution(): void {
    $p=json_decode(file_get_contents(__DIR__.'/fixtures/emit_invoice_minimal.json'),true,512,JSON_THROW_ON_ERROR); $p['document']['type']='credit_note'; $p['document']['serie']='FC01'; $p['reference']=['document_type'=>'01','serie'=>'F001','number'=>1,'reason_code'=>'01','reason'=>'ANULACION'];
    $r=(new EmitDocumentEndpoint())->handle('POST','/documents/emit',$p); self::assertSame(202,$r['status_code']); self::assertSame('credit_note',$r['body']['document']['type']);
  }

  public function testZeroTotalDescriptiveCreditNoteIsValidAtBoundary(): void {
    $p=json_decode(file_get_contents(__DIR__.'/fixtures/emit_invoice_minimal.json'),true,512,JSON_THROW_ON_ERROR);
    $p['document']['type']='credit_note'; $p['document']['serie']='FC01';
    $p['reference']=['document_type'=>'01','serie'=>'F001','number'=>1,'reason_code'=>'03','reason'=>'CORRECCION'];
    $p['items']=[['description'=>'Texto corregido','quantity'=>1,'unit_value'=>0,'igv'=>0,'total'=>0]];
    $p['totals']=['taxable'=>0,'igv'=>0,'total'=>0];
    $r=(new EmitDocumentEndpoint())->handle('POST','/documents/emit',$p);
    self::assertSame(202,$r['status_code']); self::assertSame([],$r['body']['errors']);
  }
}
