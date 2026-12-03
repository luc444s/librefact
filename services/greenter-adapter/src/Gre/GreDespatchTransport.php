<?php

declare(strict_types=1);

namespace Librefact\GreenterAdapter\Gre;

use Greenter\Sunat\GRE\Api\CpeApiInterface;
use Librefact\GreenterAdapter\GreAuth\GreAuthException;
use Librefact\GreenterAdapter\GreAuth\GreTokenProvider;
use Librefact\GreenterAdapter\Support\RequestContext;
use Greenter\Zip\ZipFly;

/**
 * Internal OAuth2 transport for GRE Remitente. Credentials never leave this
 * class and are never serialized in results or exceptions.
 *
 * The ZIP is built exactly once. A 401 rebuilds the client and resends the same
 * filename, signed XML and ZIP, never a new correlative or a recompressed file.
 */
final class GreDespatchTransport
{
    /** @var GreDespatchXmlBuilder */
    private $xml;

    /** @var GreDespatchMapper */
    private $mapper;

    /** @var object|null */
    private $materialResolver;

    /** @var object|null */
    private $credentialStore;

    /** @var object|null */
    private $api;

    /** @var callable|null */
    private $apiFactory;

    /** @var Gre31XmlValidator */
    private $validator31;

    /** @var Gre31SignatureVerifier */
    private $signatureVerifier;

    /** @var object|null */
    private $tokenProvider;

    /** @var GreCpeClientFactory */
    private $clientFactory;

    public function __construct(
        ?GreDespatchXmlBuilder $xml = null,
        ?GreDespatchMapper $mapper = null,
        ?object $materialResolver = null,
        ?object $credentialStore = null,
        ?object $api = null,
        ?callable $apiFactory = null,
        ?Gre31XmlValidator $validator31 = null,
        ?Gre31SignatureVerifier $signatureVerifier = null,
        ?object $tokenProvider = null,
        ?GreCpeClientFactory $clientFactory = null
    ) {
        $this->xml = $xml ?? new GreDespatchXmlBuilder();
        $this->mapper = $mapper ?? new GreDespatchMapper();
        $this->materialResolver = $materialResolver;
        $this->credentialStore = $credentialStore;
        $this->api = $api;
        $this->apiFactory = $apiFactory;
        $this->validator31 = $validator31 ?? new Gre31XmlValidator();
        $this->signatureVerifier = $signatureVerifier ?? new Gre31SignatureVerifier();
        $this->tokenProvider = $tokenProvider;
        $this->clientFactory = $clientFactory ?? new GreCpeClientFactory();
    }

