import type { DebitNoteCreatePayload } from "./api";
export const DEBIT_NOTE_REASONS = [
  { code: "01" as const, label: "INTERESES POR MORA", mechanism: "GLOBAL" },
  { code: "02" as const, label: "AUMENTO EN EL VALOR", mechanism: "GLOBAL_OR_LINES" },
  { code: "03" as const, label: "PENALIDADES U OTROS CONCEPTOS", mechanism: "GLOBAL" },
];
export function availableDebitNoteSeries<T extends {document_type:string;is_active:boolean}>(series:T[]){return series.filter((item)=>item.document_type==="NOTA_DEBITO"&&item.is_active);}
export function debitNoteStatusLabel(status:string){return ({DELIVERED:"Entregado",ACCEPTED:"Aceptado",ACCEPTED_WITH_OBSERVATIONS:"Aceptado con observaciones",UNKNOWN:"Incierto",REJECTED:"Rechazado"} as Record<string,string>)[status]??status;}
export function calculatePreview(gross:string,rate=18){const total=Math.round(Number(gross)*100)/100;const taxable=Math.round(total/(1+rate/100)*100)/100;return {taxable,igv:Math.round((total-taxable)*100)/100,total};}
export function buildDebitNotePayload(values:{affectedDocumentId:string;series:string;reasonCode:"01"|"02"|"03";reason:string;amount:string;lineAmounts:Record<string,string>}):DebitNoteCreatePayload{const lines=Object.entries(values.lineAmounts).filter(([,amount])=>Number(amount)>0).map(([source_item_id,amount])=>({source_item_id,amount}));return {affected_document_id:values.affectedDocumentId,series:values.series,reason_code:values.reasonCode,reason:values.reason,...(lines.length?{lines}:{amount:values.amount})};}
export function validateDebitNote(values:{series:string;reason:string;amount:string;lineAmounts:Record<string,string>}){const hasLines=Object.values(values.lineAmounts).some((x)=>Number(x)>0);if(!values.series)return "Selecciona una serie 08";if(values.reason.trim().length<3)return "Ingresa sustento";if(!hasLines&&!(Number(values.amount)>0))return "Ingresa un incremento positivo";return null;}
