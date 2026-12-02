<?php

declare(strict_types=1);

final class CertificateTestFactory
{
    /**
     * @return array{p12:string, certificate_pem:string, private_key_pem:string, fingerprint_sha256:string}
     */
    public static function make(string $password = 'secret', int $days = 2): array
    {
        $key = openssl_pkey_new([
            'private_key_bits' => 2048,
            'private_key_type' => OPENSSL_KEYTYPE_RSA,
        ]);
        if ($key === false) {
            throw new \RuntimeException('Cannot create test private key.');
        }

        $csr = openssl_csr_new(['commonName' => 'LIBREFACT CERT TEST'], $key, ['digest_alg' => 'sha256']);
        if ($csr === false) {
            throw new \RuntimeException('Cannot create test CSR.');
        }

        $certificate = openssl_csr_sign($csr, null, $key, max(0, $days), ['digest_alg' => 'sha256']);
        if ($certificate === false) {
            throw new \RuntimeException('Cannot sign test certificate.');
        }

        $certificatePem = '';
        $privateKeyPem = '';
        $pkcs12 = '';
        if (!openssl_x509_export($certificate, $certificatePem)) {
            throw new \RuntimeException('Cannot export test certificate.');
        }
        if (!openssl_pkey_export($key, $privateKeyPem)) {
            throw new \RuntimeException('Cannot export test private key.');
        }
        if (!openssl_pkcs12_export($certificate, $pkcs12, $key, $password)) {
            throw new \RuntimeException('Cannot export test PKCS#12.');
        }

        $rawFingerprint = openssl_x509_fingerprint($certificatePem, 'sha256', true);
        if (!is_string($rawFingerprint)) {
            throw new \RuntimeException('Cannot compute test fingerprint.');
        }

        return [
            'p12' => $pkcs12,
            'certificate_pem' => $certificatePem,
            'private_key_pem' => $privateKeyPem,
            'fingerprint_sha256' => strtolower(bin2hex($rawFingerprint)),
        ];
    }

    public static function temporaryStoreRoot(): string
    {
        $path = sys_get_temp_dir() . '/librefact-cert-test-' . bin2hex(random_bytes(8));
        if (!mkdir($path, 0700, true) && !is_dir($path)) {
            throw new \RuntimeException('Cannot create temporary store root.');
        }

        return $path;
    }

    /**
     * Build a PKCS#12 using RC2/3DES, the legacy format SUNAT often ships.
     *
     * @return array{p12:string, certificate_pem:string, private_key_pem:string, fingerprint_sha256:string}
     */
    public static function makeLegacy(string $password = 'secret'): array
    {
        $fixture = self::make($password);
        $directory = self::temporaryStoreRoot();
        $certificatePath = $directory . '/certificate.pem';
        $keyPath = $directory . '/private.key';
        $p12Path = $directory . '/legacy.p12';

        try {
            file_put_contents($certificatePath, $fixture['certificate_pem']);
            file_put_contents($keyPath, $fixture['private_key_pem']);
            @chmod($certificatePath, 0600);
            @chmod($keyPath, 0600);

            $environment = getenv();
            if (!is_array($environment)) {
                $environment = [];
            }
            $environment['LIBREFACT_TEST_P12_PASSWORD'] = $password;

            $openssl = getenv('LIBREFACT_OPENSSL_BINARY') ?: 'openssl';
            $process = @proc_open(
                [
                    $openssl,
                    'pkcs12',
                    '-legacy',
                    '-export',
                    '-in',
                    $certificatePath,
                    '-inkey',
                    $keyPath,
                    '-out',
                    $p12Path,
                    '-passout',
                    'env:LIBREFACT_TEST_P12_PASSWORD',
                    '-certpbe',
                    'RC2-40-CBC',
                    '-keypbe',
                    'PBE-SHA1-3DES',
                ],
                [
                    0 => ['pipe', 'r'],
                    1 => ['pipe', 'w'],
                    2 => ['pipe', 'w'],
                ],
                $pipes,
                null,
                $environment
            );

            if (!is_resource($process)) {
                throw new \RuntimeException('Cannot execute openssl for legacy PKCS#12.');
            }

            fclose($pipes[0]);
            stream_get_contents($pipes[1]);
            $stderr = stream_get_contents($pipes[2]);
            fclose($pipes[1]);
            fclose($pipes[2]);
            $exitCode = proc_close($process);

            if ($exitCode !== 0 || !is_file($p12Path)) {
                throw new \RuntimeException('Cannot create legacy PKCS#12: ' . trim((string) $stderr));
            }

            $fixture['p12'] = (string) file_get_contents($p12Path);

            return $fixture;
        } finally {
            self::removeDirectory($directory);
        }
    }

    public static function removeDirectory(string $path): void
    {
        if (!is_dir($path)) {
            return;
        }

        $entries = scandir($path);
        if ($entries !== false) {
            foreach ($entries as $entry) {
                if ($entry === '.' || $entry === '..') {
                    continue;
                }
                $child = $path . '/' . $entry;
                if (is_dir($child)) {
                    self::removeDirectory($child);
                } elseif (is_file($child)) {
                    @unlink($child);
                }
            }
        }
        @rmdir($path);
    }
}