    /**
     * @param array<string, mixed> $payload
     * @return array<string, mixed>
     */
    public function emit(array $payload): array
    {
        $errors = $this->mapper->validate($payload);
        if ($errors !== []) {
            $code = $errors[0]['code'] === 'GRE_31_NOT_READY' ? 'GRE_31_NOT_READY' : 'INVALID_REQUEST';

            return $this->failure($code, $errors[0]['message'], null, null);
        }

        $ruc = (string) $payload['issuer_ruc'];
        $tenantId = RequestContext::tenantId($payload);
        $rawEnvironment = strtoupper(trim((string) $payload['environment']));
        try {
            $environment = $rawEnvironment === '' ? GreEnvironment::normalize('') : GreEnvironment::normalize($rawEnvironment);
        } catch (\Throwable $exception) {
            return $this->failure('INVALID_ENVIRONMENT', $exception->getMessage());
        }
        if (GreEnvironment::isProduction($environment)
            && getenv('LIBREFACT_GRE_ALLOW_PRODUCTION') !== '1') {
            return $this->failure('PRODUCTION_DISABLED', 'La emisión GRE contra producción está deshabilitada.');
        }
        $filename = sprintf(
            '%s-%s-%s-%s',
            $ruc,
            (string) $payload['document_type'],
            (string) $payload['series'],
            (string) $payload['number']
        );

        try {
            $document = $this->mapper->map($payload);
            $material = $this->material($ruc);
            $unsignedXml = $this->xml->build($document);
            $signedXml = $this->xml->sign($unsignedXml, $material['certificate_pem']);
            if ((string) $payload['document_type'] === '31') {
                $this->validator31->assertValid($signedXml);
                $this->signatureVerifier->assertValid($signedXml, $material['certificate_pem']);
            }
            $zip = (new ZipFly())->compress($filename.'.xml', $signedXml);
            if (!is_string($zip)) {
                throw new \RuntimeException('No se pudo comprimir el XML GRE.');
            }
        } catch (\Throwable $exception) {
            $code = strpos($exception->getMessage(), 'XSD_') === 0
                || strpos($exception->getMessage(), 'SIGNATURE_') === 0
                || strpos($exception->getMessage(), 'MISSING_') === 0
                || strpos($exception->getMessage(), 'INVALID_') === 0
                || strpos($exception->getMessage(), 'DUPLICATE_') === 0
                ? 'VALIDATION_ERROR'
                : 'SIGNING_ERROR';

            return $this->failure($code, $exception->getMessage(), $signedXml ?? null, $zip ?? null);
        }

        try {
            $api = $this->buildApi($ruc, $rawEnvironment, $material, $tenantId);
        } catch (\Throwable $exception) {
            return $this->mappedFailure($exception, $signedXml, $zip);
        }

        $result = (new GreCpeTransport($api))->send($filename, $zip);
        if (!$result['ok'] && $result['http_status'] === 401 && $this->canRetry()) {
            $this->invalidateToken($tenantId, $ruc, $rawEnvironment);
            try {
                $api = $this->rebuildApi($ruc, $rawEnvironment, $material, $tenantId);
            } catch (\Throwable $exception) {
                return $this->mappedFailure($exception, $signedXml, $zip);
            }
            $result = (new GreCpeTransport($api))->send($filename, $zip);
        }

        if (!$result['ok']) {
            return $this->resultFailure($result, $signedXml, $zip);
        }

        return [
            'success' => true,
            'provider' => 'PE_SUNAT_GREENTER',
            'transport_status' => 'SENT',
            'tax_status' => 'PENDING',
            'ticket' => $result['ticket'],
            'xml_base64' => base64_encode($signedXml),
            'xml_hash' => hash('sha256', $signedXml),
            'zip_base64' => base64_encode($zip),
            'zip_hash' => hash('sha256', $zip),
            'errors' => [],
            'code' => null,
            'ambiguous' => false,
            'timeout' => false,
        ];
    }

    /**
     * @return array{certificate_pem:string,sol_user:string,sol_password:string,source:string}
     */
    private function material(string $ruc): array
    {
        if ($this->materialResolver === null) {
            $this->materialResolver = new \Librefact\GreenterAdapter\Certificate\SigningMaterialResolver();
        }
        $material = $this->materialResolver->resolve($ruc);
        if (!is_array($material) || !isset($material['certificate_pem']) || trim((string) $material['certificate_pem']) === '') {
            throw new \RuntimeException('No hay certificado SUNAT disponible para firmar la guía.');
        }

        return $material;
    }

    /**
     * @param array{certificate_pem:string,sol_user:string,sol_password:string,source:string} $material
     */
    private function buildApi(string $ruc, string $environment, array $material, string $tenantId): CpeApiInterface
    {
        if ($this->apiFactory !== null) {
            $api = ($this->apiFactory)($ruc, $environment, $material);
            if (!$api instanceof CpeApiInterface) {
                throw new \RuntimeException('La fábrica GRE no devolvió un cliente válido.');
            }

            return $api;
        }
        if ($this->api !== null) {
            return $this->api;
        }

        return $this->providerApi($ruc, $environment, $tenantId);
    }

    /**
     * @param array{certificate_pem:string,sol_user:string,sol_password:string,source:string} $material
     */
    private function rebuildApi(string $ruc, string $environment, array $material, string $tenantId): CpeApiInterface
    {
        if ($this->apiFactory !== null) {
            $api = ($this->apiFactory)($ruc, $environment, $material);
            if (!$api instanceof CpeApiInterface) {
                throw new \RuntimeException('La fábrica GRE no devolvió un cliente válido.');
            }

            return $api;
        }
        if ($this->tokenProvider !== null) {
            return $this->providerApi($ruc, $environment, $tenantId);
        }

        throw new GreAuthException('CREDENTIALS_ERROR', 'No se pudo reconstruir el cliente GRE.');
    }

