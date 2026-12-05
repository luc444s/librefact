<?php

declare(strict_types=1);

namespace Librefact\GreenterAdapter\Http;

use Greenter\Ws\Services\SunatEndpoints;
use Librefact\GreenterAdapter\Certificate\SigningMaterialResolver;
use Librefact\GreenterAdapter\CreditNote\CreditNoteXmlGenerator;
use Librefact\GreenterAdapter\DebitNote\DebitNoteXmlGenerator;
use Librefact\GreenterAdapter\Mapping\EmitDocumentRequestMapper;
use Librefact\GreenterAdapter\Sunat\SunatDocumentConsultant;
use Librefact\GreenterAdapter\Sunat\SunatInvoiceSender;
use Librefact\GreenterAdapter\Sunat\SunatSubmissionCredentials;
use Librefact\GreenterAdapter\Support\EnvFileLoader;
use Librefact\GreenterAdapter\Support\SunatEnvironment;
use Librefact\GreenterAdapter\Validation\EmitDocumentPayloadValidator;
use Librefact\GreenterAdapter\Xml\EmitDocumentXmlGenerator;
use Librefact\GreenterAdapter\Xml\EmitDocumentXmlSigner;

final class EmitDocumentEndpoint
{
    /** @var SigningMaterialResolver|null */
    private $resolver;

    /** @var SunatInvoiceSender|object|null */
    private $sender;

    /** @var SunatDocumentConsultant|object|null */
    private $consultant;

    public function __construct(
        ?SigningMaterialResolver $resolver = null,
        ?object $sender = null,
        ?object $consultant = null
    ) {
        $this->resolver = $resolver;
        $this->sender = $sender;
        $this->consultant = $consultant;
    }

    /**
     * @return array{certificate_pem:string, sol_user:string, sol_password:string, source:string}
     */
    public function resolveSigningMaterial(string $ruc): array
    {
        return $this->resolver()->resolve($ruc);
    }

    private function resolver(): SigningMaterialResolver
    {
        if ($this->resolver === null) {
            $this->resolver = new SigningMaterialResolver();
        }

        return $this->resolver;
    }

    /**
     * @param array<string, mixed> $payload
     * @return array{status_code:int, body:array<string, mixed>}
     */
    public function handle(string $method, string $path, array $payload): array
    {
        if ($method !== 'POST') {
            return $this->notFound();
        }

        if ($path === '/documents/emit') {
            return $this->handleEmit($payload);
        }

        if ($path === '/documents/sign') {
            return $this->handleSign($payload);
        }

        if ($path === '/documents/send-signed') {
            return $this->handleSendSigned($payload);
        }

        if ($path === '/documents/status') {
            return $this->handleStatus($payload);
        }

        return $this->notFound();
    }

    /**
     * @param array<string, mixed> $payload
     * @return array{status_code:int, body:array<string, mixed>}
     */
    private function handleEmit(array $payload): array
    {
        $errors = (new EmitDocumentPayloadValidator())->validate($payload);
        if ($errors !== []) {
            return [
                'status_code' => 400,
                'body' => [
                    'success' => false,
                    'status' => 'invalid_request',
                    'provider' => 'PE_SUNAT_GREENTER',
                    'errors' => $errors,
                ],
            ];
        }

        $document = $payload['document'];
        if (empty($payload['auto_execute'])) {
            return [
                'status_code' => 202,
                'body' => [
                    'success' => true,
                    'status' => 'received',
                    'provider' => 'PE_SUNAT_GREENTER',
                    'document' => [
                        'type' => $document['type'] ?? null,
                        'serie' => $document['serie'] ?? null,
                        'number' => $document['number'] ?? null,
                    ],
                    'xml' => null,
                    'cdr' => null,
                    'sunat_code' => null,
                    'sunat_description' => null,
                    'errors' => [],
                ],
            ];
        }

        return $this->executeFullPipeline($payload, $document);
    }

