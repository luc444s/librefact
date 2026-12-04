<?php declare(strict_types=1);

use Greenter\Model\Response\CdrResponse;
use Greenter\Model\Response\StatusCdrResult;
use Librefact\GreenterAdapter\Sunat\SunatDocumentConsultant;
use Librefact\GreenterAdapter\Sunat\SunatSubmissionCredentials;
use PHPUnit\Framework\TestCase;

final class SunatDocumentConsultantTest extends TestCase
{
    private $previousEnvironment;

    protected function setUp(): void
    {
        $this->previousEnvironment = getenv('LIBREFACT_SUNAT_ENV');
    }

    protected function tearDown(): void
    {
        if ($this->previousEnvironment === false) {
            putenv('LIBREFACT_SUNAT_ENV');
        } else {
            putenv('LIBREFACT_SUNAT_ENV=' . $this->previousEnvironment);
        }
    }

    public function testBetaDoesNotCallANonExistentConsultService(): void
    {
        putenv('LIBREFACT_SUNAT_ENV=beta');
        $consultant = new SunatDocumentConsultant();

        $status = $consultant->consult(
            '20123456789',
            '07',
            'F001',
            1,
            new SunatSubmissionCredentials('20123456789', 'SOL', 'CLAVE')
        );

        self::assertSame('unknown', $status->status());
        self::assertNull($status->cdrCode());
        self::assertSame('CONSULT_UNAVAILABLE_IN_BETA', $status->errorCode());
    }

    public function testInjectedProductionServicePreservesACdrZero(): void
    {
        putenv('LIBREFACT_SUNAT_ENV=production');
        $service = new class {
            public function getStatusCdr(string $ruc, string $type, string $serie, int $number): StatusCdrResult
            {
                return (new StatusCdrResult())
                    ->setSuccess(true)
                    ->setCdrZip('zip')
                    ->setCdrResponse((new CdrResponse())->setCode('0')->setDescription('aceptada'));
            }
        };

        $status = (new SunatDocumentConsultant($service))->consult(
            '20123456789',
            '07',
            'F001',
            1,
            new SunatSubmissionCredentials('20123456789', 'SOL', 'CLAVE')
        );

        self::assertSame('accepted', $status->status());
        self::assertSame('0', $status->cdrCode());
        self::assertTrue($status->success());
    }
}
