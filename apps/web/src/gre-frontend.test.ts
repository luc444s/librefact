import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  GRE_BASE,
  createDespatch,
  downloadGreArtifact,
  emitDespatch,
  listDespatches,
  listGreSeries,
  reconcileDespatch,
} from "../../../plugins/gre/frontend/api";
import { registerPlugin } from "../../../plugins/gre/frontend/register";
import { decodeArtifactBase64 } from "../../../plugins/gre/frontend/form/artifacts";
import {
  PAYER_THIRD_INDICATOR,
  SUBCONTRACT_INDICATOR,
} from "../../../plugins/gre/frontend/form/catalogs";
import {
  canEmitDocument,
  canReconcileDocument,
  documentLabel,
} from "../../../plugins/gre/frontend/form/display";
import { buildDespatchPayload, seriesPayload } from "../../../plugins/gre/frontend/form/mapping";
import {
  createEmptyDespatchForm,
  createEmptySeriesForm,
  emptyDirection,
  emptyItem,
} from "../../../plugins/gre/frontend/form/state";
import {
  firstIssueStep,
  issuesForStep,
  validateDespatchForm,
  validateSeriesForm,
} from "../../../plugins/gre/frontend/form/validation";
import type { DespatchFormState, DespatchRead } from "../../../plugins/gre/frontend/types";

function makeValid09(): DespatchFormState {
  const form = createEmptyDespatchForm("BETA");
  form.documentType = "09";
  form.series = "T001";
  form.issueDate = "2026-12-02";
  form.issuerName = "EMISOR PRUEBA SAC";
  form.recipient = {
    docType: "6",
    docNumber: "20987654321",
    name: "DESTINATARIO PRUEBA SAC",
  };
  form.shipment.transferCode = "01";
  form.shipment.transferMode = "02";
  form.shipment.transferDate = "2026-12-02";
  form.shipment.weightTotal = "10.5";
  form.shipment.weightUnit = "KGM";
  form.shipment.departure = {
    ...emptyDirection(),
    ubigeo: "150101",
    address: "PARTIDA",
  };
  form.shipment.arrival = {
    ...emptyDirection(),
    ubigeo: "150122",
    address: "LLEGADA",
  };
  form.items = [
    {
      ...emptyItem(),
      code: "P001",
      description: "BIEN DE PRUEBA",
      quantity: "2",
      unit: "NIU",
    },
  ];
  return form;
}

function makeValid31(): DespatchFormState {
  const form = makeValid09();
  form.documentType = "31";
  form.series = "V001";
  form.issuerName = "TRANSPORTISTA PRUEBA SAC";
  form.sender = {
    docType: "6",
    docNumber: "20111111111",
    name: "REMITENTE PRUEBA SAC",
  };
  form.vehicle = {
    plate: "ABC123",
    circulation: "TUC1234567890",
    authorization: "",
    authorizationEntity: "",
  };
  form.driver = {
    docType: "1",
    docNumber: "12345678",
    firstName: "JUAN",
    familyName: "PEREZ",
    license: "Q12345678",
  };
  form.shipment.description = "VENTA";
  form.shipment.packages = "2";
  form.shipment.indicators = ["SUNAT_Envio_IndicadorRetornoVehiculoVacio"];
  form.items = [
    {
      ...emptyItem(),
      code: "BIEN-1",
      description: "BIEN NORMALIZADO",
      quantity: "2",
      unit: "NIU",
      tariffCode: "1234567890",
      normalizedGood: true,
    },
  ];
  return form;
}

describe("GRE API client contract", () => {
  let calls: Array<{ url: string; init?: RequestInit }> = [];

  beforeEach(() => {
    calls = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        calls.push({ url: String(input), init });
        return new Response(JSON.stringify({ ok: true }), {
          status: 200,
          headers: { "content-type": "application/json" },
        });
      }),
    );
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("uses existing GRE routes, filters and idempotency header", async () => {
    await listGreSeries("BETA");
    await listDespatches({
      environment: "BETA",
      document_type: "09",
      transport_status: "TIMEOUT",
      tax_status: "UNKNOWN",
      limit: 50,
      offset: 0,
    });
    const payload = buildDespatchPayload(makeValid09());
    await createDespatch(payload, "idem-gre-1");
    await emitDespatch("doc-1");
    await reconcileDespatch("doc-1");
    await downloadGreArtifact("doc-1", "cdr");

    expect(calls[0].url).toBe("http://127.0.0.1:8000/api/v1/plugins/gre/gre/series?environment=BETA");
    expect(calls[1].url).toContain(`${GRE_BASE}/despatches?`);
    expect(calls[1].url).toContain("environment=BETA");
    expect(calls[1].url).toContain("document_type=09");
    expect(calls[1].url).toContain("transport_status=TIMEOUT");
    expect(calls[1].url).toContain("tax_status=UNKNOWN");

    expect(calls[2].url).toBe("http://127.0.0.1:8000/api/v1/plugins/gre/gre/despatches");
    expect(calls[2].init?.method).toBe("POST");
    expect(new Headers(calls[2].init?.headers).get("Idempotency-Key")).toBe("idem-gre-1");
    const body = JSON.parse(String(calls[2].init?.body)) as Record<string, unknown>;
    expect(body.emit).toBe(false);
    expect(body).not.toHaveProperty("number");

    expect(calls[3].url).toContain("/despatches/doc-1/emit");
    expect(calls[3].init?.method).toBe("POST");
    expect(calls[4].url).toContain("/despatches/doc-1/reconcile");
    expect(calls[4].init?.method).toBe("POST");
    expect(calls[5].url).toContain("/despatches/doc-1/artifacts/cdr");
    expect(calls[5].init?.method ?? "GET").toBe("GET");
  });

  it("decodes artifact content_base64 in the browser helper", () => {
    const bytes = decodeArtifactBase64({
      filename: "R-20123456789-09-T001-1.zip",
      mime_type: "application/zip",
      content_base64: btoa("PK\u0003\u0004"),
    });
    expect(Array.from(bytes)).toEqual([80, 75, 3, 4]);
  });
});

