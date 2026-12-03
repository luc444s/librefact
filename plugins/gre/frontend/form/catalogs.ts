import type { GreDocumentType, GreEnvironment, GreStepId } from "../types";

export type Option = { value: string; label: string };

export const GRE_ENVIRONMENTS: Array<{ value: GreEnvironment; label: string }> = [
  { value: "BETA", label: "Beta SUNAT" },
  { value: "NUBEFACT_SANDBOX", label: "Sandbox Nubefact" },
  { value: "LOCAL_MOCK", label: "Mock local" },
  { value: "PRODUCTION", label: "Producción SUNAT" },
  { value: "SUNAT_PRODUCTION", label: "Producción SUNAT (solo lectura)" },
];

export const GRE_ENVIRONMENT_OPTIONS: Option[] = GRE_ENVIRONMENTS.map((item) => ({
  value: item.value,
  label: item.label,
}));

export const GRE_DOCUMENT_TYPES: Array<{
  value: GreDocumentType;
  label: string;
  prefix: "T" | "V";
}> = [
  { value: "09", label: "09 — Remitente", prefix: "T" },
  { value: "31", label: "31 — Transportista", prefix: "V" },
];

export const GRE_DOCUMENT_TYPE_OPTIONS: Option[] = GRE_DOCUMENT_TYPES.map((item) => ({
  value: item.value,
  label: item.label,
}));

export const TRANSFER_CODE_OPTIONS: Option[] = [
  { value: "01", label: "01 — Venta" },
  { value: "02", label: "02 — Compra" },
  { value: "03", label: "03 — Venta con entrega a terceros" },
  { value: "04", label: "04 — Traslado entre establecimientos" },
  { value: "05", label: "05 — Consignación" },
  { value: "06", label: "06 — Devolución" },
  { value: "07", label: "07 — Recojo de bienes transformados" },
  { value: "08", label: "08 — Importación" },
  { value: "09", label: "09 — Exportación" },
  { value: "13", label: "13 — Otros" },
  { value: "14", label: "14 — Venta sujeta a confirmación" },
  { value: "17", label: "17 — Traslado para transformación" },
  { value: "18", label: "18 — Recojo de bienes transformados" },
  { value: "19", label: "19 — Traslado de bienes (DAM/DS)" },
];

export const TRANSFER_MODE_OPTIONS: Option[] = [
  { value: "01", label: "01 — Transporte público" },
  { value: "02", label: "02 — Transporte privado" },
];

export const WEIGHT_UNIT_OPTIONS: Option[] = [
  { value: "KGM", label: "KGM — Kilogramo" },
  { value: "TNE", label: "TNE — Tonelada" },
  { value: "GRM", label: "GRM — Gramo" },
];

export const ITEM_UNIT_OPTIONS: Option[] = [
  { value: "NIU", label: "NIU — Unidad" },
  { value: "KGM", label: "KGM — Kilogramo" },
  { value: "TNE", label: "TNE — Tonelada" },
  { value: "LTR", label: "LTR — Litro" },
  { value: "MTR", label: "MTR — Metro" },
  { value: "BX", label: "BX — Caja" },
  { value: "PK", label: "PK — Paquete" },
  { value: "ZZ", label: "ZZ — Servicio" },
];

export const DOCUMENT_TYPE_OPTIONS: Option[] = [
  { value: "1", label: "1 — DNI" },
  { value: "4", label: "4 — Carné de extranjería" },
  { value: "6", label: "6 — RUC" },
  { value: "7", label: "7 — Pasaporte" },
  { value: "0", label: "0 — Otro" },
];

/** Catálogo SUNAT D-37: entidades que emiten autorizaciones especiales. */
export const AUTHORIZATION_ENTITY_OPTIONS: Option[] = [
  { value: "01", label: "01 — SUCAMEC" },
  { value: "02", label: "02 — DIGEMID" },
  { value: "03", label: "03 — DIGESA" },
  { value: "04", label: "04 — SENASA" },
  { value: "05", label: "05 — SERFOR" },
  { value: "06", label: "06 — MTC" },
  { value: "07", label: "07 — PRODUCE" },
  { value: "08", label: "08 — MIN. AMBIENTE" },
  { value: "09", label: "09 — SANIPES" },
  { value: "10", label: "10 — MML" },
  { value: "11", label: "11 — MINSA" },
  { value: "12", label: "12 — GR" },
  { value: "13", label: "13 — OSINERGMIN" },
];

