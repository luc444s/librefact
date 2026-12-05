<?php declare(strict_types=1);

use Librefact\GreenterAdapter\Http\EmitDocumentEndpoint;
use PHPUnit\Framework\TestCase;

final class EmitDocumentEnvironmentGuardTest extends TestCase
{
    private $previousEnvironment;
    private $previousAllowProduction;

    protected function setUp(): void
    {
        $this->previousEnvironment = getenv('LIBREFACT_SUNAT_ENV');
        $this->previousAllowProduction = getenv('LIBREFACT_ALLOW_PRODUCTION');
    }

    protected function tearDown(): void
    {
        $this->restore('LIBREFACT_SUNAT_ENV', $this->previousEnvironment);
        $this->restore('LIBREFACT_ALLOW_PRODUCTION', $this->previousAllowProduction);
    }

    public function testProductionRequiresAnExplicitAllowFlag(): void
    {
        putenv('LIBREFACT_SUNAT_ENV=production');
        putenv('LIBREFACT_ALLOW_PRODUCTION');

        $payload = json_decode(
            file_get_contents(__DIR__ . '/fixtures/emit_invoice_minimal.json'),
            true,
            512,
            JSON_THROW_ON_ERROR
        );
        $payload['auto_execute'] = true;

        $response = (new EmitDocumentEndpoint())->handle('POST', '/documents/emit', $payload);

        self::assertSame(403, $response['status_code']);
        self::assertSame('PRODUCTION_NOT_ALLOWED', $response['body']['errors'][0]['code']);
    }

    public function testMissingEnvironmentIsRejectedInsteadOfDefaultingToBeta(): void
    {
        putenv('LIBREFACT_SUNAT_ENV');

        $payload = json_decode(
            file_get_contents(__DIR__ . '/fixtures/emit_invoice_minimal.json'),
            true,
            512,
            JSON_THROW_ON_ERROR
        );
        $payload['auto_execute'] = true;

        $response = (new EmitDocumentEndpoint())->handle('POST', '/documents/emit', $payload);

        self::assertSame(400, $response['status_code']);
        self::assertSame('ENV_INVALID', $response['body']['errors'][0]['code']);
    }

    private function restore(string $name, $previous): void
    {
        if ($previous === false) {
            putenv($name);
        } else {
            putenv($name . '=' . $previous);
        }
    }
}