    /**
     * Build and sign a document without contacting SUNAT.
     *
     * @param array<string, mixed> $payload
     * @return array{status_code:int, body:array<string, mixed>}
     */
    private function handleSign(array $payload): array
    {
        $errors = (new EmitDocumentPayloadValidator())->validate($payload);
        if ($errors !== []) {
            return [
                'status_code' => 400,
                'body' => [
                    'success' => false,
                    'status' => 'invalid_request',
                    'provider' => 'PE_SUNAT_GREENTER',
                    'errors' => $errors,
                ],
            ];
        }

        $document = $payload['document'];

        try {
            $signed = $this->signPayload($payload);
        } catch (\Throwable $e) {
            return [
                'status_code' => 500,
                'body' => [
                    'success' => false,
                    'status' => 'error',
                    'provider' => 'PE_SUNAT_GREENTER',
                    'document' => $this->documentIdentity($document),
                    'errors' => [['code' => 'SIGN_ERROR', 'message' => $e->getMessage()]],
                ],
            ];
        }

        return [
            'status_code' => 200,
            'body' => [
                'success' => true,
                'status' => 'signed',
                'provider' => 'PE_SUNAT_GREENTER',
                'document' => $this->documentIdentity($document),
                'xml_filename' => $this->xmlFilename($payload, $document),
                'xml_signed_hash' => $signed['hash'],
                'xml_base64' => base64_encode($signed['xml']),
                'cdr_zip_base64' => null,
                'cdr_code' => null,
                'cdr_description' => null,
                'cdr_notes' => [],
                'sunat_code' => null,
                'sunat_description' => null,
                'errors' => [],
            ],
        ];
    }

    /** @param array<string, mixed> $payload */
    private function handleSendSigned(array $payload): array
    {
        $errors = (new EmitDocumentPayloadValidator())->validate($payload);
        if ($errors !== []) {
            return ['status_code' => 400, 'body' => ['success' => false, 'status' => 'invalid_request', 'provider' => 'PE_SUNAT_GREENTER', 'errors' => $errors]];
        }
        $encoded = $payload['xml_base64'] ?? null;
        $claimedHash = strtolower((string) ($payload['xml_signed_hash'] ?? ''));
        $xml = is_string($encoded) ? base64_decode($encoded, true) : false;
        if ($xml === false || $xml === '' || !hash_equals(hash('sha256', $xml), $claimedHash)) {
            return $this->invalidSignedXml('XML_HASH_INVALID', 'El hash SHA-256 no coincide con los bytes recibidos.');
        }
        try {
            $this->validateSignedXml($xml, $payload);
        } catch (\Throwable $e) {
            return $this->invalidSignedXml('XML_SIGNATURE_OR_IDENTITY_INVALID', $e->getMessage());
        }
        $envError = $this->environmentError();
        if ($envError !== null) {
            return $envError;
        }
        $document = $payload['document'];
        $ruc = (string) $payload['issuer']['ruc'];
        try {
            $material = $this->resolveSigningMaterial($ruc);
            $credentials = new SunatSubmissionCredentials($ruc, $material['sol_user'], $material['sol_password'], $this->submissionEndpoint());
            $result = $this->sender()->sendSignedInvoice($this->submissionFilename($payload, $document), $xml, $credentials);
        } catch (\Throwable $e) {
            return ['status_code' => 500, 'body' => ['success' => false, 'status' => 'error', 'provider' => 'PE_SUNAT_GREENTER', 'document' => $this->documentIdentity($document), 'errors' => [['code' => 'SEND_ERROR', 'message' => $e->getMessage()]]]];
        }
        $responseErrors = $result->errorCode() === null ? [] : [['code' => $result->errorCode(), 'message' => $result->errorMessage() ?? '']];
        return ['status_code' => 200, 'body' => [
            'success' => $result->success(), 'status' => $result->success() ? 'accepted' : 'rejected',
            'provider' => 'PE_SUNAT_GREENTER', 'document' => $this->documentIdentity($document),
            'xml_filename' => $this->xmlFilename($payload, $document), 'xml_signed_hash' => $claimedHash,
            'cdr_zip_base64' => $result->cdrZip() !== null ? base64_encode($result->cdrZip()) : null,
            'cdr_code' => $result->cdrCode(), 'cdr_description' => $result->cdrDescription(), 'cdr_notes' => $result->cdrNotes(),
            'sunat_code' => $result->errorCode(), 'sunat_description' => $result->errorMessage(), 'errors' => $responseErrors,
        ]];
    }

