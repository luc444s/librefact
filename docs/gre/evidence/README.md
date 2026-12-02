# Evidencia GRE 31 — fuentes oficiales y reproducción

**Fecha de recolección:** 2026-12-02.
**Alcance:** GRE Transportista `31` (RS 000123-2022/SUNAT y modificatorias).
**Estado:** evidencia para la matriz contractual; no certifica producción.

## Fuentes descargadas

| Recurso | Versión / vigencia | URL oficial | SHA-256 |
|---|---|---|---|
| Reglas de validación GRE | Publicación 2026-11-06, v1.0 | <https://cpe.sunat.gob.pe/sites/default/files/2026-11/ValidacionesGREv20261106_publicacion_v1.0.xlsx> | `5e1aed6df969afafca284e1cda228d36336ebf1ac31ea84f877f8170f584ec01` |
| XSL GRE Transportista | 2.0.1, actualizado 2026-10-01 | <https://cpe.sunat.gob.pe/sites/default/files/2026-10/Archivos_XSL.10.zip> | `bcaa31e7195295372e905374f6b4adcd1b40bf4ba05b989132e34c03d484aeb7` (zip) |
| XSD GRE | 2.1, actualizado 2022-07-13 | <https://cpe.sunat.gob.pe/sites/default/files/inline-files/Archivo%20XSD.zip> | `011225702980d1f8874f7aa0940a0de782aa79dd0cc1931c90f2b8142490bcea` (zip) |
| Anexo RS 000123-2022/SUNAT | 2022 | <https://www.sunat.gob.pe/legislacion/superin/2022/anexo-123-2022.pdf> | `ea743fa203d413d13223556bb895093025fb5ccbbc7c7c37bb3cff078c4f06dd` |

Los SHA-256 de todos los archivos (incluidos los XSD comunes de OASIS) están en
[`SHA256SUMS`](./SHA256SUMS).

## Nota sobre XSL 2.1

El portal de GRE (`/node/116`) enlaza `Archivos_XSL.10.zip` (2.0.1). La página
de guías y manuales enlaza una versión 2.1 actualizada al 17/11/2026:

<https://cpe.sunat.gob.pe/sites/default/files/2026-11/XSL%20Actualizado%20al%2017112026_2.zip>

Ese ZIP respondió `403` (Cloudflare) a la descarga automatizada en este entorno.
Por eso la evidencia principal usa la versión 2.0.1 enlazada desde la página del
GRE. Si se obtiene la 2.1, debe añadirse a `sources/sunat/` y actualizar
`SHA256SUMS` antes de re-ejecutar la matriz.

## Nota sobre el XSD

El ZIP de SUNAT contiene solo `UBL-DespatchAdvice-2.1.xsd`. Ese archivo importa
los XSD comunes de UBL 2.1 (`../common/`). Para que la validación sea
reproducible se añadieron los XSD comunes oficiales de OASIS UBL 2.1 en
[`schema/common/`](./schema/common/). No se modificó el XSD de SUNAT.

## Estructura

```text
SHA256SUMS
sources/
  sunat/                     # XLSX, XSL, XSD y Anexo SUNAT
schema/
  maindoc/UBL-DespatchAdvice-2.1.xsd
  common/*.xsd               # XSD comunes de OASIS UBL 2.1
fixtures/                    # XML 31 válidos e inválidos
build_matrix.py              # XLSX -> CSV/JSON
render_matrix.py             # CSV -> matriz Markdown
make_fixtures.py             # genera variantes inválidas
validate_contract.py         # XSD + reglas contractuales falsables
```

## Reproducción

```bash
cd docs/gre/evidence
python3 build_matrix.py sources/sunat/ValidacionesGREv20261106_publicacion_v1.0.xlsx .
python3 render_matrix.py
php build_gre31_fixture.php
python3 make_fixtures.py
python3 validate_contract.py
python3 check_rule_traceability.py
xmllint --noout --schema schema/maindoc/UBL-DespatchAdvice-2.1.xsd \
  fixtures/gre31-max-signed.xml
```

`validate_contract.py` devuelve `0` cuando cada fixture produce los códigos
esperados.

