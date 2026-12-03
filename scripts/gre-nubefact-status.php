<?php

declare(strict_types=1);

$root = dirname(__DIR__);
require $root.'/services/greenter-adapter/vendor/autoload.php';

use Greenter\Api\ApiFactory;
use Greenter\Api\InMemoryStore;
use Greenter\Sunat\GRE\Api\AuthApi;
use Greenter\Sunat\GRE\Configuration;
use GuzzleHttp\Client;
use Librefact\GreenterAdapter\Gre\GreDespatchStatus;

if ($argc !== 2 || trim($argv[1]) === '') {
    fwrite(STDERR, "usage: php scripts/gre-nubefact-status.php <ticket>\n");
    exit(2);
}

$ruc = '20161515648';
$url = 'https://gre-test.nubefact.com/v1';
$client = new Client();
$auth = new AuthApi($client, (new Configuration())->setHost($url));
$factory = new ApiFactory($auth, $client, new InMemoryStore(), $url);
$api = $factory->create(
    getenv('LIBREFACT_NUBEFACT_CLIENT_ID') ?: 'test-85e5b0ae-255c-4891-a595-0b98c65c9854',
    getenv('LIBREFACT_NUBEFACT_CLIENT_SECRET') ?: 'test-Hty/M6QshYvPgItX2P0+Kw==',
    $ruc.'MODDATOS',
    'MODDATOS'
);
$result = (new GreDespatchStatus(null, null, $api))->status([
    'ticket' => $argv[1],
    'issuer_ruc' => $ruc,
    'environment' => 'NUBEFACT_SANDBOX',
]);
echo json_encode($result, JSON_UNESCAPED_SLASHES)."\n";
