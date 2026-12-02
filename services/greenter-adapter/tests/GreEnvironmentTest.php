<?php

declare(strict_types=1);

use Librefact\GreenterAdapter\Gre\GreEnvironment;
use PHPUnit\Framework\TestCase;

final class GreEnvironmentTest extends TestCase
{
    public function testNormalizesCanonicalAndLegacyEnvironments(): void
    {
        self::assertSame(GreEnvironment::NUBEFACT_SANDBOX, GreEnvironment::normalize('nubefact_sandbox'));
        self::assertSame(GreEnvironment::NUBEFACT_SANDBOX, GreEnvironment::normalize('BETA'));
        self::assertSame(GreEnvironment::SUNAT_PRODUCTION, GreEnvironment::normalize('sunat_production'));
        self::assertSame(GreEnvironment::SUNAT_PRODUCTION, GreEnvironment::normalize('PRODUCTION'));
        self::assertSame(GreEnvironment::LOCAL_MOCK, GreEnvironment::normalize('local_mock'));
    }

    public function testSandboxAndProductionDoNotShareEndpoints(): void
    {
        $sandbox = GreEnvironment::endpoints('NUBEFACT_SANDBOX');
        $production = GreEnvironment::endpoints('SUNAT_PRODUCTION');

        self::assertSame('https://gre-test.nubefact.com/v1', $sandbox['auth']);
        self::assertSame('https://gre-test.nubefact.com/v1', $sandbox['cpe']);
        self::assertSame('https://api-seguridad.sunat.gob.pe/v1', $production['auth']);
        self::assertSame('https://api-cpe.sunat.gob.pe/v1', $production['cpe']);
        self::assertNotSame($sandbox['cpe'], $production['cpe']);
    }

    public function testLocalMockDoesNotFallbackToNetworkEndpoint(): void
    {
        $endpoints = GreEnvironment::endpoints('LOCAL_MOCK');

        self::assertSame('local-mock', $endpoints['auth']);
        self::assertSame('local-mock', $endpoints['cpe']);
    }

    public function testUnknownEnvironmentFailsClosed(): void
    {
        $this->expectException(\InvalidArgumentException::class);
        GreEnvironment::normalize('sandbox-accidental');
    }
}
