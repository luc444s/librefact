<?php

declare(strict_types=1);

namespace Librefact\GreenterAdapter\Gre;

use Greenter\Sunat\GRE\Api\CpeApi;
use Greenter\Sunat\GRE\Api\CpeApiInterface;
use Greenter\Sunat\GRE\Configuration;
use GuzzleHttp\Client;
use GuzzleHttp\ClientInterface;

/**
 * Builds a fresh CPE client for a specific access token.
 */
final class GreCpeClientFactory
{
    public function create(string $cpeEndpoint, string $accessToken, ?ClientInterface $client = null): CpeApiInterface
    {
        $configuration = (new Configuration())
            ->setHost($cpeEndpoint)
            ->setAccessToken($accessToken);

        if ($client === null) {
            $client = new Client([
                'timeout' => $this->envFloat('LIBREFACT_GRE_HTTP_TIMEOUT', 60.0),
                'connect_timeout' => $this->envFloat('LIBREFACT_GRE_HTTP_CONNECT_TIMEOUT', 10.0),
            ]);
        }

        return new CpeApi($client, $configuration);
    }

    private function envFloat(string $name, float $default): float
    {
        $value = getenv($name);
        if (!is_string($value) || !is_numeric($value)) {
            return $default;
        }

        return max(1.0, (float) $value);
    }
}
