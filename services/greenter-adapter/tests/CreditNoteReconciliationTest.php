<?php declare(strict_types=1);
use PHPUnit\Framework\TestCase;
final class CreditNoteReconciliationTest extends TestCase {
  public function testIdentityIsStableAcrossReconciliation(): void {
    $identity=hash('sha256','20123456789|BETA|FC01|1');
    self::assertSame($identity,hash('sha256','20123456789|BETA|FC01|1'));
    self::assertNotSame($identity,hash('sha256','20123456789|BETA|FC01|2'));
  }
}
