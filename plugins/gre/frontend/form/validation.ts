import type {
  DespatchFormState,
  DirectionInput,
  DriverInput,
  GreFormIssue,
  GreStepId,
  ItemInput,
  PartyInput,
  SeriesFormState,
  VehicleInput,
} from "../types";
import {
  GRE31_INDICATORS,
  PAYER_THIRD_INDICATOR,
  SUBCONTRACT_INDICATOR,
  isProductionEnvironment,
  isSeriesCompatible,
} from "./catalogs";
import { isBlank } from "./state";

const DATE_PATTERN = /^\d{4}-\d{2}-\d{2}$/;
const UBIGEO_PATTERN = /^\d{6}$/;
const PLATE_PATTERN = /^[A-Z0-9]{6,8}$/;
const LICENSE_PATTERN = /^[A-Z0-9]{9,10}$/;
const GTIN_PATTERN = /^[0-9]{8,14}$/;
const TARIFF_PATTERN = /^[0-9]{10}$/;
const RUC_PATTERN = /^[0-9]{11}$/;
const DOC_NUMBER_PATTERN = /^[0-9A-Za-z]{8,15}$/;

function isDate(value: string): boolean {
  if (!DATE_PATTERN.test(value)) {
    return false;
  }
  const parsed = new Date(`${value}T00:00:00Z`);
  return !Number.isNaN(parsed.getTime()) && parsed.toISOString().slice(0, 10) === value;
}

function hasData(values: string[]): boolean {
  return values.some((value) => !isBlank(value));
}

function partyHasData(party: PartyInput): boolean {
  return !isBlank(party.docNumber) || !isBlank(party.name);
}

function push(
  issues: GreFormIssue[],
  step: GreStepId,
  field: string,
  message: string,
): void {
  issues.push({ step, field, message });
}

function validateParty(
  issues: GreFormIssue[],
  step: GreStepId,
  field: string,
  party: PartyInput,
  label: string,
  required: boolean,
): void {
  if (!required && !partyHasData(party)) {
    return;
  }
  if (isBlank(party.docType)) {
    push(issues, step, `${field}.docType`, `${label}: selecciona el tipo de documento.`);
  }
  if (!DOC_NUMBER_PATTERN.test(party.docNumber.trim())) {
    push(
      issues,
      step,
      `${field}.docNumber`,
      `${label}: el número de documento debe tener entre 8 y 15 caracteres alfanuméricos.`,
    );
  }
  if (isBlank(party.name)) {
    push(issues, step, `${field}.name`, `${label}: el nombre o razón social es obligatorio.`);
  }
}

function validateRuc(
  issues: GreFormIssue[],
  step: GreStepId,
  field: string,
  party: PartyInput,
  label: string,
): void {
  if (party.docType !== "6" || !RUC_PATTERN.test(party.docNumber.trim())) {
    push(issues, step, `${field}.docNumber`, `${label}: requiere RUC (tipo 6) de 11 dígitos.`);
  }
}

function validateDirection(
  issues: GreFormIssue[],
  step: GreStepId,
  field: string,
  direction: DirectionInput,
  label: string,
): void {
  if (!UBIGEO_PATTERN.test(direction.ubigeo.trim())) {
    push(issues, step, `${field}.ubigeo`, `${label}: el ubigeo debe tener 6 dígitos.`);
  }
  if (!isBlank(direction.issuerRuc) && !RUC_PATTERN.test(direction.issuerRuc.trim())) {
    push(issues, step, `${field}.issuerRuc`, `${label}: el RUC debe tener 11 dígitos.`);
  }
  const latitude = direction.latitude.trim();
  const longitude = direction.longitude.trim();
  if (
    (latitude === "") !== (longitude === "") ||
    (latitude !== "" && Number.isNaN(Number(latitude))) ||
    (longitude !== "" && Number.isNaN(Number(longitude)))
  ) {
    push(
      issues,
      step,
      `${field}.latitude`,
      `${label}: la georreferencia requiere latitud y longitud numéricas juntas.`,
    );
  }
  if (latitude !== "" && (Number(latitude) < -90 || Number(latitude) > 90)) {
    push(issues, step, `${field}.latitude`, `${label}: la latitud debe estar entre -90 y 90.`);
  }
  if (longitude !== "" && (Number(longitude) < -180 || Number(longitude) > 180)) {
    push(issues, step, `${field}.longitude`, `${label}: la longitud debe estar entre -180 y 180.`);
  }
}

