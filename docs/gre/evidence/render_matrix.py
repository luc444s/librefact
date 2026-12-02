import csv, json
from pathlib import Path

fields=list(csv.DictReader(open('gre-031-fields.csv', encoding='utf-8')))
rules=list(csv.DictReader(open('gre-031-rules.csv', encoding='utf-8')))

support={
 '1':'OK','2':'OK','3':'OK','4':'OK','5':'OK','6':'OK','7':'OK',
 '8':'OK_ATTR','9':'OK','10':'OK','11':'OK_ATTR','12':'OK','13':'OK','14':'OK','15':'OK_ATTR',
 '16':'OK','17':'OK','18':'OK_ATTR','19':'OK',
 '20':'OK','21':'OK','22':'OK_ATTR','23':'OK','24':'OK','25':'OK','26':'OK','27 / 28':'OK',
 '29':'OK','30':'OK','31':'OK','32':'OK','33':'OK','34':'OK',
 '35':'OK','36':'OK','37':'OK_ATTR','38':'OK','39':'OK','40':'OK_ATTR',
 '41':'OK','42':'OK_ATTR','43':'OK','44':'OK','45':'OK','46':'OK_ATTR','47':'OK','48':'OK',
 '49':'OK','50':'OK','51':'OK_CONDITIONAL','52':'OK_ATTR',
 '53':'OK','54':'OK','55':'OK','56':'OK','57':'OK','58':'OK',
 '59':'N/A','60':'OK_CONDITIONAL','61':'OK_CONDITIONAL','62':'OK_CONDITIONAL','63':'OK_CONDITIONAL','64':'EXTERNAL',
}
notes={
 '8':'`schemeID=6`, `schemeName`, `schemeAgencyName`, `schemeURI`',
 '11':'`AgentParty/cbc:CompanyID` con `schemeID` D-37',
 '15':'`IssuerParty` presente',
 '16':'Emitido por `Gre31DespatchBuilder` como `Delivery/Despatch/DespatchParty`.',
 '17':'Emitido por `Gre31DespatchBuilder` con `PartyLegalEntity/RegistrationName`.',
 '18':'`schemeID` y atributos de catálogo 06',
 '22':'`@unitCode` emitido',
 '25':'`CommodityClassification/cbc:ItemClassificationCode`',
 '27 / 28':'`AdditionalItemProperty` con `atributos` (`7020`, `7022`)',
 '37':'`ShipmentDocumentReference` con `schemeID` D-37',
 '40':'`ShipmentDocumentReference` con `schemeID` D-37',
 '42':'`DriverPerson/cbc:ID` con atributos de catálogo 06',
 '46':'Igual que 42 para conductor secundario',
 '51':'Emitido como `DespatchLine/ID=0` solo cuando la regla lo exige.',
 '52':'`@unitCode` KGM/TNE',
 '59':'No debe enviarse en GRE 31 normal; solo aplica a GRE por evento.',
 '60':'Emitido como `Shipment/Consignment` con `LogisticsOperatorParty`.',
 '61':'Emitido dentro de `Consignment/LogisticsOperatorParty`.',
 '62':'Emitido como `OriginatorCustomerParty` cuando el pagador es tercero.',
 '63':'Emitido dentro de `OriginatorCustomerParty`.',
 '64':'Firma manejada por `EmitDocumentXmlSigner`; no es campo del modelo.',
}
labels={'OK':'OK','OK_ATTR':'OK+ATTR','OK_CONDITIONAL':'OK CONDICIONAL','GAP_REQUIRED':'GAP REQUERIDO','GAP_CONDITIONAL':'GAP CONDICIONAL','N/A':'N/A','EXTERNAL':'EXTERNO'}

def esc(x):
    return (x or '').replace('|','\\|').replace('\n',' ').replace('\r',' ')

