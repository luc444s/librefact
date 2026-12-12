<?php

declare(strict_types=1);

namespace Librefact\GreenterAdapter\GreAuth;

use Librefact\GreenterAdapter\Certificate\SigningMaterialResolver;
use Librefact\GreenterAdapter\Gre\GreEnvironment;
use Librefact\GreenterAdapter\GreCredential\GreCredentialStore;
use Librefact\GreenterAdapter\Support\RequestContext;

/**
 * Owns the OAuth2 token lifecycle: persistent cache, single-flight, refresh,
 * explicit verification and invalidation.
 */
final class GreTokenProvider
{
    /**
     * Public SOL identity required by the Nubefact GRE test service. It is
     * shared by every issuer RUC and must never be used in production.
     */
    private const SANDBOX_SOL_USER = 'MODDATOS';
    private const SANDBOX_SOL_PASSWORD = 'MODDATOS';

    private GreTokenStore $store;
    private GreTokenFetcher $fetcher;

    /** @var object */
    private $credentialStore;

    /** @var object */
    private $materialResolver;

    /** @var callable */
    private $clock;

    private int $marginSeconds;
    private int $lockTimeoutMs;

    /**
     * @param callable|null $clock Returns a unix timestamp (injectable for tests).
     */
    public function __construct(
        ?GreTokenStore $store = null,
        ?GreTokenFetcher $fetcher = null,
        ?object $credentialStore = null,
        ?object $materialResolver = null,
        ?callable $clock = null,
        ?int $marginSeconds = null,
        ?int $lockTimeoutMs = null
    ) {
        $this->store = $store ?? new EncryptedFileTokenStore();
        $this->fetcher = $fetcher ?? new SunatTokenFetcher();
        $this->credentialStore = $credentialStore ?? new GreCredentialStore();
        $this->materialResolver = $materialResolver ?? new SigningMaterialResolver();
        $this->clock = $clock ?? static fn (): int => time();
        $this->marginSeconds = $marginSeconds ?? $this->envInt('LIBREFACT_GRE_TOKEN_EXPIRY_MARGIN', 300);
        $this->lockTimeoutMs = $lockTimeoutMs ?? $this->envInt('LIBREFACT_GRE_TOKEN_LOCK_TIMEOUT_MS', 10000);
    }

    public function token(string $tenantId, string $ruc, string $environment): string
    {
        $tenantId = RequestContext::normalize($tenantId);
        $environment = $this->normalizeEnvironment($environment);
        [$credentialEnvironment, $credentials] = $this->credentialContext($ruc, $environment);
        $identity = $this->identity($tenantId, $ruc, $credentialEnvironment, $credentials);

        $cached = $this->readCache($identity);
        if ($this->isFresh($cached)) {
            return (string) $cached['token'];
        }

        $lock = $this->store->lock($identity, $this->lockTimeoutMs);
        try {
            $cached = $this->readCache($identity);
            if ($this->isFresh($cached)) {
                return (string) $cached['token'];
            }
            $material = $this->material($ruc, $environment);
            $issued = $this->issue($ruc, $environment, $credentials, $material);
            $now = $this->now();
            $expiresAt = $this->expiresAt((int) $issued['expires_in'], $now);
            $this->store->write($identity, [
                'token' => (string) $issued['access_token'],
                'expires_at' => $expiresAt,
                'obtained_at' => $now,
            ]);

            return (string) $issued['access_token'];
        } finally {
            $lock->release();
        }
    }

    /**
     * Force a fresh token, ignoring the cache but using the same lock.
     *
     * @return array{expires_at:int}
     */
    public function verify(string $tenantId, string $ruc, string $environment): array
    {
        $tenantId = RequestContext::normalize($tenantId);
        $environment = $this->normalizeEnvironment($environment);
        [$credentialEnvironment, $credentials] = $this->credentialContext($ruc, $environment);
        $identity = $this->identity($tenantId, $ruc, $credentialEnvironment, $credentials);
        $material = $this->material($ruc, $environment);

        $lock = $this->store->lock($identity, $this->lockTimeoutMs);
        try {
            $issued = $this->issue($ruc, $environment, $credentials, $material);
            $now = $this->now();
            $expiresAt = $this->expiresAt((int) $issued['expires_in'], $now);
            $this->store->write($identity, [
                'token' => (string) $issued['access_token'],
                'expires_at' => $expiresAt,
                'obtained_at' => $now,
            ]);

            return ['expires_at' => $expiresAt];
        } finally {
            $lock->release();
        }
    }

