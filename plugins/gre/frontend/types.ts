export type GreEnvironment =
  | "BETA"
  | "PRODUCTION"
  | "LOCAL_MOCK"
  | "NUBEFACT_SANDBOX"
  | "SUNAT_PRODUCTION";

export type GreDocumentType = "09" | "31";

export type GreArtifactKind = "xml" | "zip" | "cdr";

export type GreDocumentStatus = "DRAFT" | "ISSUED" | string;

export type GreTransportStatus =
  | "PENDING"
  | "SENDING"
  | "SENT"
  | "TIMEOUT"
  | "RECONCILING"
  | "DELIVERED"
  | "TRANSPORT_ERROR"
  | string;

export type GreTaxStatus =
  | "PENDING"
  | "ACCEPTED"
  | "ACCEPTED_WITH_OBSERVATIONS"
  | "REJECTED"
  | "UNKNOWN"
  | string;

/** Party exactly as accepted by `DespatchCreate` (schema `Party`/`Recipient`). */
export type GreParty = {
  doc_type: string;
  doc_number: string;
  name: string;
};

export type GreCarrier = {
  mtc: string | null;
  authorization: string | null;
  authorization_entity: string | null;
};

export type GreVehicle = {
  plate: string;
  circulation?: string | null;
  authorization?: string | null;
  authorization_entity?: string | null;
};

export type GreDriver = {
  doc_type: string;
  doc_number: string;
  first_name: string;
  family_name: string;
  license: string;
};

export type GreRelatedDocument = {
  number: string;
  type: string;
  type_description?: string;
  issuer_ruc?: string | null;
};

export type GreDirection = {
  ubigeo: string;
  address?: string;
  cod_local?: string | null;
  issuer_ruc?: string | null;
  latitude?: number | null;
  longitude?: number | null;
};

export type GreShipment = {
  transfer_code: string;
  transfer_mode: string;
  transfer_date: string;
  weight_total: number;
  weight_unit: string;
  departure: GreDirection;
  arrival: GreDirection;
  description?: string | null;
  weight_support?: string | null;
  packages?: number | null;
  delivery_date?: string | null;
  indicators: string[];
};

export type GreDespatchItem = {
  code: string;
  description: string;
  quantity: number;
  unit: string;
  gtin?: string | null;
  sunat_code?: string | null;
  tariff_code?: string | null;
  normalized_good: boolean;
};

/** Payload accepted by the existing backend `POST /gre/despatches`. */
export type DespatchCreate = {
  environment: GreEnvironment;
  document_type: GreDocumentType;
  series: string;
  issue_date: string;
  issuer_name: string;
  note?: string | null;
  recipient: GreParty;
  sender?: GreParty;
  subcontractor?: GreParty;
  payer?: GreParty;
  carrier?: GreCarrier;
  vehicle?: GreVehicle;
  secondary_vehicles?: GreVehicle[];
  driver?: GreDriver;
  secondary_drivers?: GreDriver[];
  related_documents?: GreRelatedDocument[];
  annotation?: string | null;
  shipment: GreShipment;
  items: GreDespatchItem[];
  emit: boolean;
};

export type DespatchRead = {
  id: string;
  environment: string;
  issuer_ruc: string;
  document_type: string;
  series: string;
  number: number;
  doc_status: GreDocumentStatus;
  transport_status: GreTransportStatus;
  tax_status: GreTaxStatus;
  ticket: string | null;
  attempt_count: number;
  xml_hash: string | null;
  zip_hash: string | null;
  cdr_hash: string | null;
  cdr_code: string | null;
  cdr_description: string | null;
  has_xml: boolean;
  has_zip: boolean;
  has_cdr: boolean;
  created_at: string;
  updated_at: string;
};

export type SeriesCreate = {
  environment: GreEnvironment;
  document_type: GreDocumentType;
  series: string;
  next_number?: number | null;
  enabled: boolean;
};

export type SeriesRead = {
  id: string;
  environment: string;
  issuer_ruc: string;
  document_type: string;
  series: string;
  next_number: number;
  enabled: boolean;
  created_at: string;
  updated_at: string;
};

export type ArtifactRead = {
  filename: string;
  mime_type: string;
  content_base64: string;
};

/** Internal guide snapshot persisted by the backend (`snapshot_json`). */
export type GreGuideSnapshot = {
  environment?: string;
  issuer_ruc?: string;
  issuer_name?: string;
  document_type?: string;
  series?: string;
  number?: number;
  issue_date?: string;
  note?: string | null;
  annotation?: string | null;
  recipient?: GreParty;
  sender?: GreParty | null;
  subcontractor?: GreParty | null;
  payer?: GreParty | null;
  carrier?: GreCarrier | null;
  vehicle?: GreVehicle | null;
  secondary_vehicles?: GreVehicle[];
  driver?: GreDriver | null;
  secondary_drivers?: GreDriver[];
  related_documents?: GreRelatedDocument[];
  shipment?: GreShipment;
  items?: GreDespatchItem[];
};

export type GrePreviewRead = {
  document: DespatchRead;
  guide: GreGuideSnapshot;
};

export type DespatchFilters = {
  environment?: string;
  document_type?: string;
  transport_status?: string;
  tax_status?: string;
  limit?: number;
  offset?: number;
};

/* ------------------------------------------------------------------ */
/* Wizard state (local, never sent as-is)                              */
/* ------------------------------------------------------------------ */

export type PartyInput = {
  docType: string;
  docNumber: string;
  name: string;
};

export type CarrierInput = {
  mtc: string;
  authorization: string;
  authorizationEntity: string;
};

export type VehicleInput = {
  plate: string;
  circulation: string;
  authorization: string;
  authorizationEntity: string;
};

export type DriverInput = {
  docType: string;
  docNumber: string;
  firstName: string;
  familyName: string;
  license: string;
};

export type RelatedDocumentInput = {
  number: string;
  type: string;
  typeDescription: string;
  issuerRuc: string;
};

export type DirectionInput = {
  ubigeo: string;
  address: string;
  codLocal: string;
  issuerRuc: string;
  latitude: string;
  longitude: string;
};

export type ShipmentInput = {
  transferCode: string;
  transferMode: string;
  transferDate: string;
  weightTotal: string;
  weightUnit: string;
  departure: DirectionInput;
  arrival: DirectionInput;
  description: string;
  weightSupport: string;
  packages: string;
  deliveryDate: string;
  indicators: string[];
};

export type ItemInput = {
  code: string;
  description: string;
  quantity: string;
  unit: string;
  gtin: string;
  sunatCode: string;
  tariffCode: string;
  normalizedGood: boolean;
};

export type DespatchFormState = {
  documentType: GreDocumentType;
  environment: GreEnvironment;
  series: string;
  issueDate: string;
  issuerName: string;
  note: string;
  recipient: PartyInput;
  sender: PartyInput;
  carrier: CarrierInput;
  vehicle: VehicleInput;
  secondaryVehicles: VehicleInput[];
  driver: DriverInput;
  secondaryDrivers: DriverInput[];
  subcontractor: PartyInput;
  payer: PartyInput;
  relatedDocuments: RelatedDocumentInput[];
  annotation: string;
  shipment: ShipmentInput;
  items: ItemInput[];
};

export type SeriesFormState = {
  environment: GreEnvironment;
  documentType: GreDocumentType;
  series: string;
  nextNumber: string;
  enabled: boolean;
};

export type GreStepId = 1 | 2 | 3 | 4 | 5 | 6 | 7;

export type GreFormIssue = {
  step: GreStepId;
  field: string;
  message: string;
};