function validateVehicle(
  issues: GreFormIssue[],
  step: GreStepId,
  field: string,
  vehicle: VehicleInput,
  label: string,
  required: boolean,
): void {
  if (!required && !hasData(Object.values(vehicle))) {
    return;
  }
  if (!PLATE_PATTERN.test(vehicle.plate.trim().toUpperCase())) {
    push(issues, step, `${field}.plate`, `${label}: la placa debe tener entre 6 y 8 caracteres.`);
  }
  if (!isBlank(vehicle.authorizationEntity) && vehicle.authorizationEntity.trim().length !== 2) {
    push(
      issues,
      step,
      `${field}.authorizationEntity`,
      `${label}: la entidad autorizante debe ser un código D-37 de 2 caracteres.`,
    );
  }
}

function validateDriver(
  issues: GreFormIssue[],
  step: GreStepId,
  field: string,
  driver: DriverInput,
  label: string,
  required: boolean,
): void {
  const hasAny = hasData([
    driver.docNumber,
    driver.firstName,
    driver.familyName,
    driver.license,
  ]);
  if (!required && !hasAny) {
    return;
  }
  if (!DOC_NUMBER_PATTERN.test(driver.docNumber.trim())) {
    push(issues, step, `${field}.docNumber`, `${label}: el documento debe tener 8 a 15 caracteres.`);
  }
  if (isBlank(driver.firstName)) {
    push(issues, step, `${field}.firstName`, `${label}: los nombres son obligatorios.`);
  }
  if (isBlank(driver.familyName)) {
    push(issues, step, `${field}.familyName`, `${label}: los apellidos son obligatorios.`);
  }
  if (!LICENSE_PATTERN.test(driver.license.trim().toUpperCase())) {
    push(issues, step, `${field}.license`, `${label}: la licencia debe tener 9 o 10 caracteres.`);
  }
}

function validateItem(
  issues: GreFormIssue[],
  step: GreStepId,
  index: number,
  item: ItemInput,
): void {
  const field = `items.${index}`;
  if (isBlank(item.code)) {
    push(issues, step, `${field}.code`, `Bien ${index + 1}: el código es obligatorio.`);
  }
  if (isBlank(item.description)) {
    push(issues, step, `${field}.description`, `Bien ${index + 1}: la descripción es obligatoria.`);
  }
  const quantity = Number(item.quantity);
  if (!Number.isFinite(quantity) || quantity <= 0) {
    push(issues, step, `${field}.quantity`, `Bien ${index + 1}: la cantidad debe ser mayor que cero.`);
  }
  if (isBlank(item.unit)) {
    push(issues, step, `${field}.unit`, `Bien ${index + 1}: la unidad es obligatoria.`);
  }
  if (!isBlank(item.gtin) && !GTIN_PATTERN.test(item.gtin.trim())) {
    push(issues, step, `${field}.gtin`, `Bien ${index + 1}: el GTIN debe tener 8 a 14 dígitos.`);
  }
  if (item.normalizedGood && !TARIFF_PATTERN.test(item.tariffCode.trim())) {
    push(
      issues,
      step,
      `${field}.tariffCode`,
      `Bien ${index + 1}: el bien normalizado exige una partida de 10 dígitos.`,
    );
  }
}

