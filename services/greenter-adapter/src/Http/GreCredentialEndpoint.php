<?php

declare(strict_types=1);

namespace Librefact\GreenterAdapter\Http;

use Librefact\GreenterAdapter\Certificate\CertificateStore;
use Librefact\GreenterAdapter\GreAuth\GreAuthException;
use Librefact\GreenterAdapter\GreAuth\GreTokenProvider;
use Librefact\GreenterAdapter\GreCredential\GreCredentialException;
use Librefact\GreenterAdapter\GreCredential\GreCredentialStore;
use Librefact\GreenterAdapter\Support\RequestContext;

final class GreCredentialEndpoint
{
    private GreCredentialStore $store;
    private CertificateStore $certificates;

    /** @var object */
    private $tokenProvider;

    public function __construct(
        ?GreCredentialStore $store = null,
        ?CertificateStore $certificates = null,
        ?object $tokenProvider = null
    ) {
        $this->store = $store ?? new GreCredentialStore();
        $this->certificates = $certificates ?? new CertificateStore();
        $this->tokenProvider = $tokenProvider ?? new GreTokenProvider(null, null, $this->store);
    }

    public function handle(string $method, string $path, array $payload): array
    {
        if (preg_match('#^/gre-credentials/([0-9]{11})/([A-Za-z0-9_-]+)(/preflight|/verify)?$#', $path, $matches) !== 1) {
            return $this->error(404, 'NOT_FOUND', 'Endpoint not found.');
        }
        $ruc = $matches[1];
        $environment = strtoupper($matches[2]);
        $suffix = $matches[3] ?? '';
        $tenantId = RequestContext::tenantId($payload);
        try {
            if ($suffix === '/preflight' && $method === 'GET') {
                return $this->preflight($ruc, $environment);
            }
            if ($suffix === '/verify' && $method === 'POST') {
                return $this->verify($ruc, $environment, $tenantId);
            }
            if ($method === 'GET') { return ['status_code' => 200, 'body' => $this->store->metadata($ruc, $environment)]; }
            if ($method === 'PUT') {
                $clientId = $payload['client_id'] ?? null;
                $clientSecret = $payload['client_secret'] ?? null;
                if (
                    !is_string($clientId) || !is_string($clientSecret)
                    || trim($clientId) === '' || trim($clientSecret) === ''
                ) {
                    return $this->error(400, 'INVALID_CREDENTIALS', 'Las credenciales GRE son obligatorias.');
                }
                $metadata = $this->store->store($ruc, $environment, $clientId, $clientSecret);
                $this->invalidate($tenantId, $ruc, $environment);

                return ['status_code' => 200, 'body' => $metadata];
            }
            if ($method === 'DELETE') {
                $this->store->delete($ruc, $environment);
                $this->invalidate($tenantId, $ruc, $environment);

                return ['status_code' => 204, 'body' => null];
            }
        } catch (GreCredentialException $exception) {
            $status = in_array($exception->errorCode(), ['INVALID_RUC', 'INVALID_ENVIRONMENT', 'INVALID_CREDENTIALS'], true) ? 400 : 500;
            return $this->error($status, $exception->errorCode(), $exception->getMessage());
        }
        return $this->error(404, 'NOT_FOUND', 'Endpoint not found.');
    }

    private function verify(string $ruc, string $environment, string $tenantId): array
    {
        if (!in_array($environment, [
            'BETA',
            'PRODUCTION',
            'LOCAL_MOCK',
            'NUBEFACT_SANDBOX',
            'SUNAT_PRODUCTION',
        ], true)) {
            return $this->notReady('INVALID_ENVIRONMENT', $ruc, $environment);
        }

        try {
            if (!method_exists($this->tokenProvider, 'verify')) {
                throw new GreAuthException('CREDENTIALS_ERROR', 'El proveedor de tokens GRE no es válido.');
            }
            $result = $this->tokenProvider->verify($tenantId, $ruc, $environment);
        } catch (GreAuthException $exception) {
            return $this->notReady($exception->errorCode(), $ruc, $environment);
        } catch (\Throwable $exception) {
            return $this->notReady('INVALID_GRE_CREDENTIALS', $ruc, $environment);
        }

        $body = ['status' => 'READY', 'code' => 'READY', 'environment' => $environment, 'ruc' => $ruc];
        $expiresAt = is_array($result) ? ($result['expires_at'] ?? null) : null;
        if (is_int($expiresAt)) {
            $body['expires_at'] = gmdate('c', $expiresAt);
        }

        return ['status_code' => 200, 'body' => $body];
    }

    private function invalidate(string $tenantId, string $ruc, string $environment): void
    {
        if (!method_exists($this->tokenProvider, 'invalidate')) {
            return;
        }
        try {
            $this->tokenProvider->invalidate($tenantId, $ruc, $environment);
        } catch (\Throwable $exception) {
            // Credential rotation already changes the cache key.
        }
    }

    private function preflight(string $ruc, string $environment): array
    {
        if (!in_array($environment, [
            'BETA',
            'PRODUCTION',
            'LOCAL_MOCK',
            'NUBEFACT_SANDBOX',
            'SUNAT_PRODUCTION',
        ], true)) {
            return $this->notReady('INVALID_ENVIRONMENT');
        }

        $configured = $this->certificates->has($ruc);
        try {
            $material = $this->certificates->read($ruc);
        } catch (\Throwable $exception) {
            return $this->notReady('CERTIFICATE_UNREADABLE');
        }
        if ($material === null) {
            return $this->notReady($configured ? 'CERTIFICATE_UNREADABLE' : 'CERTIFICATE_NOT_CONFIGURED');
        }

        try {
            $certificate = $this->certificates->metadata($ruc);
        } catch (\Throwable $exception) {
            return $this->notReady('CERTIFICATE_UNREADABLE');
        }
        if ($certificate === null) {
            return $this->notReady('CERTIFICATE_UNREADABLE');
        }

        $notAfter = $certificate['not_after'] ?? null;
        if (!is_string($notAfter) || $notAfter === '') {
            return $this->notReady('CERTIFICATE_UNREADABLE');
        }
        try {
            $expiry = new \DateTimeImmutable($notAfter);
        } catch (\Exception $exception) {
            return $this->notReady('CERTIFICATE_UNREADABLE');
        }
        if ($expiry <= new \DateTimeImmutable('now')) {
            return $this->notReady('CERTIFICATE_EXPIRED');
        }

        $solUser = $material['sol_user'] ?? null;
        $solPassword = $material['sol_password'] ?? null;
        if (
            !is_string($solUser) || trim($solUser) === ''
            || !is_string($solPassword) || trim($solPassword) === ''
        ) {
            return $this->notReady('SOL_CREDENTIALS_MISSING');
        }

        try {
            $this->store->resolve($ruc, $environment);
        } catch (GreCredentialException $exception) {
            return $this->notReady($exception->errorCode());
        }

        return ['status_code' => 200, 'body' => ['status' => 'READY', 'code' => 'READY']];
    }

    private function notReady(string $code, ?string $ruc = null, ?string $environment = null): array
    {
        $body = ['status' => 'NOT_READY', 'code' => $code];
        if ($ruc !== null) {
            $body['ruc'] = $ruc;
        }
        if ($environment !== null) {
            $body['environment'] = $environment;
        }

        return ['status_code' => 200, 'body' => $body];
    }

    private function error(int $status, string $code, string $message): array
    {
        return ['status_code' => $status, 'body' => ['success' => false, 'status' => 'error', 'errors' => [['code' => $code, 'message' => $message]]]];
    }
}
