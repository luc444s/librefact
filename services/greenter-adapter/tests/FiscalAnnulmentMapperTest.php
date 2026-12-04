<?php declare(strict_types=1);
use Librefact\GreenterAdapter\FiscalAnnulment\FiscalAnnulmentMapper;
use PHPUnit\Framework\TestCase;

final class FiscalAnnulmentMapperTest extends TestCase {
  private function payload(string $type): array { return [
    'communication_type'=>$type,'generation_date'=>'2026-12-04','sequence'=>7,'reason'=>'ERROR DE EMISION',
    'issuer'=>['ruc'=>'20123456789','legal_name'=>'LIBREFACT SAC'],
    'original'=>['type'=>$type==='RA'?'01':'03','series'=>$type==='RA'?'F001':'B001','number'=>12,'issued_at'=>'2026-12-03'],
    'customer'=>['type'=>'1','number'=>'12345678'],'amounts'=>['total'=>118,'taxable'=>100,'igv'=>18]
  ]; }
  public function testMapsRaToNativeVoided(): void {
    $doc=(new FiscalAnnulmentMapper())->map($this->payload('RA'));
    self::assertInstanceOf(Greenter\Model\Voided\Voided::class,$doc);
    self::assertSame('01',$doc->getDetails()[0]->getTipoDoc());
  }

  public function testRaCommunicationDateKeepsPeruCalendarDay(): void {
    $doc=(new FiscalAnnulmentMapper())->map($this->payload('RA'));
    self::assertSame('2026-12-04',$doc->getFecComunicacion()->format('Y-m-d'));
    self::assertSame('2026-12-03',$doc->getFecGeneracion()->format('Y-m-d'));
  }

  public function testRaIssueDateIsNotBeforeReferenceDateForLateUtcEmission(): void {
    $payload=$this->payload('RA');
    $payload['original']['issued_at']='2026-12-04T20:36:23+00:00';
    $doc=(new FiscalAnnulmentMapper())->map($payload);
    self::assertSame('2026-12-04',$doc->getFecComunicacion()->format('Y-m-d'));
    self::assertSame('2026-12-04',$doc->getFecGeneracion()->format('Y-m-d'));
  }
  public function testMapsRcWithCancellationStateThree(): void {
    $doc=(new FiscalAnnulmentMapper())->map($this->payload('RC'));
    self::assertInstanceOf(Greenter\Model\Summary\Summary::class,$doc);
    self::assertSame('3',$doc->getDetails()[0]->getEstado());
    self::assertSame('B001-12',$doc->getDetails()[0]->getSerieNro());
  }
}
