<?php declare(strict_types=1);
use Librefact\GreenterAdapter\DebitNote\DebitNoteXmlGenerator;
use Librefact\GreenterAdapter\Mapping\EmitDocumentRequestMapper;
use PHPUnit\Framework\TestCase;
final class DebitNoteXmlTest extends TestCase {
 public function testBuildsDebitNoteAgainstBoletaWithDniCustomer():void{$p=json_decode(file_get_contents(__DIR__.'/fixtures/emit_invoice_minimal.json'),true,512,JSON_THROW_ON_ERROR);$p['document']['type']='debit_note';$p['document']['serie']='B001';$p['customer']=['document_type'=>'1','document_number'=>'20203030','legal_name'=>'PERSONA BOLETA'];$xml=(new DebitNoteXmlGenerator())->generate((new EmitDocumentRequestMapper())->fromPayload($p),['document_type'=>'03','serie'=>'B001','number'=>7,'reason_code'=>'02','reason'=>'AUMENTO BOLETA']);self::assertStringContainsString('B001-7',$xml);self::assertStringContainsString('>03<',$xml);self::assertStringContainsString('20203030',$xml);}
 public function testBuildsUblDebitNoteWithReferenceAndTotals():void{$p=json_decode(file_get_contents(__DIR__.'/fixtures/emit_invoice_minimal.json'),true,512,JSON_THROW_ON_ERROR);$p['document']['type']='debit_note';$p['document']['serie']='FD01';$xml=(new DebitNoteXmlGenerator())->generate((new EmitDocumentRequestMapper())->fromPayload($p),['document_type'=>'01','serie'=>'F001','number'=>1,'reason_code'=>'02','reason'=>'AUMENTO']);self::assertStringContainsString('DebitNote',$xml);self::assertStringContainsString('F001-1',$xml);self::assertStringContainsString('>02<',$xml);}
}