function validateIndicators(
  issues: GreFormIssue[],
  form: DespatchFormState,
): void {
  const indicators = form.shipment.indicators;
  const allowed = new Set(GRE31_INDICATORS.map((indicator) => indicator.value));
  if (form.documentType !== "31" && indicators.length > 0) {
    push(
      issues,
      6,
      "shipment.indicators",
      "Los indicadores de traslado aplican solo a la guía 31.",
    );
    return;
  }
  if (new Set(indicators).size !== indicators.length) {
    push(issues, 6, "shipment.indicators", "No se permite repetir indicadores.");
  }
  if (indicators.some((indicator) => !allowed.has(indicator))) {
    push(issues, 6, "shipment.indicators", "Hay un indicador fuera del catálogo permitido.");
  }
  if (indicators.filter((indicator) => indicator.startsWith("SUNAT_Envio_IndicadorPagadorFlete_")).length > 1) {
    push(issues, 6, "shipment.indicators", "Solo se permite un pagador de flete.");
  }
  if (indicators.includes(SUBCONTRACT_INDICATOR) && !partyHasData(form.subcontractor)) {
    push(issues, 6, "subcontractor.docNumber", "El indicador de subcontratación exige subcontratador.");
  }
  if (indicators.includes(PAYER_THIRD_INDICATOR) && !partyHasData(form.payer)) {
    push(issues, 6, "payer.docNumber", "El pagador por tercero exige los datos del pagador.");
  }
}

