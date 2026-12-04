<?php
declare(strict_types=1);
namespace Librefact\GreenterAdapter\FiscalAnnulment;

use Greenter\Model\Company\Company;
use Greenter\Model\Summary\Summary;
use Greenter\Model\Summary\SummaryDetail;
use Greenter\Model\TimeZonePe;
use Greenter\Model\Voided\Voided;
use Greenter\Model\Voided\VoidedDetail;

final class FiscalAnnulmentMapper
{
    /** @param array<string,mixed> $p */
    public function map(array $p)
    {
        $company = (new Company())->setRuc((string)$p['issuer']['ruc'])->setRazonSocial((string)$p['issuer']['legal_name'])->setNombreComercial((string)($p['issuer']['trade_name'] ?? $p['issuer']['legal_name']));
        // Date-only Nubefact/generation values must be interpreted as Peru
        // calendar dates. Building them in UTC shifts 00:00 to the previous
        // day when Greenter renders with America/Lima.
        $peru = new \DateTimeZone(TimeZonePe::DEFAULT);
        $date = new \DateTimeImmutable((string)$p['generation_date'], $peru);
        $originalDate = new \DateTimeImmutable((string)$p['original']['issued_at'], $peru);
        if (($p['communication_type'] ?? '') === 'RA') {
            $detail = (new VoidedDetail())->setTipoDoc((string)$p['original']['type'])->setSerie((string)$p['original']['series'])
                ->setCorrelativo((string)$p['original']['number'])->setDesMotivoBaja((string)$p['reason']);
            return (new Voided())->setCorrelativo((string)$p['sequence'])->setFecComunicacion($date)->setFecGeneracion($originalDate)->setCompany($company)->setDetails([$detail]);
        }
        if (($p['communication_type'] ?? '') !== 'RC' || ($p['original']['type'] ?? '') !== '03') {
            throw new \InvalidArgumentException('Tipo de anulación no soportado.');
        }
        $amounts = $p['amounts'] ?? [];
        $detail = (new SummaryDetail())->setTipoDoc('03')->setSerieNro((string)$p['original']['series'].'-'.(string)$p['original']['number'])
            ->setEstado('3')->setClienteTipo((string)($p['customer']['type'] ?? '1'))->setClienteNro((string)($p['customer']['number'] ?? '00000000'))
            ->setTotal((float)($amounts['total'] ?? 0))->setMtoOperGravadas((float)($amounts['taxable'] ?? 0))
            ->setMtoOperInafectas((float)($amounts['unaffected'] ?? 0))->setMtoOperExoneradas((float)($amounts['exempt'] ?? 0))
            ->setMtoIGV((float)($amounts['igv'] ?? 0))->setPorcentajeIgv((float)($amounts['igv_rate'] ?? 18));
        return (new Summary())->setCorrelativo((string)$p['sequence'])->setFecGeneracion($originalDate)->setFecResumen($date)->setCompany($company)->setDetails([$detail]);
    }
}
