import type {
  DespatchCreate,
  DespatchFormState,
  DirectionInput,
  DriverInput,
  GreDirection,
  GreParty,
  GreVehicle,
  ItemInput,
  PartyInput,
  RelatedDocumentInput,
  VehicleInput,
} from "../types";
import {
  isBlank,
  parseNumberOrNull,
  trimmed,
  trimmedOrNull,
} from "./state";

function hasData(values: string[]): boolean {
  return values.some((value) => !isBlank(value));
}

function mapParty(party: PartyInput): GreParty {
  return {
    doc_type: trimmed(party.docType),
    doc_number: trimmed(party.docNumber).toUpperCase(),
    name: trimmed(party.name),
  };
}

function optionalParty(party: PartyInput): GreParty | undefined {
  if (isBlank(party.docNumber) && isBlank(party.name)) {
    return undefined;
  }
  return mapParty(party);
}

function mapDirection(direction: DirectionInput): GreDirection {
  return {
    ubigeo: trimmed(direction.ubigeo),
    address: trimmed(direction.address),
    cod_local: trimmedOrNull(direction.codLocal),
    issuer_ruc: trimmedOrNull(direction.issuerRuc),
    latitude: parseNumberOrNull(direction.latitude),
    longitude: parseNumberOrNull(direction.longitude),
  };
}

function mapVehicle(vehicle: VehicleInput): GreVehicle {
  return {
    plate: trimmed(vehicle.plate).toUpperCase(),
    circulation: trimmedOrNull(vehicle.circulation),
    authorization: trimmedOrNull(vehicle.authorization),
    authorization_entity: trimmedOrNull(vehicle.authorizationEntity),
  };
}

function optionalVehicle(vehicle: VehicleInput) {
  if (!hasData(Object.values(vehicle))) {
    return undefined;
  }
  return mapVehicle(vehicle);
}

function mapDriver(driver: DriverInput) {
  return {
    doc_type: trimmed(driver.docType),
    doc_number: trimmed(driver.docNumber).toUpperCase(),
    first_name: trimmed(driver.firstName),
    family_name: trimmed(driver.familyName),
    license: trimmed(driver.license).toUpperCase(),
  };
}

function optionalDriver(driver: DriverInput) {
  if (
    isBlank(driver.docNumber) &&
    isBlank(driver.firstName) &&
    isBlank(driver.familyName) &&
    isBlank(driver.license)
  ) {
    return undefined;
  }
  return mapDriver(driver);
}

function mapRelatedDocument(document: RelatedDocumentInput) {
  return {
    number: trimmed(document.number),
    type: trimmed(document.type),
    type_description: trimmed(document.typeDescription),
    issuer_ruc: trimmedOrNull(document.issuerRuc),
  };
}

function mapItem(item: ItemInput) {
  return {
    code: trimmed(item.code),
    description: trimmed(item.description),
    quantity: Number(item.quantity),
    unit: trimmed(item.unit),
    gtin: trimmedOrNull(item.gtin),
    sunat_code: trimmedOrNull(item.sunatCode),
    tariff_code: trimmedOrNull(item.tariffCode),
    normalized_good: item.normalizedGood,
  };
}

/**
 * Translate the seven wizard steps into the existing `DespatchCreate`.
 * The correlative (`number`) is intentionally absent: only the backend
 * reserves it after preflight READY as part of `POST /gre/despatches`.
 */
export function buildDespatchPayload(form: DespatchFormState): DespatchCreate {
  const sender = optionalParty(form.sender);
  const subcontractor = optionalParty(form.subcontractor);
  const payer = optionalParty(form.payer);
  const carrier = hasData(Object.values(form.carrier))
    ? {
        mtc: trimmedOrNull(form.carrier.mtc),
        authorization: trimmedOrNull(form.carrier.authorization),
        authorization_entity: trimmedOrNull(form.carrier.authorizationEntity),
      }
    : undefined;
  const vehicle = optionalVehicle(form.vehicle);
  const driver = optionalDriver(form.driver);
  const secondaryVehicles = form.secondaryVehicles
    .map((item) => optionalVehicle(item))
    .filter((item): item is ReturnType<typeof mapVehicle> => item !== undefined);
  const secondaryDrivers = form.secondaryDrivers
    .map((item) => optionalDriver(item))
    .filter((item): item is ReturnType<typeof mapDriver> => item !== undefined);
  const relatedDocuments = form.relatedDocuments.map((item) => mapRelatedDocument(item));

  const payload: DespatchCreate = {
    environment: form.environment,
    document_type: form.documentType,
    series: trimmed(form.series).toUpperCase(),
    issue_date: trimmed(form.issueDate),
    issuer_name: trimmed(form.issuerName),
    note: trimmedOrNull(form.note),
    recipient: mapParty(form.recipient),
    shipment: {
      transfer_code: trimmed(form.shipment.transferCode),
      transfer_mode: trimmed(form.shipment.transferMode),
      transfer_date: trimmed(form.shipment.transferDate),
      weight_total: Number(form.shipment.weightTotal),
      weight_unit: trimmed(form.shipment.weightUnit),
      departure: mapDirection(form.shipment.departure),
      arrival: mapDirection(form.shipment.arrival),
      description: trimmedOrNull(form.shipment.description),
      weight_support: trimmedOrNull(form.shipment.weightSupport),
      packages: parseNumberOrNull(form.shipment.packages),
      delivery_date: trimmedOrNull(form.shipment.deliveryDate),
      indicators: [...form.shipment.indicators],
    },
    items: form.items.map((item) => mapItem(item)),
    emit: false,
  };

  if (sender) payload.sender = sender;
  if (subcontractor) payload.subcontractor = subcontractor;
  if (payer) payload.payer = payer;
  if (carrier) payload.carrier = carrier;
  if (vehicle) payload.vehicle = vehicle;
  if (secondaryVehicles.length > 0) payload.secondary_vehicles = secondaryVehicles;
  if (driver) payload.driver = driver;
  if (secondaryDrivers.length > 0) payload.secondary_drivers = secondaryDrivers;
  if (relatedDocuments.length > 0) payload.related_documents = relatedDocuments;
  payload.annotation = trimmedOrNull(form.annotation);

  return payload;
}

export function seriesPayload(form: {
  environment: DespatchCreate["environment"];
  documentType: DespatchCreate["document_type"];
  series: string;
  nextNumber: string;
  enabled: boolean;
}) {
  return {
    environment: form.environment,
    document_type: form.documentType,
    series: trimmed(form.series).toUpperCase(),
    next_number: parseNumberOrNull(form.nextNumber),
    enabled: form.enabled,
  };
}
