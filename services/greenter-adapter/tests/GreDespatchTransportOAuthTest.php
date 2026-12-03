<?php

declare(strict_types=1);

use Greenter\Sunat\GRE\Api\CpeApiInterface;
use Greenter\Sunat\GRE\ApiException;
use Greenter\Sunat\GRE\Model\CpeDocument;
use Greenter\Sunat\GRE\Model\CpeResponse;
use Greenter\Sunat\GRE\Model\StatusResponse;
use Librefact\GreenterAdapter\GreAuth\GreAuthException;
use Librefact\GreenterAdapter\Gre\GreDespatchTransport;
use PHPUnit\Framework\TestCase;

require_once __DIR__.'/CertificateTestFactory.php';

final class GreDespatchTransportOAuthTest extends TestCase
{
    private function payload(): array
    {
        return json_decode(
            (string) file_get_contents(__DIR__.'/fixtures/gre_despatch_emit_minimal.json'),
            true,
            512,
            JSON_THROW_ON_ERROR
        );
    }

    private function resolver(string $certificatePem): object
    {
        return new class($certificatePem) {
            private string $pem;
            public function __construct(string $pem) { $this->pem = $pem; }
            public function resolve(string $ruc): array
            {
                return [
                    'certificate_pem' => $this->pem,
                    'sol_user' => 'TEST-SOL-USER',
                    'sol_password' => 'TEST-SOL-PASSWORD',
                    'source' => 'test',
                ];
            }
        };
    }

    private function transport(CpeApiInterface $api): GreDespatchTransport
    {
        $fixture = CertificateTestFactory::make();
        $certificate = $fixture['certificate_pem'].$fixture['private_key_pem'];

        return new GreDespatchTransport(null, null, $this->resolver($certificate), null, $api);
    }

    private function failingApi(int $status, string $message = 'synthetic failure'): CpeApiInterface
    {
        return new class($status, $message) implements CpeApiInterface {
            private int $status;
            private string $message;
            public int $sentCalls = 0;
            public function __construct(int $status, string $message) { $this->status = $status; $this->message = $message; }
            public function enviarCpe(string $filename, CpeDocument $cpe_document): CpeResponse
            {
                $this->sentCalls++;
                throw new ApiException($this->message, $this->status, [], null);
            }
            public function consultarEnvio(string $ticket): StatusResponse
            {
                throw new ApiException($this->message, $this->status, [], null);
            }
        };
    }

    public function testRetries401OnceWithSameArtifacts(): void
    {
        $fixture = CertificateTestFactory::make();
        $certificate = $fixture['certificate_pem'].$fixture['private_key_pem'];
        $capture = new stdClass();
        $capture->attempts = [];
        $provider = new class {
            public int $invalidations = 0;
            public function invalidate(string $tenantId, string $ruc, string $environment): void { $this->invalidations++; }
        };
        $factory = function (string $ruc, string $environment, array $material) use ($capture): CpeApiInterface {
            $attempt = count($capture->attempts) + 1;
            return new class($capture, $attempt) implements CpeApiInterface {
                private object $capture;
                private int $attempt;
                public function __construct(object $capture, int $attempt) { $this->capture = $capture; $this->attempt = $attempt; }
                public function enviarCpe(string $filename, CpeDocument $cpe_document): CpeResponse
                {
                    $this->capture->attempts[] = [
                        'filename' => $filename,
                        'zip' => $cpe_document->getArchivo()->getArcGreZip(),
                        'hash' => $cpe_document->getArchivo()->getHashZip(),
                    ];
                    if ($this->attempt === 1) {
                        throw new ApiException('unauthorized', 401, [], null);
                    }
                    return new CpeResponse(['num_ticket' => 'TICKET-AFTER-REFRESH']);
                }
                public function consultarEnvio(string $ticket): StatusResponse
                {
                    throw new ApiException('unauthorized', 401, [], null);
                }
            };
        };
        $transport = new GreDespatchTransport(
            null,
            null,
            $this->resolver($certificate),
            null,
            null,
            $factory,
            null,
            null,
            $provider
        );

        $result = $transport->emit($this->payload());

        self::assertTrue($result['success']);
        self::assertSame('TICKET-AFTER-REFRESH', $result['ticket']);
        self::assertCount(2, $capture->attempts);
        self::assertSame(1, $provider->invalidations);
        self::assertSame($capture->attempts[0]['filename'], $capture->attempts[1]['filename']);
        self::assertSame($capture->attempts[0]['zip'], $capture->attempts[1]['zip']);
        self::assertSame($capture->attempts[0]['hash'], $capture->attempts[1]['hash']);
        self::assertSame(hash('sha256', base64_decode($capture->attempts[1]['zip'], true)), $result['zip_hash']);

        $serialized = json_encode($result, JSON_THROW_ON_ERROR);
        self::assertStringNotContainsString('TEST-SOL-USER', $serialized);
        self::assertStringNotContainsString('TEST-SOL-PASSWORD', $serialized);
    }

