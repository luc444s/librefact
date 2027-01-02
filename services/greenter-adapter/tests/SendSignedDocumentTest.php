<?php

declare(strict_types=1);

use Librefact\GreenterAdapter\Certificate\CertificateImporter;
use Librefact\GreenterAdapter\Certificate\CertificateStore;
use Librefact\GreenterAdapter\Certificate\SigningMaterialResolver;
use Librefact\GreenterAdapter\Http\EmitDocumentEndpoint;
use PHPUnit\Framework\TestCase;

require_once __DIR__ . '/CertificateTestFactory.php';

final class SendSignedDocumentTest extends TestCase
{
    public function testSendsExactlyThePreviouslySignedBytes(): void
    {
        putenv('LIBREFACT_SUNAT_ENV=beta');
        $root = CertificateTestFactory::temporaryStoreRoot();
        try {
            $fixture = CertificateTestFactory::make('clave');
            $imported = (new CertificateImporter())->import($fixture['p12'], 'clave');
            (new CertificateStore($root))->store('20123456789', $imported['certificate_pem'], ['sol_user' => 'user', 'sol_password' => 'password']);
            $sender = new class {
                public string $xml = '';
                public function sendSignedInvoice(string $filename, string $xml, object $credentials): object
                {
                    $this->xml = $xml;
                    return new class {
                        public function success(): bool { return true; }
                        public function isAccepted(): bool { return true; }
                        public function cdrCode(): ?string { return '0'; }
                        public function cdrDescription(): ?string { return 'Aceptado'; }
                        public function cdrNotes(): array { return []; }
                        public function cdrZip(): ?string { return null; }
                        public function errorCode(): ?string { return null; }
                        public function errorMessage(): ?string { return null; }
                    };
                }
            };
            $endpoint = new EmitDocumentEndpoint(new SigningMaterialResolver(new CertificateStore($root)), $sender);
            $payload = json_decode(file_get_contents(__DIR__ . '/fixtures/emit_invoice_minimal.json'), true, 512, JSON_THROW_ON_ERROR);
            $signed = $endpoint->handle('POST', '/documents/sign', $payload)['body'];
            $response = $endpoint->handle('POST', '/documents/send-signed', array_merge($payload, [
                'xml_base64' => $signed['xml_base64'], 'xml_signed_hash' => $signed['xml_signed_hash'],
            ]));
            self::assertSame(200, $response['status_code'], json_encode($response));
            self::assertSame(base64_decode($signed['xml_base64'], true), $sender->xml);
        } finally {
            CertificateTestFactory::removeDirectory($root);
        }
    }
}
