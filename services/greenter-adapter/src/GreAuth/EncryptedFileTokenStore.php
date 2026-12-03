<?php

declare(strict_types=1);

namespace Librefact\GreenterAdapter\GreAuth;

use Librefact\GreenterAdapter\Gre\GreEnvironment;

/**
 * Encrypted, cross-process token cache.
 *
 * Every token is sealed with sodium_crypto_secretbox. The cache key is derived
 * from tenant, RUC, environment and credential version, so a credential
 * rotation makes older files unreachable even if explicit invalidation fails.
 */
final class EncryptedFileTokenStore implements GreTokenStore
{
    private const DIRECTORY_MODE = 0700;
    private const FILE_MODE = 0600;
    private const LOCK_POLL_MICROSECONDS = 10000;

    private string $root;
    private ?string $encodedKey;

    public function __construct(?string $root = null, ?string $encodedKey = null)
    {
        $repositoryRoot = dirname(__DIR__, 4);
        $configured = $root;
        if ($configured === null) {
            $value = getenv('LIBREFACT_GRE_TOKEN_CACHE');
            $configured = is_string($value) && $value !== '' ? $value : null;
        }
        if ($configured === null) {
            $this->root = $repositoryRoot . '/secrets/gre/tokens';
        } else {
            if ($configured === '' || $configured[0] !== '/') {
                throw new GreAuthException('TOKEN_CACHE_UNAVAILABLE', 'La caché de tokens GRE debe usar una ruta absoluta.');
            }
            $normalized = rtrim($configured, '/');
            if ($normalized === $repositoryRoot || strpos($normalized . '/', $repositoryRoot . '/') === 0) {
                throw new GreAuthException('TOKEN_CACHE_UNAVAILABLE', 'La caché de tokens GRE no puede estar dentro del repositorio.');
            }
            $this->root = $normalized;
        }

        if ($encodedKey === null) {
            foreach (['LIBREFACT_GRE_TOKEN_KEY', 'LIBREFACT_GRE_SECRET_KEY'] as $name) {
                $value = getenv($name);
                if (is_string($value) && $value !== '') {
                    $encodedKey = $value;
                    break;
                }
            }
        }
        $this->encodedKey = $encodedKey;
    }

    public function root(): string
    {
        return $this->root;
    }

    public function read(array $identity): ?array
    {
        $path = $this->tokenPath($identity);
        if (!is_file($path)) {
            return null;
        }
        $raw = @file_get_contents($path);
        if (!is_string($raw)) {
            throw new GreAuthException('TOKEN_CACHE_UNAVAILABLE', 'No se pudo leer la caché de tokens GRE.');
        }
        $envelope = json_decode($raw, true);
        if (!is_array($envelope)) {
            throw new GreAuthException('TOKEN_CACHE_UNAVAILABLE', 'La caché de tokens GRE está corrupta.');
        }
        $key = $this->key();
        $nonce = base64_decode((string) ($envelope['nonce'] ?? ''), true);
        $ciphertext = base64_decode((string) ($envelope['ciphertext'] ?? ''), true);
        if (
            $nonce === false
            || strlen($nonce) !== SODIUM_CRYPTO_SECRETBOX_NONCEBYTES
            || $ciphertext === false
        ) {
            throw new GreAuthException('TOKEN_CACHE_UNAVAILABLE', 'La caché de tokens GRE está corrupta.');
        }
        $plaintext = sodium_crypto_secretbox_open($ciphertext, $nonce, $key);
        if ($plaintext === false) {
            throw new GreAuthException('TOKEN_CACHE_UNAVAILABLE', 'La caché de tokens GRE no se puede descifrar.');
        }
        $data = json_decode($plaintext, true);
        sodium_memzero($plaintext);
        if (
            !is_array($data)
            || !isset($data['token'], $data['expires_at'], $data['obtained_at'])
            || !is_string($data['token'])
            || $data['token'] === ''
            || !is_int($data['expires_at'])
            || !is_int($data['obtained_at'])
        ) {
            throw new GreAuthException('TOKEN_CACHE_UNAVAILABLE', 'La caché de tokens GRE está corrupta.');
        }

        return [
            'token' => $data['token'],
            'expires_at' => $data['expires_at'],
            'obtained_at' => $data['obtained_at'],
        ];
    }

    public function write(array $identity, array $token): void
    {
        $key = $this->key();
        $plaintext = json_encode($token, JSON_UNESCAPED_SLASHES);
        if ($plaintext === false) {
            throw new GreAuthException('TOKEN_CACHE_UNAVAILABLE', 'No se pudo proteger el token GRE.');
        }
        $nonce = random_bytes(SODIUM_CRYPTO_SECRETBOX_NONCEBYTES);
        $envelope = json_encode([
            'version' => 1,
            'nonce' => base64_encode($nonce),
            'ciphertext' => base64_encode(sodium_crypto_secretbox($plaintext, $nonce, $key)),
        ], JSON_UNESCAPED_SLASHES);
        sodium_memzero($plaintext);
        if ($envelope === false) {
            throw new GreAuthException('TOKEN_CACHE_UNAVAILABLE', 'No se pudo proteger el token GRE.');
        }
        $directory = dirname($this->tokenPath($identity));
        $this->ensureDirectory($this->root);
        $this->ensureDirectory($directory);
        $this->atomicWrite($this->tokenPath($identity), $envelope);
    }

    public function delete(array $identity): void
    {
        $path = $this->tokenPath($identity);
        if (is_file($path)) {
            @unlink($path);
        }
        $lock = $this->lockPath($identity);
        if (is_file($lock)) {
            @unlink($lock);
        }
    }

