<?php

declare(strict_types=1);

namespace Librefact\GreenterAdapter\Gre;

use Greenter\Sunat\GRE\Configuration;

/**
 * Canonical GRE environments and their endpoints.
 *
 * BETA and PRODUCTION are legacy aliases kept for compatibility:
 * - BETA no longer points to SUNAT production; it maps to NUBEFACT_SANDBOX.
 * - PRODUCTION maps to SUNAT_PRODUCTION.
 *
 * There is deliberately no fallback from sandbox to production.
 */
final class GreEnvironment
{
    public const LOCAL_MOCK = 'LOCAL_MOCK';
    public const NUBEFACT_SANDBOX = 'NUBEFACT_SANDBOX';
    public const SUNAT_PRODUCTION = 'SUNAT_PRODUCTION';

    public static function normalize(string $value): string
    {
        $normalized = strtoupper(trim($value));

        return match ($normalized) {
            self::LOCAL_MOCK => self::LOCAL_MOCK,
            self::NUBEFACT_SANDBOX, 'BETA' => self::NUBEFACT_SANDBOX,
            self::SUNAT_PRODUCTION, 'PRODUCTION' => self::SUNAT_PRODUCTION,
            default => throw new \InvalidArgumentException('INVALID_ENVIRONMENT'),
        };
    }

    /**
     * @return array{auth:string,cpe:string}
     */
    public static function endpoints(string $environment): array
    {
        return match (self::normalize($environment)) {
            self::NUBEFACT_SANDBOX => [
                'auth' => 'https://gre-test.nubefact.com/v1',
                'cpe' => 'https://gre-test.nubefact.com/v1',
            ],
            self::SUNAT_PRODUCTION => [
                'auth' => Configuration::HOST_SEGURIDAD,
                'cpe' => Configuration::HOST_CPE,
            ],
            self::LOCAL_MOCK => [
                'auth' => 'local-mock',
                'cpe' => 'local-mock',
            ],
        };
    }

    public static function isProduction(string $environment): bool
    {
        return self::normalize($environment) === self::SUNAT_PRODUCTION;
    }

    /**
     * Credential-store keys for one environment, most specific first.
     *
     * Legacy aliases share a single logical credential entry with their
     * canonical environment (BETA/NUBEFACT_SANDBOX,
     * PRODUCTION/SUNAT_PRODUCTION), so credentials saved under either name
     * satisfy both preflight and emission.
     *
     * @return list<string>
     */
    public static function credentialKeys(string $value): array
    {
        $raw = strtoupper(trim($value));
        $canonical = self::normalize($raw);
        $legacy = match ($canonical) {
            self::NUBEFACT_SANDBOX => 'BETA',
            self::SUNAT_PRODUCTION => 'PRODUCTION',
            default => null,
        };
        $keys = [$raw];
        if ($legacy !== null && $legacy !== $raw) {
            $keys[] = $legacy;
        }
        if ($canonical !== $raw && !in_array($canonical, $keys, true)) {
            $keys[] = $canonical;
        }

        return array_values(array_unique($keys));
    }
}
