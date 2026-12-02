#!/usr/bin/env python3
"""Genera variantes negativas reproducibles a partir del XML 31 completo."""
from pathlib import Path

from lxml import etree

HERE = Path(__file__).resolve().parent
BASE = HERE / "fixtures" / "gre31-max-signed.xml"
NS = {
    "cac": "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2",
    "cbc": "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2",
    "d": "urn:oasis:names:specification:ubl:schema:xsd:DespatchAdvice-2",
}


def save(name: str, tree) -> None:
    (HERE / "fixtures" / name).write_bytes(
        etree.tostring(tree, xml_declaration=True, encoding="utf-8")
    )


def load():
    return etree.fromstring(BASE.read_bytes())


def remove_first(tree, xpath: str) -> None:
    found = tree.xpath(xpath, namespaces=NS)
    if not found:
        raise SystemExit(f"no se encontró {xpath}")
    node = found[0]
    node.getparent().remove(node)


def main() -> None:
    # 1. tipo de documento inválido (09 en una GRE transportista)
    tree = load()
    tree.xpath("//cbc:DespatchAdviceTypeCode", namespaces=NS)[0].text = "09"
    save("gre31-invalid-type.xml", tree)

    # 2. placa inválida (minúsculas y guion)
    tree = load()
    tree.xpath("//cac:TransportEquipment/cbc:ID", namespaces=NS)[0].text = "abc-12"
    save("gre31-invalid-plate.xml", tree)

    # 3. peso cero
    tree = load()
    tree.xpath("//cac:Shipment/cbc:GrossWeightMeasure", namespaces=NS)[0].text = "0.000"
    save("gre31-invalid-weight.xml", tree)

    # 4. indicador duplicado
    tree = load()
    indicators = tree.xpath("//cac:Shipment/cbc:SpecialInstructions", namespaces=NS)
    indicators[0].addnext(etree.fromstring(etree.tostring(indicators[0])))
    save("gre31-duplicate-indicator.xml", tree)

    # 5. subcontratado sin Consignment/LogisticsOperatorParty
    tree = load()
    remove_first(tree, "//cac:Shipment/cac:Consignment")
    save("gre31-subcontract-missing-party.xml", tree)

    # 6. pagador de flete sin OriginatorCustomerParty
    tree = load()
    remove_first(tree, "//cac:OriginatorCustomerParty")
    save("gre31-payer-missing-party.xml", tree)

    # 7. anotación exigida por documento relacionado 09 pero línea ID=0 ausente
    tree = load()
    tree.xpath(
        "//cac:AdditionalDocumentReference/cbc:DocumentTypeCode", namespaces=NS
    )[0].text = "09"
    remove_first(tree, "//cac:DespatchLine[cbc:ID='0']")
    save("gre31-annotation-missing.xml", tree)

    print("fixtures generated")


if __name__ == "__main__":
    main()
