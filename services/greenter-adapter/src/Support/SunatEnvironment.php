<?php

declare(strict_types=1);

namespace Librefact\GreenterAdapter\Support;

/**
 * Single source of truth for the deployment SUNAT environment.
 *
 * The adapter never falls back to an implicit environment: a missing or
 * invalid LIBREFACT_SUNAT_ENV is a configuration error.
 */
final class SunatEnvironment
{
    public static function value(): ?string
    {
        $value = getenv('LIBREFACT_SUNAT_ENV');
        if (!is_string($value) || trim($value) === '') {
            return null;
        }

        $normalized = strtolower(trim($value));

        return in_array($normalized, ['beta', 'production'], true) ? $normalized : null;
    }

    public static function required(): string
    {
        $value = self::value();
        if ($value === null) {
            throw new \RuntimeException('LIBREFACT_SUNAT_ENV debe estar definido como beta o production.');
        }

        return $value;
    }
}
