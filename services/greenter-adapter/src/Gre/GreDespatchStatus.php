<?php

declare(strict_types=1);

namespace Librefact\GreenterAdapter\Gre;

use Greenter\Api\ApiFactory;
use Greenter\Api\GreSender;
use Greenter\Api\InMemoryStore;
use Greenter\Model\Response\BillResult;
use Greenter\Sunat\GRE\Api\AuthApi;
use Greenter\Sunat\GRE\Api\CpeApiInterface;
use Greenter\Sunat\GRE\Configuration;
use GuzzleHttp\Client;

/**
 * Read-only GRE ticket consultation. This class has no send capability and can
 * never re-emit a document.
 */
final class GreDespatchStatus
{
    /** @var object|null */
    private $materialResolver;

    /** @var object|null */
    private $credentialStore;

    /** @var object|null */
    private $api;

    /** @var callable|null */
    private $apiFactory;

    public function __construct(
        ?object $materialResolver = null,
        ?object $credentialStore = null,
        ?object $api = null,
        ?callable $apiFactory = null
    ) {
        $this->materialResolver = $materialResolver;
        $this->credentialStore = $credentialStore;
        $this->api = $api;
        $this->apiFactory = $apiFactory;
    }

    /**
     * @param array<string, mixed> $payload
     * @return array<string, mixed>
     */
    public function status(array $payload): array
    {
        $ticket = isset($payload['ticket']) ? trim((string) $payload['ticket']) : '';
        $ruc = isset($payload['issuer_ruc']) ? (string) $payload['issuer_ruc'] : '';
        try {
            $environment = GreEnvironment::normalize(
                isset($payload['environment']) ? (string) $payload['environment'] : ''
            );
        } catch (\Throwable $exception) {
            return $this->response('RECONCILING', 'UNKNOWN', null, 'INVALID_STATUS_REQUEST', 'La consulta GRE requiere ticket, RUC y entorno válidos.');
        }
        if ($ticket === '' || preg_match('/^[0-9]{11}$/', $ruc) !== 1) {
            return $this->response('RECONCILING', 'UNKNOWN', null, 'INVALID_STATUS_REQUEST', 'La consulta GRE requiere ticket, RUC y entorno válidos.');
        }

        try {
            $api = $this->api($ruc, $environment);
            $result = (new GreSender($api))->status($ticket);
        } catch (\Throwable $exception) {
            return $this->response('RECONCILING', 'UNKNOWN', null, 'STATUS_CONSULTATION_ERROR', $exception->getMessage());
        }

        if (!$result instanceof BillResult) {
            return $this->response('RECONCILING', 'UNKNOWN', null, 'INVALID_STATUS_RESPONSE', 'SUNAT no devolvió un estado válido.');
        }

        $code = $result->getCode() !== null ? (string) $result->getCode() : null;
        $cdr = $result->getCdrResponse();
        $description = $cdr !== null ? (string) $cdr->getDescription() : null;
        $notes = $cdr !== null ? ($cdr->getNotes() ?: []) : [];
        $cdrZip = $result->getCdrZip();
        $cdrBase64 = is_string($cdrZip) && $cdrZip !== '' ? base64_encode($cdrZip) : null;

        if ($code === '98') {
            return $this->response('SENT', 'PENDING', '98', null, $description, $notes, $cdrBase64, [], $cdrZip);
        }
        if ($code === '0') {
            $tax = $notes === [] ? 'ACCEPTED' : 'ACCEPTED_WITH_OBSERVATIONS';

            return $this->response('DELIVERED', $tax, '0', null, $description, $notes, $cdrBase64, [], $cdrZip);
        }
        if ($code === '99') {
            $error = $result->getError();

            return $this->response(
                'DELIVERED',
                'REJECTED',
                '99',
                $error !== null ? (string) $error->getCode() : '99',
                $description !== null ? $description : ($error !== null ? (string) $error->getMessage() : null),
                $notes,
                $cdrBase64,
                [],
                $cdrZip
            );
        }

        return $this->response(
            'RECONCILING',
            'UNKNOWN',
            $code,
            'UNKNOWN_STATUS',
            'SUNAT devolvió un estado no reconocido; requiere revisión manual.',
            $notes,
            $cdrBase64,
            [],
            $cdrZip
        );
    }

    private function api(string $ruc, string $environment): CpeApiInterface
    {
        if ($this->api !== null) {
            return $this->api;
        }

        if ($this->materialResolver === null) {
            $this->materialResolver = new \Librefact\GreenterAdapter\Certificate\SigningMaterialResolver();
        }
        $material = $this->materialResolver->resolve($ruc);

        if (GreEnvironment::normalize($environment) === GreEnvironment::LOCAL_MOCK) {
            throw new \RuntimeException('LOCAL_MOCK requiere una API inyectada; no hay red.');
        }

        if ($this->apiFactory !== null) {
            $api = ($this->apiFactory)($ruc, $environment, $material);
            if (!$api instanceof CpeApiInterface) {
                throw new \RuntimeException('La fábrica GRE no devolvió un cliente válido.');
            }

            return $api;
        }

        if ($this->credentialStore === null) {
            $this->credentialStore = new \Librefact\GreenterAdapter\GreCredential\GreCredentialStore();
        }
        $credentials = $this->credentialStore->resolve($ruc, $environment);
        $defaults = GreEnvironment::endpoints($environment);
        $client = new Client();
        $auth = new AuthApi($client, (new Configuration())->setHost($this->endpoint('LIBREFACT_GRE_AUTH_ENDPOINT', $environment, $defaults['auth'])));
        $factory = new ApiFactory($auth, $client, new InMemoryStore(), $this->endpoint('LIBREFACT_GRE_CPE_ENDPOINT', $environment, $defaults['cpe']));

        return $factory->create(
            (string) $credentials['client_id'],
            (string) $credentials['client_secret'],
            $ruc.(string) $material['sol_user'],
            (string) $material['sol_password']
        );
    }

    private function endpoint(string $prefix, string $environment, string $default): string
    {
        $specific = getenv($prefix.'_'.$environment);
        if (is_string($specific) && $specific !== '') {
            return $specific;
        }
        $configured = getenv($prefix);

        return is_string($configured) && $configured !== '' ? $configured : $default;
    }

    /**
     * @param string[] $notes
     * @param array<int, array{code:string,message:string}> $errors
     * @return array<string, mixed>
     */
    private function response(
        string $transport,
        string $tax,
        ?string $code,
        ?string $errorCode,
        ?string $description,
        array $notes = [],
        ?string $cdrBase64 = null,
        array $errors = [],
        ?string $cdrZip = null
    ): array {
        if ($errorCode !== null) {
            $errors[] = ['code' => $errorCode, 'message' => $description ?? $errorCode];
        }

        return [
            'success' => $errorCode === null,
            'provider' => 'PE_SUNAT_GREENTER',
            'transport_status' => $transport,
            'tax_status' => $tax,
            'code' => $code,
            'description' => $description,
            'observations' => array_values($notes),
            'cdr_zip_base64' => $cdrBase64,
            'cdr_hash' => $cdrZip === null ? null : hash('sha256', $cdrZip),
            'errors' => $errors,
        ];
    }
}
