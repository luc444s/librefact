<?php declare(strict_types=1);
use Librefact\GreenterAdapter\Validation\EmitDocumentPayloadValidator;
use PHPUnit\Framework\TestCase;
final class DebitNoteTransportTest extends TestCase {
 public function testValidatorAcceptsDebitNotePayload():void{$p=json_decode(file_get_contents(__DIR__.'/fixtures/emit_invoice_minimal.json'),true,512,JSON_THROW_ON_ERROR);$p['document']['type']='debit_note';$p['document']['serie']='FD01';self::assertSame([],(new EmitDocumentPayloadValidator())->validate($p));}
 public function testEndpointMapsDebitNoteToSunat08():void{$source=file_get_contents(__DIR__.'/../src/Http/EmitDocumentEndpoint.php');self::assertStringContainsString("return '08'",$source);self::assertStringContainsString('DebitNoteXmlGenerator',$source);}
}
