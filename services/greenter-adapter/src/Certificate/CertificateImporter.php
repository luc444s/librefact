<?php

declare(strict_types=1);

namespace Librefact\GreenterAdapter\Certificate;

class CertificateImporter
{
    public const MAX_BYTES = 5 * 1024 * 1024;

    protected function opensslAvailable(): bool
    {
        return extension_loaded('openssl') && function_exists('openssl_pkcs12_read');
    }

    /**
     * @return array{certificate_pem:string, metadata:array<string, mixed>}
     */
    public function import(string $pkcs12Binary, string $password, ?string $filename = null): array
    {
        if (!$this->opensslAvailable()) {
            throw new CertificateException(
                'OPENSSL_UNAVAILABLE',
                'La extensión openssl con soporte PKCS#12 no está disponible.'
            );
        }

        if ($pkcs12Binary === '') {
            throw new CertificateException('INVALID_P12', 'El archivo PKCS#12 está vacío.');
        }

        if (strlen($pkcs12Binary) > self::MAX_BYTES) {
            throw new CertificateException('FILE_TOO_LARGE', 'El archivo PKCS#12 supera los 5 MB.');
        }

        $certificates = [];
        if (!@openssl_pkcs12_read($pkcs12Binary, $certificates, $password)) {
            $certificates = $this->readLegacyPkcs12($pkcs12Binary, $password);
        }

        $certificatePem = $certificates['cert'] ?? '';
        $privateKeyPem = $certificates['pkey'] ?? '';
        if (!is_string($certificatePem) || $certificatePem === '') {
            throw new CertificateException('INVALID_CERTIFICATE', 'El PKCS#12 no contiene un certificado.');
        }
        if (!is_string($privateKeyPem) || $privateKeyPem === '') {
            throw new CertificateException('INVALID_PRIVATE_KEY', 'El PKCS#12 no contiene una clave privada.');
        }

        $parsed = @openssl_x509_parse($certificatePem);
        if (!is_array($parsed)) {
            throw new CertificateException('INVALID_CERTIFICATE', 'El certificado del PKCS#12 no es válido.');
        }

        $notBefore = (int) ($parsed['validFrom_time_t'] ?? 0);
        $notAfter = (int) ($parsed['validTo_time_t'] ?? 0);
        $now = time();
        if ($notBefore > $now) {
            throw new CertificateException('CERTIFICATE_NOT_YET_VALID', 'El certificado aún no es válido.');
        }
        if ($notAfter <= $now) {
            throw new CertificateException('CERTIFICATE_EXPIRED', 'El certificado está vencido.');
        }

        $fingerprint = @openssl_x509_fingerprint($certificatePem, 'sha256', true);
        if (!is_string($fingerprint) || $fingerprint === '') {
            throw new CertificateException('INVALID_CERTIFICATE', 'No se pudo calcular la huella del certificado.');
        }

        $serial = $parsed['serialNumberHex'] ?? $parsed['serialNumber'] ?? '';

        $metadata = [
            'subject' => $this->formatDistinguishedName($parsed['name'] ?? ''),
            'issuer' => $this->formatDistinguishedName($parsed['issuer'] ?? ''),
            'serial' => (string) $serial,
            'not_before' => gmdate('c', $notBefore),
            'not_after' => gmdate('c', $notAfter),
            'fingerprint_sha256' => strtolower(bin2hex($fingerprint)),
            'filename' => $filename,
        ];

        return [
            'certificate_pem' => $certificatePem . $privateKeyPem,
            'metadata' => $metadata,
        ];
    }

