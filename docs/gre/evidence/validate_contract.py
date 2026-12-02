#!/usr/bin/env python3
"""Validación offline reproducible de fixtures GRE 31.

Cubre XSD oficial + un subconjunto falsable de reglas del XLSX SUNAT.
No sustituye el XSL oficial ni las validaciones REST de SUNAT.
"""
from __future__ import annotations

import json
import re
import sys
from datetime import date
from pathlib import Path

from lxml import etree

ROOT = Path(__file__).resolve().parent
NS = {
    'cac': 'urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2',
    'cbc': 'urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2',
    'd': 'urn:oasis:names:specification:ubl:schema:xsd:DespatchAdvice-2',
    'ds': 'http://www.w3.org/2000/09/xmldsig#',
}
SCHEMA = etree.XMLSchema(etree.parse(str(ROOT / 'schema/maindoc/UBL-DespatchAdvice-2.1.xsd')))

ALLOWED_INDICATORS = {
    'SUNAT_Envio_IndicadorTransbordoProgramado',
    'SUNAT_Envio_IndicadorRetornoVehiculoEnvaseVacio',
    'SUNAT_Envio_IndicadorRetornoVehiculoVacio',
    'SUNAT_Envio_IndicadorTrasporteSubcontratado',
    'SUNAT_Envio_IndicadorPagadorFlete_Remitente',
    'SUNAT_Envio_IndicadorPagadorFlete_Subcontratador',
    'SUNAT_Envio_IndicadorPagadorFlete_Tercero',
    'SUNAT_Envio_IndicadorTrasladoTotal',
}


def text(node) -> str:
    return (node.text or '').strip() if node is not None else ''


def first(tree, path):
    found = tree.xpath(path, namespaces=NS)
    return found[0] if found else None


def validate_xsd(path: Path) -> tuple[bool, list[str]]:
    doc = etree.parse(str(path))
    ok = SCHEMA.validate(doc)
    return ok, [str(e) for e in SCHEMA.error_log]


