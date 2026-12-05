<?php declare(strict_types=1);

use Librefact\GreenterAdapter\Support\SunatEnvironment;
use PHPUnit\Framework\TestCase;

final class SunatEnvironmentTest extends TestCase
{
    private $previous;

    protected function setUp(): void
    {
        $this->previous = getenv('LIBREFACT_SUNAT_ENV');
    }

    protected function tearDown(): void
    {
        if ($this->previous === false) {
            putenv('LIBREFACT_SUNAT_ENV');
        } else {
            putenv('LIBREFACT_SUNAT_ENV=' . $this->previous);
        }
    }

    public function testNormalizesConfiguredValue(): void
    {
        putenv('LIBREFACT_SUNAT_ENV= PRODUCTION ');

        self::assertSame('production', SunatEnvironment::value());
        self::assertSame('production', SunatEnvironment::required());
    }

    public function testMissingValueIsNullAndRequiredFailsClosed(): void
    {
        putenv('LIBREFACT_SUNAT_ENV');

        self::assertNull(SunatEnvironment::value());
        $this->expectException(\RuntimeException::class);
        SunatEnvironment::required();
    }

    public function testInvalidValueIsRejected(): void
    {
        putenv('LIBREFACT_SUNAT_ENV=sandbox');

        self::assertNull(SunatEnvironment::value());
    }
}
