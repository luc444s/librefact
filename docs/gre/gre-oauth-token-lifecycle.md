# Ciclo de vida OAuth2 de SUNAT para GRE

> Implementa la A.SPEC 0065. La emisión GRE sigue siendo síncrona: no hay
> workers, colas ni emisiones en segundo plano. Lo que cambia es cómo se
> autentica, cachea, invalida y reintenta el token OAuth2.

## Arquitectura

El adaptador PHP separa cuatro responsabilidades:

1. **UBL/firma** — `GreDespatchXmlBuilder`, mappers y validadores. Sin cambios.
2. **OAuth** — `GreTokenProvider`, `EncryptedFileTokenStore`,
   `SunatTokenFetcher`.
3. **Transporte HTTP** — `GreCpeTransport` envía el ZIP ya construido y
   `GreErrorMapper` traduce fallos HTTP/conectividad.
4. **Orquestación** — `GreDespatchTransport` firma, comprime una sola vez,
   envía, reintenta una sola vez ante `401` y conserva los artefactos.

`GreDespatchStatus` usa el mismo proveedor de tokens para consultar tickets.
Nunca envía documentos; ante `401` refresca el token y repite la consulta una
sola vez.

## Caché persistente y cifrada

- Ruta por defecto: `secrets/gre/tokens/{tenant}/{ruc}/{environment}/`.
- Override: `LIBREFACT_GRE_TOKEN_CACHE` (ruta absoluta fuera del repositorio).
- Directorios `0700`, archivos y locks `0600`.
- Cada token se sella con `sodium_crypto_secretbox` usando
  `LIBREFACT_GRE_TOKEN_KEY` o, si no existe, `LIBREFACT_GRE_SECRET_KEY`.
- Si la clave falta o es inválida, se falla cerrado con
  `TOKEN_CACHE_UNAVAILABLE`; nunca se escribe un token en claro.
- Un archivo de caché corrupto o cifrado con una clave anterior se descarta
  como *miss* y se reconstruye con el siguiente fetch; la clave inválida sigue
  fallando cerrado al escribir.
- La clave de caché es
  `sha256(tenant_id | ruc | environment | credential_version)`.
- `credential_version` es un valor opaco aleatorio que rota en cada `PUT` de
  credenciales. Sobre archivos antiguos sin versión se deriva de `updated_at`
  y del `mtime`.

La identidad `tenant_id` llega en el header `X-Librefact-Tenant`; si falta se
usa `-`. El plugin Python lo envía en todas las llamadas al adaptador.

## Expiración real

`expires_at = now + expires_in - margen`, usando el `expires_in` que devuelve
SUNAT. El margen se configura con `LIBREFACT_GRE_TOKEN_EXPIRY_MARGIN` (300 s
por defecto). Si el margen es mayor o igual que `expires_in`, se usa
`max(1, expires_in / 2)`. El reloj es inyectable en pruebas.

## Single-flight entre procesos

Antes de pedir un token se adquiere `flock(LOCK_EX)` sobre
`{identity}.lock`. Si otro proceso lo tiene, se espera hasta
`LIBREFACT_GRE_TOKEN_LOCK_TIMEOUT_MS` (10000 ms por defecto). Al adquirir el
lock se relee la caché; si el token ya es válido no se llama a SUNAT. Al vencer
el timeout se devuelve `TOKEN_LOCK_TIMEOUT`. El lock se libera siempre al
terminar, con éxito o error.

## Verificación real

- Adaptador: `POST /gre-credentials/{ruc}/{environment}/verify`.
- Plugin: `POST /billing/gre-credentials/{environment}/verify`, permiso
  `configuracion.gre_credentials.manage`.
- Fuerza una obtención fresca (ignora la caché, usa el mismo lock y guarda el
  resultado).
- Respuesta del adaptador: `{status, code, environment, ruc, expires_at?}`.
- Nunca devuelve token, `client_id`, `client_secret` ni claves SOL.
- `preflight` sigue siendo local, rápido y sin llamadas externas.

## Reintento `401` y artefactos

`GreDespatchTransport` construye el XML, lo firma, lo valida y lo comprime una
sola vez. El ZIP se envía mediante `CpeApiInterface::enviarCpe` dentro de un
`CpeDocument`. Ante `401`:

1. invalida el token de la identidad;
2. pide un token nuevo;
3. reconstruye `CpeApi`;
4. reenvía el mismo `$filename`, XML firmado y ZIP;
5. si el segundo intento falla, propaga el error mapeado.

El reintento no reserva correlativo ni recomprime. La reserva de correlativos
sigue viviendo en el plugin Python.