    public function testPersistent401RetriesExactlyOnceAndMapsToInvalidCredentials(): void
    {
        $fixture = CertificateTestFactory::make();
        $certificate = $fixture['certificate_pem'].$fixture['private_key_pem'];
        $calls = 0;
        $factory = function () use (&$calls): CpeApiInterface {
            $calls++;
            return $this->failingApi(401, 'unauthorized');
        };
        $transport = new GreDespatchTransport(null, null, $this->resolver($certificate), null, null, $factory);

        $result = $transport->emit($this->payload());

        self::assertFalse($result['success']);
        self::assertSame('INVALID_GRE_CREDENTIALS', $result['code']);
        self::assertSame('TRANSPORT_ERROR', $result['transport_status']);
        self::assertSame('PENDING', $result['tax_status']);
        self::assertFalse($result['ambiguous']);
        self::assertSame(2, $calls);
    }

    public function testMapsAuthRateLimitBeforeSending(): void
    {
        $fixture = CertificateTestFactory::make();
        $certificate = $fixture['certificate_pem'].$fixture['private_key_pem'];
        $provider = new class {
            public function token(string $tenantId, string $ruc, string $environment): string
            {
                throw new GreAuthException('GRE_AUTH_RATE_LIMITED', 'rate limited');
            }
            public function invalidate(string $tenantId, string $ruc, string $environment): void {}
        };
        $transport = new GreDespatchTransport(
            null,
            null,
            $this->resolver($certificate),
            null,
            null,
            null,
            null,
            null,
            $provider
        );

        $result = $transport->emit($this->payload());

        self::assertFalse($result['success']);
        self::assertSame('GRE_AUTH_RATE_LIMITED', $result['code']);
        self::assertSame('TRANSPORT_ERROR', $result['transport_status']);
        self::assertSame('PENDING', $result['tax_status']);
        self::assertFalse($result['ambiguous']);
        self::assertNotNull($result['xml_base64']);
        self::assertNotNull($result['zip_base64']);
    }

    /**
     * @dataProvider mappedErrors
     */
    public function testMapsHttpAndConnectivityErrors(int $status, string $message, string $code, string $transportStatus, string $taxStatus, bool $ambiguous, bool $timeout): void
    {
        $api = $this->failingApi($status, $message);
        $result = $this->transport($api)->emit($this->payload());

        self::assertFalse($result['success']);
        self::assertSame($code, $result['code']);
        self::assertSame($transportStatus, $result['transport_status']);
        self::assertSame($taxStatus, $result['tax_status']);
        self::assertSame($ambiguous, $result['ambiguous']);
        self::assertSame($timeout, $result['timeout']);
        self::assertSame(1, $api->sentCalls);
        self::assertNotNull($result['xml_base64']);
        self::assertNotNull($result['zip_base64']);
        $serialized = json_encode($result, JSON_THROW_ON_ERROR);
        self::assertStringNotContainsString('TEST-SOL-USER', $serialized);
        self::assertStringNotContainsString('TEST-SOL-PASSWORD', $serialized);
    }

    /**
     * @return array<string, array{0:int,1:string,2:string,3:string,4:string,5:bool,6:bool}>
     */
    public function mappedErrors(): array
    {
        return [
            '400 rejected' => [400, 'bad request', 'SUNAT_REJECTED', 'TRANSPORT_ERROR', 'PENDING', false, false],
            '403 forbidden' => [403, 'forbidden', 'SUNAT_FORBIDDEN', 'TRANSPORT_ERROR', 'PENDING', false, false],
            '429 rate limited' => [429, 'too many requests', 'SUNAT_RATE_LIMITED', 'TRANSPORT_ERROR', 'PENDING', false, false],
            '500 server' => [500, 'server error', 'SUNAT_SERVER_ERROR', 'RECONCILING', 'UNKNOWN', true, false],
            'timeout' => [0, 'cURL error 28: Operation timed out', 'TRANSPORT_TIMEOUT', 'RECONCILING', 'UNKNOWN', true, true],
            'connectivity' => [0, 'Connection refused', 'TRANSPORT_UNAVAILABLE', 'RECONCILING', 'UNKNOWN', true, false],
        ];
    }
}
