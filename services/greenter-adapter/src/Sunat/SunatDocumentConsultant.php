<?php

declare(strict_types=1);

namespace Librefact\GreenterAdapter\Sunat;

use Greenter\Model\Response\StatusCdrResult;
use Greenter\Ws\Services\ConsultCdrService;
use Greenter\Ws\Services\SoapClient;
use Greenter\Ws\Services\SunatEndpoints;
use Greenter\Ws\Services\WsdlProvider;

/**
 * Read-only SUNAT document status consultation.
 *
 * This class never submits a document. It is deliberately separate from
 * SunatInvoiceSender so reconciliation cannot accidentally re-emit a note.
 */
final class SunatDocumentConsultant
{
    private const BETA_CONSULT_ENDPOINT = 'https://e-beta.sunat.gob.pe/ol-it-wsconscpegem-beta/billConsultService';

    /** @var object|null */
    private $service;

    public function __construct(?object $service = null)
    {
        $this->service = $service;
    }

    public function consult(
        string $ruc,
        string $documentType,
        string $serie,
        int $number,
        SunatSubmissionCredentials $credentials
    ): SunatDocumentStatusResult {
        if ($this->service === null && $this->isBeta()) {
            // SUNAT publishes billConsultService only for production. Do not
            // invent a beta capability or turn the HTTP 404 into a rejection.
            return SunatDocumentStatusResult::unavailable(
                'CONSULT_UNAVAILABLE_IN_BETA',
                'SUNAT no publica billConsultService en beta; la aceptación debe provenir del CDR de emisión.'
            );
        }

        $service = $this->service($credentials);

        $result = $service->getStatusCdr($ruc, $documentType, $serie, $number);
        if (!$result instanceof StatusCdrResult) {
            $result = $service->getStatus($ruc, $documentType, $serie, $number);
        }

        if (!$result instanceof StatusCdrResult) {
            throw new \RuntimeException('SUNAT consultation service did not return a status result.');
        }

        return SunatDocumentStatusResult::fromStatusCdrResult($result);
    }

    private function isBeta(): bool
    {
        return strtolower((string) (getenv('LIBREFACT_SUNAT_ENV') ?: 'beta')) === 'beta';
    }

    private function service(SunatSubmissionCredentials $credentials): object
    {
        if ($this->service !== null) {
            return $this->service;
        }

        $client = new SoapClient(WsdlProvider::getConsultPath());
        $client->setCredentials($credentials->soapUser(), $credentials->solPassword());
        $client->setService($this->consultEndpoint());

        return (new ConsultCdrService())->setClient($client);
    }

    private function consultEndpoint(): string
    {
        $configured = getenv('LIBREFACT_SUNAT_CONSULT_ENDPOINT');
        if (is_string($configured) && $configured !== '') {
            return $configured;
        }

        $environment = strtolower((string) (getenv('LIBREFACT_SUNAT_ENV') ?: 'beta'));

        return $environment === 'beta' ? self::BETA_CONSULT_ENDPOINT : SunatEndpoints::FE_CONSULTA_CDR;
    }
}
