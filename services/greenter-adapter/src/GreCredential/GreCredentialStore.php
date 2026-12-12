<?php

declare(strict_types=1);

namespace Librefact\GreenterAdapter\GreCredential;

use Librefact\GreenterAdapter\Gre\GreEnvironment;

final class GreCredentialStore
{
    private const DIRECTORY_MODE = 0700;
    private const FILE_MODE = 0600;
    private string $root;
    private ?string $encodedKey;

    public function __construct(?string $root = null, ?string $encodedKey = null)
    {
        $repositoryRoot = dirname(__DIR__, 4);
        $configuredRoot = $root;
        if ($configuredRoot === null) {
            $value = getenv('LIBREFACT_GRE_CREDENTIAL_STORE');
            $configuredRoot = is_string($value) && $value !== '' ? $value : null;
        }
        if ($configuredRoot === null) {
            $this->root = $repositoryRoot . '/secrets/gre';
        } else {
            if ($configuredRoot === '' || $configuredRoot[0] !== '/') {
                throw new GreCredentialException('INVALID_STORE_ROOT', 'El almacén GRE debe usar una ruta absoluta.');
            }
            $normalized = rtrim($configuredRoot, '/');
            if ($normalized === $repositoryRoot || strpos($normalized . '/', $repositoryRoot . '/') === 0) {
                throw new GreCredentialException('INVALID_STORE_ROOT', 'El almacén GRE no puede estar dentro del repositorio.');
            }
            $this->root = $normalized;
        }
        if ($encodedKey === null) {
            $value = getenv('LIBREFACT_GRE_SECRET_KEY');
            $encodedKey = is_string($value) && $value !== '' ? $value : null;
        }
        $this->encodedKey = $encodedKey;
    }

    public function root(): string { return $this->root; }

    public function store(string $ruc, string $environment, string $clientId, string $clientSecret): array
    {
        $environment = $this->environment($environment);
        if (trim($clientId) === '' || trim($clientSecret) === '') {
            throw new GreCredentialException('INVALID_CREDENTIALS', 'Las credenciales GRE son obligatorias.');
        }
        $key = $this->key();
        $nonce = random_bytes(SODIUM_CRYPTO_SECRETBOX_NONCEBYTES);
        $plaintext = json_encode(['client_id' => $clientId, 'client_secret' => $clientSecret], JSON_UNESCAPED_SLASHES);
        if ($plaintext === false) {
            throw new GreCredentialException('ENCRYPTION_FAILED', 'No se pudieron proteger las credenciales GRE.');
        }
        $updatedAt = gmdate('c');
        $blob = json_encode([
            'version' => 1,
            'nonce' => base64_encode($nonce),
            'ciphertext' => base64_encode(sodium_crypto_secretbox($plaintext, $nonce, $key)),
            'updated_at' => $updatedAt,
            'credential_version' => bin2hex(random_bytes(16)),
        ], JSON_UNESCAPED_SLASHES);
        sodium_memzero($plaintext);
        if ($blob === false) {
            throw new GreCredentialException('ENCRYPTION_FAILED', 'No se pudieron proteger las credenciales GRE.');
        }
        $directory = $this->directory($ruc);
        $this->ensureDirectory($this->root);
        $this->ensureDirectory($directory);
        $this->atomicWrite($directory . '/' . $environment . '.json', $blob);
        return $this->metadata($ruc, $environment);
    }

    public function metadata(string $ruc, string $environment): array
    {
        $environment = $this->environment($environment);
        $found = $this->find($ruc, $environment);
        return [
            'environment' => $environment,
            'ruc' => $ruc,
            'configured' => $found !== null,
            'updated_at' => $found === null ? null : ($found['data']['updated_at'] ?? null),
        ];
    }

    /** @return array{client_id:string,client_secret:string} */
    public function resolve(string $ruc, string $environment): array
    {
        $environment = $this->environment($environment);
        $found = $this->find($ruc, $environment);
        if ($found === null) {
            throw new GreCredentialException('GRE_CREDENTIALS_NOT_FOUND', 'No hay credenciales GRE configuradas.');
        }
        $data = $found['data'];
        $key = $this->key();
        $nonce = base64_decode((string) ($data['nonce'] ?? ''), true);
        $ciphertext = base64_decode((string) ($data['ciphertext'] ?? ''), true);
        if ($nonce === false || strlen($nonce) !== SODIUM_CRYPTO_SECRETBOX_NONCEBYTES || $ciphertext === false) {
            throw new GreCredentialException('GRE_CREDENTIALS_CORRUPTED', 'Las credenciales GRE no se pueden descifrar.');
        }
        $plaintext = sodium_crypto_secretbox_open($ciphertext, $nonce, $key);
        if ($plaintext === false) {
            throw new GreCredentialException('GRE_CREDENTIALS_CORRUPTED', 'Las credenciales GRE no se pueden descifrar.');
        }
        $credentials = json_decode($plaintext, true);
        sodium_memzero($plaintext);
        if (!is_array($credentials) || !isset($credentials['client_id'], $credentials['client_secret'])) {
            throw new GreCredentialException('GRE_CREDENTIALS_CORRUPTED', 'Las credenciales GRE no se pueden descifrar.');
        }
        return ['client_id' => (string) $credentials['client_id'], 'client_secret' => (string) $credentials['client_secret']];
    }