sections=[
 ('Documento', ['1','2','3','4','5','6','7']),
 ('Transportista', ['8','9','10','11']),
 ('Documentos relacionados', ['12','13','14','15']),
 ('Remitente', ['16','17']),
 ('Destinatario', ['18','19']),
 ('Bienes', ['20','21','22','23','24','25','26','27 / 28']),
 ('Punto de partida', ['29','30','31']),
 ('Punto de llegada', ['32','33','34']),
 ('Vehículo principal', ['35','36','37']),
 ('Vehículos secundarios', ['38','39','40']),
 ('Conductor principal', ['41','42','43','44']),
 ('Conductores secundarios', ['45','46','47','48']),
 ('Traslado', ['49','50','51','52','53','54','55','56','57','58']),
 ('Evento (solo GRE por evento)', ['59']),
 ('Subcontratista', ['60','61']),
 ('Pagador del flete', ['62','63']),
 ('Firma', ['64']),
]
by={f['field']:f for f in fields}
out=[]
out.append('# Matriz contractual GRE Transportista `31`')
out.append('')
out.append('Generada desde `gre-031-fields.csv` (XLSX oficial SUNAT 2026-11-06).')
out.append('La columna **Greenter** indica la salida real de `DespatchBuilder` 5.5.0 para un XML 31 firmado que valida contra el XSD oficial.')
out.append('')
out.append('## Resumen')
out.append('')
out.append(f'- Campos oficiales: **{len(fields)} grupos** (64 campos numerados; 27/28 comparten grupo).')
out.append(f'- Reglas de validación: **{len(rules)} filas**; códigos únicos: **{len({r["codigo_error"] for r in rules if r["codigo_error"]})}**.')
out.append(f'- Reglas XSL: **{sum(1 for r in rules if r["fuente"].strip().startswith("XSL"))}**; REST: **{sum(1 for r in rules if r["fuente"].strip().startswith("REST"))}**.')
out.append('')
out.append('### Estados')
out.append('')
out.append('| Estado | Significado |')
out.append('|---|---|')
out.append('| `STRUCTURAL_READY` | Greenter 5.5 construye un 31 y el XML firmado valida contra el XSD oficial. |')
out.append('| `CONTRACT_VALIDATED` | Se cubren todos los campos obligatorios y condicionales aplicables del XLSX/XSL. |')
out.append('| `SFS_VALIDATED` | Validación con el validador offline SFS de SUNAT. |')
out.append('| `SANDBOX_VALIDATED` | Guías 09/31 aceptadas por el sandbox Nubefact con ticket y CDR. |')
out.append('| `SUNAT_BETA_VALIDATED` | `NOT_APPLICABLE`: SUNAT no ofrece beta REST para GRE. |')
out.append('| `PRODUCTION_VALIDATED` | Evidencia productiva y operativa sostenida. |')
out.append('| `READY_FOR_PRODUCTION_VALIDATION` | Local + sandbox cerrados; falta una operación real autorizada. |')
out.append('')
out.append('## Matriz por campo')
out.append('')
for title, nums in sections:
    out.append(f'### {title}')
    out.append('')
    out.append('| Campo | Dato | Oblig. | XPath UBL | Tipo / formato | Catálogo / listado | Códigos | Greenter | Nota |')
    out.append('|---|---|---|---|---|---|---|---|---|')
    for n in nums:
        f=by[n]
        out.append('| {c} | {d} | {o} | `{x}` | {t} / {fm} | {li} | {co} | **{s}** | {note} |'.format(
            c=f['field'], d=esc(f['dato']), o=f['obligatoriedad'] or '-', x=esc(f['xpath']),
            t=esc(f['tipo_longitud']), fm=esc(f['formato']), li=esc(f['listados']) or '-',
            co=esc(f['codigos']) or '-', s=labels.get(support.get(n,'?'),support.get(n,'?')),
            note=notes.get(n,'')))
    out.append('')

out.append('## Estado de los antiguos gaps')
out.append('')
out.append('El builder especializado `Gre31DespatchBuilder` cierra los gaps de Greenter 5.5:')
out.append('')
out.append('- **Campos 16 y 17:** emite `cac:Shipment/cac:Delivery/cac:Despatch/cac:DespatchParty` con identificación y razón social del remitente antes de firmar.')
out.append('- **Campo 51:** emite la anotación como `DespatchLine` con `cbc:ID=0` solo cuando la regla aplica.')
out.append('- **Campos 60–61:** emite `cac:Shipment/cac:Consignment` con `LogisticsOperatorParty` cuando hay subcontratación.')
out.append('- **Campos 62–63:** emite `cac:OriginatorCustomerParty` cuando el pagador del flete es tercero.')
out.append('- **Campo 59:** no se emite en GRE 31 normal; es exclusivo de guía por eventos.')
out.append('')
out.append('## Validaciones condicionales y de catálogo')
out.append('')
out.append('El XLSX contiene condiciones que no se reducen a “campo presente”:')
out.append('')
out.append('- combinaciones de `Indicador de traslado total`, documentos relacionados `01/03/04/12/48/50/52/80` y partida arancelaria;')
out.append('- obligatoriedad de `Partida arancelaria` y `Indicador de bien normalizado`;')
out.append('- reglas de conductores principal/secundario y límite de vehículos secundarios (máx. 2);')
out.append('- reglas de peso, fecha de inicio, indicadores de retorno/transbordo/pagador;')
out.append('- unicidad de indicadores y de documentos relacionados;')
out.append('- validaciones REST contra padrones (RUC, DNI, placas, licencias, partida arancelaria, bienes normalizados).')
out.append('')
out.append('Las validaciones REST no pueden demostrarse offline; requieren SUNAT o listados oficiales versionados.')
Path('gre-031-contract-matrix.md').write_text('\n'.join(out)+'\n', encoding='utf-8')
print('wrote', len(out), 'lines')
