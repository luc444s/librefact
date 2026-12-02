<?php

declare(strict_types=1);

namespace Librefact\GreenterAdapter\Http;

use Librefact\GreenterAdapter\Gre\GreDespatchStatus;
use Librefact\GreenterAdapter\Gre\GreDespatchTransport;

/**
 * Internal adapter boundary for GRE Remitente 09.
 *
 * The endpoint never accepts credentials from the request; transport resolves
 * them internally from the configured stores.
 */
final class GreDespatchEndpoint
{
    /** @var GreDespatchTransport */
    private $transport;

    /** @var GreDespatchStatus */
    private $status;

    public function __construct(?GreDespatchTransport $transport = null, ?GreDespatchStatus $status = null)
    {
        $this->transport = $transport ?? new GreDespatchTransport();
        $this->status = $status ?? new GreDespatchStatus();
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

        if ($path === '/gre/despatches/emit') {
            return $this->emit($payload);
        }
        if ($path === '/gre/despatches/status') {
            return $this->status($payload);
        }

        return $this->notFound();
    }

    /**
     * @param array<string, mixed> $payload
     * @return array{status_code:int, body:array<string, mixed>}
     */
    private function emit(array $payload): array
    {
        $result = $this->transport->emit($payload);
        $errors = $result['errors'] ?? [];
        $first = is_array($errors) && $errors !== [] ? $errors[0] : [];
        $code = (string) ($result['code'] ?? (is_array($first) ? ($first['code'] ?? '') : ''));

        if ($result['success'] !== true) {
            if ($code === 'GRE_31_NOT_READY') {
                return ['status_code' => 409, 'body' => $result];
            }
            if ($code === 'INVALID_REQUEST' || $code === 'INVALID_DOCUMENT_TYPE' || $code === 'INVALID_SERIES' || $code === 'INVALID_ISSUER_RUC') {
                return ['status_code' => 400, 'body' => $result];
            }
            return ['status_code' => 502, 'body' => $result];
        }

        return ['status_code' => 200, 'body' => $result];
    }

    /**
     * @param array<string, mixed> $payload
     * @return array{status_code:int, body:array<string, mixed>}
     */
    private function status(array $payload): array
    {
        $result = $this->status->status($payload);
        $code = (string) ($result['errors'][0]['code'] ?? '');
        if ($code === 'INVALID_STATUS_REQUEST') {
            return ['status_code' => 400, 'body' => $result];
        }

        return ['status_code' => 200, 'body' => $result];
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
                'status' => 'error',
                'provider' => 'PE_SUNAT_GREENTER',
                'errors' => [['code' => 'NOT_FOUND', 'message' => 'Endpoint not found.']],
            ],
        ];
    }
}
