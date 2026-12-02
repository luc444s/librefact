<?php

declare(strict_types=1);

namespace Librefact\GreenterAdapter\Certificate;

final class SigningMaterialResolver
{
    /** @var CertificateStore */
    private $store;

    public function __construct(?CertificateStore $store = null)
    {
        $this->store = $store ?? new CertificateStore();
    }

    /**
     * @return array{certificate_pem:string, sol_user:string, sol_password:string, source:string}
     */
    public function resolve(string $ruc): array
    {
        if ($ruc !== '' && preg_match('/^[0-9]{11}$/', $ruc)) {
            $material = $this->store->read($ruc);
            if ($material !== null && $material['certificate_pem'] !== '') {
                return [
                    'certificate_pem' => $material['certificate_pem'],
                    'sol_user' => $material['sol_user'] !== ''
                        ? $material['sol_user']
                        : (getenv('LIBREFACT_SUNAT_SOL_USER') ?: ''),
                    'sol_password' => $material['sol_password'] !== ''
                        ? $material['sol_password']
                        : (getenv('LIBREFACT_SUNAT_SOL_PASSWORD') ?: ''),
                    'source' => 'store',
                ];
            }
        }

        return [
            'certificate_pem' => $this->environmentCertificate(),
            'sol_user' => getenv('LIBREFACT_SUNAT_SOL_USER') ?: '',
            'sol_password' => getenv('LIBREFACT_SUNAT_SOL_PASSWORD') ?: '',
            'source' => 'env',
        ];
    }

    private function environmentCertificate(): string
    {
        $certPath = getenv('LIBREFACT_SUNAT_CERT_PATH') ?: '';
        if ($certPath === '') {
            $certPath = getenv('LIBREFACT_SUNAT_CERTIFICATE_PEM_PATH') ?: '';
        }

        if ($certPath !== '' && is_file($certPath)) {
            $content = file_get_contents($certPath);
            if (is_string($content) && $content !== '') {
                return $content;
            }
        }

        return getenv('LIBREFACT_SUNAT_CERT_PEM') ?: '';
    }
}
