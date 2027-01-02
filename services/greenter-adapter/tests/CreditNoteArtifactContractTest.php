<?php

declare(strict_types=1);

use Greenter\Model\Response\CdrResponse;
use Greenter\Model\Response\StatusCdrResult;
use Librefact\GreenterAdapter\Certificate\CertificateImporter;
use Librefact\GreenterAdapter\Certificate\CertificateStore;
use Librefact\GreenterAdapter\Certificate\SigningMaterialResolver;
use Librefact\GreenterAdapter\Http\EmitDocumentEndpoint;
use Librefact\GreenterAdapter\Sunat\SunatDocumentConsultant;
use PHPUnit\Framework\TestCase;

require_once __DIR__ . '/CertificateTestFactory.php';

final class CreditNoteArtifactContractTest extends TestCase
{
    private string $root = '';
    private ?string $previousEnv = null;

    protected function setUp(): void
    {
        $this->root = CertificateTestFactory::temporaryStoreRoot();
        $fixture = CertificateTestFactory::make('clave');
        $imported = (new CertificateImporter())->import($fixture['p12'], 'clave');
        (new CertificateStore($this->root))->store('20123456789', $imported['certificate_pem'], [
            'sol_user' => 'MODDATOS',
            'sol_password' => 'moddatos',
        ]);

        $this->previousEnv = getenv('LIBREFACT_SUNAT_ENV') !== false ? (string) getenv('LIBREFACT_SUNAT_ENV') : null;
        putenv('LIBREFACT_SUNAT_ENV=beta');
    }

    protected function tearDown(): void
    {
        CertificateTestFactory::removeDirectory($this->root);
        if ($this->previousEnv === null) {
            putenv('LIBREFACT_SUNAT_ENV');
        } else {
            putenv('LIBREFACT_SUNAT_ENV=' . $this->previousEnv);
        }
    }

    public function testAcceptedPipelineReturnsSignedXmlBase64(): void
    {
        $sender = new RecordingDocumentSender(RecordedDocumentResult::accepted());
        $endpoint = $this->endpoint($sender);

        $response = $endpoint->handle('POST', '/documents/emit', $this->creditNotePayload());

        self::assertSame(200, $response['status_code']);
        self::assertSame('accepted', $response['body']['status']);
        self::assertArrayHasKey('xml_base64', $response['body']);
        $xml = base64_decode($response['body']['xml_base64'], true);
        self::assertNotFalse($xml);
        self::assertStringContainsString('<CreditNote', $xml);
        self::assertSame(hash('sha256', $xml), $response['body']['xml_signed_hash']);
        self::assertSame(1, $sender->calls);
    }

    public function testRejectedPipelineAlsoReturnsSignedXmlBase64(): void
    {
        $sender = new RecordingDocumentSender(RecordedDocumentResult::rejected());
        $endpoint = $this->endpoint($sender);

        $response = $endpoint->handle('POST', '/documents/emit', $this->creditNotePayload());

        self::assertSame(200, $response['status_code']);
        self::assertSame('rejected', $response['body']['status']);
        self::assertNotFalse(base64_decode($response['body']['xml_base64'], true));
        self::assertSame(1, $sender->calls);
    }

    public function testSignOnlyBuildsDeterministicXmlWithoutCallingSender(): void
    {
        $sender = new RecordingDocumentSender(RecordedDocumentResult::accepted());
        $endpoint = $this->endpoint($sender);
        $payload = $this->creditNotePayload();

        $first = $endpoint->handle('POST', '/documents/sign', $payload);
        $second = $endpoint->handle('POST', '/documents/sign', $payload);

        self::assertSame(200, $first['status_code']);
        self::assertSame('signed', $first['body']['status']);
        self::assertNotFalse(base64_decode($first['body']['xml_base64'], true));
        self::assertSame($first['body']['xml_signed_hash'], $second['body']['xml_signed_hash']);
        self::assertSame($first['body']['xml_base64'], $second['body']['xml_base64']);
        self::assertSame(0, $sender->calls);
    }