def contract_checks(tree) -> list[dict]:
    problems = []

    def fail(code, field, message):
        problems.append({'code': code, 'field': field, 'message': message})

    root = tree.getroot()
    if text(first(tree, '//cbc:DespatchAdviceTypeCode')) != '31':
        fail('1051', '6', 'DespatchAdviceTypeCode debe ser 31')
    if text(first(tree, '//cbc:UBLVersionID')) != '2.1':
        fail('2110', '1', 'UBLVersionID debe ser 2.1')
    if text(first(tree, '//cbc:CustomizationID')) != '2.0':
        fail('2112', '2', 'CustomizationID debe ser 2.0')
    identity = text(first(tree, '//d:DespatchAdvice/cbc:ID'))
    if not re.fullmatch(r'[A-Z][A-Z0-9]{3}-[0-9]{1,8}', identity):
        fail('1001', '3', f'ID inválido: {identity!r}')

    # Campos 8/9 transportista
    supplier = first(tree, '//cac:DespatchSupplierParty/cac:Party')
    if supplier is None:
        fail('2678', '8', 'Falta DespatchSupplierParty')
    else:
        sid = first(supplier, './cac:PartyIdentification/cbc:ID')
        if sid is None or sid.get('schemeID') != '6':
            fail('2678', '8', 'Transportista requiere schemeID=6')
        if not text(first(supplier, './cac:PartyLegalEntity/cbc:RegistrationName')):
            fail('2678', '9', 'Falta razón social del transportista')

    # Campos 16/17 remitente (gap de Greenter)
    remitente = first(tree, '//cac:Shipment/cac:Delivery/cac:Despatch/cac:DespatchParty')
    if remitente is None:
        fail('GAP-16', '16/17', 'Falta Delivery/Despatch/DespatchParty (remitente)')
    else:
        rid = first(remitente, './cac:PartyIdentification/cbc:ID')
        if rid is None or rid.get('schemeID') != '6':
            fail('2678', '16', 'Remitente requiere schemeID=6')
        if not text(first(remitente, './cac:PartyLegalEntity/cbc:RegistrationName')):
            fail('GAP-17', '17', 'Falta razón social del remitente')

    # Campos 18/19 destinatario
    dest = first(tree, '//cac:DeliveryCustomerParty/cac:Party')
    if dest is None:
        fail('GAP-18', '18', 'Falta DeliveryCustomerParty')
    else:
        did = first(dest, './cac:PartyIdentification/cbc:ID')
        if did is None or not text(did):
            fail('GAP-18', '18', 'Falta documento del destinatario')
        if not text(first(dest, './cac:PartyLegalEntity/cbc:RegistrationName')):
            fail('GAP-19', '19', 'Falta razón social del destinatario')

    # Campos 41-48 conductores
    drivers = tree.xpath('//cac:Shipment/cac:ShipmentStage/cac:DriverPerson', namespaces=NS)
    principals = [d for d in drivers if text(first(d, './cbc:JobTitle')) == 'Principal']
    if len(principals) != 1:
        fail('3357', '41', f'Debe existir exactamente un conductor principal; hay {len(principals)}')
    for d in drivers:
        tipo = text(first(d, './cbc:JobTitle'))
        did = first(d, './cbc:ID')
        if did is None or not text(did):
            fail('2568', '42/46', 'Conductor sin documento')
            continue
        if tipo == 'Principal':
            if did.get('schemeID') != '1' or not re.fullmatch(r'\d{8}', text(did)):
                fail('2571', '42', 'Conductor principal requiere DNI schemeID=1 de 8 dígitos')
        if not text(first(d, './cbc:FirstName')) or not text(first(d, './cbc:FamilyName')):
            fail('GAP-43', '43/47', 'Conductor sin nombres/apellidos')
        lic = text(first(d, './cac:IdentityDocumentReference/cbc:ID'))
        if not re.fullmatch(r'[A-Z0-9]{9,10}', lic):
            fail('2573', '44/48', f'Licencia inválida: {lic!r}')

    # Campos 35-40 vehículos
    vehicles = tree.xpath('//cac:TransportHandlingUnit/cac:TransportEquipment', namespaces=NS)
    if not vehicles:
        fail('2566', '35', 'Falta vehículo principal')
    for eq in vehicles:
        plate = text(first(eq, './cbc:ID'))
        if not re.fullmatch(r'[A-Z0-9]{6,8}', plate) or set(plate) == {'0'}:
            fail('2567', '35/38', f'Placa inválida: {plate!r}')
    secondary = tree.xpath('//cac:TransportEquipment/cac:AttachedTransportEquipment', namespaces=NS)
    if len(secondary) > 2:
        fail('4389', '38', 'Máximo 2 vehículos secundarios')

    # Campo 49-50 traslado
    if text(first(tree, '//cac:Shipment/cbc:ID')) != 'SUNAT_Envio':
        fail('GAP-49', '49', 'Shipment/cbc:ID debe ser SUNAT_Envio')
    issue = text(first(tree, '//cbc:IssueDate'))
    start = text(first(tree, '//cac:Shipment/cac:ShipmentStage/cac:TransitPeriod/cbc:StartDate'))
    if not issue or not start:
        fail('3406', '50', 'Falta fecha de emisión o inicio de traslado')
    else:
        try:
            if date.fromisoformat(start) < date.fromisoformat(issue):
                fail('3343', '50', 'Inicio de traslado anterior a emisión')
        except ValueError:
            fail('3407', '50', 'Fecha de inicio inválida')

    # Campo 52 peso
    weight = first(tree, '//cac:Shipment/cbc:GrossWeightMeasure')
    if weight is None:
        fail('2880', '52', 'Falta peso bruto')
    else:
        try:
            if float(text(weight)) <= 0:
                fail('2523', '52', 'Peso bruto debe ser positivo')
        except ValueError:
            fail('2523', '52', 'Peso bruto inválido')
        if weight.get('unitCode') not in {'KGM', 'TNE'}:
            fail('2881', '52', 'Unidad de peso debe ser KGM o TNE')

    # Campos 53-58 indicadores
    inds = [text(x) for x in tree.xpath('//cac:Shipment/cbc:SpecialInstructions', namespaces=NS)]
    for i in inds:
        if i.startswith('SUNAT_') and i not in ALLOWED_INDICATORS:
            fail('3388', '53-58', f'Indicador no permitido: {i}')
    if len(inds) != len(set(inds)):
        fail('3344', '53-58', 'Indicador duplicado')
    subcontract = 'SUNAT_Envio_IndicadorTrasporteSubcontratado' in inds
    payer = any(i.startswith('SUNAT_Envio_IndicadorPagadorFlete_') for i in inds)

    # Campos 60-61 subcontratista
    consignment = first(tree, '//cac:Shipment/cac:Consignment')
    if subcontract:
        if consignment is None:
            fail('GAP-60/61', '60/61', 'Indicador de subcontratado sin Consignment')
        else:
            op = first(consignment, './cac:LogisticsOperatorParty')
            if op is None:
                fail('4425', '60', 'Falta LogisticsOperatorParty')
            else:
                rid = first(op, './cac:PartyIdentification/cbc:ID')
                if rid is None or rid.get('schemeID') != '6' or not re.fullmatch(r'\d{11}', text(rid)):
                    fail('3391', '60', 'Subcontratador requiere RUC schemeID=6')
                if not text(first(op, './cac:PartyLegalEntity/cbc:RegistrationName')):
                    fail('4426', '61', 'Falta razón social del subcontratador')

    # Campos 62-63 pagador del flete
    if payer:
        payer_party = first(tree, '//cac:OriginatorCustomerParty/cac:Party')
        if payer_party is None:
            fail('GAP-62/63', '62/63', 'Indicador de pagador sin OriginatorCustomerParty')
        else:
            pid = first(payer_party, './cac:PartyIdentification/cbc:ID')
            if pid is None or not text(pid):
                fail('GAP-62', '62', 'Pagador sin documento')
            if not text(first(payer_party, './cac:PartyLegalEntity/cbc:RegistrationName')):
                fail('GAP-63', '63', 'Pagador sin razón social')

    # Campo 51 anotación: línea ID=0. Condición representativa: total + doc 03/12/48,
    # o doc 09/82, o total + doc 01/04 con serie numérica.
    docs = tree.xpath('//cac:AdditionalDocumentReference', namespaces=NS)
    def doc_type(n):
        return text(first(n, './cbc:DocumentTypeCode'))
    def doc_id(n):
        return text(first(n, './cbc:ID'))
    needs_annotation = False
    for n in docs:
        t = doc_type(n)
        if t in {'09', '82'}:
            needs_annotation = True
        if 'SUNAT_Envio_IndicadorTrasladoTotal' in inds and t in {'03', '12', '48'}:
            needs_annotation = True
        if 'SUNAT_Envio_IndicadorTrasladoTotal' in inds and t in {'01', '04'} and re.match(r'^\d', doc_id(n)):
            needs_annotation = True
    if needs_annotation:
        zero = [ln for ln in tree.xpath('//cac:DespatchLine', namespaces=NS)
                if text(first(ln, './cbc:ID')) == '0'
                and len(text(first(ln, './cac:Item/cbc:Description'))) >= 3]
        if not zero:
            fail('GAP-51', '51', 'Falta línea de anotación DespatchLine/ID=0 con descripción')

    # Campos 27/28 partida arancelaria e indicador de bien normalizado
    props = tree.xpath('//cac:DespatchLine/cac:Item/cac:AdditionalItemProperty', namespaces=NS)
    codes = {}
    for p in props:
        code = text(first(p, './cbc:NameCode'))
        value = text(first(p, './cbc:Value'))
        if code:
            codes[code] = value
    if codes.get('7022') == '1' and not re.fullmatch(r'\d{10}', codes.get('7020', '')):
        fail('3426/3377', '27/28', 'Indicador de bien normalizado exige partida arancelaria de 10 dígitos')

    return problems