    private function providerApi(string $ruc, string $environment, string $tenantId): CpeApiInterface
    {
        if (GreEnvironment::normalize($environment) === GreEnvironment::LOCAL_MOCK) {
            throw new \RuntimeException('LOCAL_MOCK requiere una API inyectada; no hay red.');
        }
        if ($this->tokenProvider === null) {
            $this->tokenProvider = new GreTokenProvider(
                null,
                null,
                $this->credentialStore,
                $this->materialResolver
            );
        }
        if (!method_exists($this->tokenProvider, 'token')) {
            throw new GreAuthException('CREDENTIALS_ERROR', 'El proveedor de tokens GRE no es válido.');
        }
        $token = (string) $this->tokenProvider->token($tenantId, $ruc, $environment);

        return $this->clientFactory->create($this->cpeEndpoint($environment), $token);
    }

    private function canRetry(): bool
    {
        return $this->apiFactory !== null || $this->tokenProvider !== null;
    }

    private function invalidateToken(string $tenantId, string $ruc, string $environment): void
    {
        if ($this->tokenProvider === null || !method_exists($this->tokenProvider, 'invalidate')) {
            return;
        }
        try {
            $this->tokenProvider->invalidate($tenantId, $ruc, $environment);
        } catch (\Throwable $exception) {
            // A credential rotation changes the cache key; invalidation is best effort.
        }
    }

    private function cpeEndpoint(string $environment): string
    {
        $defaults = GreEnvironment::endpoints($environment);
        $specific = getenv('LIBREFACT_GRE_CPE_ENDPOINT_'.$environment);
        if (is_string($specific) && $specific !== '') {
            return $specific;
        }
        $configured = getenv('LIBREFACT_GRE_CPE_ENDPOINT');

        return is_string($configured) && $configured !== '' ? $configured : $defaults['cpe'];
    }

    /**
     * @return array<string, mixed>
     */
    private function mappedFailure(\Throwable $exception, ?string $xml = null, ?string $zip = null): array
    {
        $mapped = GreErrorMapper::map($exception);

        return $this->failure(
            $mapped['code'],
            $mapped['message'],
            $xml,
            $zip,
            $mapped['transport_status'],
            $mapped['tax_status'],
            $mapped['ambiguous'],
            $mapped['timeout']
        );
    }

    /**
     * @param array{ok:bool,ticket:?string,code:?string,message:?string,ambiguous:bool,timeout:bool,http_status:int} $result
     * @return array<string, mixed>
     */
    private function resultFailure(array $result, ?string $xml, ?string $zip): array
    {
        $transport = $result['ambiguous'] ? 'RECONCILING' : 'TRANSPORT_ERROR';
        $tax = $result['ambiguous'] ? 'UNKNOWN' : 'PENDING';

        return $this->failure(
            (string) ($result['code'] ?? 'TRANSPORT_ERROR'),
            (string) ($result['message'] ?? 'SUNAT no confirmó el envío de la guía.'),
            $xml,
            $zip,
            $transport,
            $tax,
            (bool) $result['ambiguous'],
            (bool) $result['timeout']
        );
    }

    /**
     * @return array<string, mixed>
     */
    private function failure(
        string $code,
        string $message,
        ?string $xml = null,
        ?string $zip = null,
        string $transport = 'TRANSPORT_ERROR',
        string $tax = 'PENDING',
        bool $ambiguous = false,
        bool $timeout = false
    ): array {
        return [
            'success' => false,
            'provider' => 'PE_SUNAT_GREENTER',
            'transport_status' => $transport,
            'tax_status' => $tax,
            'ticket' => null,
            'xml_base64' => $xml === null ? null : base64_encode($xml),
            'xml_hash' => $xml === null ? null : hash('sha256', $xml),
            'zip_base64' => $zip === null ? null : base64_encode($zip),
            'zip_hash' => $zip === null ? null : hash('sha256', $zip),
            'errors' => [['code' => $code, 'message' => $message]],
            'code' => $code,
            'ambiguous' => $ambiguous,
            'timeout' => $timeout,
        ];
    }
}
