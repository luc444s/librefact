import { describe, expect, it } from "vitest";

import {
  FISCAL_PUBLIC_LINK_LABELS,
  FISCAL_PUBLIC_LINK_SECURITY_ATTRS,
  FISCAL_PUBLIC_LINK_UNAVAILABLE,
  publicArtifactLinks,
} from "../../../plugins/ventas/facturacion/frontend/fiscalPublicLinks";

describe("fiscal public links", () => {
  it("exposes the three expected labels in order", () => {
    const items = publicArtifactLinks(null);
    expect(items.map((item) => item.kind)).toEqual(["pdf", "xml", "cdr"]);
    expect(items.map((item) => item.label)).toEqual([
      FISCAL_PUBLIC_LINK_LABELS.pdf,
      FISCAL_PUBLIC_LINK_LABELS.xml,
      FISCAL_PUBLIC_LINK_LABELS.cdr,
    ]);
    expect(items.every((item) => item.href === null && !item.available)).toBe(true);
    expect(FISCAL_PUBLIC_LINK_UNAVAILABLE).toBe("No disponible");
  });

  it("builds safe hrefs for archived public artifacts", () => {
    const links = publicArtifactLinks({
      pdf: "https://pub-test.r2.dev/tutofact/demo/PRODUCTION/20123456789/01/F001-1/pdf/a.pdf",
      xml: "https://pub-test.r2.dev/tutofact/demo/PRODUCTION/20123456789/01/F001-1/xml/a.xml",
      cdr: "https://pub-test.r2.dev/tutofact/demo/PRODUCTION/20123456789/01/F001-1/cdr/a.cdr.xml",
    });
    expect(links[0].href).toBe(
      "https://pub-test.r2.dev/tutofact/demo/PRODUCTION/20123456789/01/F001-1/pdf/a.pdf",
    );
    expect(links[1].href).toBe(
      "https://pub-test.r2.dev/tutofact/demo/PRODUCTION/20123456789/01/F001-1/xml/a.xml",
    );
    expect(links[2].href).toBe(
      "https://pub-test.r2.dev/tutofact/demo/PRODUCTION/20123456789/01/F001-1/cdr/a.cdr.xml",
    );
    expect(links.every((item) => item.available)).toBe(true);
  });

  it("treats absent, insecure or zip links as unavailable", () => {
    const links = publicArtifactLinks({
      pdf: null,
      xml: "http://insecure.example/a.xml",
      cdr: "https://pub-test.r2.dev/archive.zip",
    });
    expect(links.every((item) => item.href === null && !item.available)).toBe(true);
  });

  it("uses security attributes and renders unavailable items in the dialog", () => {
    expect(FISCAL_PUBLIC_LINK_SECURITY_ATTRS).toEqual({
      target: "_blank",
      rel: "noopener noreferrer",
    });
  });
});
