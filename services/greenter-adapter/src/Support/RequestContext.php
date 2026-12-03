<?php

declare(strict_types=1);

namespace Librefact\GreenterAdapter\Support;

/**
 * Request-scoped tenant identity.
 *
 * The PHP built-in server resets process state for every request, so a static
 * value is safe there. Under PHP-FPM the router sets it from the authenticated
 * header before dispatch. Tests may pass tenant_id in the payload instead.
 */
final class RequestContext
{
    private static ?string $tenantId = null;

    public const HEADER = 'X-Librefact-Tenant';
    public const DEFAULT_TENANT = '-';

    public static function setTenantId(?string $tenantId): void
    {
        $value = trim((string) $tenantId);
        self::$tenantId = $value === '' ? null : $value;
    }

    public static function reset(): void
    {
        self::$tenantId = null;
    }

    /**
     * @param array<string, mixed>|null $payload
     */
    public static function tenantId(?array $payload = null): string
    {
        // The authenticated header/request context always wins. Payload fields
        // are only a fallback for internal calls and tests.
        if (self::$tenantId !== null) {
            return self::$tenantId;
        }

        $header = $_SERVER['HTTP_X_LIBREFACT_TENANT'] ?? null;
        if (is_string($header) && trim($header) !== '') {
            return self::normalize($header);
        }

        if (is_array($payload)) {
            foreach (['tenant_id', '_tenant_id'] as $key) {
                if (isset($payload[$key]) && trim((string) $payload[$key]) !== '') {
                    return self::normalize((string) $payload[$key]);
                }
            }
        }

        $configured = getenv('LIBREFACT_GRE_TENANT');

        return self::normalize(is_string($configured) ? $configured : null);
    }

    public static function normalize(?string $tenantId): string
    {
        $value = trim((string) $tenantId);

        return $value === '' ? self::DEFAULT_TENANT : $value;
    }
}