    /** @param array<string, mixed> $payload */
    private function validateSignedXml(string $xml, array $payload): void
    {
        $dom = new \DOMDocument();
        $previous = libxml_use_internal_errors(true);
        $loaded = $dom->loadXML($xml, LIBXML_NONET);
        libxml_use_internal_errors($previous);
        if (!$loaded) {
            throw new \RuntimeException('XML firmado malformado.');
        }
        $xpath = new \DOMXPath($dom);
        $xpath->registerNamespace('ds', 'http://www.w3.org/2000/09/xmldsig#');
        $signature = $xpath->query('//ds:Signature')->item(0);
        if (!$signature instanceof \DOMElement || !(new \Greenter\XMLSecLibs\Sunat\SignedXml())->verifyXml($xml)) {
            throw new \RuntimeException('Firma criptográfica inválida.');
        }
        $document = $payload['document'];
        $expectedId = (string) $document['serie'] . '-' . (string) $document['number'];
        $id = $xpath->evaluate('string(/*[local-name()="Invoice"]/*[local-name()="ID"])');
        $type = $xpath->evaluate('string(/*[local-name()="Invoice"]/*[local-name()="InvoiceTypeCode"])');
        $issuer = $xpath->evaluate('string(//*[local-name()="AccountingSupplierParty"]//*[local-name()="PartyIdentification"]/*[local-name()="ID"][1])');
        if ($issuer === '') {
            $issuer = $xpath->evaluate('string(//*[local-name()="AccountingSupplierParty"]//*[local-name()="CompanyID"][1])');
        }
        if ($id !== $expectedId || $type !== $this->documentTypeCode((string) $document['type']) || $issuer !== (string) $payload['issuer']['ruc']) {
            throw new \RuntimeException('Identidad fiscal del XML no coincide con el payload.');
        }
    }

    /** @return array{status_code:int, body:array<string,mixed>} */
    private function invalidSignedXml(string $code, string $message): array
    {
        return ['status_code' => 400, 'body' => ['success' => false, 'status' => 'invalid_request', 'provider' => 'PE_SUNAT_GREENTER', 'errors' => [['code' => $code, 'message' => $message]]]];
    }

    /**
     * Consult the SUNAT status of an already issued document without sending it.
     *
     * @param array<string, mixed> $payload
     * @return array{status_code:int, body:array<string, mixed>}
     */
    private function handleStatus(array $payload): array
    {
        $errors = (new EmitDocumentPayloadValidator())->validate($payload);
        if ($errors !== []) {
            return [
                'status_code' => 400,
                'body' => [
                    'success' => false,
                    'status' => 'invalid_request',
                    'provider' => 'PE_SUNAT_GREENTER',
                    'errors' => $errors,
                ],
            ];
        }

        $envError = $this->environmentError();
        if ($envError !== null) {
            return $envError;
        }

        $document = $payload['document'];
        $ruc = (string) ($payload['issuer']['ruc'] ?? '');
        $material = $this->resolveSigningMaterial($ruc);

        if (trim((string) $material['sol_user']) === '' || trim((string) $material['sol_password']) === '') {
            return [
                'status_code' => 500,
                'body' => [
                    'success' => false,
                    'status' => 'error',
                    'provider' => 'PE_SUNAT_GREENTER',
                    'document' => $this->documentIdentity($document),
                    'errors' => [['code' => 'NO_CREDENTIALS', 'message' => 'Credenciales SOL no encontradas.']],
                ],
            ];
        }

        try {
            $credentials = new SunatSubmissionCredentials($ruc, $material['sol_user'], $material['sol_password'], $this->submissionEndpoint());
            $result = $this->consultant()->consult(
                $ruc,
                $this->documentTypeCode((string) ($document['type'] ?? '')),
                (string) ($document['serie'] ?? ''),
                (int) ($document['number'] ?? 0),
                $credentials
            );
        } catch (\Throwable $e) {
            return [
                'status_code' => 200,
                'body' => [
                    'success' => false,
                    'status' => 'unknown',
                    'provider' => 'PE_SUNAT_GREENTER',
                    'document' => $this->documentIdentity($document),
                    'cdr_code' => null,
                    'cdr_description' => null,
                    'cdr_notes' => [],
                    'sunat_code' => null,
                    'sunat_description' => null,
                    'errors' => [['code' => 'CONSULT_ERROR', 'message' => $e->getMessage()]],
                ],
            ];
        }

        $errors = [];
        if ($result->errorCode() !== null) {
            $errors[] = ['code' => $result->errorCode(), 'message' => $result->errorMessage() ?? ''];
        }

        return [
            'status_code' => 200,
            'body' => [
                'success' => $result->success(),
                'status' => $result->status(),
                'provider' => 'PE_SUNAT_GREENTER',
                'document' => $this->documentIdentity($document),
                'xml_filename' => $this->xmlFilename($payload, $document),
                'xml_signed_hash' => null,
                'cdr_zip_base64' => $result->cdrZip() !== null ? base64_encode($result->cdrZip()) : null,
                'cdr_code' => $result->cdrCode(),
                'cdr_description' => $result->cdrDescription(),
                'cdr_notes' => $result->cdrNotes(),
                'sunat_code' => $result->errorCode(),
                'sunat_description' => $result->errorMessage(),
                'errors' => $errors,
            ],
        ];
    }

