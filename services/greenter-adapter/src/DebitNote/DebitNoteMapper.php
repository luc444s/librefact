<?php
declare(strict_types=1);
namespace Librefact\GreenterAdapter\DebitNote;
use DateTimeImmutable;
use Greenter\Model\Sale\Note;
use Greenter\Model\Sale\SaleDetail;
use Librefact\GreenterAdapter\Domain\EmitDocumentRequest;
use Librefact\GreenterAdapter\Mapping\EmitDocumentGreenterMapper;
final class DebitNoteMapper {
    /** @param array<string,mixed> $reference */
    public function map(EmitDocumentRequest $request,array $reference):Note {
        $invoice=(new EmitDocumentGreenterMapper())->toInvoice($request); $details=[];
        foreach($request->items as $item){$details[]=(new SaleDetail())->setUnidad($item->unitCode?:'NIU')->setCantidad($item->quantity)->setCodProducto($item->sku?:'SERVICE')->setDescripcion($item->description)->setMtoValorUnitario($item->unitValue)->setMtoBaseIgv($item->subtotal)->setPorcentajeIgv($item->taxRate)->setIgv($item->igv)->setTipAfeIgv($item->taxAffectationCode)->setTotalImpuestos($item->igv)->setMtoPrecioUnitario($item->total/$item->quantity)->setMtoValorVenta($item->subtotal);}
        return (new Note())->setUblVersion('2.1')->setTipoDoc('08')->setSerie($request->document->serie)->setCorrelativo((string)$request->document->number)->setFechaEmision(new DateTimeImmutable($request->document->issueDate.' 00:00:00-05:00'))->setTipDocAfectado((string)$reference['document_type'])->setNumDocfectado($reference['serie'].'-'.$reference['number'])->setCodMotivo((string)$reference['reason_code'])->setDesMotivo((string)$reference['reason'])->setTipoMoneda($request->document->currency)->setCompany($invoice->getCompany())->setClient($invoice->getClient())->setDetails($details)->setMtoOperGravadas($request->totals->taxable)->setValorVenta($request->totals->taxable)->setSubTotal($request->totals->total)->setMtoIGV($request->totals->igv)->setTotalImpuestos($request->totals->igv)->setMtoImpVenta($request->totals->total);
    }
}
