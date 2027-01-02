<?php

declare(strict_types=1);

namespace Librefact\GreenterAdapter\Mapping;

use DateTimeImmutable;
use Greenter\Model\Client\Client;
use Greenter\Model\Company\Address as GreenterAddress;
use Greenter\Model\Company\Company;
use Greenter\Model\Sale\FormaPagos\FormaPagoContado;
use Greenter\Model\Sale\Invoice;
use Greenter\Model\Sale\SaleDetail;
use Librefact\GreenterAdapter\Domain\DocumentItem;
use Librefact\GreenterAdapter\Domain\EmitDocumentRequest;

final class EmitDocumentGreenterMapper
{
    /** Catálogo 07: operaciones gratuitas (no onerosas). */
    private const FREE_AFFECTATION_CODES = [
        '11', '12', '13', '14', '15', '16', '21',
        '31', '32', '33', '34', '35', '36', '37',
    ];

    /** Gratuitas exoneradas/inafectas: SUNAT exige IGV en cero. */
    private const FREE_EXEMPT_AFFECTATION_CODES = [
        '21', '31', '32', '33', '34', '35', '36', '37',
    ];

    public function toInvoice(EmitDocumentRequest $request): Invoice
    {
        $regularTaxable = 0.0;
        $regularIgv = 0.0;
        $regularTotal = 0.0;
        $freeTaxable = 0.0;
        $freeIgv = 0.0;
        $hasFree = false;

        foreach ($request->items as $item) {
            if ($this->isFree($item)) {
                $hasFree = true;
                $freeTaxable += $item->subtotal;
                $freeIgv += $this->effectiveIgv($item);
                continue;
            }
            $regularTaxable += $item->subtotal;
            $regularIgv += $this->effectiveIgv($item);
            $regularTotal += $item->total;
        }

        if (!$hasFree) {
            // External systems are the source of truth for declared amounts;
            // transport them verbatim even when they are arithmetically incoherent.
            $regularTaxable = $request->totals->taxable;
            $regularIgv = $request->totals->igv;
            $regularTotal = $request->totals->total;
        } else {
            $regularTaxable = round($regularTaxable, 2);
            $regularIgv = round($regularIgv, 2);
            $regularTotal = round($regularTotal, 2);
        }
        $freeTaxable = round($freeTaxable, 2);
        $freeIgv = round($freeIgv, 2);

        $invoice = (new Invoice())
            ->setUblVersion('2.1')
            ->setTipoOperacion('0101')
            ->setTipoDoc($this->sunatDocumentType($request))
            ->setSerie($request->document->serie)
            ->setCorrelativo((string) $request->document->number)
            ->setFechaEmision(new DateTimeImmutable($request->document->issueDate))
            ->setTipoMoneda($request->document->currency)
            ->setCompany($this->toCompany($request))
            ->setClient($this->toClient($request))
            ->setFormaPago(new FormaPagoContado())
            ->setDetails(array_map(fn (DocumentItem $item): SaleDetail => $this->toDetail($item), $request->items))
            ->setValorVenta($regularTaxable)
            ->setSubTotal($regularTotal)
            ->setMtoOperGravadas($regularTaxable)
            ->setMtoIGV($regularIgv)
            ->setTotalImpuestos($hasFree ? round($regularIgv + $freeIgv, 2) : $regularIgv)
            ->setMtoImpVenta($regularTotal);

        if ($freeTaxable > 0.0 || $freeIgv > 0.0) {
            $invoice
                ->setMtoOperGratuitas($freeTaxable)
                ->setMtoIGVGratuitas($freeIgv);
        }

        return $invoice;
    }

    private function isFree(DocumentItem $item): bool
    {
        return in_array($item->taxAffectationCode, self::FREE_AFFECTATION_CODES, true);
    }

    private function isFreeExempt(DocumentItem $item): bool
    {
        return in_array($item->taxAffectationCode, self::FREE_EXEMPT_AFFECTATION_CODES, true);
    }

    private function effectiveIgv(DocumentItem $item): float
    {
        if (!$this->isFree($item)) {
            return $item->igv;
        }
        if ($this->isFreeExempt($item)) {
            return 0.0;
        }
        // SUNAT rule 3111: free taxable lines (catalog 07 codes 11-16) must
        // carry IGV calculated on the referential base, never 0.00.
        $igv = $item->igv;
        if ($igv <= 0.0 && $item->taxRate > 0.0) {
            $igv = round($item->subtotal * $item->taxRate / 100, 2);
        }
        return $igv;
    }

    private function sunatDocumentType(EmitDocumentRequest $request): string
    {
        return $request->document->type === 'boleta' ? '03' : '01';
    }

    private function toCompany(EmitDocumentRequest $request): Company
    {
        $company = (new Company())
            ->setRuc($request->issuer->ruc)
            ->setRazonSocial($request->issuer->legalName);

        if ($request->issuer->address !== null) {
            $company->setAddress($this->toGreenterAddress($request->issuer->address));
        }

        return $company;
    }

    private function toGreenterAddress(\Librefact\GreenterAdapter\Domain\Address $address): GreenterAddress
    {
        return (new GreenterAddress())
            ->setUbigueo($address->ubigueo)
            ->setCodigoPais($address->codigoPais)
            ->setDepartamento($address->departamento)
            ->setProvincia($address->provincia)
            ->setDistrito($address->distrito)
            ->setUrbanizacion($address->urbanizacion)
            ->setDireccion($address->direccion)
            ->setCodLocal($address->codLocal);
    }

    private function toClient(EmitDocumentRequest $request): Client
    {
        return (new Client())
            ->setTipoDoc($request->customer->documentType)
            ->setNumDoc($request->customer->documentNumber)
            ->setRznSocial($request->customer->legalName);
    }

    private function toDetail(DocumentItem $item): SaleDetail
    {
        $taxable = $item->subtotal;

        $detail = (new SaleDetail())
            ->setUnidad($item->unitCode ?: 'ZZ')
            ->setCodProducto($item->sku ?: 'SERVICE')
            ->setDescripcion($item->description)
            ->setCantidad($item->quantity)
            ->setMtoBaseIgv($taxable)
            ->setTipAfeIgv($item->taxAffectationCode)
            ->setMtoValorVenta($taxable);

        if ($this->isFree($item)) {
            $igv = $this->effectiveIgv($item);
            $detail
                ->setMtoValorUnitario(0.0)
                ->setMtoValorGratuito($item->unitValue)
                ->setPorcentajeIgv($this->isFreeExempt($item) ? 0.0 : $item->taxRate)
                ->setIgv($igv)
                ->setTotalImpuestos($igv)
                ->setMtoPrecioUnitario(0.0);
        } else {
            $detail
                ->setMtoValorUnitario($item->unitValue)
                ->setPorcentajeIgv($item->taxRate)
                ->setIgv($item->igv)
                ->setTotalImpuestos($item->igv)
                ->setMtoPrecioUnitario($item->total / $item->quantity);
        }

        if ($item->discount > 0) {
            $detail->setDescuento($item->discount);
        }

        if ($item->productCode !== '') {
            $detail->setCodProdSunat($item->productCode);
        }

        return $detail;
    }
}
