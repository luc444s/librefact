<?php

declare(strict_types=1);

namespace Librefact\GreenterAdapter\Gre;

use Greenter\Sunat\GRE\Api\CpeApiInterface;
use Greenter\Sunat\GRE\Model\StatusResponse;
use Greenter\Ws\Reader\DomCdrReader;
use Greenter\Ws\Reader\XmlReader;
use Greenter\Zip\ZipFly;
use Librefact\GreenterAdapter\GreAuth\GreAuthException;
use Librefact\GreenterAdapter\GreAuth\GreTokenProvider;
use Librefact\GreenterAdapter\Support\RequestContext;

/**
 * Read-only GRE ticket consultation. This class has no send capability and can
 * never re-emit a document. A 401 triggers one token refresh and one status
 * retry only; it never resends a document.
 */
final class GreDespatchStatus
{
    /** @var object|null */
    private $materialResolver;

    /** @var object|null */
    private $credentialStore;

    /** @var object|null */
    private $api;

    /** @var callable|null */
    private $apiFactory;

    /** @var object|null */
    private $tokenProvider;

    /** @var GreCpeClientFactory */
    private $clientFactory;

    public function __construct(
        ?object $materialResolver = null,
        ?object $credentialStore = null,
        ?object $api = null,
        ?callable $apiFactory = null,
        ?object $tokenProvider = null,
        ?GreCpeClientFactory $clientFactory = null
    ) {
        $this->materialResolver = $materialResolver;
        $this->credentialStore = $credentialStore;
        $this->api = $api;
        $this->apiFactory = $apiFactory;
        $this->tokenProvider = $tokenProvider;
        $this->clientFactory = $clientFactory ?? new GreCpeClientFactory();
    }

    /**
     * @param array<string, mixed> $payload
     * @return array<string, mixed>
     */
    public function status(array $payload): array
    {
        $ticket = isset($payload['ticket']) ? trim((string) $payload['ticket']) : '';
        $ruc = isset($payload['issuer_ruc']) ? (string) $payload['issuer_ruc'] : '';
        $tenantId = RequestContext::tenantId($payload);
        $rawEnvironment = isset($payload['environment']) ? strtoupper(trim((string) $payload['environment'])) : '';
        try {
            $environment = GreEnvironment::normalize($rawEnvironment);
        } catch (\Throwable $exception) {
            return $this->response('RECONCILING', 'UNKNOWN', null, 'INVALID_STATUS_REQUEST', 'La consulta GRE requiere ticket, RUC y entorno válidos.');
        }
        if ($ticket === '' || preg_match('/^[0-9]{11}$/', $ruc) !== 1) {
            return $this->response('RECONCILING', 'UNKNOWN', null, 'INVALID_STATUS_REQUEST', 'La consulta GRE requiere ticket, RUC y entorno válidos.');
        }

        try {
            $material = $this->material($ruc);
            $api = $this->buildApi($ruc, $rawEnvironment, $material, $tenantId);
        } catch (\Throwable $exception) {
            $mapped = GreErrorMapper::map($exception);

            return $this->response('RECONCILING', 'UNKNOWN', null, $mapped['code'], $mapped['message']);
        }

        $result = (new GreCpeTransport($api))->status($ticket);
        if (!$result['ok'] && $result['http_status'] === 401 && $this->canRetry()) {
            $this->invalidateToken($tenantId, $ruc, $rawEnvironment);
            try {
                $api = $this->rebuildApi($ruc, $rawEnvironment, $material, $tenantId);
            } catch (\Throwable $exception) {
                $mapped = GreErrorMapper::map($exception);

                return $this->response('RECONCILING', 'UNKNOWN', null, $mapped['code'], $mapped['message']);
            }
            $result = (new GreCpeTransport($api))->status($ticket);
        }
        if (!$result['ok']) {
            return $this->response(
                'RECONCILING',
                'UNKNOWN',
                null,
                (string) ($result['code'] ?? 'STATUS_CONSULTATION_ERROR'),
                (string) ($result['message'] ?? 'No se pudo consultar el estado GRE.')
            );
        }

        $status = $result['response'];
        if (!$status instanceof StatusResponse) {
            return $this->response('RECONCILING', 'UNKNOWN', null, 'INVALID_STATUS_RESPONSE', 'SUNAT no devolvió un estado válido.');
        }

        $code = $status->getCodRespuesta() !== null ? (string) $status->getCodRespuesta() : null;
        [$description, $notes, $cdrZip, $cdrBase64] = $this->cdr($status);

        if ($code === '98') {
            return $this->response('SENT', 'PENDING', '98', null, $description, $notes, $cdrBase64, [], $cdrZip);
        }
        if ($code === '0') {
            $tax = $notes === [] ? 'ACCEPTED' : 'ACCEPTED_WITH_OBSERVATIONS';

            return $this->response('DELIVERED', $tax, '0', null, $description, $notes, $cdrBase64, [], $cdrZip);
        }
        if ($code === '99') {
            $error = $status->getError();
            $errorCode = $error !== null && method_exists($error, 'getNumError')
                ? (string) $error->getNumError()
                : '99';
            $errorMessage = $error !== null && method_exists($error, 'getDesError')
                ? (string) $error->getDesError()
                : null;

            return $this->response(
                'DELIVERED',
                'REJECTED',
                '99',
                $errorCode !== '' ? $errorCode : '99',
                $description !== null ? $description : $errorMessage,
                $notes,
                $cdrBase64,
                [],
                $cdrZip
            );
        }

        return $this->response(
            'RECONCILING',
            'UNKNOWN',
            $code,
            'UNKNOWN_STATUS',
            'SUNAT devolvió un estado no reconocido; requiere revisión manual.',
            $notes,
            $cdrBase64,
            [],
            $cdrZip
        );
    }

