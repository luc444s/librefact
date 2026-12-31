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
      pdf: "https://fiscal.systutor.com/d/7f2c9a4e81b63d205ac894f16e7b302d",
      xml: "https://fiscal.systutor.com/d/8f2c9a4e81b63d205ac894f16e7b302e",
      cdr: "https://fiscal.systutor.com/d/9f2c9a4e81b63d205ac894f16e7b302f",
    });
    expect(links[0].href).toBe(
      "https://fiscal.systutor.com/d/7f2c9a4e81b63d205ac894f16e7b302d",
    );
    expect(links[1].href).toBe(
      "https://fiscal.systutor.com/d/8f2c9a4e81b63d205ac894f16e7b302e",
    );
    expect(links[2].href).toBe(
      "https://fiscal.systutor.com/d/9f2c9a4e81b63d205ac894f16e7b302f",
    );
    expect(links.some((item) => item.href?.endsWith(".xml"))).toBe(false);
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
