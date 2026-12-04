<?php declare(strict_types=1);

use Greenter\Model\Response\CdrResponse;
use Greenter\Model\Response\Error;
use Greenter\Model\Response\StatusCdrResult;
use Librefact\GreenterAdapter\Sunat\SunatDocumentStatusResult;
use PHPUnit\Framework\TestCase;

final class SunatDocumentStatusResultTest extends TestCase
{
    public function testValidCdrZeroIsAccepted(): void
    {
        $result = (new StatusCdrResult())
            ->setSuccess(true)
            ->setCdrZip('zip')
            ->setCdrResponse((new CdrResponse())->setCode('0')->setDescription('aceptada'));

        $status = SunatDocumentStatusResult::fromStatusCdrResult($result);

        self::assertSame('accepted', $status->status());
        self::assertSame('0', $status->cdrCode());
        self::assertTrue($status->success());
    }

    public function testCdrWithNonZeroCodeIsRejected(): void
    {
        $result = (new StatusCdrResult())
            ->setSuccess(false)
            ->setCdrZip('zip')
            ->setCdrResponse((new CdrResponse())->setCode('2500')->setDescription('rechazada'));

        $status = SunatDocumentStatusResult::fromStatusCdrResult($result);

        self::assertSame('rejected', $status->status());
        self::assertSame('2500', $status->cdrCode());
        self::assertFalse($status->success());
    }

    public function testHttpErrorWithoutCdrIsUnknownNotRejected(): void
    {
        $result = (new StatusCdrResult())
            ->setSuccess(false)
            ->setCode('HTTP')
            ->setError(new Error('HTTP', 'Not Found'));

        $status = SunatDocumentStatusResult::fromStatusCdrResult($result);

        self::assertSame('unknown', $status->status());
        self::assertNull($status->cdrCode());
        self::assertSame('HTTP', $status->errorCode());
        self::assertFalse($status->success());
    }

    public function testEmptyResultIsUnknown(): void
    {
        $status = SunatDocumentStatusResult::fromStatusCdrResult(new StatusCdrResult());

        self::assertSame('unknown', $status->status());
        self::assertNull($status->cdrCode());
    }

    public function testUnavailableFactoryDoesNotInventACdr(): void
    {
        $status = SunatDocumentStatusResult::unavailable('CONSULT_UNAVAILABLE_IN_BETA', 'sin consulta');

        self::assertSame('unknown', $status->status());
        self::assertNull($status->cdrCode());
        self::assertSame('CONSULT_UNAVAILABLE_IN_BETA', $status->errorCode());
    }
}
