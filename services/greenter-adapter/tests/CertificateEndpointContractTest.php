<?php

declare(strict_types=1);

use Librefact\GreenterAdapter\Certificate\CertificateStore;
use Librefact\GreenterAdapter\Http\CertificateEndpoint;
use PHPUnit\Framework\TestCase;

require_once __DIR__ . '/CertificateTestFactory.php';

final class CertificateEndpointContractTest extends TestCase
{
    private string $root = '';

    protected function setUp(): void
    {
        $this->root = CertificateTestFactory::temporaryStoreRoot();
    }

    protected function tearDown(): void
    {
        CertificateTestFactory::removeDirectory($this->root);
    }

    public function testImportGetDeleteLifecycleReturnsMetadataWithoutSecrets(): void
    {
        $fixture = CertificateTestFactory::make('clave');
        $endpoint = $this->endpoint();

        $import = $endpoint->handle('POST', '/certificates/import', [
            'p12_base64' => base64_encode($fixture['p12']),
            'password' => 'clave',
            'ruc' => '20123456789',
            'sol_user' => 'MODDATOS',
            'sol_password' => 'moddatos',
        ]);

        self::assertSame(200, $import['status_code']);
        self::assertSame('20123456789', $import['body']['ruc']);
        self::assertSame($fixture['fingerprint_sha256'], $import['body']['fingerprint_sha256']);
        self::assertSame('MODDATOS', $import['body']['sol_user']);
        foreach (['sol_password', 'password', 'p12_base64', 'certificate_pem'] as $secretKey) {
            self::assertArrayNotHasKey($secretKey, $import['body']);
        }

        $show = $endpoint->handle('GET', '/certificates/20123456789', []);
        self::assertSame(200, $show['status_code']);
        self::assertSame($fixture['fingerprint_sha256'], $show['body']['fingerprint_sha256']);
        self::assertArrayNotHasKey('sol_password', $show['body']);
        self::assertArrayNotHasKey('certificate_pem', $show['body']);

        $delete = $endpoint->handle('DELETE', '/certificates/20123456789', []);
        self::assertSame(204, $delete['status_code']);
        self::assertNull($delete['body']);
        self::assertSame(204, $endpoint->handle('DELETE', '/certificates/20123456789', [])['status_code']);
        self::assertSame(404, $endpoint->handle('GET', '/certificates/20123456789', [])['status_code']);
    }

    public function testWrongPasswordIsRejectedAndKeepsPreviousFingerprint(): void
    {
        $fixture = CertificateTestFactory::make('clave');
        $endpoint = $this->endpoint();
        $payload = [
            'p12_base64' => base64_encode($fixture['p12']),
            'password' => 'clave',
            'ruc' => '20123456789',
            'sol_user' => 'MODDATOS',
            'sol_password' => 'moddatos',
        ];
        self::assertSame(200, $endpoint->handle('POST', '/certificates/import', $payload)['status_code']);

        $payload['password'] = 'incorrecta';
        $rejected = $endpoint->handle('POST', '/certificates/import', $payload);
        self::assertSame(400, $rejected['status_code']);
        self::assertSame('INVALID_P12', $rejected['body']['errors'][0]['code']);
        self::assertStringNotContainsString('clave', json_encode($rejected['body']));

        $show = $endpoint->handle('GET', '/certificates/20123456789', []);
        self::assertSame($fixture['fingerprint_sha256'], $show['body']['fingerprint_sha256']);
    }

    public function testInvalidInputsReturn400(): void
    {
        $endpoint = $this->endpoint();

        self::assertSame(400, $endpoint->handle('POST', '/certificates/import', [])['status_code']);
        self::assertSame(400, $endpoint->handle('POST', '/certificates/import', [
            'p12_base64' => '%%%',
            'password' => 'x',
            'ruc' => '20123456789',
            'sol_user' => 'MODDATOS',
            'sol_password' => 'moddatos',
        ])['status_code']);
        self::assertSame(400, $endpoint->handle('POST', '/certificates/import', [
            'p12_base64' => base64_encode('not-a-p12'),
            'password' => 'x',
            'ruc' => '123',
            'sol_user' => 'MODDATOS',
            'sol_password' => 'moddatos',
        ])['status_code']);
    }

    private function endpoint(): CertificateEndpoint
    {
        return new CertificateEndpoint(null, new CertificateStore($this->root));
    }
}
