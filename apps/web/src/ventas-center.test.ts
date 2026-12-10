import { describe, expect, it } from "vitest";

import { buildVentasRegistrationData } from "../../../plugins/ventas/frontend/registration";
import {
  countByTab,
  deriveOrderTab,
  filterByDateRange,
  filterByStatus,
  filterByTab,
  formatRelativeTime,
  hasObservations,
  indexLatestEmissionsByOrder,
  normalizeUnifiedFeed,
  searchDocs,
  statusFiltersFor,
  summarizeFeed,
  type UnifiedDoc,
} from "../../../plugins/ventas/frontend/center/feed";
import {
  buildShellSidebarSections,
  filterShellNavSectionsForMode,
  isRouteHiddenInMode,
  MODE_FALLBACK_PATH,
} from "./features/shell/navigation";
import type { SalesOrder } from "../../../plugins/ventas/frontend/types";
import type {
  CreditNote,
  DebitNote,
  FiscalEmission,
} from "../../../plugins/ventas/facturacion/frontend/api";
import type { DespatchRead } from "../../../plugins/gre/frontend/types";

function makeOrder(overrides: Partial<SalesOrder> & { id: string }): SalesOrder {
  return {
    customer: null,
    document_type: "NOTA_VENTA",
    customer_name: "Comercial Andina SAC",
    customer_document_type: "6",
    customer_document_number: "20123456789",
    customer_address: null,
    status: "DRAFT",
    order_date: "2026-12-01",
    expected_date: null,
    notes: null,
    created_by: "user-1",
    created_at: "2026-12-01T09:00:00Z",
    updated_at: "2026-12-01T09:00:00Z",
    document_series_id: null,
    document_series: null,
    document_number: null,
    document_full_number: null,
    ...overrides,
  };
}

function makeEmission(
  overrides: Partial<FiscalEmission> & { id: string; order_id: string },
): FiscalEmission {
  return {
    document_type: "FACTURA",
    document_series: "F001",
    document_number: 123,
    status: "ACCEPTED",
    environment: null,
    sunat_code: null,
    sunat_description: null,
    sunat_notes: null,
    sunat_error_code: null,
    sunat_error_message: null,
    xml_filename: null,
    xml_signed_hash: null,
    cdr_zip_path: null,
    cdr_zip_hash: null,
    cdr_zip_size: null,
    cdr_response_code: null,
    cdr_description: null,
    attempt_count: 1,
    last_attempt_at: null,
    created_at: "2026-12-01T10:00:00Z",
    updated_at: "2026-12-01T10:00:00Z",
    ...overrides,
  };
}

function makeDespatch(
  overrides: Partial<DespatchRead> & { id: string },
): DespatchRead {
  return {
    environment: "BETA",
    issuer_ruc: "20123456789",
    document_type: "09",
    series: "T001",
    number: 7,
    doc_status: "ISSUED",
    transport_status: "SENT",
    tax_status: "ACCEPTED",
    ticket: null,
    attempt_count: 1,
    xml_hash: null,
    zip_hash: null,
    cdr_hash: null,
    cdr_code: null,
    cdr_description: null,
    has_xml: false,
    has_zip: false,
    has_cdr: false,
    created_at: "2026-12-01T11:00:00Z",
    updated_at: "2026-12-01T11:00:00Z",
    ...overrides,
  };
}

function makeCreditNote(
  overrides: Partial<CreditNote> & { id: string; affected_emission_id: string },
): CreditNote {
  return {
    environment: "BETA",
    document_type: "07",
    series: "FC01",
    number: 9,
    currency: "PEN",
    reason_code: "01",
    reason: "Anulación",
    total: 472,
    mechanism: null,
    catalog_version: null,
    monetary_effect: null,
    taxable_effect: null,
    igv_effect: null,
    transport_status: "SENT",
    tax_status: "ACCEPTED",
    cdr_code: null,
    xml_hash: null,
    pdf_hash: null,
    cdr_hash: null,
    has_xml: false,
    has_pdf: false,
    has_cdr: false,
    created_at: "2026-12-01T12:00:00Z",
    ...overrides,
  };
}

