import { describe, expect, it } from "vitest";

import {
  FISCAL_DOWNLOAD_LABELS,
  FISCAL_DOWNLOAD_LINK_SECURITY_ATTRS,
  FISCAL_LOOKUP_CONFIG_ENDPOINT,
  FISCAL_LOOKUP_LABELS,
  FISCAL_LOOKUP_UNAVAILABLE,
  RECAPTCHA_ACTION,
  RECAPTCHA_TOKEN_HEADER,
  buildFiscalLookupHeaders,
  buildFiscalLookupQuery,
  buildFiscalLookupUrl,
  fiscalDownloadLinks,
  isSafePublicArtifactUrl,
  isValidRecaptchaSiteKey,
  normalizeSerie,
  validateFiscalLookup,
} from "./features/public/fiscalLookup";

const validForm = {
  ruc: "20608856197",
  tipo: "01",
  serie: "f001",
  numero: "123",
  total: "118.00",
};

describe("fiscal lookup validation", () => {
  it("accepts a valid form and exposes the exact labels", () => {
    expect(validateFiscalLookup(validForm)).toEqual({});
    expect(FISCAL_LOOKUP_LABELS).toEqual({
      ruc: "RUC del emisor",
      tipo: "Tipo de comprobante",
      serie: "Serie",
      numero: "Número",
      total: "Total",
      submit: "Buscar",
    });
    expect(normalizeSerie(" f001 ")).toBe("F001");
  });

  it("rejects invalid values aligned with the backend", () => {
    const cases: Array<[keyof typeof validForm, string]> = [
      ["ruc", "123"],
      ["ruc", "2060885619a"],
      ["tipo", "02"],
      ["serie", "F01"],
      ["serie", "F0-1"],
      ["numero", "0"],
      ["numero", "123456789"],
      ["numero", "12a"],
      ["total", "0"],
      ["total", "-1"],
      ["total", "1.234"],
      ["total", "abc"],
    ];
    for (const [field, value] of cases) {
      const errors = validateFiscalLookup({ ...validForm, [field]: value });
      expect(errors[field], `${field}=${value}`).toBeTruthy();
    }
  });
});

describe("fiscal lookup query construction", () => {
  it("builds the query with normalized upper-case series", () => {
    expect(buildFiscalLookupQuery(validForm)).toBe(
      "ruc=20608856197&tipo=01&serie=F001&numero=123&total=118.00",
    );
    const params = new URLSearchParams(buildFiscalLookupQuery(validForm));
    expect(params.get("ruc")).toBe("20608856197");
    expect(params.get("tipo")).toBe("01");
    expect(params.get("serie")).toBe("F001");
    expect(params.get("numero")).toBe("123");
    expect(params.get("total")).toBe("118.00");
  });

  it("builds the full endpoint url", () => {
    expect(buildFiscalLookupUrl(validForm)).toBe(
      "/api/v1/public/fiscal/search?ruc=20608856197&tipo=01&serie=F001&numero=123&total=118.00",
    );
  });
});

describe("fiscal download links", () => {
  const token = "7f2c9a4e81b63d205ac894f16e7b302d";

  it("orders PDF, XML and CDR with exact labels", () => {
    const links = fiscalDownloadLinks({
      pdf_url: `https://fiscal.systutor.com/d/${token}`,
      xml_url: `https://fiscal.systutor.com/d/${token}`,
      cdr_url: `https://fiscal.systutor.com/d/${token}`,
    });
    expect(links.map((link) => link.kind)).toEqual(["pdf", "xml", "cdr"]);
    expect(links.map((link) => link.label)).toEqual([
      FISCAL_DOWNLOAD_LABELS.pdf,
      FISCAL_DOWNLOAD_LABELS.xml,
      FISCAL_DOWNLOAD_LABELS.cdr,
    ]);
    expect(links.every((link) => link.available && link.href !== null)).toBe(true);
  });

  it("marks missing or unsafe links as unavailable", () => {
    const links = fiscalDownloadLinks({
      pdf_url: `https://fiscal.systutor.com/d/${token}`,
      xml_url: null,
      cdr_url: "http://insecure.example/d/7f2c9a4e81b63d205ac894f16e7b302d",
    });
    expect(links[0].available).toBe(true);
    expect(links[1].available).toBe(false);
    expect(links[1].href).toBeNull();
    expect(links[2].available).toBe(false);
    expect(FISCAL_LOOKUP_UNAVAILABLE).toBe("No disponible");
  });

  it("rejects non opaque, non https or malformed artifact urls", () => {
    expect(isSafePublicArtifactUrl(`https://fiscal.systutor.com/d/${token}`)).toBe(true);
    expect(isSafePublicArtifactUrl("https://fiscal.systutor.com/a.xml")).toBe(false);
    expect(isSafePublicArtifactUrl("https://fiscal.systutor.com/archive.zip")).toBe(false);
    expect(isSafePublicArtifactUrl("http://fiscal.systutor.com/d/" + token)).toBe(false);
    expect(isSafePublicArtifactUrl("https://user:pass@fiscal.systutor.com/d/" + token)).toBe(
      false,
    );
    expect(isSafePublicArtifactUrl("https://fiscal.systutor.com/d/short")).toBe(false);
  });

  it("uses safe link attributes", () => {
    expect(FISCAL_DOWNLOAD_LINK_SECURITY_ATTRS).toEqual({
      target: "_blank",
      rel: "noopener noreferrer",
    });
  });
});

describe("fiscal lookup reCAPTCHA v3", () => {
  it("uses the expected config endpoint, action and token header", () => {
    expect(FISCAL_LOOKUP_CONFIG_ENDPOINT).toBe("/api/v1/public/fiscal/config");
    expect(RECAPTCHA_ACTION).toBe("fiscal_lookup");
    expect(RECAPTCHA_TOKEN_HEADER).toBe("X-Recaptcha-Token");
    expect(buildFiscalLookupHeaders("token-123")).toEqual({
      Accept: "application/json",
      "X-Recaptcha-Token": "token-123",
    });
  });

  it("validates public reCAPTCHA site keys", () => {
    expect(isValidRecaptchaSiteKey("6LcExampleKey_1234567890")).toBe(true);
    expect(isValidRecaptchaSiteKey("short")).toBe(false);
    expect(isValidRecaptchaSiteKey("")).toBe(false);
    expect(isValidRecaptchaSiteKey("key with spaces 123456")).toBe(false);
    expect(isValidRecaptchaSiteKey(null)).toBe(false);
  });
});
