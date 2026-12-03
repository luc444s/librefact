<?php

declare(strict_types=1);

namespace Librefact\GreenterAdapter\GreAuth;

use Greenter\Sunat\GRE\Api\AuthApi;
use Greenter\Sunat\GRE\ApiException;
use Greenter\Sunat\GRE\Configuration;
use GuzzleHttp\Client;
use Librefact\GreenterAdapter\Gre\GreEnvironment;

/**
 * OAuth2 password grant against SUNAT's security platform.
 *
 * The fetcher never logs or serializes credentials. Only the access token and
 * the real expires_in value leave this class.
 */
final class SunatTokenFetcher implements GreTokenFetcher
{
    private const DEFAULT_SCOPE = 'https://api-cpe.sunat.gob.pe';

    /** @var callable|null */
    private $clientFactory;

    public function __construct(?callable $clientFactory = null)
    {
        $this->clientFactory = $clientFactory;
    }

    public function fetch(
        string $ruc,
        string $environment,
        string $clientId,
        string $clientSecret,
        string $solUser,
        string $solPassword
    ): array {
        $environment = GreEnvironment::normalize($environment);
        if ($environment === GreEnvironment::LOCAL_MOCK) {
            throw new GreAuthException('INVALID_GRE_CREDENTIALS', 'LOCAL_MOCK no permite autenticación real.');
        }

        $scope = getenv('LIBREFACT_GRE_OAUTH_SCOPE');
        $scope = is_string($scope) && $scope !== '' ? $scope : self::DEFAULT_SCOPE;
        $client = $this->clientFactory !== null
            ? ($this->clientFactory)()
            : new Client([
                'timeout' => $this->envFloat('LIBREFACT_GRE_AUTH_TIMEOUT', 20.0),
                'connect_timeout' => $this->envFloat('LIBREFACT_GRE_HTTP_CONNECT_TIMEOUT', 10.0),
            ]);
        $auth = new AuthApi($client, (new Configuration())->setHost($this->authEndpoint($environment)));

        try {
            $token = $auth->getToken(
                'password',
                $scope,
                $clientId,
                $clientSecret,
                $ruc . $solUser,
                $solPassword
            );
        } catch (ApiException $exception) {
            if (in_array((int) $exception->getCode(), [400, 401, 403], true)) {
                throw new GreAuthException('INVALID_GRE_CREDENTIALS', 'SUNAT rechazó las credenciales GRE.', $exception);
            }
            if ((int) $exception->getCode() === 429) {
                throw new GreAuthException('GRE_AUTH_RATE_LIMITED', 'SUNAT limitó temporalmente la autenticación GRE.', $exception);
            }
            throw new GreAuthException('GRE_AUTH_UNAVAILABLE', 'No se pudo autenticar contra SUNAT.', $exception);
        } catch (\Throwable $exception) {
            throw new GreAuthException('GRE_AUTH_UNAVAILABLE', 'No se pudo autenticar contra SUNAT.', $exception);
        }

        $accessToken = $token->getAccessToken();
        $expiresIn = $token->getExpiresIn();
        if (!is_string($accessToken) || $accessToken === '' || !is_int($expiresIn) || $expiresIn <= 0) {
            throw new GreAuthException('INVALID_GRE_CREDENTIALS', 'SUNAT no devolvió un token válido.');
        }

        return ['access_token' => $accessToken, 'expires_in' => $expiresIn];
    }

    private function envFloat(string $name, float $default): float
    {
        $value = getenv($name);
        if (!is_string($value) || !is_numeric($value)) {
            return $default;
        }

        return max(1.0, (float) $value);
    }

    private function authEndpoint(string $environment): string
    {
        $defaults = GreEnvironment::endpoints($environment);
        $specific = getenv('LIBREFACT_GRE_AUTH_ENDPOINT_' . $environment);
        if (is_string($specific) && $specific !== '') {
            return $specific;
        }
        $configured = getenv('LIBREFACT_GRE_AUTH_ENDPOINT');

        return is_string($configured) && $configured !== '' ? $configured : $defaults['auth'];
    }
}