## Matriz de errores

| Situación | Código | `transport_status` | `tax_status` | `ambiguous` |
|---|---|---|---|---|
| `400`/`422` de CPE | código SUNAT o `SUNAT_REJECTED` | `TRANSPORT_ERROR` | `PENDING` | `false` |
| `401` persistente | `INVALID_GRE_CREDENTIALS` | `TRANSPORT_ERROR` | `PENDING` | `false` |
| `403` | `SUNAT_FORBIDDEN` | `TRANSPORT_ERROR` | `PENDING` | `false` |
| `429` | `SUNAT_RATE_LIMITED` | `TRANSPORT_ERROR` | `PENDING` | `false` |
| `5xx` | `SUNAT_SERVER_ERROR` | `RECONCILING` | `UNKNOWN` | `true` |
| timeout | `TRANSPORT_TIMEOUT` | `RECONCILING` | `UNKNOWN` | `true` |
| conectividad | `TRANSPORT_UNAVAILABLE` | `RECONCILING` | `UNKNOWN` | `true` |
| credenciales/caché local | `CREDENTIALS_ERROR` / `TOKEN_CACHE_UNAVAILABLE` | `TRANSPORT_ERROR` | `PENDING` | `false` |

Fallos del endpoint de token ocurren antes de enviar y no son ambiguos:
`INVALID_GRE_CREDENTIALS`, `GRE_AUTH_RATE_LIMITED`, `GRE_AUTH_UNAVAILABLE`,
`TOKEN_CACHE_UNAVAILABLE` o `TOKEN_LOCK_TIMEOUT`.

Las respuestas ambiguas no se reenvían. El plugin Python guarda el
`response_json`, conserva XML/ZIP y deja el documento en `RECONCILING` /
`UNKNOWN`. La propiedad `timeout` se mantiene por compatibilidad con el flujo
existente.

## Invalidación

- `PUT`/`DELETE` de credenciales invalidan la caché de `(tenant, ruc, entorno)`.
- Importar o eliminar un certificado invalida todos los tokens del RUC en todos
  los tenants, porque usuario/clave SOL pueden haber cambiado.
- La rotación de credenciales cambia `credential_version`; una caché vieja
  queda inalcanzable aunque la invalidación explícita fallara.

## Variables de entorno

| Variable | Uso |
|---|---|
| `LIBREFACT_GRE_SECRET_KEY` | Clave maestra histórica (32 bytes base64). |
| `LIBREFACT_GRE_TOKEN_KEY` | Clave específica de tokens; tiene prioridad. |
| `LIBREFACT_GRE_TOKEN_CACHE` | Ruta absoluta de caché fuera del repo. |
| `LIBREFACT_GRE_TOKEN_EXPIRY_MARGIN` | Margen de expiración en segundos (300). |
| `LIBREFACT_GRE_TOKEN_LOCK_TIMEOUT_MS` | Timeout de single-flight (10000). |
| `LIBREFACT_GRE_HTTP_TIMEOUT` | Timeout total de CPE en segundos (60). |
| `LIBREFACT_GRE_HTTP_CONNECT_TIMEOUT` | Timeout de conexión HTTP en segundos (10). |
| `LIBREFACT_GRE_AUTH_TIMEOUT` | Timeout total del token OAuth2 en segundos (20). |
| `LIBREFACT_GRE_OAUTH_SCOPE` | Scope OAuth2 (por defecto `https://api-cpe.sunat.gob.pe`). |
| `LIBREFACT_GRE_ALLOW_PRODUCTION` | Sigue siendo obligatorio para producción. |

## Operación y rollback

La caché es descartable. Para revertir:

1. revertir el commit de 0065;
2. borrar `rm -rf secrets/gre/tokens` (o `LIBREFACT_GRE_TOKEN_CACHE`);
3. reiniciar el adaptador para descartar estado en memoria.

No hay migraciones ni cambios de esquema. Las credenciales y certificados no se
tocan. El peor caso de perder la caché es pedir un token nuevo.

## Verificación

```bash
(cd services/greenter-adapter && composer validate --strict)
composer test --working-dir services/greenter-adapter
.venv/bin/python -m pytest plugins/configuracion/tests/test_gre_credentials.py -q
.venv/bin/python -m pytest plugins/gre/tests -q
.venv/bin/python -m pytest plugins/configuracion/tests -q
(cd apps/web && npx tsc --noEmit)
```

Los tests usan fetchers y APIs falsas. Ningún comando de verificación envía
documentos fiscales a SUNAT.