    /**
     * @return array{certificate_pem:string,sol_user:string,sol_password:string,source:string}
     */
    private function material(string $ruc): array
    {
        if ($this->materialResolver === null) {
            $this->materialResolver = new \Librefact\GreenterAdapter\Certificate\SigningMaterialResolver();
        }

        return $this->materialResolver->resolve($ruc);
    }

    /**
     * @param array{certificate_pem:string,sol_user:string,sol_password:string,source:string} $material
     */
    private function buildApi(string $ruc, string $environment, array $material, string $tenantId): CpeApiInterface
    {
        if ($this->api !== null) {
            return $this->api;
        }
        if ($this->apiFactory !== null) {
            $api = ($this->apiFactory)($ruc, $environment, $material);
            if (!$api instanceof CpeApiInterface) {
                throw new \RuntimeException('La fábrica GRE no devolvió un cliente válido.');
            }

            return $api;
        }

        return $this->providerApi($ruc, $environment, $tenantId);
    }

    /**
     * @param array{certificate_pem:string,sol_user:string,sol_password:string,source:string} $material
     */
    private function rebuildApi(string $ruc, string $environment, array $material, string $tenantId): CpeApiInterface
    {
        if ($this->apiFactory !== null) {
            $api = ($this->apiFactory)($ruc, $environment, $material);
            if (!$api instanceof CpeApiInterface) {
                throw new \RuntimeException('La fábrica GRE no devolvió un cliente válido.');
            }

            return $api;
        }
        if ($this->tokenProvider !== null) {
            return $this->providerApi($ruc, $environment, $tenantId);
        }

        throw new GreAuthException('CREDENTIALS_ERROR', 'No se pudo reconstruir el cliente GRE.');
    }

