<?php declare(strict_types=1);
use Librefact\GreenterAdapter\CreditNote\CreditNoteXmlGenerator;
use Librefact\GreenterAdapter\Mapping\EmitDocumentRequestMapper;
use PHPUnit\Framework\TestCase;
final class CreditNoteXmlTest extends TestCase {
  private function payload(): array {
    $p=json_decode(file_get_contents(__DIR__.'/fixtures/emit_invoice_minimal.json'),true,512,JSON_THROW_ON_ERROR); $p['document']['type']='credit_note'; $p['document']['serie']='FC01';
    return $p;
  }

  public function testBuildsUblCreditNoteWithReference(): void {
    $xml=(new CreditNoteXmlGenerator())->generate((new EmitDocumentRequestMapper())->fromPayload($this->payload()),['document_type'=>'01','serie'=>'F001','number'=>1,'reason_code'=>'01','reason'=>'ANULACION']);
    self::assertStringContainsString('CreditNote',$xml); self::assertStringContainsString('F001-1',$xml); self::assertStringContainsString('FC01',$xml);
  }

  public function testCarriesReasonAndAdjustedTotals(): void {
    $p=$this->payload();
    $p['items']=[['description'=>'Devolucion parcial','quantity'=>1,'unit_value'=>20,'igv'=>3.6,'total'=>23.6]];
    $p['totals']=['taxable'=>20,'igv'=>3.6,'total'=>23.6];
    $xml=(new CreditNoteXmlGenerator())->generate((new EmitDocumentRequestMapper())->fromPayload($p),['document_type'=>'01','serie'=>'F001','number'=>3,'reason_code'=>'07','reason'=>'DEVOLUCION PARCIAL']);
    self::assertStringContainsString('<cbc:ResponseCode>07</cbc:ResponseCode>',$xml);
    self::assertStringContainsString('DEVOLUCION PARCIAL',$xml);
    self::assertStringContainsString('23.60',$xml);
  }

  public function testBuildsCreditNoteAgainstBoletaWithDniCustomer(): void {
    $p=$this->payload();
    $p['document']['serie']='B001';
    $p['customer']=['document_type'=>'1','document_number'=>'20203030','legal_name'=>'PERSONA BOLETA'];
    $xml=(new CreditNoteXmlGenerator())->generate(
      (new EmitDocumentRequestMapper())->fromPayload($p),
      ['document_type'=>'03','serie'=>'B001','number'=>7,'reason_code'=>'01','reason'=>'ANULACION BOLETA']
    );
    self::assertStringContainsString('B001-7',$xml);
    self::assertStringContainsString('>03<',$xml);
    self::assertStringContainsString('20203030',$xml);
  }

  public function testCarriesInstallmentsForReason13(): void {
    $p=$this->payload();
    $p['totals']=['taxable'=>0,'igv'=>0,'total'=>0];
    $p['items']=[['description'=>'Condiciones de pago','quantity'=>1,'unit_value'=>0,'igv'=>0,'total'=>0]];
    $xml=(new CreditNoteXmlGenerator())->generate((new EmitDocumentRequestMapper())->fromPayload($p),[
      'document_type'=>'01','serie'=>'F001','number'=>4,'reason_code'=>'13','reason'=>'CORRECCION DE CUOTAS',
      'payment_terms'=>['installments'=>[['number'=>1,'amount'=>'118.00','due_date'=>'2027-01-15']]],
    ]);
    self::assertStringContainsString('Cuota001',$xml);
    self::assertStringContainsString('2027-01-15',$xml);
    self::assertStringContainsString('118.00',$xml);
  }
}
