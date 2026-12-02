import zipfile, re, sys, csv, json, xml.etree.ElementTree as ET
from pathlib import Path

NS='{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
RELNS='{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'

def load_sheet(path, sheet_name):
    z=zipfile.ZipFile(path)
    sst=[]
    root=ET.fromstring(z.read('xl/sharedStrings.xml'))
    for si in root.findall(NS+'si'):
        sst.append(''.join(t.text or '' for t in si.iter(NS+'t')))
    rels={r.attrib['Id']: r.attrib['Target'] for r in ET.fromstring(z.read('xl/_rels/workbook.xml.rels'))}
    wb=ET.fromstring(z.read('xl/workbook.xml'))
    target=None
    for sh in wb.find(NS+'sheets'):
        if sh.attrib['name']==sheet_name:
            target=rels[sh.attrib[RELNS+'id']]
            break
    if target is None: raise SystemExit('sheet not found: '+sheet_name)
    if target.startswith('/'): target=target.lstrip('/')
    if not target.startswith('xl/'): target='xl/'+target
    root=ET.fromstring(z.read(target))
    rows=[]
    for row in root.find(NS+'sheetData').findall(NS+'row'):
        vals={}
        for c in row.findall(NS+'c'):
            m=re.match(r'([A-Z]+)(\d+)', c.attrib['r'])
            col=m.group(1); idx=0
            for ch in col: idx=idx*26+ord(ch)-64
            idx-=1
            t=c.attrib.get('t'); v=c.find(NS+'v'); isel=c.find(NS+'is')
            if t=='s' and v is not None: val=sst[int(v.text)]
            elif t=='inlineStr' and isel is not None: val=''.join(x.text or '' for x in isel.iter(NS+'t'))
            elif v is not None: val=v.text or ''
            else: val=''
            vals[idx]=val
        if vals:
            rows.append([vals.get(i,'') for i in range(max(vals)+1)])
    return rows

def main(xlsx, out_dir):
    rows=load_sheet(xlsx, 'Guía-Transportista2_0')
    out=Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    current={}
    rules=[]
    for r in rows:
        r=r+['']*(14-len(r))
        num=r[1].strip(); dato=r[2].strip(); nivel=r[3].strip(); cond=r[4].strip()
        typ=r[5].strip(); fmt=r[6].strip(); xpath=r[7].strip(); val=r[8].strip()
        ret=r[9].strip(); code=r[10].strip(); msg=r[11].strip(); src=r[12].strip(); lists=r[13].strip()
        if num and all(x.isdigit() for x in num.split()):
            num=' / '.join(num.split())
            current={'field':num, 'dato':dato, 'nivel':nivel, 'cond':cond, 'type':typ,
                     'format':fmt, 'xpath':xpath, 'lists':lists}
        elif dato and not val and not code and not xpath:
            # section header
            continue
        if not (val or code or xpath):
            continue
        if not current:
            continue
        rules.append({
            'field': current['field'], 'dato': current['dato'], 'nivel': current['nivel'],
            'obligatoriedad': current['cond'], 'tipo_longitud': current['type'],
            'formato': current['format'], 'xpath': xpath or current['xpath'],
            'validacion': val, 'tipo_retorno': ret, 'codigo_error': code,
            'mensaje': msg, 'fuente': src, 'listados': lists or current['lists'],
        })
    # one row per field+error code, preserving all conditions
    with (out/'gre-031-rules.csv').open('w', newline='', encoding='utf-8') as f:
        w=csv.DictWriter(f, fieldnames=list(rules[0].keys()))
        w.writeheader(); w.writerows(rules)
    # field summary
    fields={}
    for r in rules:
        key=(r['field'], r['dato'])
        fields.setdefault(key, {'field':r['field'],'dato':r['dato'],'nivel':r['nivel'],
            'obligatoriedad':r['obligatoriedad'],'tipo_longitud':r['tipo_longitud'],
            'formato':r['formato'],'xpath':r['xpath'],'listados':r['listados'],
            'codigos':[], 'validaciones':[]})
        if r['codigo_error'] and r['codigo_error'] not in fields[key]['codigos']:
            fields[key]['codigos'].append(r['codigo_error'])
        fields[key]['validaciones'].append(r['validacion'])
    with (out/'gre-031-fields.csv').open('w', newline='', encoding='utf-8') as f:
        w=csv.writer(f)
        w.writerow(['field','dato','nivel','obligatoriedad','tipo_longitud','formato','xpath','listados','codigos','validaciones'])
        for k,v in fields.items():
            w.writerow([v['field'],v['dato'],v['nivel'],v['obligatoriedad'],v['tipo_longitud'],v['formato'],v['xpath'],v['listados'],' '.join(v['codigos']),' | '.join(v['validaciones'])])
    (out/'gre-031-rules.json').write_text(json.dumps(rules, ensure_ascii=False, indent=2), encoding='utf-8')
    print('rules',len(rules),'fields',len(fields))

if __name__=='__main__':
    main(sys.argv[1], sys.argv[2])
