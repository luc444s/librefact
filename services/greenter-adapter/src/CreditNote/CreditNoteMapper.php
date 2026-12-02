<?php
declare(strict_types=1);
namespace Librefact\GreenterAdapter\CreditNote;

use DateTimeImmutable;
use Greenter\Model\Sale\Cuota;
use Greenter\Model\Sale\FormaPagos\FormaPagoCredito;
use Greenter\Model\Sale\Note;
use Greenter\Model\Sale\SaleDetail;
use Librefact\GreenterAdapter\Domain\EmitDocumentRequest;
use Librefact\GreenterAdapter\Mapping\EmitDocumentGreenterMapper;

final class CreditNoteMapper
{
    /** @param array<string,mixed> $reference */
    public function map(EmitDocumentRequest $request, array $reference): Note
    {
        $invoice = (new EmitDocumentGreenterMapper())->toInvoice($request);
        $details = [];
        foreach ($request->items as $item) {
            $details[] = (new SaleDetail())->setUnidad($item->unitCode ?: 'NIU')->setCantidad($item->quantity)
                ->setCodProducto($item->sku ?: 'SERVICE')->setDescripcion($item->description)
                ->setMtoValorUnitario($item->unitValue)->setMtoBaseIgv($item->subtotal)
                ->setPorcentajeIgv($item->taxRate)->setIgv($item->igv)->setTipAfeIgv($item->taxAffectationCode)
                ->setTotalImpuestos($item->igv)->setMtoPrecioUnitario($item->total / $item->quantity)->setMtoValorVenta($item->subtotal);
        }
        $note = (new Note())->setUblVersion('2.1')->setTipoDoc('07')->setSerie($request->document->serie)
            ->setCorrelativo((string)$request->document->number)->setFechaEmision(new DateTimeImmutable($request->document->issueDate . ' 00:00:00-05:00'))
            ->setTipDocAfectado((string)$reference['document_type'])->setNumDocfectado($reference['serie'].'-'.$reference['number'])
            ->setCodMotivo((string)$reference['reason_code'])->setDesMotivo((string)$reference['reason'])
            ->setTipoMoneda($request->document->currency)->setCompany($invoice->getCompany())->setClient($invoice->getClient())
            ->setDetails($details)->setMtoOperGravadas($request->totals->taxable)->setValorVenta($request->totals->taxable)
            ->setSubTotal($request->totals->total)->setMtoIGV($request->totals->igv)
            ->setTotalImpuestos($request->totals->igv)->setMtoImpVenta($request->totals->total);

        // Code 13 (payment-terms correction) replaces the schedule without
        // changing the note total.  Greenter's Note model already supports the
        // UBL PaymentTerms/Cuota representation, so no fork is needed.
        $paymentTerms = $reference['payment_terms'] ?? null;
        if (is_array($paymentTerms) && !empty($paymentTerms['installments'])) {
            $cuotas = [];
            foreach ($paymentTerms['installments'] as $installment) {
                if (!is_array($installment) || empty($installment['amount']) || empty($installment['due_date'])) {
                    continue;
                }
                $cuotas[] = (new Cuota())
                    ->setMonto((float) $installment['amount'])
                    ->setFechaPago(new DateTimeImmutable((string) $installment['due_date'] . ' 00:00:00-05:00'))
                    ->setMoneda($request->document->currency);
            }
            if ($cuotas !== []) {
                $note->setFormaPago(new FormaPagoCredito(null, $request->document->currency))
                    ->setCuotas($cuotas);
            }
        }

        return $note;
    }
}
