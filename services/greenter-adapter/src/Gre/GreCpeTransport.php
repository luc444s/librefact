<?php

declare(strict_types=1);

namespace Librefact\GreenterAdapter\Gre;

use Greenter\Sunat\GRE\Api\CpeApiInterface;
use Greenter\Sunat\GRE\Model\CpeDocument;
use Greenter\Sunat\GRE\Model\CpeDocumentArchivo;

/**
 * Thin CPE sender. It always sends the exact ZIP it receives; it never
 * recompresses or regenerates the document. HTTP failures are mapped to stable
 * states by GreErrorMapper.
 */
final class GreCpeTransport
{
    private CpeApiInterface $api;

    public function __construct(CpeApiInterface $api)
    {
        $this->api = $api;
    }

    /**
     * @return array{ok:bool,ticket:?string,code:?string,message:?string,ambiguous:bool,timeout:bool,http_status:int}
     */
    public function send(string $filename, string $zip): array
    {
        $document = (new CpeDocument())
            ->setArchivo((new CpeDocumentArchivo())
                ->setNomArchivo($filename . '.zip')
                ->setArcGreZip(base64_encode($zip))
                ->setHashZip(hash('sha256', $zip)));

        try {
            $response = $this->api->enviarCpe($filename, $document);

            return [
                'ok' => true,
                'ticket' => $response->getNumTicket(),
                'code' => null,
                'message' => null,
                'ambiguous' => false,
                'timeout' => false,
                'http_status' => 200,
            ];
        } catch (\Throwable $exception) {
            $mapped = GreErrorMapper::map($exception);

            return [
                'ok' => false,
                'ticket' => null,
                'code' => $mapped['code'],
                'message' => $mapped['message'],
                'ambiguous' => $mapped['ambiguous'],
                'timeout' => $mapped['timeout'],
                'http_status' => $mapped['http_status'],
            ];
        }
    }

    /**
     * @return array{ok:bool,response:?object,code:?string,message:?string,ambiguous:bool,timeout:bool,http_status:int}
     */
    public function status(string $ticket): array
    {
        try {
            $response = $this->api->consultarEnvio($ticket);

            return [
                'ok' => true,
                'response' => $response,
                'code' => null,
                'message' => null,
                'ambiguous' => false,
                'timeout' => false,
                'http_status' => 200,
            ];
        } catch (\Throwable $exception) {
            $mapped = GreErrorMapper::map($exception);

            return [
                'ok' => false,
                'response' => null,
                'code' => $mapped['code'],
                'message' => $mapped['message'],
                'ambiguous' => $mapped['ambiguous'],
                'timeout' => $mapped['timeout'],
                'http_status' => $mapped['http_status'],
            ];
        }
    }
}