function makeDebitNote(
  overrides: Partial<DebitNote> & { id: string; affected_document_id: string },
): DebitNote {
  return {
    environment: "BETA",
    document_type: "08",
    series: "FC01",
    number: 4,
    currency: "PEN",
    reason_code: "01",
    reason: "Ajuste",
    affected_series: "F001",
    affected_number: 123,
    total: 118,
    taxable: 100,
    igv: 18,
    mechanism: "01",
    catalog_version: "1",
    transport_status: "SENT",
    tax_status: "ACCEPTED",
    cdr_code: null,
    xml_hash: null,
    pdf_hash: null,
    cdr_hash: null,
    has_xml: false,
    has_pdf: false,
    has_cdr: false,
    created_at: "2026-12-01T13:00:00Z",
    ...overrides,
  };
}

function feedWith(overrides: {
  orders?: SalesOrder[];
  emissions?: FiscalEmission[];
  despatches?: DespatchRead[];
  creditNotes?: CreditNote[];
  debitNotes?: DebitNote[];
}): UnifiedDoc[] {
  return normalizeUnifiedFeed({
    orders: overrides.orders ?? [],
    emissions: overrides.emissions ?? [],
    despatches: overrides.despatches ?? [],
    creditNotes: overrides.creditNotes ?? [],
    debitNotes: overrides.debitNotes ?? [],
  });
}