    public function invalidate(string $tenantId, string $ruc, string $environment): void
    {
        $tenantId = RequestContext::normalize($tenantId);
        $raw = strtoupper(trim($environment));
        try {
            $normalized = GreEnvironment::normalize($raw);
        } catch (\Throwable $exception) {
            return;
        }
        $this->store->deleteEnvironment($tenantId, $ruc, $raw);
        if ($normalized !== $raw) {
            $this->store->deleteEnvironment($tenantId, $ruc, $normalized);
        }
    }

    public function invalidateRuc(string $tenantId, string $ruc): void
    {
        $this->store->deleteRuc(RequestContext::normalize($tenantId), $ruc);
    }

    public function invalidateRucEverywhere(string $ruc): void
    {
        $this->store->deleteRucEverywhere($ruc);
    }

    /**
     * @param array{client_id:string,client_secret:string} $credentials
     * @return array{tenant:string,ruc:string,environment:string,version:string}
     */
    private function identity(string $tenantId, string $ruc, string $environment, array $credentials): array
    {
        return [
            'tenant' => $tenantId,
            'ruc' => $ruc,
            'environment' => $environment,
            'version' => $this->credentialVersion($ruc, $environment, $credentials),
        ];
    }

    /**
     * @param array{client_id:string,client_secret:string} $credentials
     */
    private function credentialVersion(string $ruc, string $environment, array $credentials): string
    {
        if (method_exists($this->credentialStore, 'version')) {
            try {
                return (string) $this->credentialStore->version($ruc, $environment);
            } catch (\Throwable $exception) {
                throw new GreAuthException('CREDENTIALS_ERROR', 'No se pudieron leer las credenciales GRE.', $exception);
            }
        }

        return hash('sha256', (string) $credentials['client_id'] . '|' . (string) $credentials['client_secret']);
    }

    /**
     * @return array{client_id:string,client_secret:string}
     */
    private function credentials(string $ruc, string $environment): array
    {
        try {
            $credentials = $this->credentialStore->resolve($ruc, $environment);
        } catch (GreAuthException $exception) {
            throw $exception;
        } catch (\Throwable $exception) {
            throw new GreAuthException('CREDENTIALS_ERROR', 'No se pudieron leer las credenciales GRE.', $exception);
        }
        if (
            !is_array($credentials)
            || !isset($credentials['client_id'], $credentials['client_secret'])
            || trim((string) $credentials['client_id']) === ''
            || trim((string) $credentials['client_secret']) === ''
        ) {
            throw new GreAuthException('CREDENTIALS_ERROR', 'No se pudieron leer las credenciales GRE.');
        }

        return [
            'client_id' => (string) $credentials['client_id'],
            'client_secret' => (string) $credentials['client_secret'],
        ];
    }

    /**
     * @return array{sol_user:string,sol_password:string}
     */
    private function material(string $ruc, string $environment): array
    {
        if ($this->isSandbox($environment)) {
            return [
                'sol_user' => self::SANDBOX_SOL_USER,
                'sol_password' => self::SANDBOX_SOL_PASSWORD,
            ];
        }

        try {
            $material = $this->materialResolver->resolve($ruc);
        } catch (\Throwable $exception) {
            throw new GreAuthException('CREDENTIALS_ERROR', 'No se pudieron leer las credenciales SOL.', $exception);
        }
        if (
            !is_array($material)
            || !isset($material['sol_user'], $material['sol_password'])
            || trim((string) $material['sol_user']) === ''
            || trim((string) $material['sol_password']) === ''
        ) {
            throw new GreAuthException('CREDENTIALS_ERROR', 'No se pudieron leer las credenciales SOL.');
        }

        return [
            'sol_user' => (string) $material['sol_user'],
            'sol_password' => (string) $material['sol_password'],
        ];
    }