    public function deleteEnvironment(string $tenant, string $ruc, string $environment): void
    {
        $environment = strtoupper(trim($environment));
        if ($environment === '' || preg_match('/^[A-Z0-9_-]+$/', $environment) !== 1) {
            return;
        }
        $directory = $this->environmentDirectory($tenant, $ruc, $environment);
        $this->removeDirectory($directory);
    }

    public function deleteRuc(string $tenant, string $ruc): void
    {
        $this->removeDirectory($this->rucDirectory($tenant, $ruc));
    }

    public function deleteRucEverywhere(string $ruc): void
    {
        if (preg_match('/^[0-9]{11}$/', $ruc) !== 1 || !is_dir($this->root)) {
            return;
        }
        foreach (glob($this->root . '/*/' . $ruc, GLOB_ONLYDIR) ?: [] as $directory) {
            $this->removeDirectory($directory);
        }
    }

    public function lock(array $identity, int $timeoutMs): GreTokenLock
    {
        $path = $this->lockPath($identity);
        $this->ensureDirectory($this->root);
        $this->ensureDirectory(dirname($path));
        $handle = @fopen($path, 'c');
        if ($handle === false) {
            throw new GreAuthException('TOKEN_CACHE_UNAVAILABLE', 'No se pudo abrir el lock de tokens GRE.');
        }
        @chmod($path, self::FILE_MODE);
        $deadline = microtime(true) + max(0, $timeoutMs) / 1000;
        while (true) {
            if (@flock($handle, LOCK_EX | LOCK_NB)) {
                return new GreTokenLock($handle);
            }
            if (microtime(true) >= $deadline) {
                @fclose($handle);
                throw new GreAuthException('TOKEN_LOCK_TIMEOUT', 'La caché de tokens GRE está ocupada.');
            }
            usleep(self::LOCK_POLL_MICROSECONDS);
        }
    }

    private function key(): string
    {
        if (!function_exists('sodium_crypto_secretbox')) {
            throw new GreAuthException('TOKEN_CACHE_UNAVAILABLE', 'El cifrado seguro de tokens GRE no está disponible.');
        }
        $key = $this->encodedKey === null ? false : base64_decode($this->encodedKey, true);
        if ($key === false || strlen($key) !== SODIUM_CRYPTO_SECRETBOX_KEYBYTES) {
            throw new GreAuthException('TOKEN_CACHE_UNAVAILABLE', 'La clave de tokens GRE no está configurada correctamente.');
        }

        return $key;
    }

    /**
     * @param array{tenant:string,ruc:string,environment:string,version:string} $identity
     */
    private function cacheKey(array $identity): string
    {
        return hash('sha256', implode('|', [
            $identity['tenant'],
            $identity['ruc'],
            $identity['environment'],
            $identity['version'],
        ]));
    }

    private function tokenPath(array $identity): string
    {
        return $this->environmentDirectory($identity['tenant'], $identity['ruc'], $identity['environment'])
            . '/' . $this->cacheKey($identity) . '.json';
    }

    private function lockPath(array $identity): string
    {
        return $this->environmentDirectory($identity['tenant'], $identity['ruc'], $identity['environment'])
            . '/' . $this->cacheKey($identity) . '.lock';
    }

    private function environmentDirectory(string $tenant, string $ruc, string $environment): string
    {
        return $this->rucDirectory($tenant, $ruc) . '/' . $environment;
    }

    private function rucDirectory(string $tenant, string $ruc): string
    {
        return $this->root . '/' . $this->segment($tenant) . '/' . $this->segment($ruc);
    }

    private function segment(string $value): string
    {
        $value = trim($value);
        if ($value !== '' && preg_match('/^[A-Za-z0-9._-]{1,80}$/', $value) === 1 && $value !== '.' && $value !== '..') {
            return $value;
        }

        return 'id-' . hash('sha256', $value);
    }

    private function ensureDirectory(string $path): void
    {
        if (!is_dir($path) && !@mkdir($path, self::DIRECTORY_MODE, true) && !is_dir($path)) {
            throw new GreAuthException('TOKEN_CACHE_UNAVAILABLE', 'No se pudo escribir la caché de tokens GRE.');
        }
        @chmod($path, self::DIRECTORY_MODE);
    }

    private function atomicWrite(string $path, string $content): void
    {
        $temporary = @tempnam(dirname($path), '.tmp-');
        if ($temporary === false) {
            throw new GreAuthException('TOKEN_CACHE_UNAVAILABLE', 'No se pudo escribir la caché de tokens GRE.');
        }
        try {
            if (@file_put_contents($temporary, $content, LOCK_EX) === false) {
                throw new GreAuthException('TOKEN_CACHE_UNAVAILABLE', 'No se pudo escribir la caché de tokens GRE.');
            }
            @chmod($temporary, self::FILE_MODE);
            if (!@rename($temporary, $path)) {
                throw new GreAuthException('TOKEN_CACHE_UNAVAILABLE', 'No se pudo reemplazar la caché de tokens GRE.');
            }
            @chmod($path, self::FILE_MODE);
        } catch (\Throwable $exception) {
            if (is_file($temporary)) {
                @unlink($temporary);
            }
            throw $exception;
        }
    }

    private function removeDirectory(string $directory): void
    {
        if (!is_dir($directory)) {
            return;
        }
        foreach (glob($directory . '/*') ?: [] as $entry) {
            if (is_dir($entry)) {
                $this->removeDirectory($entry);
            } else {
                @unlink($entry);
            }
        }
        @rmdir($directory);
    }
}
