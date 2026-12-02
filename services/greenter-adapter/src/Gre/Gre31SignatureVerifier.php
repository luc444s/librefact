<?php

declare(strict_types=1);

namespace Librefact\GreenterAdapter\Gre;

use Greenter\XMLSecLibs\Sunat\SignedXml;

/**
 * Cryptographically verifies a signed GRE XML before it is compressed/sent.
 *
 * The signature must remain untouched after this verification: no node may be
 * edited once the pipeline reaches the ZIP step.
 */
final class Gre31SignatureVerifier
{
    public function verify(string $signedXml, string $certificatePem): bool
    {
        if (strpos($signedXml, '<ds:Signature') === false) {
            return false;
        }

        try {
            $verifier = new SignedXml();
            $verifier->setCertificate($certificatePem);

            return $verifier->verifyXml($signedXml) === true;
        } catch (\Throwable $exception) {
            return false;
        }
    }

    public function assertValid(string $signedXml, string $certificatePem): void
    {
        if (!$this->verify($signedXml, $certificatePem)) {
            throw new \RuntimeException('SIGNATURE_INVALID: la firma criptográfica no pudo verificarse.');
        }
    }
}