export const RELATED_DOCUMENT_TYPE_OPTIONS: Option[] = [
  { value: "01", label: "01 — Factura" },
  { value: "03", label: "03 — Boleta" },
  { value: "07", label: "07 — Nota de crédito" },
  { value: "08", label: "08 — Nota de débito" },
  { value: "09", label: "09 — Guía de remisión" },
  { value: "50", label: "50 — DAM" },
  { value: "52", label: "52 — DS" },
  { value: "91", label: "91 — Otro" },
];

/** Catálogo oficial de indicadores aceptado por el backend para GRE 31. */
export const GRE31_INDICATORS: Array<{ value: string; label: string }> = [
  {
    value: "SUNAT_Envio_IndicadorTransbordoProgramado",
    label: "Transbordo programado",
  },
  {
    value: "SUNAT_Envio_IndicadorRetornoVehiculoEnvaseVacio",
    label: "Retorno de vehículo con envase vacío",
  },
  {
    value: "SUNAT_Envio_IndicadorRetornoVehiculoVacio",
    label: "Retorno de vehículo vacío",
  },
  {
    value: "SUNAT_Envio_IndicadorTrasporteSubcontratado",
    label: "Transporte subcontratado",
  },
  {
    value: "SUNAT_Envio_IndicadorPagadorFlete_Remitente",
    label: "Pagador del flete: remitente",
  },
  {
    value: "SUNAT_Envio_IndicadorPagadorFlete_Subcontratador",
    label: "Pagador del flete: subcontratador",
  },
  {
    value: "SUNAT_Envio_IndicadorPagadorFlete_Tercero",
    label: "Pagador del flete: tercero",
  },
  {
    value: "SUNAT_Envio_IndicadorTrasladoTotal",
    label: "Traslado total",
  },
];

export const PAYER_THIRD_INDICATOR = "SUNAT_Envio_IndicadorPagadorFlete_Tercero";
export const SUBCONTRACT_INDICATOR = "SUNAT_Envio_IndicadorTrasporteSubcontratado";

export const GRE_STEPS: Array<{ id: GreStepId; label: string; title: string }> = [
  { id: 1, label: "Tipo y serie", title: "Tipo de guía, ambiente y serie" },
  { id: 2, label: "Partes", title: "Emisor, destinatario y participantes" },
  { id: 3, label: "Traslado", title: "Datos del traslado" },
  { id: 4, label: "Vehículos", title: "Vehículos y conductores" },
  { id: 5, label: "Bienes", title: "Bienes trasladados" },
  { id: 6, label: "Condicionales", title: "Datos condicionales" },
  { id: 7, label: "Revisión", title: "Revisión y preflight" },
];

const PRODUCTION_ENVIRONMENTS = new Set<string>(["PRODUCTION", "SUNAT_PRODUCTION"]);

export function isProductionEnvironment(environment: string): boolean {
  return PRODUCTION_ENVIRONMENTS.has(environment);
}

export function environmentLabel(environment: string): string {
  return GRE_ENVIRONMENTS.find((item) => item.value === environment)?.label ?? environment;
}

export function documentTypePrefix(documentType: GreDocumentType): string {
  return documentType === "31" ? "V" : "T";
}

export function isSeriesCompatible(documentType: GreDocumentType, series: string): boolean {
  return new RegExp(`^${documentTypePrefix(documentType)}[0-9]{3}$`).test(series);
}

export function isGre31Indicator(value: string): boolean {
  return GRE31_INDICATORS.some((indicator) => indicator.value === value);
}

export function optionLabel(options: Option[], value: string): string {
  return options.find((option) => option.value === value)?.label ?? value;
}