    private function providerApi(string $ruc, string $environment, string $tenantId): CpeApiInterface
    {
        if (GreEnvironment::normalize($environment) === GreEnvironment::LOCAL_MOCK) {
            throw new \RuntimeException('LOCAL_MOCK requiere una API inyectada; no hay red.');
        }
        if ($this->tokenProvider === null) {
            $this->tokenProvider = new GreTokenProvider(
                null,
                null,
                $this->credentialStore,
                $this->materialResolver
            );
        }
        if (!method_exists($this->tokenProvider, 'token')) {
            throw new GreAuthException('CREDENTIALS_ERROR', 'El proveedor de tokens GRE no es válido.');
        }
        $token = (string) $this->tokenProvider->token($tenantId, $ruc, $environment);

        return $this->clientFactory->create($this->cpeEndpoint($environment), $token);
    }

    private function canRetry(): bool
    {
        return $this->apiFactory !== null || $this->tokenProvider !== null;
    }

    private function invalidateToken(string $tenantId, string $ruc, string $environment): void
    {
        if ($this->tokenProvider === null || !method_exists($this->tokenProvider, 'invalidate')) {
            return;
        }
        try {
            $this->tokenProvider->invalidate($tenantId, $ruc, $environment);
        } catch (\Throwable $exception) {
            // Cache invalidation is best effort; the next request will still verify.
        }
    }

    /**
     * @return array{0:?string,1:string[],2:?string,3:?string}
     */
    private function cdr(StatusResponse $status): array
    {
        $description = null;
        $notes = [];
        $cdrZip = null;
        $cdrBase64 = null;

        if ((string) $status->getIndCdrGenerado() === '1') {
            $encoded = $status->getArcCdr();
            if (is_string($encoded) && $encoded !== '') {
                $decoded = base64_decode($encoded, true);
                if (is_string($decoded) && $decoded !== '') {
                    $cdrZip = $decoded;
                    $cdrBase64 = base64_encode($decoded);
                    $response = $this->readCdr($decoded);
                    if ($response !== null) {
                        $description = $response->getDescription();
                        $notes = $response->getNotes() ?: [];
                    }
                }
            }
        }

        return [$description, array_values($notes), $cdrZip, $cdrBase64];
    }

    private function readCdr(string $cdrZip): ?\Greenter\Model\Response\CdrResponse
    {
        try {
            $files = (new ZipFly())->decompress($cdrZip, static function (?string $filename): bool {
                return is_string($filename) && strtolower(pathinfo($filename, PATHINFO_EXTENSION)) === 'xml';
            });
            if (!is_array($files) || $files === []) {
                return null;
            }

            return (new DomCdrReader(new XmlReader()))->getCdrResponse((string) $files[0]['content']);
        } catch (\Throwable $exception) {
            return null;
        }
    }

    private function cpeEndpoint(string $environment): string
    {
        $defaults = GreEnvironment::endpoints($environment);
        $specific = getenv('LIBREFACT_GRE_CPE_ENDPOINT_'.$environment);
        if (is_string($specific) && $specific !== '') {
            return $specific;
        }
        $configured = getenv('LIBREFACT_GRE_CPE_ENDPOINT');

        return is_string($configured) && $configured !== '' ? $configured : $defaults['cpe'];
    }

    /**
     * @param string[] $notes
     * @param array<int, array{code:string,message:string}> $errors
     * @return array<string, mixed>
     */
    private function response(
        string $transport,
        string $tax,
        ?string $code,
        ?string $errorCode,
        ?string $description,
        array $notes = [],
        ?string $cdrBase64 = null,
        array $errors = [],
        ?string $cdrZip = null
    ): array {
        if ($errorCode !== null) {
            $errors[] = ['code' => $errorCode, 'message' => $description ?? $errorCode];
        }

        return [
            'success' => $errorCode === null,
            'provider' => 'PE_SUNAT_GREENTER',
            'transport_status' => $transport,
            'tax_status' => $tax,
            'code' => $code,
            'description' => $description,
            'observations' => array_values($notes),
            'cdr_zip_base64' => $cdrBase64,
            'cdr_hash' => $cdrZip === null ? null : hash('sha256', $cdrZip),
            'errors' => $errors,
        ];
    }
}
