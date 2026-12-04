import {describe,expect,it} from "vitest";
import {availableDebitNoteSeries,buildDebitNotePayload,calculatePreview,DEBIT_NOTE_REASONS,debitNoteStatusLabel,validateDebitNote} from "../../../plugins/ventas/facturacion/frontend/debitNoteRules";
describe("debit-note UI",()=>{
 it("implements Catálogo 10",()=>expect(DEBIT_NOTE_REASONS.map(x=>x.code)).toEqual(["01","02","03"]));
 it("filters active 08 series",()=>expect(availableDebitNoteSeries([{document_type:"NOTA_DEBITO",is_active:true},{document_type:"NOTA_DEBITO",is_active:false},{document_type:"FACTURA",is_active:true}])).toHaveLength(1));
 it("builds one modality without trusting calculated taxes",()=>{const payload=buildDebitNotePayload({affectedDocumentId:"e",series:"F001",reasonCode:"02",reason:"AUMENTO",amount:"11.80",lineAmounts:{}});expect(payload).toEqual({affected_document_id:"e",series:"F001",reason_code:"02",reason:"AUMENTO",amount:"11.80"});expect(payload).not.toHaveProperty("igv")});
 it("previews base IGV total and labels separate states",()=>{expect(calculatePreview("11.80")).toEqual({taxable:10,igv:1.8,total:11.8});expect(debitNoteStatusLabel("DELIVERED")).toBe("Entregado");expect(debitNoteStatusLabel("UNKNOWN")).toBe("Incierto")});
 it("rejects empty increment",()=>expect(validateDebitNote({series:"F001",reason:"AUMENTO",amount:"",lineAmounts:{}})).toContain("positivo"));
});