describe("GRE seven-step mapping", () => {
  it("maps step 1-7 to DespatchCreate for 09 without a correlative", () => {
    const form = makeValid09();
    form.relatedDocuments = [
      { number: "F001-1", type: "01", typeDescription: "Factura", issuerRuc: "" },
    ];
    form.annotation = "TRASLADO DE PRUEBA";

    const payload = buildDespatchPayload(form);

    expect(payload.document_type).toBe("09");
    expect(payload.series).toBe("T001");
    expect(payload.issue_date).toBe("2026-12-02");
    expect(payload.issuer_name).toBe("EMISOR PRUEBA SAC");
    expect(payload.recipient).toEqual({
      doc_type: "6",
      doc_number: "20987654321",
      name: "DESTINATARIO PRUEBA SAC",
    });
    expect(payload.sender).toBeUndefined();
    expect(payload.vehicle).toBeUndefined();
    expect(payload.driver).toBeUndefined();
    expect(payload.shipment).toMatchObject({
      transfer_code: "01",
      transfer_mode: "02",
      transfer_date: "2026-12-02",
      weight_total: 10.5,
      weight_unit: "KGM",
      departure: { ubigeo: "150101", address: "PARTIDA" },
      arrival: { ubigeo: "150122", address: "LLEGADA" },
    });
    expect(payload.items).toEqual([
      {
        code: "P001",
        description: "BIEN DE PRUEBA",
        quantity: 2,
        unit: "NIU",
        gtin: null,
        sunat_code: null,
        tariff_code: null,
        normalized_good: false,
      },
    ]);
    expect(payload.related_documents?.[0]).toMatchObject({ number: "F001-1", type: "01" });
    expect(payload.annotation).toBe("TRASLADO DE PRUEBA");
    expect(payload.emit).toBe(false);
    expect(payload).not.toHaveProperty("number");
    expect(Object.keys(payload)).not.toContain("number");
  });

  it("maps 31 sender, fleet, indicators and normalized goods", () => {
    const form = makeValid31();
    form.vehicle.authorizationEntity = "MTC";
    form.secondaryVehicles = [
      { plate: "XYZ789", circulation: "", authorization: "", authorizationEntity: "" },
    ];
    form.secondaryDrivers = [
      {
        docType: "1",
        docNumber: "87654321",
        firstName: "ANA",
        familyName: "GOMEZ",
        license: "Q87654321",
      },
    ];

    const payload = buildDespatchPayload(form);

    expect(payload.document_type).toBe("31");
    expect(payload.series).toBe("V001");
    expect(payload.sender).toEqual({
      doc_type: "6",
      doc_number: "20111111111",
      name: "REMITENTE PRUEBA SAC",
    });
    expect(payload.vehicle).toMatchObject({
      plate: "ABC123",
      circulation: "TUC1234567890",
      authorization_entity: "MTC",
    });
    expect(payload.driver).toMatchObject({
      doc_number: "12345678",
      first_name: "JUAN",
      family_name: "PEREZ",
      license: "Q12345678",
    });
    expect(payload.secondary_vehicles).toEqual([
      {
        plate: "XYZ789",
        circulation: null,
        authorization: null,
        authorization_entity: null,
      },
    ]);
    expect(payload.secondary_drivers).toEqual([
      {
        doc_type: "1",
        doc_number: "87654321",
        first_name: "ANA",
        family_name: "GOMEZ",
        license: "Q87654321",
      },
    ]);
    expect(payload.shipment.indicators).toEqual(["SUNAT_Envio_IndicadorRetornoVehiculoVacio"]);
    expect(payload.items[0]).toMatchObject({
      tariff_code: "1234567890",
      normalized_good: true,
    });
  });

  it("keeps valid 09 and 31 forms without preflight errors", () => {
    expect(validateDespatchForm(makeValid09())).toEqual([]);
    expect(validateDespatchForm(makeValid31())).toEqual([]);
  });
});