describe("Centro de ventas: fase y pestañas", () => {
  it("keeps NOTA_VENTA in Ventas even if a fiscal emission exists", () => {
    const order = makeOrder({ id: "o-nv", document_type: "NOTA_VENTA" });
    const emission = makeEmission({ id: "e-nv", order_id: "o-nv" });

    expect(deriveOrderTab(order, emission)).toBe("ventas");
    const [doc] = feedWith({ orders: [order], emissions: [emission] });
    expect(doc.tab).toBe("ventas");
    expect(doc.documentType).toBe("NV");
    expect(doc.statusLabel).toBe("Borrador");
  });

  it("moves FACTURA/BOLETA to Facturación only after emission and shows Por emitir before", () => {
    const fatura = makeOrder({
      id: "o-f",
      document_type: "FACTURA",
      document_full_number: "F001-000123",
      status: "CONFIRMED",
    });
    const emission = makeEmission({ id: "e-f", order_id: "o-f" });

    const before = feedWith({ orders: [fatura] });
    expect(before[0].tab).toBe("ventas");
    expect(before[0].statusLabel).toBe("Por emitir");

    const after = feedWith({ orders: [fatura], emissions: [emission] });
    expect(after).toHaveLength(1);
    expect(after[0].tab).toBe("facturacion");
    expect(after[0].emission?.id).toBe("e-f");
    expect(after[0].statusLabel).toBe("Aceptada");
  });

  it("uses the most recent emission per order and does not duplicate the sale card", () => {
    const order = makeOrder({ id: "o-f", document_type: "BOLETA", document_full_number: "B001-000045" });
    const older = makeEmission({
      id: "e-old",
      order_id: "o-f",
      document_number: 1,
      created_at: "2026-12-01T10:00:00Z",
      updated_at: "2026-12-01T10:00:00Z",
    });
    const newer = makeEmission({
      id: "e-new",
      order_id: "o-f",
      document_number: 2,
      created_at: "2026-12-01T12:00:00Z",
      updated_at: "2026-12-01T12:00:00Z",
    });

    const indexed = indexLatestEmissionsByOrder([older, newer]);
    expect(indexed.get("o-f")?.id).toBe("e-new");

    const docs = feedWith({ orders: [order], emissions: [older, newer] });
    const orderDocs = docs.filter((doc) => doc.order?.id === "o-f");
    expect(orderDocs).toHaveLength(1);
    expect(orderDocs[0].emission?.id).toBe("e-new");
    expect(orderDocs[0].tab).toBe("facturacion");
  });

  it("adds notes 07/08 as their own Facturación cards linked to the affected emission", () => {
    const order = makeOrder({ id: "o-f", document_type: "FACTURA", document_full_number: "F001-000123" });
    const emission = makeEmission({ id: "e-f", order_id: "o-f" });
    const credit = makeCreditNote({ id: "c-1", affected_emission_id: "e-f" });
    const debit = makeDebitNote({ id: "d-1", affected_document_id: "e-f" });

    const docs = feedWith({
      orders: [order],
      emissions: [emission],
      creditNotes: [credit],
      debitNotes: [debit],
    });

    const noteDocs = docs.filter((doc) => doc.note);
    expect(noteDocs).toHaveLength(2);
    expect(noteDocs.map((doc) => doc.documentType).sort()).toEqual(["07", "08"]);
    for (const doc of noteDocs) {
      expect(doc.tab).toBe("facturacion");
      expect(doc.emission?.id).toBe("e-f");
    }
    const creditDoc = noteDocs.find((doc) => doc.documentType === "07")!;
    expect(creditDoc.total).toBe(-472);
    expect(filterByTab(docs, "notas-credito")).toHaveLength(1);
    expect(filterByTab(docs, "notas-debito")).toHaveLength(1);
    expect(countByTab(docs).facturacion).toBe(3);
  });

  it("keeps multiple credit and debit notes for the same emission as separate cards", () => {
    const order = makeOrder({ id: "o-f", document_type: "FACTURA", document_full_number: "F001-000123" });
    const emission = makeEmission({ id: "e-f", order_id: "o-f" });
    const creditOne = makeCreditNote({ id: "c-1", affected_emission_id: "e-f", number: 1 });
    const creditTwo = makeCreditNote({ id: "c-2", affected_emission_id: "e-f", number: 2 });
    const debitOne = makeDebitNote({ id: "d-1", affected_document_id: "e-f", number: 1 });
    const debitTwo = makeDebitNote({ id: "d-2", affected_document_id: "e-f", number: 2 });

    const docs = feedWith({
      orders: [order],
      emissions: [emission],
      creditNotes: [creditOne, creditTwo],
      debitNotes: [debitOne, debitTwo],
    });

    const noteDocs = docs.filter((doc) => doc.note);
    expect(noteDocs).toHaveLength(4);
    expect(new Set(noteDocs.map((doc) => doc.id)).size).toBe(4);
    expect(filterByTab(docs, "notas-credito")).toHaveLength(2);
    expect(filterByTab(docs, "notas-debito")).toHaveLength(2);
    expect(noteDocs.every((doc) => doc.emission?.id === "e-f")).toBe(true);
  });

  it("places despatches in Guías and orders Everything by updatedAt without duplicates", () => {
    const order = makeOrder({
      id: "o-f",
      document_type: "FACTURA",
      document_full_number: "F001-000123",
      updated_at: "2026-12-01T09:00:00Z",
    });
    const emission = makeEmission({
      id: "e-f",
      order_id: "o-f",
      updated_at: "2026-12-01T10:00:00Z",
    });
    const despatch = makeDespatch({ id: "g-1", updated_at: "2026-12-01T11:00:00Z" });

    const docs = feedWith({ orders: [order], emissions: [emission], despatches: [despatch] });

    expect(docs.map((doc) => doc.id)).toEqual(["gre:g-1", "order:o-f"]);
    expect(docs[1].tab).toBe("facturacion");
    expect(filterByTab(docs, "todos")).toHaveLength(2);
    expect(filterByTab(docs, "ventas")).toHaveLength(0);
    expect(countByTab(docs)).toEqual({
      todos: 2,
      ventas: 0,
      facturacion: 1,
      guias: 1,
      boletas: 0,
      facturas: 1,
      "notas-venta": 0,
      "notas-credito": 0,
      "notas-debito": 0,
    });
  });

  it("filters document-type tabs across phases", () => {
    const factura = makeOrder({
      id: "o-f",
      document_type: "FACTURA",
      document_full_number: "F001-000123",
    });
    const boleta = makeOrder({
      id: "o-b",
      document_type: "BOLETA",
      document_full_number: "B001-000045",
    });
    const nota = makeOrder({ id: "o-n", document_type: "NOTA_VENTA" });
    const emission = makeEmission({ id: "e-f", order_id: "o-f" });

    const docs = feedWith({ orders: [factura, boleta, nota], emissions: [emission] });

    expect(filterByTab(docs, "facturas").map((doc) => doc.order?.id)).toEqual(["o-f"]);
    expect(filterByTab(docs, "boletas").map((doc) => doc.order?.id)).toEqual(["o-b"]);
    expect(filterByTab(docs, "notas-venta").map((doc) => doc.order?.id)).toEqual(["o-n"]);
    expect(countByTab(docs)).toMatchObject({ boletas: 1, facturas: 1, "notas-venta": 1 });
  });

  it("keeps emissions whose order is not in the list instead of dropping them", () => {
    const emission = makeEmission({ id: "e-orphan", order_id: "o-missing" });
    const docs = feedWith({ emissions: [emission] });

    expect(docs).toHaveLength(1);
    expect(docs[0].source).toBe("fiscal");
    expect(docs[0].tab).toBe("facturacion");
    expect(docs[0].emission?.id).toBe("e-orphan");
  });

  it("summarizes counts for the active tab and detects observations", () => {
    const order = makeOrder({ id: "o-nv", document_type: "NOTA_VENTA" });
    const pending = makeOrder({
      id: "o-f",
      document_type: "FACTURA",
      document_full_number: "F001-000124",
      status: "CONFIRMED",
    });
    const observed = makeEmission({
      id: "e-obs",
      order_id: "o-obs",
      status: "ACCEPTED_WITH_OBSERVATIONS" as FiscalEmission["status"],
    });
    const docs = feedWith({ orders: [order, pending], emissions: [observed] });

    expect(summarizeFeed(docs, "todos")).toEqual({
      documents: 3,
      toIssue: 1,
      withObservations: 1,
    });
    expect(summarizeFeed(docs, "ventas")).toEqual({
      documents: 2,
      toIssue: 1,
      withObservations: 0,
    });
    const observedDoc = docs.find((doc) => doc.emission?.id === "e-obs")!;
    expect(hasObservations(observedDoc)).toBe(true);
  });
});

