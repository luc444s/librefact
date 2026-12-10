<?php
declare(strict_types=1);
namespace Librefact\GreenterAdapter\Http;

use Greenter\See;
use Librefact\GreenterAdapter\Certificate\SigningMaterialResolver;
use Librefact\GreenterAdapter\FiscalAnnulment\FiscalAnnulmentMapper;

final class FiscalAnnulmentEndpoint
{
    private $see;
    public function __construct(?object $see = null) { $this->see = $see; }

    /** @param array<string,mixed> $payload @return array{status_code:int,body:array<string,mixed>} */
    public function handle(string $method, string $path, array $payload): array
    {
        if ($method !== 'POST') return ['status_code'=>404,'body'=>['success'=>false]];
        try {
            $see = $this->see ?: $this->configuredSee($payload);
            if ($path === '/fiscal-annulments/prepare') {
                $document = (new FiscalAnnulmentMapper())->map($payload);
                $xml = (string)$see->getXmlSigned($document);
                return ['status_code'=>200,'body'=>['success'=>true,'identifier'=>$document->getName(),'signed_xml_base64'=>base64_encode($xml),'xml_sha256'=>hash('sha256',$xml)]];
            }
            if ($path === '/fiscal-annulments/send') {
                $xml = base64_decode((string)($payload['signed_xml_base64'] ?? ''), true);
                if ($xml === false || !hash_equals((string)($payload['xml_sha256'] ?? ''), hash('sha256',$xml))) throw new \InvalidArgumentException('XML firmado o hash inválido.');
                $document = (new FiscalAnnulmentMapper())->map($payload);
                $result = $see->sendXml(get_class($document), $document->getName(), $xml);
                return ['status_code'=>200,'body'=>$this->result($result)];
            }
            if ($path === '/fiscal-annulments/status') {
                $ticket = trim((string)($payload['ticket'] ?? ''));
                if ($ticket === '') throw new \InvalidArgumentException('Ticket requerido.');
                return ['status_code'=>200,'body'=>$this->result($see->getStatus($ticket))];
            }
            return ['status_code'=>404,'body'=>['success'=>false]];
        } catch (\InvalidArgumentException $e) {
            return ['status_code'=>400,'body'=>['success'=>false,'errors'=>[['code'=>'INVALID_ANNULMENT','message'=>$e->getMessage()]]]];
        } catch (\Throwable $e) {
            return ['status_code'=>502,'body'=>['success'=>false,'status'=>'unknown','errors'=>[['code'=>'SUNAT_TECHNICAL_ERROR','message'=>'No se obtuvo resultado concluyente.']]]];
        }
    }

    /** @param object $result @return array<string,mixed> */
    private function result($result): array
    {
        if (method_exists($result, 'isSuccess') && !$result->isSuccess()) {
            $error = $result->getError();
            $ticket = method_exists($result, 'getTicket') ? $result->getTicket() : null;
            return ['success'=>false,'ticket'=>$ticket ?: null,'code'=>(string)$error->getCode(),'description'=>(string)$error->getMessage()];
        }
        $ticket = method_exists($result, 'getTicket') ? $result->getTicket() : null;
        $cdr = method_exists($result, 'getCdrZip') ? $result->getCdrZip() : null;
        return ['success'=>true,'ticket'=>$ticket ?: null,'cdr_zip_base64'=>$cdr ? base64_encode($cdr) : null,'code'=>$cdr ? '0' : '98'];
    }

    /** @param array<string,mixed> $payload */
    private function configuredSee(array $payload): See
    {
        $ruc = (string)($payload['issuer']['ruc'] ?? '');
        $material = (new SigningMaterialResolver())->resolve($ruc);
        $see = new See(); $see->setCertificate($material['certificate_pem']);
        $see->setClaveSOL($ruc, $material['sol_user'], $material['sol_password']);
        $environment = strtoupper(trim((string)($payload['environment'] ?? '')));
        if (!in_array($environment, ['BETA', 'PRODUCTION'], true)) {
            throw new \InvalidArgumentException('El payload debe incluir environment BETA o PRODUCTION.');
        }
        if ($environment === 'PRODUCTION' && getenv('LIBREFACT_ALLOW_PRODUCTION') !== '1') {
            throw new \InvalidArgumentException('Producción requiere LIBREFACT_ALLOW_PRODUCTION=1 explícito.');
        }
        $see->setService($environment === 'PRODUCTION' ? \Greenter\Ws\Services\SunatEndpoints::FE_PRODUCCION : \Greenter\Ws\Services\SunatEndpoints::FE_BETA);
        return $see;
    }
}