- `gre31-raw-greenter*.xml` es la salida directa de `DespatchBuilder` 5.5 y
  conserva la evidencia del gap original: `GAP-16`, `GAP-60/61` y `GAP-62/63`.
- `gre31-max*.xml` es la salida del builder 0061: incluye remitente,
  subcontratador, pagador y anotación; valida contra el XSD oficial y no produce
  esos gaps.

## Trazabilidad de las 278 reglas

`gre-031-rule-traceability.csv` contiene una fila por cada regla de
`gre-031-rules.csv`, con estado `VERIFIED`, `PENDING`, `NOT_APPLICABLE` o
`REST_ONLY` y la prueba local asociada cuando existe. Verificación:

```bash
python3 check_rule_traceability.py
```

Las reglas que dependen de listados, padrones o comparaciones de nombre/estado
en SUNAT quedan como `REST_ONLY`; no se simulan offline.

## Redistribución

Los archivos se conservan localmente para reproducibilidad técnica. Son
documentos públicos de SUNAT/OASIS; se mantienen sin modificaciones y con su
fuente y hash. Si la política de distribución del repositorio cambia, los
binarios pueden reemplazarse por el manifiesto y los scripts de descarga sin
perder la trazabilidad.

## Sandbox Nubefact

SUNAT no ofrece un ambiente beta para la nueva GRE REST. La validación externa se
realiza contra el sandbox público de Nubefact, el mismo usado por el demo oficial
de Greenter:

- Auth: `https://gre-test.nubefact.com/v1`
- CPE: `https://gre-test.nubefact.com/v1`
- Credenciales de prueba: ver `LIBREFACT_NUBEFACT_*` en el test; son públicas y
  no se reutilizan en producción.

Evidencia reproducible:

```bash
cd /home/lucas/Proyectos/librefact/services/greenter-adapter
LIBREFACT_GRE_SANDBOX=1 vendor/bin/phpunit tests/GreNubefactSandboxTest.php

cd /home/lucas/Proyectos/librefact
php docs/gre/evidence/run_nubefact_sandbox.php
# escribe nubefact-sandbox-evidence.json
```

Resultado de la última ejecución: guías `31 V001-*` y `09 T001-*` con
`transport_status=DELIVERED`, `tax_status=ACCEPTED_WITH_OBSERVATIONS`, CDR `0` y
observación de sandbox `"CDR de prueba"`. Los hashes y tickets están en
`nubefact-sandbox-evidence.json`.

`SUNAT_BETA_VALIDATED` se registra como `NOT_APPLICABLE`. No existe fallback de
sandbox a producción.

## Validador offline SFS

El Facturador SUNAT SFS 2.6 está disponible en
`https://www2.sunat.gob.pe/facturador/SFS_v-2.6.zip`. El runner headless de 0062
usa su SOAP para importar XML previo a firma con identidad única y consulta la
bandeja hasta un estado terminal:

```bash
python3 docs/gre/evidence/run_sfs_e2e.py --sfs-dir /tmp/opencode/sfs
python3 docs/gre/evidence/verify_sfs_evidence.py
```

La ejecución verificada del 2026-12-02 cerró el criterio. El positivo
`20123456789-31-V001-217072` alcanzó `02` sin observación (XML SHA-256
`d62c276f88a742465d1355fdcbd62262f829cebbd93cdf4386c3a9184d8cd488`, ZIP
`e0c1886cdd9a7c536e409190383085857b7fc7cedc39bc17b4d36e382d5bfb6d`). El
negativo `20123456789-31-V001-217073` alcanzó `06` con la regla esperada `1051`
por `DespatchAdviceTypeCode=99` (XML SHA-256
`473c7f66717804bc0e8dcd78946ada87dbd567e072301b2eaf8c41017c332a17`, ZIP
`5bf37fbb3f9a6c7f12197606724383bd0af076de4b1a8cd6416d12d6ca0eb254`).
El detalle sanitizado, timestamps y hash del SFS están en
`sfs-e2e-evidence.json`. No hubo tráfico de producción. `SFS_VALIDATED` queda
cerrado; las filas antiguas `V001-1` y `V001-2` no forman parte de la aceptación.