describe("Centro de ventas: búsqueda y tiempo relativo", () => {
  const docs = feedWith({
    orders: [
      makeOrder({
        id: "o-1",
        document_type: "FACTURA",
        document_full_number: "F001-000123",
        customer_name: "Comercial Andina SAC",
      }),
    ],
    despatches: [makeDespatch({ id: "g-1", series: "T001", number: 7 })],
    creditNotes: [
      makeCreditNote({
        id: "c-1",
        affected_emission_id: "e-missing",
        series: "FC01",
        number: 9,
      }),
    ],
  });

  it("filters the active tab by client, series or number", () => {
    expect(searchDocs(docs, "andina")).toHaveLength(1);
    expect(searchDocs(docs, "F001-000123")).toHaveLength(1);
    expect(searchDocs(docs, "T001")).toHaveLength(1);
    expect(searchDocs(docs, "FC01-9")).toHaveLength(1);
    expect(searchDocs(docs, "nada-que-ver")).toHaveLength(0);
    expect(searchDocs(docs, "   ")).toBe(docs);
  });

  it("formats relative times without locale-dependent output", () => {
    const now = Date.parse("2026-12-02T12:00:00Z");
    expect(formatRelativeTime("2026-12-02T11:58:00Z", now)).toBe("hace 2 min");
    expect(formatRelativeTime("2026-12-02T09:00:00Z", now)).toBe("hace 3 h");
    expect(formatRelativeTime("2026-12-01T12:00:00Z", now)).toBe("ayer");
    expect(formatRelativeTime("not-a-date", now)).toBe("—");
  });
});

describe("Centro de ventas: filtros de estado y fecha", () => {
  const docs = feedWith({
    orders: [
      makeOrder({
        id: "o-1",
        document_type: "FACTURA",
        document_full_number: "F001-000123",
        status: "CONFIRMED",
        updated_at: "2026-12-01T12:00:00Z",
      }),
    ],
    emissions: [
      makeEmission({
        id: "e-1",
        order_id: "o-1",
        status: "ACCEPTED",
        updated_at: "2026-12-01T12:00:00Z",
      }),
      makeEmission({
        id: "e-2",
        order_id: "o-2",
        document_number: 124,
        status: "ACCEPTED_WITH_OBSERVATIONS" as FiscalEmission["status"],
        updated_at: "2026-11-20T12:00:00Z",
      }),
    ],
  });

  it("filters by status label, with an empty value meaning no filter", () => {
    expect(filterByStatus(docs, "Aceptada")).toHaveLength(1);
    expect(filterByStatus(docs, "Con observaciones")).toHaveLength(1);
    expect(filterByStatus(docs, "Aceptada")[0].emission?.id).toBe("e-1");
    expect(filterByStatus(docs, "")).toBe(docs);
  });

  it("lists available statuses with counts sorted by label", () => {
    expect(statusFiltersFor(docs)).toEqual([
      { value: "Aceptada", label: "Aceptada", count: 1 },
      { value: "Con observaciones", label: "Con observaciones", count: 1 },
    ]);
    expect(statusFiltersFor([])).toEqual([]);
  });

  it("filters by inclusive date range on updatedAt", () => {
    expect(filterByDateRange(docs, "2026-12-01", "2026-12-01")).toHaveLength(1);
    expect(filterByDateRange(docs, "2026-11-01", "2026-11-30")).toHaveLength(1);
    expect(filterByDateRange(docs, "2026-12-02", "")).toHaveLength(0);
    expect(filterByDateRange(docs, "", "2026-11-30")).toHaveLength(1);
    expect(filterByDateRange(docs, "", "")).toBe(docs);
  });
});