    /**
     * Opaque token-cache version. Rotates on every store() call.
     */
    public function version(string $ruc, string $environment): string
    {
        $environment = $this->environment($environment);
        $found = $this->find($ruc, $environment);
        if ($found === null) {
            throw new GreCredentialException('GRE_CREDENTIALS_NOT_FOUND', 'No hay credenciales GRE configuradas.');
        }
        $path = $found['path'];
        $data = $found['data'];
        $version = $data['credential_version'] ?? null;
        if (is_string($version) && $version !== '') {
            return $version;
        }
        $updatedAt = $data['updated_at'] ?? null;
        $mtime = @filemtime($path);

        return hash('sha256', (is_string($updatedAt) ? $updatedAt : '') . '|' . (is_int($mtime) ? $mtime : 0) . '|' . $path);
    }

    public function delete(string $ruc, string $environment): bool
    {
        $environment = $this->environment($environment);
        $deleted = false;
        foreach (GreEnvironment::credentialKeys($environment) as $key) {
            $path = $this->path($ruc, $key);
            if (!is_file($path)) {
                continue;
            }
            if (!@unlink($path) || is_file($path)) {
                throw new GreCredentialException('STORE_DELETE_FAILED', 'No se pudieron eliminar las credenciales GRE.');
            }
            $deleted = true;
        }

        return $deleted;
    }

    /**
     * @return array{path:string,data:array<string,mixed>}|null
     */
    private function find(string $ruc, string $environment): ?array
    {
        foreach (GreEnvironment::credentialKeys($environment) as $key) {
            $path = $this->path($ruc, $key);
            $data = $this->envelope($path);
            if ($data !== null) {
                return ['path' => $path, 'data' => $data];
            }
        }

        return null;
    }

    private function key(): string
    {
        if (!function_exists('sodium_crypto_secretbox')) {
            throw new GreCredentialException('SODIUM_UNAVAILABLE', 'El cifrado seguro GRE no está disponible.');
        }
        $key = $this->encodedKey === null ? false : base64_decode($this->encodedKey, true);
        if ($key === false || strlen($key) !== SODIUM_CRYPTO_SECRETBOX_KEYBYTES) {
            throw new GreCredentialException('INVALID_SECRET_KEY', 'La clave maestra GRE no está configurada correctamente.');
        }
        return $key;
    }

    private function environment(string $environment): string
    {
        $normalized = strtoupper(trim($environment));
        if (!in_array($normalized, [
            'BETA',
            'PRODUCTION',
            'LOCAL_MOCK',
            'NUBEFACT_SANDBOX',
            'SUNAT_PRODUCTION',
        ], true)) {
            throw new GreCredentialException('INVALID_ENVIRONMENT', 'El entorno GRE no es válido.');
        }
        return $normalized;
    }

    private function directory(string $ruc): string
    {
        if (preg_match('/^[0-9]{11}$/', $ruc) !== 1) {
            throw new GreCredentialException('INVALID_RUC', 'El RUC debe tener 11 dígitos.');
        }
        return $this->root . '/' . $ruc;
    }

    private function path(string $ruc, string $environment): string { return $this->directory($ruc) . '/' . $environment . '.json'; }

    private function envelope(string $path): ?array
    {
        if (!is_file($path)) { return null; }
        $data = json_decode((string) @file_get_contents($path), true);
        if (!is_array($data)) {
            throw new GreCredentialException('GRE_CREDENTIALS_CORRUPTED', 'Las credenciales GRE no se pueden leer.');
        }
        return $data;
    }

    private function ensureDirectory(string $path): void
    {
        if (!is_dir($path) && !@mkdir($path, self::DIRECTORY_MODE, true) && !is_dir($path)) {
            throw new GreCredentialException('STORE_WRITE_FAILED', 'No se pudo escribir el almacén GRE.');
        }
        @chmod($path, self::DIRECTORY_MODE);
    }

    private function atomicWrite(string $path, string $content): void
    {
        $temporary = @tempnam(dirname($path), '.tmp-');
        if ($temporary === false) { throw new GreCredentialException('STORE_WRITE_FAILED', 'No se pudo escribir el almacén GRE.'); }
        try {
            if (@file_put_contents($temporary, $content, LOCK_EX) === false) { throw new GreCredentialException('STORE_WRITE_FAILED', 'No se pudo escribir el almacén GRE.'); }
            @chmod($temporary, self::FILE_MODE);
            if (!@rename($temporary, $path)) { throw new GreCredentialException('STORE_WRITE_FAILED', 'No se pudo reemplazar el almacén GRE.'); }
            @chmod($path, self::FILE_MODE);
        } catch (\Throwable $exception) {
            if (is_file($temporary)) { @unlink($temporary); }
            throw $exception;
        }
    }
}
