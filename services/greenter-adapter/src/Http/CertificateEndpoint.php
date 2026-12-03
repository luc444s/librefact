<?php

declare(strict_types=1);

namespace Librefact\GreenterAdapter\Http;

use Librefact\GreenterAdapter\Certificate\CertificateException;
use Librefact\GreenterAdapter\Certificate\CertificateImporter;
use Librefact\GreenterAdapter\Certificate\CertificateStore;
use Librefact\GreenterAdapter\GreAuth\GreTokenProvider;

final class CertificateEndpoint
{
    /** @var CertificateImporter */
    private $importer;

    /** @var CertificateStore */
    private $store;

    /** @var object|null */
    private $tokenProvider;

    public function __construct(
        ?CertificateImporter $importer = null,
        ?CertificateStore $store = null,
        ?object $tokenProvider = null
    ) {
        $this->importer = $importer ?? new CertificateImporter();
        $this->store = $store ?? new CertificateStore(null, $this->importer);
        $this->tokenProvider = $tokenProvider;
    }

    /**
     * @param array<string, mixed> $payload
     * @return array{status_code:int, body:array<string, mixed>|null}
     */
    public function handle(string $method, string $path, array $payload): array
    {
        if ($method === 'POST' && $path === '/certificates/import') {
            return $this->importCertificate($payload);
        }

        if (preg_match('#^/certificates/([0-9]{11})$#', $path, $matches) === 1) {
            $ruc = $matches[1];
            if ($method === 'GET') {
                return $this->showCertificate($ruc);
            }
            if ($method === 'DELETE') {
                return $this->deleteCertificate($ruc);
            }
        }

        return [
            'status_code' => 404,
            'body' => [
                'success' => false,
                'status' => 'not_found',
                'errors' => [['code' => 'NOT_FOUND', 'message' => 'Endpoint not found.']],
            ],
        ];
    }

    /**
     * @param array<string, mixed> $payload
     * @return array{status_code:int, body:array<string, mixed>|null}
     */
    private function importCertificate(array $payload): array
    {
        foreach (['p12_base64', 'password', 'ruc', 'sol_user', 'sol_password'] as $field) {
            if (!array_key_exists($field, $payload)) {
                return $this->validationError('MISSING_FIELD', sprintf('Campo requerido: %s.', $field));
            }
        }

        $ruc = (string) $payload['ruc'];
        if (preg_match('/^[0-9]{11}$/', $ruc) !== 1) {
            return $this->validationError('INVALID_RUC', 'El RUC debe tener 11 dígitos.');
        }

        $base64 = (string) $payload['p12_base64'];
        $binary = base64_decode($base64, true);
        if ($binary === false) {
            return $this->validationError('INVALID_BASE64', 'El archivo PKCS#12 no está codificado en base64.');
        }

        try {
            $imported = $this->importer->import($binary, (string) $payload['password']);
        } catch (CertificateException $exception) {
            return $this->validationError($exception->errorCode(), $exception->getMessage());
        } catch (\Throwable $exception) {
            return $this->serverError('IMPORT_FAILED', $exception->getMessage());
        }

        try {
            $this->store->store($ruc, $imported['certificate_pem'], [
                'sol_user' => (string) $payload['sol_user'],
                'sol_password' => (string) $payload['sol_password'],
            ]);
        } catch (CertificateException $exception) {
            return $this->serverError($exception->errorCode(), $exception->getMessage());
        } catch (\Throwable $exception) {
            return $this->serverError('STORE_WRITE_FAILED', $exception->getMessage());
        }

        $metadata = $imported['metadata'];
        $metadata['ruc'] = $ruc;
        $metadata['sol_user'] = (string) $payload['sol_user'];
        $metadata['uploaded_at'] = gmdate('c');

        $this->invalidateTokens($ruc);

        return [
            'status_code' => 200,
            'body' => $metadata,
        ];
    }

    /**
     * @return array{status_code:int, body:array<string, mixed>|null}
     */
    private function showCertificate(string $ruc): array
    {
        $metadata = $this->store->metadata($ruc);
        if ($metadata === null) {
            return [
                'status_code' => 404,
                'body' => [
                    'success' => false,
                    'status' => 'not_found',
                    'errors' => [['code' => 'CERTIFICATE_NOT_FOUND', 'message' => 'Certificado no encontrado.']],
                ],
            ];
        }

        return [
            'status_code' => 200,
            'body' => $metadata,
        ];
    }

    /**
     * @return array{status_code:int, body:array<string, mixed>|null}
     */
    private function deleteCertificate(string $ruc): array
    {
        try {
            $this->store->delete($ruc);
        } catch (CertificateException $exception) {
            return $this->validationError($exception->errorCode(), $exception->getMessage());
        }

        $this->invalidateTokens($ruc);

        return [
            'status_code' => 204,
            'body' => null,
        ];
    }

    private function invalidateTokens(string $ruc): void
    {
        try {
            if ($this->tokenProvider === null) {
                $this->tokenProvider = new GreTokenProvider();
            }
            if (method_exists($this->tokenProvider, 'invalidateRucEverywhere')) {
                $this->tokenProvider->invalidateRucEverywhere($ruc);
            }
        } catch (\Throwable $exception) {
            // The token cache is disposable; certificate operations must not fail because of it.
        }
    }

    /**
     * @return array{status_code:int, body:array<string, mixed>|null}
     */
    private function validationError(string $code, string $message): array
    {
        return [
            'status_code' => 400,
            'body' => [
                'success' => false,
                'status' => 'invalid_request',
                'errors' => [['code' => $code, 'message' => $message]],
            ],
        ];
    }

    /**
     * @return array{status_code:int, body:array<string, mixed>}
     */
    private function serverError(string $code, string $message): array
    {
        return [
            'status_code' => 500,
            'body' => [
                'success' => false,
                'status' => 'error',
                'errors' => [['code' => $code, 'message' => $message]],
            ],
        ];
    }
}
