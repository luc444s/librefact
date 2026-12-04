<?php declare(strict_types=1);
use Librefact\GreenterAdapter\Http\FiscalAnnulmentEndpoint;
use PHPUnit\Framework\TestCase;

final class FiscalAnnulmentEndpointTest extends TestCase {
  private function payload(): array { return ['communication_type'=>'RA','generation_date'=>'2026-12-04','sequence'=>1,'reason'=>'ERROR','environment'=>'BETA',
    'issuer'=>['ruc'=>'20123456789','legal_name'=>'LIBREFACT SAC'],'original'=>['type'=>'01','series'=>'F001','number'=>1,'issued_at'=>'2026-12-03']]; }
  public function testPrepareReturnsSignedBytesAndHash(): void {
    $see=new class { public function getXmlSigned($doc): string { return '<signed/> '; } };
    $body=(new FiscalAnnulmentEndpoint($see))->handle('POST','/fiscal-annulments/prepare',$this->payload())['body'];
    self::assertSame(hash('sha256','<signed/> '),$body['xml_sha256']);
  }
  public function testSendUsesExactPreparedXmlAndReturnsTicket(): void {
    $see=new class { public $xml; public function sendXml($type,$name,$xml) { $this->xml=$xml; return new class { function isSuccess(){return true;} function getTicket(){return 'T-1';} function getCdrZip(){return null;} }; } };
    $p=$this->payload(); $p['signed_xml_base64']=base64_encode('signed'); $p['xml_sha256']=hash('sha256','signed');
    $body=(new FiscalAnnulmentEndpoint($see))->handle('POST','/fiscal-annulments/send',$p)['body'];
    self::assertSame('signed',$see->xml); self::assertSame('T-1',$body['ticket']); self::assertNull($body['cdr_zip_base64']);
  }
  public function testStatusUsesTicketAndReturnsCdr(): void {
    $see=new class { public $ticket; function getStatus($ticket){$this->ticket=$ticket; return new class { function isSuccess(){return true;} function getTicket(){return null;} function getCdrZip(){return 'zip';} };} };
    $p=$this->payload(); $p['ticket']='T-2';
    $body=(new FiscalAnnulmentEndpoint($see))->handle('POST','/fiscal-annulments/status',$p)['body'];
    self::assertSame('T-2',$see->ticket); self::assertSame(base64_encode('zip'),$body['cdr_zip_base64']); self::assertSame('0',$body['code']);
  }
}