describe("Centro de ventas: registro y navegación", () => {
  it("registers centro, pedidos and emisiones with ventas.order.read", () => {
    const registration = buildVentasRegistrationData("/app");

    const routes = Object.fromEntries(
      registration.routes.map((route) => [route.path, route.requiredPermissions]),
    );
    expect(routes).toEqual({
      "ventas/centro": ["ventas.order.read"],
      "ventas/pedidos": ["ventas.order.read"],
      "ventas/emisiones": ["ventas.order.read"],
    });

    expect(registration.navigation).toEqual([
      {
        to: "/app/ventas/centro",
        label: "Centro de ventas",
        requiredPermissions: ["ventas.order.read"],
        group: "Ventas",
      },
      {
        to: "/app/ventas/pedidos",
        label: "Ventas",
        requiredPermissions: ["ventas.order.read"],
        group: "Ventas",
      },
      {
        to: "/app/ventas/emisiones",
        label: "Emisiones SUNAT",
        requiredPermissions: ["ventas.order.read"],
        group: "Ventas",
      },
    ]);
  });

  it("filters navigation by dynamic/classic mode without touching routes", () => {
    const sections = buildShellSidebarSections({
      permissions: ["ventas.order.read", "gre.despatch.read"],
      pluginNavigation: [
        { to: "/app/ventas/centro", label: "Centro de ventas", group: "Ventas" },
        { to: "/app/ventas/pedidos", label: "Ventas", group: "Ventas" },
        { to: "/app/ventas/emisiones", label: "Emisiones SUNAT", group: "Ventas" },
        { to: "/app/gre", label: "Guías de Remisión", group: "Ventas" },
      ],
    });

    const linksFor = (mode: "dynamic" | "classic") =>
      filterShellNavSectionsForMode(sections, mode)
        .flatMap((section) => section.items)
        .flatMap((item) => (item.kind === "group" ? item.items : item.kind === "link" ? [item] : []))
        .map((item) => item.to)
        .filter((to) => to.startsWith("/app/ventas") || to === "/app/gre");

    expect(linksFor("dynamic")).toEqual(["/app/ventas/centro"]);
    expect(linksFor("classic")).toEqual([
      "/app/ventas/pedidos",
      "/app/gre",
      "/app/ventas/emisiones",
    ]);
  });

  it("detects routes left without navigation when switching modes", () => {
    expect(isRouteHiddenInMode("/app/ventas/pedidos", "dynamic")).toBe(true);
    expect(isRouteHiddenInMode("/app/ventas/emisiones", "dynamic")).toBe(true);
    expect(isRouteHiddenInMode("/app/gre", "dynamic")).toBe(true);
    expect(isRouteHiddenInMode("/app/ventas/centro", "dynamic")).toBe(false);

    expect(isRouteHiddenInMode("/app/ventas/centro", "classic")).toBe(true);
    expect(isRouteHiddenInMode("/app/ventas/pedidos", "classic")).toBe(false);
    expect(isRouteHiddenInMode("/app/dashboard", "classic")).toBe(false);
  });

  it("has a visible landing page per mode as switch fallback", () => {
    expect(MODE_FALLBACK_PATH.dynamic).toBe("/app/ventas/centro");
    expect(MODE_FALLBACK_PATH.classic).toBe("/app/ventas/pedidos");
  });
});
