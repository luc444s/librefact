<?php

declare(strict_types=1);

namespace Librefact\GreenterAdapter\Gre;

use Greenter\Api\ApiFactory;
use Greenter\Api\GreSender;
use Greenter\Api\InMemoryStore;
use Greenter\Sunat\GRE\Api\AuthApi;
use Greenter\Sunat\GRE\Api\CpeApiInterface;
use Greenter\Sunat\GRE\Configuration;
use Greenter\Zip\ZipFly;
use GuzzleHttp\Client;

/**
 * Internal OAuth2 transport for GRE Remitente. Credentials never leave this
 * class and are never serialized in results or exceptions.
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

    public function __construct(
        ?GreDespatchXmlBuilder $xml = null,
        ?GreDespatchMapper $mapper = null,
        ?object $materialResolver = null,
        ?object $credentialStore = null,
        ?object $api = null,
        ?callable $apiFactory = null,
        ?Gre31XmlValidator $validator31 = null,
        ?Gre31SignatureVerifier $signatureVerifier = null
    ) {
        $this->xml = $xml ?? new GreDespatchXmlBuilder();
        $this->mapper = $mapper ?? new GreDespatchMapper();
        $this->materialResolver = $materialResolver;
        $this->credentialStore = $credentialStore;
        $this->api = $api;
        $this->apiFactory = $apiFactory;
        $this->validator31 = $validator31 ?? new Gre31XmlValidator();
        $this->signatureVerifier = $signatureVerifier ?? new Gre31SignatureVerifier();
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

            return [
                'success' => false,
                'provider' => 'PE_SUNAT_GREENTER',
                'transport_status' => 'TRANSPORT_ERROR',
                'tax_status' => 'PENDING',
                'ticket' => null,
                'xml_base64' => null,
                'xml_hash' => null,
                'zip_base64' => null,
                'zip_hash' => null,
                'errors' => $errors,
                'code' => $code,
            ];
        }

        $ruc = (string) $payload['issuer_ruc'];
        try {
            $environment = GreEnvironment::normalize((string) $payload['environment']);
        } catch (\Throwable $exception) {
            return $this->failure('INVALID_ENVIRONMENT', $exception);
        }
        if (GreEnvironment::isProduction($environment)
            && getenv('LIBREFACT_GRE_ALLOW_PRODUCTION') !== '1') {
            return $this->failure(
                'PRODUCTION_DISABLED',
                new \RuntimeException('La emisión GRE contra producción está deshabilitada.')
            );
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

            return $this->failure($code, $exception);
        }

        try {
            $factory = $this->api !== null ? null : $this->factory($ruc, $environment, $material);
            $api = $this->api !== null ? $this->api : $factory['api'];
        } catch (\Throwable $exception) {
            return $this->failure('CREDENTIALS_ERROR', $exception, $signedXml, $zip);
        }
        $sender = new GreSender($api);

        try {
            $result = $sender->send($filename, $signedXml);
        } catch (\Throwable $exception) {
            return $this->failure('TRANSPORT_ERROR', $exception, $signedXml, $zip);
        }

        if (!$result instanceof \Greenter\Model\Response\SummaryResult || $result->isSuccess() !== true) {
            $error = $result !== null && method_exists($result, 'getError') ? $result->getError() : null;
            $code = $error !== null ? (string) $error->getCode() : 'TRANSPORT_ERROR';
            $message = $error !== null ? (string) $error->getMessage() : 'SUNAT no confirmó el envío de la guía.';

            return [
                'success' => false,
                'provider' => 'PE_SUNAT_GREENTER',
                'transport_status' => 'TRANSPORT_ERROR',
                'tax_status' => 'PENDING',
                'ticket' => null,
                'xml_base64' => base64_encode($signedXml),
                'xml_hash' => hash('sha256', $signedXml),
                'zip_base64' => base64_encode($zip),
                'zip_hash' => hash('sha256', $zip),
                'errors' => [['code' => $code, 'message' => $message]],
                'code' => $code,
            ];
        }

        return [
            'success' => true,
            'provider' => 'PE_SUNAT_GREENTER',
            'transport_status' => 'SENT',
            'tax_status' => 'PENDING',
            'ticket' => $result->getTicket(),
            'xml_base64' => base64_encode($signedXml),
            'xml_hash' => hash('sha256', $signedXml),
            'zip_base64' => base64_encode($zip),
            'zip_hash' => hash('sha256', $zip),
            'errors' => [],
            'code' => null,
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
     * @return array{api:CpeApiInterface}
     */
    private function factory(string $ruc, string $environment, array $material): array
    {
        if (GreEnvironment::normalize($environment) === GreEnvironment::LOCAL_MOCK) {
            throw new \RuntimeException('LOCAL_MOCK requiere una API inyectada; no hay red.');
        }
        if ($this->apiFactory !== null) {
            $api = ($this->apiFactory)($ruc, $environment, $material);
            if (!$api instanceof CpeApiInterface) {
                throw new \RuntimeException('La fábrica GRE no devolvió un cliente válido.');
            }

            return ['api' => $api];
        }

        if ($this->credentialStore === null) {
            $this->credentialStore = new \Librefact\GreenterAdapter\GreCredential\GreCredentialStore();
        }
        $credentials = $this->credentialStore->resolve($ruc, $environment);
        $client = new Client();
        $auth = new AuthApi($client, (new Configuration())->setHost($this->authEndpoint($environment)));
        $factory = new ApiFactory(
            $auth,
            $client,
            new InMemoryStore(),
            $this->cpeEndpoint($environment)
        );

        return [
            'api' => $factory->create(
                (string) $credentials['client_id'],
                (string) $credentials['client_secret'],
                $ruc.(string) $material['sol_user'],
                (string) $material['sol_password']
            ),
        ];
    }

    private function authEndpoint(string $environment): string
    {
        $defaults = GreEnvironment::endpoints($environment);
        $specific = getenv('LIBREFACT_GRE_AUTH_ENDPOINT_'.$environment);
        if (is_string($specific) && $specific !== '') {
            return $specific;
        }
        $configured = getenv('LIBREFACT_GRE_AUTH_ENDPOINT');

        return is_string($configured) && $configured !== '' ? $configured : $defaults['auth'];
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
    private function failure(string $code, \Throwable $exception, ?string $xml = null, ?string $zip = null): array
    {
        return [
            'success' => false,
            'provider' => 'PE_SUNAT_GREENTER',
            'transport_status' => 'TRANSPORT_ERROR',
            'tax_status' => 'PENDING',
            'ticket' => null,
            'xml_base64' => $xml === null ? null : base64_encode($xml),
            'xml_hash' => $xml === null ? null : hash('sha256', $xml),
            'zip_base64' => $zip === null ? null : base64_encode($zip),
            'zip_hash' => $zip === null ? null : hash('sha256', $zip),
            'errors' => [['code' => $code, 'message' => $exception->getMessage()]],
            'code' => $code,
        ];
    }
}