    /**
     * @param array<string, mixed> $payload
     * @param array<string, mixed> $document
     * @return array{status_code:int, body:array<string, mixed>}
     */
    private function executeFullPipeline(array $payload, array $document): array
    {
        $envError = $this->environmentError();
        if ($envError !== null) {
            return $envError;
        }

        try {
            $signed = $this->signPayload($payload);

            $ruc = (string) ($payload['issuer']['ruc'] ?? '');
            $material = $this->resolveSigningMaterial($ruc);

            $credentials = new SunatSubmissionCredentials($ruc, $material['sol_user'], $material['sol_password'], $this->submissionEndpoint());
            $result = $this->sender()->sendSignedInvoice(
                $this->submissionFilename($payload, $document),
                $signed['xml'],
                $credentials
            );

            $xmlFilename = $this->xmlFilename($payload, $document);
            $xmlBase64 = base64_encode($signed['xml']);

            if ($result->success()) {
                return [
                    'status_code' => 200,
                    'body' => [
                        'success' => true,
                        'status' => 'accepted',
                        'provider' => 'PE_SUNAT_GREENTER',
                        'document' => $this->documentIdentity($document),
                        'xml_filename' => $xmlFilename,
                        'xml_signed_hash' => $signed['hash'],
                        'xml_base64' => $xmlBase64,
                        'cdr_zip_base64' => $result->cdrZip() !== null ? base64_encode($result->cdrZip()) : null,
                        'cdr_code' => $result->cdrCode(),
                        'cdr_description' => $result->cdrDescription(),
                        'cdr_notes' => $result->cdrNotes(),
                        'sunat_code' => null,
                        'sunat_description' => null,
                        'errors' => [],
                    ],
                ];
            }

            $errors = [];
            if ($result->errorCode() !== null) {
                $errors[] = ['code' => $result->errorCode(), 'message' => $result->errorMessage() ?? ''];
            }

            return [
                'status_code' => 200,
                'body' => [
                    'success' => false,
                    'status' => 'rejected',
                    'provider' => 'PE_SUNAT_GREENTER',
                    'document' => $this->documentIdentity($document),
                    'xml_filename' => $xmlFilename,
                    'xml_signed_hash' => $signed['hash'],
                    'xml_base64' => $xmlBase64,
                    'cdr_zip_base64' => $result->cdrZip() !== null ? base64_encode($result->cdrZip()) : null,
                    'cdr_code' => $result->cdrCode(),
                    'cdr_description' => $result->cdrDescription(),
                    'cdr_notes' => $result->cdrNotes(),
                    'sunat_code' => $result->errorCode(),
                    'sunat_description' => $result->errorMessage(),
                    'errors' => $errors,
                ],
            ];
        } catch (\Throwable $e) {
            return [
                'status_code' => 500,
                'body' => [
                    'success' => false,
                    'status' => 'error',
                    'provider' => 'PE_SUNAT_GREENTER',
                    'document' => $this->documentIdentity($document),
                    'errors' => [['code' => 'PIPELINE_ERROR', 'message' => $e->getMessage()]],
                ],
            ];
        }
    }

    /**
     * @param array<string, mixed> $payload
     * @return array{xml:string, hash:string}
     */
    private function signPayload(array $payload): array
    {
        $document = $payload['document'];
        $request = (new EmitDocumentRequestMapper())->fromPayload($payload);

        if (($document['type'] ?? '') === 'credit_note') {
            $unsignedXml = (new CreditNoteXmlGenerator())->generate($request, (array) ($payload['reference'] ?? []));
        } elseif (($document['type'] ?? '') === 'debit_note') {
            $unsignedXml = (new DebitNoteXmlGenerator())->generate($request, (array) ($payload['reference'] ?? []));
        } else {
            $unsignedXml = (new EmitDocumentXmlGenerator())->generate($request);
        }

        $ruc = (string) ($payload['issuer']['ruc'] ?? '');
        $material = $this->resolveSigningMaterial($ruc);
        if ($material['certificate_pem'] === '') {
            throw new \RuntimeException('Certificado de firma no encontrado.');
        }

        $signedXml = (new EmitDocumentXmlSigner())->sign($unsignedXml, $material['certificate_pem']);

        return ['xml' => $signedXml, 'hash' => hash('sha256', $signedXml)];
    }