    /**
     * OpenSSL 3 disables RC2/3DES in the default provider. SUNAT certificates
     * often use RC2-40-CBC, so retry through the CLI with the legacy provider.
     *
     * @return array{cert:string, pkey:string}
     */
    private function readLegacyPkcs12(string $pkcs12Binary, string $password): array
    {
        if (!function_exists('proc_open')) {
            throw new CertificateException(
                'LEGACY_OPENSSL_UNAVAILABLE',
                'El PKCS#12 usa cifrado legacy y no hay soporte para convertirlo.'
            );
        }

        $temporary = @tempnam(sys_get_temp_dir(), 'librefact-p12-');
        if ($temporary === false) {
            throw new CertificateException('INVALID_P12', 'No se pudo preparar el archivo temporal.');
        }

        try {
            @chmod($temporary, 0600);
            if (@file_put_contents($temporary, $pkcs12Binary) === false) {
                throw new CertificateException('INVALID_P12', 'No se pudo preparar el archivo temporal.');
            }

            $openssl = getenv('LIBREFACT_OPENSSL_BINARY') ?: 'openssl';
            $environment = getenv();
            if (!is_array($environment)) {
                $environment = [];
            }
            $environment['LIBREFACT_PKCS12_PASSWORD'] = $password;

            $descriptors = [
                1 => ['pipe', 'w'],
                2 => ['pipe', 'w'],
            ];
            $process = @proc_open(
                [$openssl, 'pkcs12', '-legacy', '-in', $temporary, '-nodes', '-passin', 'env:LIBREFACT_PKCS12_PASSWORD'],
                $descriptors,
                $pipes,
                null,
                $environment
            );

            if (!is_resource($process)) {
                throw new CertificateException(
                    'LEGACY_OPENSSL_UNAVAILABLE',
                    'El PKCS#12 usa cifrado legacy y no se pudo ejecutar OpenSSL.'
                );
            }

            $stdout = stream_get_contents($pipes[1]);
            $stderr = stream_get_contents($pipes[2]);
            fclose($pipes[1]);
            fclose($pipes[2]);
            $exitCode = proc_close($process);

            if ($exitCode !== 0) {
                if (stripos($stderr, 'Mac verify error') !== false) {
                    throw new CertificateException(
                        'INVALID_P12',
                        'No se pudo abrir el PKCS#12. Verifica el archivo y la contraseña.'
                    );
                }
                if (
                    stripos($stderr, 'legacy') !== false
                    || stripos($stderr, 'unknown option') !== false
                    || stripos($stderr, 'not found') !== false
                ) {
                    throw new CertificateException(
                        'LEGACY_OPENSSL_UNAVAILABLE',
                        'El PKCS#12 usa cifrado legacy y este OpenSSL no puede convertirlo.'
                    );
                }
                throw new CertificateException(
                    'INVALID_P12',
                    'No se pudo abrir el PKCS#12. Verifica el archivo y la contraseña.'
                );
            }

            $certificatePem = '';
            $privateKeyPem = '';
            if (preg_match('/-----BEGIN CERTIFICATE-----.*?-----END CERTIFICATE-----/s', $stdout, $match) === 1) {
                $certificatePem = $match[0] . "\n";
            }
            if (preg_match('/-----BEGIN (?:RSA )?PRIVATE KEY-----.*?-----END (?:RSA )?PRIVATE KEY-----/s', $stdout, $match) === 1) {
                $privateKeyPem = $match[0] . "\n";
            }

            if ($certificatePem === '' || $privateKeyPem === '') {
                throw new CertificateException(
                    'INVALID_P12',
                    'No se pudo extraer el certificado y la clave privada del PKCS#12.'
                );
            }

            return ['cert' => $certificatePem, 'pkey' => $privateKeyPem];
        } finally {
            if (is_file($temporary)) {
                @unlink($temporary);
            }
        }
    }

    /**
     * @return array<string, mixed>
     */
    public function metadataFromPem(string $certificatePem): array
    {
        $parsed = @openssl_x509_parse($certificatePem);
        if (!is_array($parsed)) {
            throw new CertificateException('INVALID_CERTIFICATE', 'El certificado almacenado no es válido.');
        }

        $fingerprint = @openssl_x509_fingerprint($certificatePem, 'sha256', true);
        if (!is_string($fingerprint) || $fingerprint === '') {
            throw new CertificateException('INVALID_CERTIFICATE', 'No se pudo calcular la huella del certificado.');
        }

        return [
            'subject' => $this->formatDistinguishedName($parsed['name'] ?? ''),
            'issuer' => $this->formatDistinguishedName($parsed['issuer'] ?? ''),
            'serial' => (string) ($parsed['serialNumberHex'] ?? $parsed['serialNumber'] ?? ''),
            'not_before' => gmdate('c', (int) ($parsed['validFrom_time_t'] ?? 0)),
            'not_after' => gmdate('c', (int) ($parsed['validTo_time_t'] ?? 0)),
            'fingerprint_sha256' => strtolower(bin2hex($fingerprint)),
        ];
    }

    /**
     * @param mixed $value
     */
    private function formatDistinguishedName($value): string
    {
        if (is_string($value)) {
            return $value;
        }
        if (!is_array($value)) {
            return '';
        }

        $parts = [];
        foreach ($value as $key => $part) {
            $parts[] = $key . '=' . (is_scalar($part) ? (string) $part : json_encode($part));
        }

        return implode(', ', $parts);
    }
}
