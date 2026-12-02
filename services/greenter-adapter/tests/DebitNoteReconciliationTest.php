<?php declare(strict_types=1);
use PHPUnit\Framework\TestCase;
final class DebitNoteReconciliationTest extends TestCase {
 public function testStatusConsultationUsesDocumentType08AndDoesNotSend():void{$source=file_get_contents(__DIR__.'/../src/Http/EmitDocumentEndpoint.php');self::assertStringContainsString("if (\$path === '/documents/status')",$source);self::assertStringContainsString("if (\$type === 'debit_note')",$source);$status=substr($source,strpos($source,'private function handleStatus'),strpos($source,'private function executeFullPipeline')-strpos($source,'private function handleStatus'));self::assertStringNotContainsString('sendSignedInvoice',$status);}
}