    /**
     * @param array{client_id:string,client_secret:string} $credentials
     * @param array{sol_user:string,sol_password:string} $material
     * @return array{access_token:string,expires_in:int}
     */
    private function issue(string $ruc, string $environment, array $credentials, array $material): array
    {
        try {
            $issued = $this->fetcher->fetch(
                $ruc,
                $environment,
                $credentials['client_id'],
                $credentials['client_secret'],
                $material['sol_user'],
                $material['sol_password']
            );
        } catch (GreAuthException $exception) {
            throw $exception;
        } catch (\Throwable $exception) {
            throw new GreAuthException('INVALID_GRE_CREDENTIALS', 'SUNAT no entregó un token GRE.', $exception);
        }
        if (
            !is_array($issued)
            || !isset($issued['access_token'], $issued['expires_in'])
            || !is_string($issued['access_token'])
            || $issued['access_token'] === ''
            || !is_int($issued['expires_in'])
        ) {
            throw new GreAuthException('INVALID_GRE_CREDENTIALS', 'SUNAT no entregó un token GRE.');
        }

        return $issued;
    }

    /**
     * A corrupt or undecryptable cache entry is disposable: it is treated as a
     * miss and overwritten on the next successful fetch. An invalid key still
     * fails closed at write() time, so no plaintext token can ever be stored.
     *
     * @param array{tenant:string,ruc:string,environment:string,version:string} $identity
     * @return array{token:string,expires_at:int,obtained_at:int}|null
     */
    private function readCache(array $identity): ?array
    {
        try {
            return $this->store->read($identity);
        } catch (GreAuthException $exception) {
            if ($exception->errorCode() === 'TOKEN_CACHE_UNAVAILABLE') {
                return null;
            }
            throw $exception;
        }
    }

    /**
     * @param array{token:string,expires_at:int,obtained_at:int}|null $cached
     */
    private function isFresh(?array $cached): bool
    {
        return $cached !== null && (int) $cached['expires_at'] > $this->now();
    }

    private function expiresAt(int $expiresIn, int $now): int
    {
        $expiresIn = max(1, $expiresIn);
        $margin = $this->marginSeconds;
        if ($margin >= $expiresIn) {
            $margin = max(1, intdiv($expiresIn, 2));
        }

        return max($now + 1, $now + $expiresIn - $margin);
    }

    /**
     * @return array{0:string,1:array{client_id:string,client_secret:string}}
     */
    private function credentialContext(string $ruc, string $environment): array
    {
        try {
            return [$environment, $this->credentials($ruc, $environment)];
        } catch (GreAuthException $exception) {
            if ($exception->errorCode() !== 'CREDENTIALS_ERROR') {
                throw $exception;
            }
            $normalized = GreEnvironment::normalize($environment);
            if ($normalized === $environment) {
                throw $exception;
            }

            return [$normalized, $this->credentials($ruc, $normalized)];
        }
    }

    private function normalizeEnvironment(string $environment): string
    {
        $raw = strtoupper(trim($environment));
        try {
            GreEnvironment::normalize($raw);
        } catch (\Throwable $exception) {
            throw new GreAuthException('INVALID_ENVIRONMENT', 'El entorno GRE no es válido.', $exception);
        }

        return $raw;
    }

    /**
     * The Nubefact sandbox (including the legacy BETA alias) authenticates
     * with the public MODDATOS SOL identity instead of tenant credentials.
     */
    private function isSandbox(string $environment): bool
    {
        return GreEnvironment::normalize($environment) === GreEnvironment::NUBEFACT_SANDBOX;
    }

    private function now(): int
    {
        return (int) ($this->clock)();
    }

    private function envInt(string $name, int $default): int
    {
        $value = getenv($name);
        if (!is_string($value) || !preg_match('/^-?[0-9]+$/', $value)) {
            return $default;
        }

        return max(0, (int) $value);
    }
}
