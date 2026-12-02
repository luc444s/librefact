from pathlib import Path
from lxml import etree

src=Path('fixtures/gre31-max-signed.xml')
base=src.read_text(encoding='utf-8')
ns={'cac':'urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2',
    'cbc':'urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2',
    'd':'urn:oasis:names:specification:ubl:schema:xsd:DespatchAdvice-2'}

def save(name, tree):
    Path('fixtures', name).write_bytes(etree.tostring(tree, xml_declaration=True, encoding='utf-8'))

def load():
    return etree.fromstring(base.encode('utf-8'))

# 1. tipo de documento inválido (09 en una GRE transportista)
t=load(); t.xpath('//cbc:DespatchAdviceTypeCode', namespaces=ns)[0].text='09'; save('gre31-invalid-type.xml', t)
# 2. placa inválida (minúsculas y guion)
t=load(); t.xpath('//cac:TransportEquipment/cbc:ID', namespaces=ns)[0].text='abc-12'; save('gre31-invalid-plate.xml', t)
# 3. peso cero
t=load(); t.xpath('//cac:Shipment/cbc:GrossWeightMeasure', namespaces=ns)[0].text='0.000'; save('gre31-invalid-weight.xml', t)
# 4. indicador duplicado
t=load(); inds=t.xpath('//cac:Shipment/cbc:SpecialInstructions', namespaces=ns)
inds[0].addnext(etree.fromstring(etree.tostring(inds[0])))
save('gre31-duplicate-indicator.xml', t)
# 5. subcontratado sin Consignment
t=load(); inds=t.xpath('//cac:Shipment/cbc:SpecialInstructions', namespaces=ns)
new=etree.Element('{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}SpecialInstructions')
new.text='SUNAT_Envio_IndicadorTrasporteSubcontratado'
inds[-1].addnext(new)
save('gre31-subcontract-missing-party.xml', t)
# 6. pagador de flete sin OriginatorCustomerParty
t=load(); inds=t.xpath('//cac:Shipment/cbc:SpecialInstructions', namespaces=ns)
new=etree.Element('{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}SpecialInstructions')
new.text='SUNAT_Envio_IndicadorPagadorFlete_Tercero'
inds[-1].addnext(new)
save('gre31-payer-missing-party.xml', t)
print('fixtures generated')