EXPECTED = {
    'gre31-raw-greenter.xml': ['GAP-16', 'GAP-60/61', 'GAP-62/63'],
    'gre31-raw-greenter-signed.xml': ['GAP-16', 'GAP-60/61', 'GAP-62/63'],
    'gre31-max.xml': [],
    'gre31-max-signed.xml': [],
    'gre31-invalid-type.xml': ['1051'],
    'gre31-invalid-plate.xml': ['2567'],
    'gre31-invalid-weight.xml': ['2523'],
    'gre31-duplicate-indicator.xml': ['3344'],
    'gre31-subcontract-missing-party.xml': ['GAP-60/61'],
    'gre31-payer-missing-party.xml': ['GAP-62/63'],
    'gre31-annotation-missing.xml': ['GAP-51'],
}


def main() -> int:
    results = []
    all_ok = True
    for path in sorted((ROOT / 'fixtures').glob('gre31-*.xml')):
        if path.name == 'gre31-max.xml':
            xsd_ok = False
            xsd_errors = ['unsigned: ExtensionContent vacío']
        else:
            xsd_ok, xsd_errors = validate_xsd(path)
        tree = etree.parse(str(path))
        problems = contract_checks(tree)
        codes = sorted({p['code'] for p in problems})
        expected = EXPECTED.get(path.name)
        matched = expected is not None and all(code in codes for code in expected)
        if expected is not None and not matched:
            all_ok = False
        results.append({
            'fixture': path.name,
            'xsd': 'PASS' if xsd_ok else 'FAIL',
            'contract_problems': problems,
            'codes': codes,
            'expected': expected,
            'matched': matched,
        })

    print(json.dumps(results, ensure_ascii=False, indent=2))
    (ROOT / 'gre-031-validation-results.json').write_text(
        json.dumps(results, ensure_ascii=False, indent=2), encoding='utf-8'
    )
    return 0 if all_ok else 1


if __name__ == '__main__':
    sys.exit(main())
