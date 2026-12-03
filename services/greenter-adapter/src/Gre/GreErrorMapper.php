<?php

declare(strict_types=1);

namespace Librefact\GreenterAdapter\Gre;

use Greenter\Sunat\GRE\ApiException;
use Librefact\GreenterAdapter\GreAuth\GreAuthException;

/**
 * Stable mapping from HTTP/connectivity failures to transport/tax states.
 * It never includes credentials, tokens or request bodies in its output.
 */
final class GreErrorMapper
{
    /**
     * @return array{code:string,message:string,transport_status:string,tax_status:string,ambiguous:bool,timeout:bool,http_status:int}
     */
    public static function map(\Throwable $exception): array
    {
        if ($exception instanceof GreAuthException) {
            return self::result(
                self::authCode($exception),
                'No se pudo obtener el token de acceso GRE.',
                'TRANSPORT_ERROR',
                'PENDING',
                false,
                false,
                0
            );
        }

        $httpStatus = $exception instanceof ApiException ? (int) $exception->getCode() : 0;
        if ($httpStatus === 0) {
            $message = strtolower($exception->getMessage());
            $class = strtolower($exception::class);
            $timeout = strpos($class, 'timeout') !== false
                || strpos($message, 'timed out') !== false
                || strpos($message, 'timeout') !== false
                || strpos($message, 'curl error 28') !== false;
            if ($timeout) {
                return self::result(
                    'TRANSPORT_TIMEOUT',
                    'SUNAT no respondió dentro del tiempo esperado; la guía queda en conciliación.',
                    'RECONCILING',
                    'UNKNOWN',
                    true,
                    true,
                    $httpStatus
                );
            }

            return self::result(
                'TRANSPORT_UNAVAILABLE',
                'No se pudo contactar a SUNAT; la guía queda en conciliación.',
                'RECONCILING',
                'UNKNOWN',
                true,
                false,
                $httpStatus
            );
        }

        if (in_array($httpStatus, [400, 422], true)) {
            $code = self::sunatCode($exception) ?? 'SUNAT_REJECTED';

            return self::result(
                $code,
                'SUNAT rechazó el comprobante GRE.',
                'TRANSPORT_ERROR',
                'PENDING',
                false,
                false,
                $httpStatus
            );
        }

        if ($httpStatus === 401) {
            return self::result(
                'INVALID_GRE_CREDENTIALS',
                'SUNAT rechazó las credenciales GRE.',
                'TRANSPORT_ERROR',
                'PENDING',
                false,
                false,
                $httpStatus
            );
        }

        if ($httpStatus === 403) {
            return self::result(
                'SUNAT_FORBIDDEN',
                'SUNAT denegó el acceso al servicio GRE.',
                'TRANSPORT_ERROR',
                'PENDING',
                false,
                false,
                $httpStatus
            );
        }

        if ($httpStatus === 429) {
            return self::result(
                'SUNAT_RATE_LIMITED',
                'SUNAT limitó temporalmente las peticiones GRE.',
                'TRANSPORT_ERROR',
                'PENDING',
                false,
                false,
                $httpStatus
            );
        }

        if ($httpStatus >= 500) {
            return self::result(
                'SUNAT_SERVER_ERROR',
                'SUNAT devolvió un error interno; la guía queda en conciliación.',
                'RECONCILING',
                'UNKNOWN',
                true,
                false,
                $httpStatus
            );
        }

        return self::result(
            'TRANSPORT_ERROR',
            'SUNAT devolvió una respuesta no esperada.',
            'TRANSPORT_ERROR',
            'PENDING',
            false,
            false,
            $httpStatus
        );
    }

    private static function authCode(GreAuthException $exception): string
    {
        return match ($exception->errorCode()) {
            'INVALID_GRE_CREDENTIALS' => 'INVALID_GRE_CREDENTIALS',
            'GRE_AUTH_UNAVAILABLE' => 'GRE_AUTH_UNAVAILABLE',
            'GRE_AUTH_RATE_LIMITED' => 'GRE_AUTH_RATE_LIMITED',
            'TOKEN_CACHE_UNAVAILABLE' => 'TOKEN_CACHE_UNAVAILABLE',
            'TOKEN_LOCK_TIMEOUT' => 'TOKEN_LOCK_TIMEOUT',
            'INVALID_ENVIRONMENT' => 'INVALID_ENVIRONMENT',
            default => 'CREDENTIALS_ERROR',
        };
    }

    private static function sunatCode(ApiException $exception): ?string
    {
        $object = $exception->getResponseObject();
        if (is_object($object)) {
            if (method_exists($object, 'getErrors')) {
                $errors = $object->getErrors();
                if (is_array($errors) && isset($errors[0]) && is_object($errors[0]) && method_exists($errors[0], 'getCod')) {
                    $code = (string) $errors[0]->getCod();
                    if ($code !== '') {
                        return $code;
                    }
                }
            }
            if (method_exists($object, 'getCod')) {
                $code = (string) $object->getCod();
                if ($code !== '') {
                    return $code;
                }
            }
        }

        $body = $exception->getResponseBody();
        if (is_string($body) && $body !== '') {
            $decoded = json_decode($body, true);
            if (is_array($decoded)) {
                $candidate = $decoded['errors'][0]['cod'] ?? ($decoded['cod'] ?? null);
                if (is_string($candidate) && $candidate !== '') {
                    return $candidate;
                }
            }
        }

        return null;
    }

    /**
     * @return array{code:string,message:string,transport_status:string,tax_status:string,ambiguous:bool,timeout:bool,http_status:int}
     */
    private static function result(
        string $code,
        string $message,
        string $transportStatus,
        string $taxStatus,
        bool $ambiguous,
        bool $timeout,
        int $httpStatus
    ): array {
        return [
            'code' => $code,
            'message' => $message,
            'transport_status' => $transportStatus,
            'tax_status' => $taxStatus,
            'ambiguous' => $ambiguous,
            'timeout' => $timeout,
            'http_status' => $httpStatus,
        ];
    }
}
