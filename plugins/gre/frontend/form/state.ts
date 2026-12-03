import type {
  DespatchFormState,
  DirectionInput,
  DriverInput,
  GreEnvironment,
  ItemInput,
  PartyInput,
  RelatedDocumentInput,
  SeriesFormState,
  VehicleInput,
} from "../types";
import { documentTypePrefix } from "./catalogs";

export function todayIsoDate(): string {
  return new Date().toISOString().slice(0, 10);
}

export function emptyParty(): PartyInput {
  return { docType: "6", docNumber: "", name: "" };
}

export function emptyDirection(): DirectionInput {
  return {
    ubigeo: "",
    address: "",
    codLocal: "",
    issuerRuc: "",
    latitude: "",
    longitude: "",
  };
}

export function emptyVehicle(): VehicleInput {
  return {
    plate: "",
    circulation: "",
    authorization: "",
    authorizationEntity: "",
  };
}

export function emptyDriver(): DriverInput {
  return {
    docType: "1",
    docNumber: "",
    firstName: "",
    familyName: "",
    license: "",
  };
}

export function emptyItem(): ItemInput {
  return {
    code: "",
    description: "",
    quantity: "1",
    unit: "NIU",
    gtin: "",
    sunatCode: "",
    tariffCode: "",
    normalizedGood: false,
  };
}

export function emptyRelatedDocument(): RelatedDocumentInput {
  return { number: "", type: "09", typeDescription: "", issuerRuc: "" };
}

export function createEmptyDespatchForm(
  environment: GreEnvironment = "BETA",
): DespatchFormState {
  return {
    documentType: "09",
    environment,
    series: "",
    issueDate: todayIsoDate(),
    issuerName: "",
    note: "",
    recipient: emptyParty(),
    sender: emptyParty(),
    carrier: { mtc: "", authorization: "", authorizationEntity: "" },
    vehicle: emptyVehicle(),
    secondaryVehicles: [],
    driver: emptyDriver(),
    secondaryDrivers: [],
    subcontractor: emptyParty(),
    payer: emptyParty(),
    relatedDocuments: [],
    annotation: "",
    shipment: {
      transferCode: "01",
      transferMode: "02",
      transferDate: todayIsoDate(),
      weightTotal: "",
      weightUnit: "KGM",
      departure: emptyDirection(),
      arrival: emptyDirection(),
      description: "",
      weightSupport: "",
      packages: "",
      deliveryDate: "",
      indicators: [],
    },
    items: [emptyItem()],
  };
}

export function createEmptySeriesForm(
  environment: GreEnvironment = "BETA",
): SeriesFormState {
  return {
    environment,
    documentType: "09",
    series: `${documentTypePrefix("09")}001`,
    nextNumber: "",
    enabled: true,
  };
}

export function isBlank(value: string | null | undefined): boolean {
  return value === null || value === undefined || value.trim() === "";
}

export function trimmedOrNull(value: string): string | null {
  const trimmed = value.trim();
  return trimmed === "" ? null : trimmed;
}

export function trimmed(value: string): string {
  return value.trim();
}

export function parseNumberOrNull(value: string): number | null {
  if (isBlank(value)) {
    return null;
  }
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : null;
}

/** A stable key for retrying the same draft creation without duplicating it. */
export function createIdempotencyKey(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `gre-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}