export function validateDespatchForm(form: DespatchFormState): GreFormIssue[] {
  const issues: GreFormIssue[] = [];

  // Step 1 — type, environment and series.
  if (form.documentType !== "09" && form.documentType !== "31") {
    push(issues, 1, "documentType", "Selecciona el tipo de guía 09 o 31.");
  }
  if (!isSeriesCompatible(form.documentType, form.series.trim())) {
    push(
      issues,
      1,
      "series",
      `La serie debe empezar con ${form.documentType === "31" ? "V" : "T"} y tener 4 caracteres.`,
    );
  }
  if (!isDate(form.issueDate)) {
    push(issues, 1, "issueDate", "La fecha de emisión debe tener formato AAAA-MM-DD.");
  }
  if (isProductionEnvironment(form.environment)) {
    push(
      issues,
      1,
      "environment",
      "Producción SUNAT está deshabilitada para emisión en este corte. Usa Beta o sandbox.",
    );
  }

  // Step 2 — parties.
  if (isBlank(form.issuerName)) {
    push(issues, 2, "issuerName", "El nombre del emisor es obligatorio.");
  }
  validateParty(issues, 2, "recipient", form.recipient, "Destinatario", true);
  if (form.documentType === "31") {
    validateParty(issues, 2, "sender", form.sender, "Remitente", true);
    validateRuc(issues, 2, "sender", form.sender, "Remitente");
  } else {
    validateParty(issues, 2, "sender", form.sender, "Remitente", false);
  }
  const carrierHasData = hasData(Object.values(form.carrier));
  if (carrierHasData) {
    if (!isBlank(form.carrier.authorizationEntity) && form.carrier.authorizationEntity.trim().length !== 2) {
      push(issues, 2, "carrier.authorizationEntity", "La entidad autorizante debe ser un código D-37 de 2 caracteres.");
    }
  }

  // Step 3 — shipment.
  if (isBlank(form.shipment.transferCode)) {
    push(issues, 3, "shipment.transferCode", "Selecciona el motivo de traslado.");
  }
  if (isBlank(form.shipment.transferMode)) {
    push(issues, 3, "shipment.transferMode", "Selecciona la modalidad de traslado.");
  }
  if (!isDate(form.shipment.transferDate)) {
    push(issues, 3, "shipment.transferDate", "La fecha de inicio de traslado debe ser AAAA-MM-DD.");
  }
  const weight = Number(form.shipment.weightTotal);
  if (!Number.isFinite(weight) || weight <= 0) {
    push(issues, 3, "shipment.weightTotal", "El peso total debe ser mayor que cero.");
  }
  if (isBlank(form.shipment.weightUnit)) {
    push(issues, 3, "shipment.weightUnit", "Selecciona la unidad de peso.");
  }
  validateDirection(issues, 3, "shipment.departure", form.shipment.departure, "Punto de partida");
  validateDirection(issues, 3, "shipment.arrival", form.shipment.arrival, "Punto de llegada");
  if (!isBlank(form.shipment.packages)) {
    const packages = Number(form.shipment.packages);
    if (!Number.isInteger(packages) || packages < 1) {
      push(issues, 3, "shipment.packages", "Los bultos deben ser un entero mayor que cero.");
    }
  }
  if (!isBlank(form.shipment.deliveryDate) && !isDate(form.shipment.deliveryDate)) {
    push(issues, 3, "shipment.deliveryDate", "La fecha de entrega debe ser AAAA-MM-DD.");
  }

  // Step 4 — fleet.
  validateVehicle(issues, 4, "vehicle", form.vehicle, "Vehículo principal", form.documentType === "31");
  if (form.secondaryVehicles.length > 2) {
    push(issues, 4, "secondaryVehicles", "Solo se permiten dos vehículos secundarios.");
  }
  form.secondaryVehicles.forEach((vehicle, index) => {
    validateVehicle(issues, 4, `secondaryVehicles.${index}`, vehicle, `Vehículo secundario ${index + 1}`, false);
  });
  validateDriver(issues, 4, "driver", form.driver, "Conductor principal", form.documentType === "31");
  if (form.secondaryDrivers.length > 2) {
    push(issues, 4, "secondaryDrivers", "Solo se permiten dos conductores secundarios.");
  }
  form.secondaryDrivers.forEach((driver, index) => {
    validateDriver(issues, 4, `secondaryDrivers.${index}`, driver, `Conductor secundario ${index + 1}`, false);
  });

  // Step 5 — goods.
  if (form.items.length === 0) {
    push(issues, 5, "items", "La guía requiere al menos un bien trasladado.");
  }
  form.items.forEach((item, index) => validateItem(issues, 5, index, item));

  // Step 6 — conditional data.
  form.relatedDocuments.forEach((document, index) => {
    if (isBlank(document.number)) {
      push(issues, 6, `relatedDocuments.${index}.number`, `Documento relacionado ${index + 1}: el número es obligatorio.`);
    }
    if (isBlank(document.type)) {
      push(issues, 6, `relatedDocuments.${index}.type`, `Documento relacionado ${index + 1}: el tipo es obligatorio.`);
    }
    if (!isBlank(document.issuerRuc) && !RUC_PATTERN.test(document.issuerRuc.trim())) {
      push(issues, 6, `relatedDocuments.${index}.issuerRuc`, `Documento relacionado ${index + 1}: el RUC debe tener 11 dígitos.`);
    }
  });
  validateParty(issues, 6, "subcontractor", form.subcontractor, "Subcontratador", false);
  if (partyHasData(form.subcontractor)) {
    validateRuc(issues, 6, "subcontractor", form.subcontractor, "Subcontratador");
  }
  validateParty(issues, 6, "payer", form.payer, "Pagador del flete", false);
  validateIndicators(issues, form);
  if (!isBlank(form.annotation)) {
    const annotation = form.annotation.trim();
    if (annotation.length < 3 || annotation.length > 500) {
      push(issues, 6, "annotation", "La anotación debe tener entre 3 y 500 caracteres.");
    }
  }
  if (form.note.trim().length > 250) {
    push(issues, 6, "note", "La nota interna no puede superar 250 caracteres.");
  }

  return issues;
}

export function issuesForStep(issues: GreFormIssue[], step: GreStepId): GreFormIssue[] {
  return issues.filter((issue) => issue.step === step);
}

export function stepHasIssues(issues: GreFormIssue[], step: GreStepId): boolean {
  return issues.some((issue) => issue.step === step);
}

export function firstIssueStep(issues: GreFormIssue[]): GreStepId | null {
  return issues.length > 0 ? issues[0].step : null;
}

export function validateSeriesForm(form: SeriesFormState): string[] {
  const issues: string[] = [];
  if (!isSeriesCompatible(form.documentType, form.series.trim().toUpperCase())) {
    issues.push(
      `La serie debe empezar con ${form.documentType === "31" ? "V" : "T"} y tener 4 caracteres.`,
    );
  }
  if (!isBlank(form.nextNumber)) {
    const next = Number(form.nextNumber);
    if (!Number.isInteger(next) || next < 1) {
      issues.push("El siguiente número debe ser un entero mayor que cero.");
    }
  }
  return issues;
}