    /**
     * @return array{status_code:int, body:array<string, mixed>}|null
     */
    private function environmentError(): ?array
    {
        $envFile = getenv('LIBREFACT_SUNAT_ENV_FILE') ?: '/app/.env.sunat';
        EnvFileLoader::load($envFile);

        $env = SunatEnvironment::value();
        if ($env === null) {
            return [
                'status_code' => 400,
                'body' => [
                    'success' => false,
                    'status' => 'error',
                    'provider' => 'PE_SUNAT_GREENTER',
                    'errors' => [[
                        'code' => 'ENV_INVALID',
                        'message' => 'LIBREFACT_SUNAT_ENV debe estar definido como beta o production.',
                    ]],
                ],
            ];
        }
        if ($env === 'production' && getenv('LIBREFACT_ALLOW_PRODUCTION') !== '1') {
            return [
                'status_code' => 403,
                'body' => [
                    'success' => false,
                    'status' => 'error',
                    'provider' => 'PE_SUNAT_GREENTER',
                    'errors' => [[
                        'code' => 'PRODUCTION_NOT_ALLOWED',
                        'message' => 'Producción requiere LIBREFACT_ALLOW_PRODUCTION=1 explícito.',
                    ]],
                ],
            ];
        }

        $endpoint = (string) (getenv('LIBREFACT_SUNAT_ENDPOINT') ?: '');
        if ($env === 'production' && stripos($endpoint, 'beta') !== false) {
            return [
                'status_code' => 403,
                'body' => [
                    'success' => false,
                    'status' => 'error',
                    'provider' => 'PE_SUNAT_GREENTER',
                    'errors' => [[
                        'code' => 'ENDPOINT_ENVIRONMENT_MISMATCH',
                        'message' => 'El endpoint configurado es beta y el entorno es producción.',
                    ]],
                ],
            ];
        }
        if ($env === 'beta' && $endpoint !== '' && stripos($endpoint, 'e-factura.sunat.gob.pe') !== false) {
            return [
                'status_code' => 403,
                'body' => [
                    'success' => false,
                    'status' => 'error',
                    'provider' => 'PE_SUNAT_GREENTER',
                    'errors' => [[
                        'code' => 'ENDPOINT_ENVIRONMENT_MISMATCH',
                        'message' => 'El endpoint configurado es producción y el entorno es beta.',
                    ]],
                ],
            ];
        }

        return null;
    }

    private function submissionEndpoint(): string
    {
        $configured = getenv('LIBREFACT_SUNAT_ENDPOINT');
        if (is_string($configured) && $configured !== '') {
            return $configured;
        }

        $environment = SunatEnvironment::required();

        return $environment === 'production'
            ? SunatEndpoints::FE_PRODUCCION
            : SunatEndpoints::FE_BETA;
    }

    private function sender(): object
    {
        if ($this->sender === null) {
            $this->sender = new SunatInvoiceSender();
        }

        return $this->sender;
    }

    private function consultant(): object
    {
        if ($this->consultant === null) {
            $this->consultant = new SunatDocumentConsultant();
        }

        return $this->consultant;
    }

    /**
     * @param array<string, mixed> $document
     * @return array{type:mixed, serie:mixed, number:mixed}
     */
    private function documentIdentity(array $document): array
    {
        return [
            'type' => $document['type'] ?? null,
            'serie' => $document['serie'] ?? null,
            'number' => $document['number'] ?? null,
        ];
    }

    /**
     * @param array<string, mixed> $payload
     * @param array<string, mixed> $document
     */
    private function xmlFilename(array $payload, array $document): string
    {
        return (string) ($payload['issuer']['ruc'] ?? '') . '-' . $this->documentTypeCode((string) ($document['type'] ?? ''))
            . '-' . ($document['serie'] ?? '') . '-' . ($document['number'] ?? '');
    }

    /**
     * @param array<string, mixed> $payload
     * @param array<string, mixed> $document
     */
    private function submissionFilename(array $payload, array $document): string
    {
        return (string) ($payload['issuer']['ruc'] ?? '') . '-' . $this->documentTypeCode((string) ($document['type'] ?? ''))
            . '-' . ($document['serie'] ?? '') . '-' . ($document['number'] ?? '');
    }

    private function documentTypeCode(string $type): string
    {
        if ($type === 'invoice') {
            return '01';
        }

        if ($type === 'credit_note') {
            return '07';
        }

        if ($type === 'debit_note') {
            return '08';
        }

        return '03';
    }

    /**
     * @return array{status_code:int, body:array<string, mixed>}
     */
    private function notFound(): array
    {
        return [
            'status_code' => 404,
            'body' => [
                'success' => false,
                'status' => 'not_found',
                'errors' => ['Endpoint not found.'],
            ],
        ];
    }
}
