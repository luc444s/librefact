<?php

declare(strict_types=1);

namespace Librefact\GreenterAdapter\Certificate;

final class CertificateStore
{
    private const DIRECTORY_MODE = 0700;
    private const FILE_MODE = 0600;

    /** @var string */
    private $root;

    /** @var CertificateImporter */
    private $importer;

    public function __construct(?string $root = null, ?CertificateImporter $importer = null)
    {
        $repositoryRoot = dirname(__DIR__, 4);
        $override = $root;
        if ($override === null) {
            $fromEnvironment = getenv('LIBREFACT_SUNAT_CERT_STORE');
            $override = is_string($fromEnvironment) && $fromEnvironment !== '' ? $fromEnvironment : null;
        }

        if ($override !== null) {
            if ($override === '' || $override[0] !== '/') {
                throw new CertificateException(
                    'INVALID_STORE_ROOT',
                    'LIBREFACT_SUNAT_CERT_STORE debe ser una ruta absoluta.'
                );
            }
            $normalized = rtrim($override, '/');
            if ($normalized === $repositoryRoot || strpos($normalized . '/', $repositoryRoot . '/') === 0) {
                throw new CertificateException(
                    'INVALID_STORE_ROOT',
                    'LIBREFACT_SUNAT_CERT_STORE no puede estar dentro del repositorio.'
                );
            }
            $this->root = $normalized;
        } else {
            $this->root = $repositoryRoot . '/secrets/sunat';
        }

        $this->importer = $importer ?? new CertificateImporter();
    }

    public function root(): string
    {
        return $this->root;
    }

    /**
     * @param array{sol_user:string, sol_password:string} $credentials
     */
    public function store(string $ruc, string $certificatePem, array $credentials): void
    {
        $this->assertRuc($ruc);
        $directory = $this->directoryFor($ruc);
        $this->ensureDirectory($this->root);
        $this->ensureDirectory($directory);

        $credentialsJson = json_encode([
            'sol_user' => (string) ($credentials['sol_user'] ?? ''),
            'sol_password' => (string) ($credentials['sol_password'] ?? ''),
        ], JSON_UNESCAPED_SLASHES);
        if ($credentialsJson === false) {
            throw new CertificateException('STORE_WRITE_FAILED', 'No se pudieron serializar las credenciales.');
        }

        $this->atomicWrite($directory . '/credentials.json', $credentialsJson);
        $this->atomicWrite($directory . '/certificate.pem', $certificatePem);
    }

    public function has(string $ruc): bool
    {
        $this->assertRuc($ruc);

        return is_file($this->directoryFor($ruc) . '/certificate.pem');
    }

    /**
     * @return array{certificate_pem:string, sol_user:string, sol_password:string}|null
     */
    public function read(string $ruc): ?array
    {
        $this->assertRuc($ruc);
        $directory = $this->directoryFor($ruc);
        $certificatePath = $directory . '/certificate.pem';
        if (!is_file($certificatePath)) {
            return null;
        }

        $certificatePem = file_get_contents($certificatePath);
        if ($certificatePem === false || $certificatePem === '') {
            return null;
        }

        $solUser = '';
        $solPassword = '';
        $credentialsPath = $directory . '/credentials.json';
        if (is_file($credentialsPath)) {
            $credentials = json_decode((string) file_get_contents($credentialsPath), true);
            if (is_array($credentials)) {
                $solUser = (string) ($credentials['sol_user'] ?? '');
                $solPassword = (string) ($credentials['sol_password'] ?? '');
            }
        }

        return [
            'certificate_pem' => $certificatePem,
            'sol_user' => $solUser,
            'sol_password' => $solPassword,
        ];
    }

    /**
     * @return array<string, mixed>|null
     */
    public function metadata(string $ruc): ?array
    {
        $material = $this->read($ruc);
        if ($material === null) {
            return null;
        }

        $metadata = $this->importer->metadataFromPem($material['certificate_pem']);
        $metadata['ruc'] = $ruc;
        $metadata['sol_user'] = $material['sol_user'];
        $metadata['filename'] = null;
        $metadata['uploaded_at'] = gmdate('c', (int) filemtime($this->directoryFor($ruc) . '/certificate.pem'));

        return $metadata;
    }

    public function delete(string $ruc): bool
    {
        $this->assertRuc($ruc);
        $directory = $this->directoryFor($ruc);
        if (!is_dir($directory)) {
            return false;
        }

        $entries = scandir($directory);
        if ($entries !== false) {
            foreach ($entries as $entry) {
                if ($entry === '.' || $entry === '..') {
                    continue;
                }
                $path = $directory . '/' . $entry;
                if (is_file($path)) {
                    @unlink($path);
                }
            }
        }

        return @rmdir($directory);
    }

    private function directoryFor(string $ruc): string
    {
        return $this->root . '/' . $ruc;
    }

    private function assertRuc(string $ruc): void
    {
        if (!preg_match('/^[0-9]{11}$/', $ruc)) {
            throw new CertificateException('INVALID_RUC', 'El RUC debe tener 11 dígitos.');
        }
    }

    private function ensureDirectory(string $path): void
    {
        if (!is_dir($path) && !@mkdir($path, self::DIRECTORY_MODE, true) && !is_dir($path)) {
            throw new CertificateException('STORE_WRITE_FAILED', 'No se pudo crear el directorio del certificado.');
        }
        @chmod($path, self::DIRECTORY_MODE);
    }

    private function atomicWrite(string $path, string $content): void
    {
        $temporary = @tempnam(dirname($path), '.tmp-');
        if ($temporary === false) {
            throw new CertificateException('STORE_WRITE_FAILED', 'No se pudo crear el archivo temporal.');
        }

        try {
            if (@file_put_contents($temporary, $content) === false) {
                throw new CertificateException('STORE_WRITE_FAILED', 'No se pudo escribir el archivo temporal.');
            }
            @chmod($temporary, self::FILE_MODE);
            if (!@rename($temporary, $path)) {
                throw new CertificateException('STORE_WRITE_FAILED', 'No se pudo reemplazar el archivo del certificado.');
            }
            @chmod($path, self::FILE_MODE);
        } catch (\Throwable $exception) {
            if (is_file($temporary)) {
                @unlink($temporary);
            }
            throw $exception;
        }
    }
}