describe("GRE conditional rules", () => {
  it("requires transportista sender, vehicle and driver for 31", () => {
    const form = makeValid31();
    form.sender = { docType: "6", docNumber: "", name: "" };
    form.vehicle = { plate: "", circulation: "", authorization: "", authorizationEntity: "" };
    form.driver = {
      docType: "1",
      docNumber: "",
      firstName: "",
      familyName: "",
      license: "",
    };

    const issues = validateDespatchForm(form);
    const fields = issues.map((issue) => issue.field);

    expect(fields).toContain("sender.docNumber");
    expect(fields).toContain("vehicle.plate");
    expect(fields).toContain("driver.docNumber");
    expect(fields).toContain("driver.license");
  });

  it("rejects indicators on 09 and normalized goods without tariff code", () => {
    const form = makeValid09();
    form.shipment.indicators = ["SUNAT_Envio_IndicadorRetornoVehiculoVacio"];
    form.items[0].normalizedGood = true;
    form.items[0].tariffCode = "";

    const issues = validateDespatchForm(form);

    expect(issuesForStep(issues, 6).map((issue) => issue.field)).toContain("shipment.indicators");
    expect(issuesForStep(issues, 5).map((issue) => issue.field)).toContain("items.0.tariffCode");
  });

  it("couples subcontract and third-payer indicators to their parties", () => {
    const form = makeValid31();
    form.shipment.indicators = [SUBCONTRACT_INDICATOR, PAYER_THIRD_INDICATOR];

    const issues = validateDespatchForm(form);

    expect(issues.map((issue) => issue.field)).toContain("subcontractor.docNumber");
    expect(issues.map((issue) => issue.field)).toContain("payer.docNumber");
  });

  it("blocks production environments instead of falling back", () => {
    const form = makeValid09();
    form.environment = "SUNAT_PRODUCTION";

    const issues = validateDespatchForm(form);

    expect(firstIssueStep(issues)).toBe(1);
    expect(issues.map((issue) => issue.field)).toContain("environment");
  });
});

describe("GRE series and emission safety", () => {
  it("validates T### for 09 and V### for 31 without document correlative input", () => {
    const series = createEmptySeriesForm("BETA");
    series.series = "V001";
    expect(validateSeriesForm(series)).toHaveLength(1);

    series.series = "T001";
    expect(validateSeriesForm(series)).toEqual([]);
    expect(seriesPayload(series)).toEqual({
      environment: "BETA",
      document_type: "09",
      series: "T001",
      next_number: null,
      enabled: true,
    });

    const form = createEmptyDespatchForm();
    expect(Object.prototype.hasOwnProperty.call(form, "number")).toBe(false);
  });

  it("offers emit only for a created pending draft and never for production", () => {
    const document = {
      id: "doc-1",
      environment: "BETA",
      issuer_ruc: "20123456789",
      document_type: "09",
      series: "T001",
      number: 1,
      doc_status: "DRAFT",
      transport_status: "PENDING",
      tax_status: "PENDING",
      ticket: null,
      attempt_count: 0,
      xml_hash: null,
      zip_hash: null,
      cdr_hash: null,
      cdr_code: null,
      cdr_description: null,
      has_xml: false,
      has_zip: false,
      has_cdr: false,
      created_at: "2026-12-02T00:00:00Z",
      updated_at: "2026-12-02T00:00:00Z",
    } satisfies DespatchRead;

    expect(documentLabel(document)).toBe("T001-1");
    expect(canEmitDocument(document)).toBe(true);
    expect(canEmitDocument({ ...document, environment: "SUNAT_PRODUCTION" })).toBe(false);
    expect(canEmitDocument({ ...document, transport_status: "TIMEOUT" })).toBe(false);

    expect(canReconcileDocument(document)).toBe(false);
    expect(canReconcileDocument({ ...document, ticket: "TICKET-1", transport_status: "TIMEOUT" })).toBe(true);
    expect(canReconcileDocument({ ...document, ticket: "TICKET-1", tax_status: "ACCEPTED" })).toBe(false);
  });
});

describe("GRE registration", () => {
  it("registers list, wizard and detail routes with existing permissions", () => {
    const registration = registerPlugin({ appBasePath: "/app" });

    expect(registration.pluginId).toBe("gre");
    const routes = Object.fromEntries(
      registration.routes.map((route) => [route.path, route.requiredPermissions]),
    );
    expect(routes).toEqual({
      gre: ["gre.despatch.read"],
      "gre/nueva": ["gre.despatch.manage"],
      "gre/:id": ["gre.despatch.read"],
    });
    expect(registration.navigation).toEqual([
      {
        to: "/app/gre",
        label: "Guías de Remisión",
        group: "Ventas",
        requiredPermissions: ["gre.despatch.read"],
      },
    ]);
    expect(registration.widgets).toEqual([]);
  });
});