    public function testStatusConsultationUsesConsultServiceAndNeverSender(): void
    {
        $sender = new RecordingDocumentSender(RecordedDocumentResult::accepted());
        $service = new RecordingConsultService();
        $endpoint = new EmitDocumentEndpoint(
            new SigningMaterialResolver(new CertificateStore($this->root)),
            $sender,
            new SunatDocumentConsultant($service)
        );

        $response = $endpoint->handle('POST', '/documents/status', $this->creditNotePayload());

        self::assertSame(200, $response['status_code']);
        self::assertSame('accepted', $response['body']['status']);
        self::assertSame('0', $response['body']['cdr_code']);
        self::assertSame(1, $service->statusCdrCalls);
        self::assertSame(0, $sender->calls);
    }

    private function endpoint(object $sender): EmitDocumentEndpoint
    {
        return new EmitDocumentEndpoint(
            new SigningMaterialResolver(new CertificateStore($this->root)),
            $sender
        );
    }

    /**
     * @return array<string, mixed>
     */
    private function creditNotePayload(): array
    {
        $payload = json_decode(
            file_get_contents(__DIR__ . '/fixtures/emit_invoice_minimal.json'),
            true,
            512,
            JSON_THROW_ON_ERROR
        );
        $payload['document']['type'] = 'credit_note';
        $payload['document']['serie'] = 'FC01';
        $payload['reference'] = [
            'document_type' => '01',
            'serie' => 'F001',
            'number' => 1,
            'reason_code' => '01',
            'reason' => 'ANULACION DE LA OPERACION',
        ];
        $payload['auto_execute'] = true;

        return $payload;
    }
}

final class RecordingDocumentSender
{
    /** @var int */
    public $calls = 0;

    /** @var object */
    private $result;

    public function __construct(object $result)
    {
        $this->result = $result;
    }

    public function sendSignedInvoice(string $filename, string $signedXml, object $credentials): object
    {
        $this->calls++;

        return $this->result;
    }
}

final class RecordedDocumentResult
{
    /** @var bool */
    private $success;
    /** @var string|null */
    private $cdrCode;
    /** @var string|null */
    private $cdrDescription;
    /** @var string[] */
    private $notes;
    /** @var string|null */
    private $cdrZip;
    /** @var string|null */
    private $errorCode;
    /** @var string|null */
    private $errorMessage;

    private function __construct(bool $success, ?string $cdrCode, ?string $cdrDescription, array $notes, ?string $cdrZip, ?string $errorCode, ?string $errorMessage)
    {
        $this->success = $success;
        $this->cdrCode = $cdrCode;
        $this->cdrDescription = $cdrDescription;
        $this->notes = $notes;
        $this->cdrZip = $cdrZip;
        $this->errorCode = $errorCode;
        $this->errorMessage = $errorMessage;
    }

    public static function accepted(): self
    {
        return new self(true, '0', 'La nota ha sido aceptada', ['4092 - Observacion de prueba'], 'fake-cdr-zip', null, null);
    }

    public static function rejected(): self
    {
        return new self(false, null, null, [], null, '1033', 'Rechazado por SUNAT');
    }

    public function success(): bool { return $this->success; }
    public function isAccepted(): bool { return $this->success && $this->cdrCode === '0'; }
    public function cdrCode(): ?string { return $this->cdrCode; }
    public function cdrDescription(): ?string { return $this->cdrDescription; }
    public function cdrNotes(): array { return $this->notes; }
    public function cdrZip(): ?string { return $this->cdrZip; }
    public function errorCode(): ?string { return $this->errorCode; }
    public function errorMessage(): ?string { return $this->errorMessage; }
}

final class RecordingConsultService
{
    /** @var int */
    public $statusCdrCalls = 0;

    /** @var int */
    public $statusCalls = 0;

    public function getStatusCdr(string $ruc, string $tipo, string $serie, int $numero): StatusCdrResult
    {
        $this->statusCdrCalls++;

        return (new StatusCdrResult())
            ->setSuccess(true)
            ->setCode('0')
            ->setMessage('ACEPTADO')
            ->setCdrResponse(
                (new CdrResponse())
                    ->setCode('0')
                    ->setDescription('La nota ha sido aceptada')
                    ->setNotes(['4092 - Observacion de prueba'])
            )
            ->setCdrZip('fake-cdr-zip');
    }

    public function getStatus(string $ruc, string $tipo, string $serie, int $numero): StatusCdrResult
    {
        $this->statusCalls++;

        return $this->getStatusCdr($ruc, $tipo, $serie, $numero);
    }
}
