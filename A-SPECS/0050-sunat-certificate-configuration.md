# A.SPEC 0050 — Configure SUNAT certificate and SOL credentials from Settings

> `risk: high` — handles private-key material and SOL credentials, writes secret
> files, and changes the source of the certificate used by the fiscal signing
> pipeline. Requires a human `approver` before implementation.

## WHY

Today the SUNAT signing certificate and SOL credentials live in `.env` and
`secrets/certs/*`. Rotating them requires shell access, editing secrets by hand
and knowing Greenter's PEM/SOL contract. A Librefact administrator cannot do it
from the product.

Librefact already has the pieces needed to avoid a new module: the
`configuracion` plugin (A.SPEC 0016), the Greenter adapter (A.SPEC 0001), the
ventas emitter (A.SPEC 0027), and a drag-and-drop `FileUpload` component in the
shell. The missing work is to join them under `Configuración > Certificados`.

## WHAT

Add a `Certificados` navigation item under `Configuración`. Clicking it opens a
modal (not a flat CRUD page) with:

- drag & drop of a `.p12` / `.pfx` file (max 5 MB),
- certificate password,
- issuer RUC (11 digits),
- SOL user and SOL password.

Uploading a valid `.p12` makes that certificate and SOL credential the material
the Greenter adapter uses to sign and send documents whose `issuer.ruc` matches,
without editing `.env` and without restarting the adapter. A wrong password, an
invalid file, an expired certificate, or a non-owned RUC is rejected and leaves
the previous material intact.

New independent falsable truth:

```text
After a valid .p12 is uploaded from Configuración > Certificados, the Greenter
adapter resolves that certificate for the issuer RUC and signs with it (proven
by the certificate fingerprint in the signed XML), while env-based signing still
works when no uploaded certificate exists.
```

## SCOPE

- `plugins/configuracion/**`:
  - permissions `configuracion.certificate.read` and `configuracion.certificate.manage`,
  - migration `0004_create_sunat_certificate`,
  - new isolated backend modules `backend/certificate_models.py`,
    `backend/certificate_schemas.py`, `backend/certificate_services.py`,
    `backend/certificate_router.py`, `backend/certificate_client.py`
    (HTTP only, no CLI fallback),
  - `plugin.py` registers the certificate router and permissions,
  - frontend route `/app/configuracion/facturacion/certificados` that auto-opens
    the modal, navigation entry, API and types.
  - The existing series files `backend/models.py`, `backend/schemas.py`,
    `backend/services.py`, `backend/router.py`, and migrations 0001–0003 are
    NOT modified.
- `services/greenter-adapter/**`:
  - `src/Certificate/CertificateImporter.php` (PKCS#12 → PEM + metadata),
  - `src/Certificate/CertificateStore.php` (atomic filesystem store by RUC),
  - `src/Certificate/SigningMaterialResolver.php` (store-first, env fallback),
  - `src/Http/CertificateEndpoint.php`
    (`POST /certificates/import`, `GET /certificates/<ruc>`,
    `DELETE /certificates/<ruc>`),
  - `router.php` dispatch for the certificate endpoints,
  - `src/Http/EmitDocumentEndpoint.php` uses `SigningMaterialResolver`,
  - adapter tests.
- `plugins/configuracion/tests/**`.
- `A-SPECS/0050-sunat-certificate-configuration.md`.

## OUT OF SCOPE

- Production SUNAT endpoint or removing the current beta-only gate.
- KMS, HSM, Vault, or encryption-at-rest beyond filesystem permissions.
- Multiple certificates per tenant, certificate history, or scheduled rotation.
  Rotation is explicit overwrite; the old material is removed, not archived.
- Returning PEM/private key/certificate password/SOL password through any API
  or log.
- Real SUNAT submission or CDR changes.
- Series/correlatives, sales orders, dispatch, stock, or reports.
- Kernel, shell, other plugins, `.env`, or committed secret material.
- Real SUNAT submission in automated tests.

## CONTRACT

Preconditions:

- The `configuracion` plugin is migrated and the admin role has its permissions.
- The Greenter adapter is reachable over HTTP (`LIBREFACT_ADAPTER_URL`, default
  `http://localhost:8099`). No CLI fallback is added.
- PHP `ext-openssl` is loaded and `openssl_pkcs12_read` is available.
- The uploaded `.p12` is at most 5 MB and contains a certificate + private key.
- The user provides the issuer RUC used in emission (11 digits).
- Store root is `<repo-root>/secrets/sunat` unless
  `LIBREFACT_SUNAT_CERT_STORE` overrides it. The adapter computes it from its
  own location; the Python side never writes certificate files.

Postconditions:

- `GET /api/v1/plugins/configuracion/billing/certificate` returns `null` or
  metadata (`ruc`, `subject`, `issuer`, `serial`, `not_before`, `not_after`,
  `fingerprint_sha256`, `filename`, `sol_user`, `uploaded_at`). It never returns
  PEM, private key, certificate password, or SOL password.
- `PUT /api/v1/plugins/configuracion/billing/certificate` (multipart: `file`,
  `password`, `ruc`, `sol_user`, `sol_password`) returns `200` with the same
  metadata on success and `400` on validation failure.
- `DELETE /api/v1/plugins/configuracion/billing/certificate` returns `204` when
  the adapter store is removed or already absent; `502` when the adapter is
  unreachable (row and store are kept).
- `cfg_sunat_certificate` enforces `UNIQUE(tenant_id)` and `UNIQUE(ruc)`.
  A tenant may own at most one certificate; a RUC may be owned by at most one
  tenant in this deployment. The table stores `previous_ruc` for pending
  rotation cleanup; it never stores PEM, private key, or passwords.
- Importing a RUC already owned by another tenant returns `409` before calling
  the adapter, and does not modify that tenant's row or store.
- A successful import writes exactly these adapter-owned files with mode `0600`
  under a `0700` directory:
  - `<store>/<ruc>/certificate.pem` (certificate + private key),
  - `<store>/<ruc>/credentials.json` (`sol_user`, `sol_password`).
- The adapter `POST /certificates/import` accepts JSON
  `{p12_base64, password, ruc, sol_user, sol_password}`, returns `200` with
  metadata or `400` with an error code, and never contacts SUNAT. It validates
  before writing; writes use temp files + rename so a failed import does not
  replace the previous material.
- Legacy PKCS#12: when `openssl_pkcs12_read` fails because the file uses
  RC2/3DES ciphers disabled by OpenSSL 3's default provider, the importer
  retries through `openssl pkcs12 -legacy` using a `0600` temp file and
  `-passin env:<VAR>` (the password never appears in argv). A wrong password
  still returns `400 INVALID_P12`. If the CLI or the legacy provider is
  unavailable, it returns `400 LEGACY_OPENSSL_UNAVAILABLE`.
- The adapter `GET /certificates/<ruc>` returns metadata or `404`; it never
  returns PEM or passwords.
- The adapter `DELETE /certificates/<ruc>` is idempotent (`204` when absent).
- `SigningMaterialResolver` resolves `certificate.pem` and `credentials.json`
  for `issuer.ruc` from the store first, then from the current env/.env values.
  Existing env-only signing is unchanged.
- Concurrency: before ownership checks, adapter writes, and cleanup deletes,
  `PUT`, `DELETE`, and pending `previous_ruc` cleanup take transaction-scoped
  Postgres advisory locks on `configuracion:certificate:tenant:<tenant_id>` and
  `configuracion:certificate:ruc:<ruc>` (plus the previous RUC during cleanup)
  in sorted key order, held until commit/rollback. The key is
  `SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))`. This serializes
  check-then-act ownership and cleanup. The second concurrent request sees the
  committed owner and returns `409` without calling the adapter.
- Import ordering: adapter write first, then DB upsert. If the DB upsert fails,
  the service calls adapter delete for the just-written RUC while the lock is
  still held, then rolls back and returns `500` with `METADATA_WRITE_FAILED`
  (or `COMPENSATION_FAILED` if that delete fails). When the RUC changed, the
  previous store was not deleted yet, so it remains the active material.
- `PUT` returns `502` when the adapter is unreachable; no DB row or file is
  changed.
- Delete ordering: adapter delete first, then DB delete. If the DB delete
  fails, the response is `500`; retrying `DELETE` is safe because the adapter
  delete is idempotent (`404` is treated as success) and will then remove the
  row. `DELETE` returns `204` when no row exists and when the adapter store is
  already absent; if pending `previous_ruc` cleanup fails, `DELETE` returns
  `502` and keeps the row.
- Rotation: importing a new RUC for the same tenant writes the new store, then
  upserts the row and records `previous_ruc`. The old store is deleted after
  the upsert; if that cleanup fails, `previous_ruc` is kept and the next
  `PUT`/`DELETE` retries the deletion. The request succeeds with the new
  certificate active; old-store cleanup never rolls back the new material.
- Pending rotation cleanup is ownership-safe: before deleting
  `<store>/<previous_ruc>`, the service checks the current owner. If another
  tenant now owns `previous_ruc`, the service clears `previous_ruc` without
  deleting that tenant's store. A `PUT` or `DELETE` first resolves any pending
  `previous_ruc`; if that cleanup fails, the request returns `502` and the row
  is unchanged, so a second rotation cannot orphan an older store.
- `GET` is side-effect free: it returns the DB row without calling the adapter.
  It never returns PEM, private key, certificate password, or SOL password.
- Invalid password, malformed file, expired certificate, not-yet-valid
  certificate, file > 5 MB, or non-11-digit RUC returns `400` and does not
  modify DB rows or files.
- The certificate modal opens immediately when the route is mounted; the
  drag-and-drop area only accepts `.p12`/`.pfx`.

## INVARIANTS

```yaml
invariants:
  - id: existing-adapter-suite-preserved
    statement: Every existing Greenter adapter test keeps passing, including env-only certificate behavior.
    proof: "`composer test --working-dir services/greenter-adapter`"
  - id: env-fallback-preserved
    statement: With an empty store, the adapter still reads the certificate and SOL credentials from env/.env exactly as before.
    proof: "`SigningMaterialResolverTest` covers store-miss → env values."
  - id: no-secret-values-returned-or-logged
    statement: API responses, adapter responses, and error paths never contain PEM, private key, certificate password, or SOL password.
    proof: "`CertificateEndpointContractTest` + `plugins/configuracion/tests/test_certificate_service.py` assert response keys and `test_error_path_does_not_log_secrets`; `! grep -R -E 'var_dump|print_r|error_log|file_put_contents.*p12_base64' services/greenter-adapter/src/Certificate services/greenter-adapter/src/Http/CertificateEndpoint.php`; `! grep -R -E '(logger\\.|print\\(|logging\\.).*(password|p12|pem)' plugins/configuracion/backend/certificate_*.py`"
  - id: secret-files-protected
    statement: With the default store root, imported files are mode 0600 inside a 0700 directory under the gitignored `secrets/sunat` tree. A custom `LIBREFACT_SUNAT_CERT_STORE` must be absolute and outside the repository.
    proof: "`CertificateStoreTest` asserts permissions and rejects a store root inside the repo when overridden; `git check-ignore -v secrets/sunat/00000000000/certificate.pem`"
  - id: invalid-import-is-non-destructive
    statement: A rejected import does not change the previously stored certificate, credentials, or metadata.
    proof: "`CertificateImporterTest` + `CertificateEndpointContractTest` compare fingerprints before/after wrong-password import."
  - id: no-sunat-network-on-import
    statement: Certificate import, lookup, and delete perform no SUNAT network calls.
    proof: "`! grep -R -E 'sunat\\.gob|beta\\.sunat|BillSender|SoapClient|sendXml|sendBill' services/greenter-adapter/src/Certificate services/greenter-adapter/src/Http/CertificateEndpoint.php services/greenter-adapter/tests/Certificate*`"
  - id: beta-gate-preserved
    statement: The existing beta-only emission gate is unchanged.
    proof: "`composer test --working-dir services/greenter-adapter -- --filter EmitDocumentEndpointContractTest` and `grep -q \"ENV_NOT_BETA\" services/greenter-adapter/src/Http/EmitDocumentEndpoint.php`"
  - id: ruc-ownership-isolated
    statement: A RUC may be imported/read/deleted only by its owning tenant; a second tenant gets 409/404 and the store is untouched.
    proof: "`plugins/configuracion/tests/test_certificate_service.py::test_second_tenant_cannot_claim_or_delete_ruc` and `::test_import_takes_tenant_and_ruc_locks_before_adapter`"
  - id: concurrent-claim-serialized
    statement: Concurrent imports and DELETE/previous-RUC cleanup for the same RUC are serialized by Postgres advisory locks; the loser gets 409 and never writes or deletes another tenant's adapter store.
    proof: "`plugins/configuracion/tests/test_certificate_service.py::test_concurrent_second_tenant_gets_409_without_adapter_write` and `plugins/configuracion/tests/test_certificate_concurrency_postgres.py` (real Postgres; the verification command requires `SYSTUTOR_DATABASE_URL`; a skip is a GAP)"
  - id: legacy-pkcs12-supported
    statement: A PKCS#12 using RC2/3DES is imported via `openssl pkcs12 -legacy` without exposing the password in argv, and a wrong password is still rejected.
    proof: "`CertificateImporterTest::testLegacyRc2Pkcs12IsAccepted`, `::testWrongPasswordStillRejectedViaLegacy`, and `! grep -R -E \"passin (pass:|file:)\" services/greenter-adapter/src/Certificate`"
  - id: db-upsert-compensation
    statement: If the DB upsert fails after the adapter write, the service compensates by deleting the just-written adapter store while holding the lock; if compensation fails it returns `500 COMPENSATION_FAILED`.
    proof: "`plugins/configuracion/tests/test_certificate_service.py::test_db_upsert_failure_compensates_adapter_store` and `::test_compensation_failure_returns_500`"
  - id: certificate-routes-protected
    statement: The certificate GET requires `configuracion.certificate.read`; PUT and DELETE require `configuracion.certificate.manage`.
    proof: "`plugins/configuracion/tests/test_certificate_service.py::test_certificate_routes_require_permissions` inspects the FastAPI route dependencies."
  - id: series-untouched
    statement: Document series CRUD, numbering, and `cfg_document_series` are unchanged; the certificate code lives in new modules and the series router stays registered.
    proof: "`git diff --name-only \"$BASE_SHA\"..HEAD -- plugins/configuracion/backend/models.py plugins/configuracion/backend/schemas.py plugins/configuracion/backend/services.py plugins/configuracion/backend/router.py plugins/configuracion/migrations/0001_create_document_series.py plugins/configuracion/migrations/0002_add_nota_venta_document_series.py plugins/configuracion/migrations/0003_seed_nota_venta_default_series.py | wc -l` returns 0; `grep -q 'billing/document-series' plugins/configuracion/backend/router.py`; `! grep -q 'cfg_document_series' plugins/configuracion/migrations/0004_create_sunat_certificate.py`; `grep -q 'from plugins.configuracion.backend.router import router' plugins/configuracion/backend/plugin.py`; `grep -q 'context.register_router(router)' plugins/configuracion/backend/plugin.py`; `grep -q 'configuracion.document_series.read' plugins/configuracion/plugin.json`; `grep -q 'configuracion.document_series.read' plugins/configuracion/backend/plugin.py`; `grep -q 'configuracion.document_series.manage' plugins/configuracion/plugin.json`; `grep -q 'configuracion.document_series.manage' plugins/configuracion/backend/plugin.py`"
  - id: sales-payload-untouched
    statement: Sales order creation/confirmation and the emit payload shape produced by ventas are unchanged.
    proof: "`git diff --name-only \"$BASE_SHA\"..HEAD -- plugins/ventas | wc -l` returns 0; `PYTHONPATH=\"$PWD:$PWD/vendor/systutor-core/src\" .venv/bin/python -m pytest plugins/ventas/facturacion/tests -q`"
  - id: cdr-path-untouched
    statement: CDR handling and SUNAT sender code are unchanged.
    proof: "`git diff --name-only \"$BASE_SHA\"..HEAD -- services/greenter-adapter/src/Sunat | wc -l` returns 0; `composer test --working-dir services/greenter-adapter -- --filter SunatInvoiceSenderTest`"
  - id: rbac-tenancy-audit-preserved
    statement: Kernel auth, tenant isolation, RBAC, and audit behavior are unchanged; new routes require the declared permissions.
    proof: "`PYTHONPATH=\"$PWD:$PWD/vendor/systutor-core/src\" .venv/bin/python -m pytest vendor/systutor-core/tests/test_tenant_isolation.py -q` and `grep -q 'configuracion.certificate.manage' plugins/configuracion/backend/certificate_router.py`"
  - id: no-files-outside-change-surface
    statement: Only files under the declared `change_surface.allowed` are modified; prohibited subtrees stay untouched.
    proof: "`git diff --name-only \"$BASE_SHA\"..HEAD | grep -Ev '^(plugins/configuracion/(plugin\\.json|backend/plugin\\.py|backend/certificate_.*\\.py|frontend/.*|migrations/0004_.*|tests/.*)|services/greenter-adapter/(src/Certificate/.*|src/Http/CertificateEndpoint\\.php|src/Http/EmitDocumentEndpoint\\.php|router\\.php|tests/Certificate.*|tests/SigningMaterialResolverTest\\.php|tests/EmitDocumentEndpointCertificateWiringTest\\.php)|A-SPECS/0050-sunat-certificate-configuration\\.md)$' | wc -l` returns 0, with `BASE_SHA` recorded before implementation."
  - id: openssl-available
    statement: The adapter refuses to import if `ext-openssl` or `openssl_pkcs12_read` is unavailable, with a deterministic error.
    proof: "`php -r \"exit(extension_loaded('openssl') && function_exists('openssl_pkcs12_read') ? 0 : 1);\"` and `CertificateImporterTest::testMissingOpensslThrows`"
  - id: rotation-removes-old-material
    statement: Importing a new RUC for the same tenant removes the previous RUC directory, except when another tenant already owns that RUC (then `previous_ruc` is cleared without deleting); if cleanup fails, `previous_ruc` is kept and the next PUT/DELETE retries it.
    proof: "`plugins/configuracion/tests/test_certificate_service.py::test_rotation_removes_old_ruc_store`, `::test_rotation_cleanup_failure_is_retried`, and `::test_rotation_cleanup_does_not_delete_new_owner_store`"
  - id: endpoint-wiring-proven
    statement: The modified `EmitDocumentEndpoint` resolves the imported material through `SigningMaterialResolver`, not only in an isolated helper.
    proof: "`EmitDocumentEndpointCertificateWiringTest` imports into a temp store, constructs the endpoint, and asserts the resolved PEM fingerprint without calling SUNAT."
  - id: no-restart-needed
    statement: A fresh resolver instance in the same PHP process finds material imported moments before.
    proof: "`CertificateSigningCompositionTest` imports, constructs a new resolver, and signs."
```

## VERIFICATION

Test-first gate before implementation:

```bash
composer test --working-dir services/greenter-adapter -- --filter CertificateImporterTest
```

Expected before implementation: the test fails because
`Librefact\GreenterAdapter\Certificate\CertificateImporter` does not exist.

Adapter checks after implementation:

```bash
composer validate --strict --working-dir services/greenter-adapter
php -r "exit(extension_loaded('openssl') && function_exists('openssl_pkcs12_read') ? 0 : 1);"
composer test --working-dir services/greenter-adapter -- --filter CertificateImporterTest
composer test --working-dir services/greenter-adapter -- --filter CertificateStoreTestcomposer test --working-dir services/greenter-adapter -- --filter SigningMaterialResolverTest
composer test --working-dir services/greenter-adapter -- --filter CertificateEndpointContractTest
composer test --working-dir services/greenter-adapter -- --filter EmitDocumentEndpointCertificateWiringTest
composer test --working-dir services/greenter-adapter -- --filter CertificateSigningCompositionTest
composer test --working-dir services/greenter-adapter -- --filter SunatInvoiceSenderTest
composer test --working-dir services/greenter-adapter
php -l services/greenter-adapter/router.php
php -l services/greenter-adapter/src/Http/CertificateEndpoint.php
php -l services/greenter-adapter/src/Certificate/CertificateImporter.php
php -l services/greenter-adapter/src/Certificate/CertificateStore.php
php -l services/greenter-adapter/src/Certificate/SigningMaterialResolver.php
! find services/greenter-adapter -type f \( -name '*.pem' -o -name '*.pfx' -o -name '*.p12' -o -name '*.crt' -o -name '*.key' \)
```

`CertificateSigningCompositionTest` proves the truth end-to-end inside the
adapter: it generates a test certificate, imports it through
`CertificateImporter` into a temporary store root, constructs a new
`SigningMaterialResolver` in the same process, resolves the PEM by RUC, signs
the canonical invoice XML, and asserts the `ds:X509Certificate` fingerprint
matches the imported certificate. It also asserts a store miss falls back to the
env PEM and that a different RUC does not receive the imported material.
`EmitDocumentEndpointCertificateWiringTest` proves the endpoint itself uses the
resolver, without SUNAT. All temporary store roots live under
`sys_get_temp_dir()` (outside `services/greenter-adapter`) and are removed in a
`finally` block so the `find` check below stays clean.

Backend/frontend checks after implementation:

```bash
PYTHONPATH="$PWD:$PWD/vendor/systutor-core/src" .venv/bin/python -m py_compile \
  plugins/configuracion/backend/plugin.py \
  plugins/configuracion/backend/certificate_models.py \
  plugins/configuracion/backend/certificate_schemas.py \
  plugins/configuracion/backend/certificate_services.py \
  plugins/configuracion/backend/certificate_router.py \
  plugins/configuracion/backend/certificate_client.py
PYTHONPATH="$PWD:$PWD/vendor/systutor-core/src" .venv/bin/python -m pytest \
  plugins/configuracion/tests -q
SYSTUTOR_DATABASE_URL="${SYSTUTOR_DATABASE_URL:-postgresql+psycopg://postgres:postgres@localhost:5432/librefact}" \
PYTHONPATH="$PWD:$PWD/vendor/systutor-core/src" .venv/bin/python -m pytest \
  plugins/configuracion/tests/test_certificate_concurrency_postgres.py -q -rs
PYTHONPATH="$PWD:$PWD/vendor/systutor-core/src" .venv/bin/python -m pytest \
  plugins/ventas/facturacion/tests -q
PYTHONPATH="$PWD:$PWD/vendor/systutor-core/src" .venv/bin/python -m pytest \
  vendor/systutor-core/tests/test_tenant_isolation.py -q
npm run plugins:migrate
npm run typecheck
```

`plugins/configuracion/tests/test_certificate_service.py` uses a fake adapter
client and a fake session to prove: multipart fields map to the adapter import,
the tenant/RUC advisory locks are taken before the adapter call, metadata never
includes secrets, tenant B cannot claim/delete tenant A's RUC, a concurrent
loser gets 409 without an adapter write, adapter failure leaves the previous
row untouched, delete failure keeps the row, a failed DB upsert compensates by
deleting the just-written store, a failed compensation returns
`COMPENSATION_FAILED`, rotation removes the old store, a failed rotation cleanup
is retried, old-store cleanup never deletes a new owner's store, route
dependencies require read/manage, and error paths do not log secrets.
`test_certificate_concurrency_postgres.py` runs against real Postgres and adds
the DELETE/previous-RUC cleanup race; its verification command sets
`SYSTUTOR_DATABASE_URL` and a skip is treated as GAP.

Migration reversibility (SPECIFICATION §9.1) must be executed and recorded:

```bash
# Upgrade to 0004
npm run plugins:migrate
# Downgrade to 0003
PYTHONPATH="$PWD/vendor/systutor-core/src:$PWD" \
SYSTUTOR_DATABASE_URL="${SYSTUTOR_DATABASE_URL:-postgresql+psycopg://postgres:postgres@localhost:5432/librefact}" \
SYSTUTOR_PLUGINS_DIR="$PWD/plugins" \
.venv/bin/python - <<'PY'
from pathlib import Path
from systutor.core.config import get_settings
from systutor.core.database import build_session_factory
from systutor.kernel.plugins.persistent import downgrade_plugin
from systutor.kernel.plugins.runtime import PluginManifestRegistry

settings = get_settings()
registry = PluginManifestRegistry(Path(settings.plugins_dir))
registry.discover()
with build_session_factory(settings)() as session:
    record = downgrade_plugin(session, registry=registry, plugin_id="configuracion", target_revision="0003")
    session.commit()
    print(record.migration_version)
PY
# Expected output: 0003
# Re-upgrade to leave the dev DB usable
npm run plugins:migrate
```

Record both command outputs in Traceability.

Authenticated HTTP smoke (documented result in Traceability):

```bash
# 1. Upload the operator's local .p12.
curl -sS -X PUT "$API/api/v1/plugins/configuracion/billing/certificate" \
  -H "Authorization: Bearer $TOKEN" \
  -F "file=@/home/lucas/Descargas/certificado.p12" \
  -F "password=$P12_PASSWORD" \
  -F "ruc=$RUC" \
  -F "sol_user=$SOL_USER" \
  -F "sol_password=$SOL_PASSWORD"
# 2. Read back metadata and assert no PEM/password appears.
curl -sS "$API/api/v1/plugins/configuracion/billing/certificate" -H "Authorization: Bearer $TOKEN"
# 3. Repeat with a wrong password and assert HTTP 400 + unchanged fingerprint.
# 4. Assert the adapter now signs with the uploaded fingerprint.
```

The smoke uses the operator's local certificate; no certificate, password, or
fingerprint is committed.

Surface check (with `BASE_SHA` recorded before implementation):

```bash
git diff --name-only "$BASE_SHA"..HEAD | grep -Ev '^(plugins/configuracion/(plugin\.json|backend/plugin\.py|backend/certificate_.*\.py|frontend/.*|migrations/0004_.*|tests/.*)|services/greenter-adapter/(src/Certificate/.*|src/Http/CertificateEndpoint\.php|src/Http/EmitDocumentEndpoint\.php|router\.php|tests/Certificate.*|tests/SigningMaterialResolverTest\.php|tests/EmitDocumentEndpointCertificateWiringTest\.php)|A-SPECS/0050-sunat-certificate-configuration\.md)$' | wc -l
# Expected: 0
git diff --name-only "$BASE_SHA"..HEAD -- services/greenter-adapter/src/Sunat | wc -l
# Expected: 0
git diff --name-only "$BASE_SHA"..HEAD -- plugins/ventas | wc -l
# Expected: 0
git diff --name-only "$BASE_SHA"..HEAD -- \
  plugins/configuracion/backend/models.py \
  plugins/configuracion/backend/schemas.py \
  plugins/configuracion/backend/services.py \
  plugins/configuracion/backend/router.py \
  plugins/configuracion/migrations/0001_create_document_series.py \
  plugins/configuracion/migrations/0002_add_nota_venta_document_series.py \
  plugins/configuracion/migrations/0003_seed_nota_venta_default_series.py | wc -l
# Expected: 0
git diff --name-only "$BASE_SHA"..HEAD | grep -E '^secrets/' | wc -l
# Expected: 0 (runtime store is never staged)
git check-ignore -v secrets/sunat/00000000000/certificate.pem
# Expected: .gitignore:secrets/
grep -q 'configuracion/facturacion/certificados' plugins/configuracion/frontend/register.tsx
grep -q 'configuracion.certificate.read' plugins/configuracion/frontend/register.tsx
grep -q 'from plugins.configuracion.backend.certificate_router import certificate_router' plugins/configuracion/backend/plugin.py
grep -q 'register_router(certificate_router)' plugins/configuracion/backend/plugin.py
grep -q 'configuracion.certificate.read' plugins/configuracion/plugin.json
grep -q 'configuracion.certificate.manage' plugins/configuracion/plugin.json
grep -q 'configuracion.certificate.read' plugins/configuracion/backend/plugin.py
grep -q 'configuracion.certificate.manage' plugins/configuracion/backend/plugin.py
grep -q 'hashtextextended' plugins/configuracion/backend/certificate_services.py
grep -q 'configuracion.document_series.read' plugins/configuracion/plugin.json
grep -q 'configuracion.document_series.read' plugins/configuracion/backend/plugin.py
grep -q 'configuracion.document_series.manage' plugins/configuracion/plugin.json
grep -q 'configuracion.document_series.manage' plugins/configuracion/backend/plugin.py
! grep -R -E '(logger\.|print\(|logging\.).*(password|p12|pem)' plugins/configuracion/backend/certificate_*.py
SYSTUTOR_DATABASE_URL="${SYSTUTOR_DATABASE_URL:-postgresql+psycopg://postgres:postgres@localhost:5432/librefact}" \
PYTHONPATH="$PWD:$PWD/vendor/systutor-core/src" .venv/bin/python -m pytest \
  plugins/configuracion/tests/test_certificate_concurrency_postgres.py -q -rs
```

## ROLLBACK

Reversible with an executed migration downgrade (see VERIFICATION) and code
revert:

```bash
# DB: downgrade configuracion 0004 -> 0003 (command above, expected output 0003)
# Runtime secrets
rm -rf secrets/sunat
# Code
rm -f services/greenter-adapter/src/Certificate/CertificateImporter.php
rm -f services/greenter-adapter/src/Certificate/CertificateStore.php
rm -f services/greenter-adapter/src/Certificate/SigningMaterialResolver.php
rm -f services/greenter-adapter/src/Http/CertificateEndpoint.php
rm -f plugins/configuracion/backend/certificate_client.py
rm -f plugins/configuracion/migrations/0004_create_sunat_certificate.py
rm -f plugins/configuracion/tests/test_certificate_service.py
```

Revert `router.php`, `EmitDocumentEndpoint.php`, `plugin.json`, `plugin.py`,
`register.tsx`, the new `backend/certificate_*.py` modules, the new
`frontend/**` certificate files, and migration 0004. Keep the A.SPEC file as the
traceability record and record the rollback in Traceability instead of deleting
it. The existing series files (`models.py`, `schemas.py`, `services.py`,
`router.py`) were never modified, so they stay as-is. The pre-existing
`.env`/`secrets/certs` material continues to work because the resolver falls
back to it.

Irreversible/compensating cases:

- A successful import overwrites the previous `certificate.pem`; there is no
  history. To recover an old certificate, the operator must re-upload it.
- A DB-metadata failure after a successful adapter write triggers an adapter
  delete of the just-written RUC while the advisory lock is held, then rolls
  back and returns `500`. For a RUC change, the previous store was not deleted
  yet and remains active. If the compensating delete fails, the response is
  `500 COMPENSATION_FAILED`; retry the `PUT`.
- If adapter deletion fails, deletion returns `502` and the store is kept;
  retry is safe and idempotent.
- If old-store cleanup during rotation fails, `previous_ruc` is retained and the
  next `PUT`/`DELETE` retries it; the new certificate remains active.

## Change Surface

```yaml
change_surface:
  allowed:
    - A-SPECS/0050-sunat-certificate-configuration.md
    - plugins/configuracion/plugin.json
    - plugins/configuracion/backend/plugin.py
    - plugins/configuracion/backend/certificate_models.py
    - plugins/configuracion/backend/certificate_schemas.py
    - plugins/configuracion/backend/certificate_services.py
    - plugins/configuracion/backend/certificate_router.py
    - plugins/configuracion/backend/certificate_client.py
    - plugins/configuracion/frontend/**
    - plugins/configuracion/migrations/0004_create_sunat_certificate.py
    - plugins/configuracion/tests/**
    - services/greenter-adapter/src/Certificate/**
    - services/greenter-adapter/src/Http/CertificateEndpoint.php
    - services/greenter-adapter/src/Http/EmitDocumentEndpoint.php
    - services/greenter-adapter/router.php
    - services/greenter-adapter/tests/Certificate*
    - services/greenter-adapter/tests/SigningMaterialResolverTest.php
    - services/greenter-adapter/tests/EmitDocumentEndpointCertificateWiringTest.php
  runtime_writes:
    # Never staged, never committed; gitignored.
    - secrets/sunat/<ruc>/certificate.pem
    - secrets/sunat/<ruc>/credentials.json
  prohibited:
    - vendor/systutor-core/**
    - vendor/systutor-shell/**
    - apps/web/**
    - .env
    - secrets/certs/**
    - services/greenter-adapter/composer.json
    - services/greenter-adapter/composer.lock
    - services/greenter-adapter/src/Domain/**
    - services/greenter-adapter/src/Mapping/**
    - services/greenter-adapter/src/Validation/**
    - services/greenter-adapter/src/Xml/**
    - services/greenter-adapter/src/Sunat/**
    - plugins/ventas/**
    - plugins/commerce/**
    - plugins/productos/**
    - plugins/stock/**
    - plugins/crm/**
    - database core migrations
```

## Blast Radius

```yaml
blast_radius:
  direct:
    - configuracion plugin certificate metadata and API
    - certificate modal and navigation
    - Greenter adapter certificate import and store
    - Greenter adapter certificate resolution during emission
  indirect:
    - admin role permissions after plugin migration
    - local filesystem under secrets/sunat
  must_not_affect:
    - document series CRUD and numbering
    - sales order creation/confirmation and adapter payload shape
    - SUNAT beta-only gate
    - CDR handling and SUNAT sender behavior
    - existing env-based certificate configuration
    - existing Greenter adapter tests
    - core auth, tenants, RBAC, audit
    - kernel or shell source
```

## Composition

```yaml
composition:
  requires_aspecs:
    - A-SPECS/0016-configuration-document-series.md
    - A-SPECS/0001-greenter-adapter-in-repo.md
    - A-SPECS/0007-sign-xml-with-test-certificate.md
    - A-SPECS/0009-validate-sunat-beta-real-pipeline.md
    - A-SPECS/0010-harden-sunat-beta-cdr-acceptance.md
    - A-SPECS/0027-sunat-fiscal-emission-from-erp.md
  must_compose_with:
    - ventas keeps sending the same emit payload with issuer.ruc
    - configuracion keeps serving series under its existing routes
    - adapter keeps beta-only emission and env fallback
  systemic_invariants:
    - Fiscal certificate material stays inside the Greenter adapter boundary.
    - Librefact core stays tax-authority agnostic.
    - No secret is returned by any API or log; secrets only move from the
      authenticated upload into the adapter store and from the store into the
      signing process.
    - Configuration becomes effective for emission without editing .env or
      restarting the adapter.
    - The adapter store is authoritative for signing material; the plugin row is metadata that PUT retries keep eventually consistent (GET is read-only).
  composition_checks:
    - `composer test --working-dir services/greenter-adapter -- --filter CertificateSigningCompositionTest`
    - `PYTHONPATH="$PWD:$PWD/vendor/systutor-core/src" .venv/bin/python -m pytest plugins/configuracion/tests -q`
    - `npm run typecheck`
    - `grep -q 'configuracion.certificate.manage' plugins/configuracion/plugin.json`
    - `grep -q 'configuracion/facturacion/certificados' plugins/configuracion/frontend/register.tsx`
```

## Structural Constraints

```yaml
structural_constraints:
  primary_rule: one coherent responsibility and one main reason to change
  entrypoints_must_stay_thin: true
  review_threshold_lines: 400
  extraction_threshold_lines: 600
  preferred_new_logic_locations:
    - services/greenter-adapter/src/Certificate
    - plugins/configuracion/backend/certificate_client.py
    - plugins/configuracion/frontend/components/CertificateDialog.tsx
```

## Traceability

- Requirement: User asked for a `Certificados` option inside `Configuración`
  that opens a modal with drag-and-drop `.p12` upload and the Greenter-required
  passwords, reusing the existing Greenter adapter.
- owner: Lucas
- approver: Lucas (human approval given 2026-12-01)
- Commit: pendiente (working tree, sin commit por indicación de la tarea)
- BASE_SHA: `a640655bd1faca52d92d63b3c71e52564121fd2e`
- Migration downgrade proof: ejecutado 0004 → 0003 con `downgrade_plugin(... target_revision="0003")` → salida `0003`; re-upgrade con `npm run plugins:migrate` → `configuracion: installed migration=0004` (posteriormente re-habilitado: `enabled migration=0004`).
- Deployment: local Librefact dev DB + local adapter; no production deployment

## Definition of Done

- [x] Objective satisfied
- [x] Scope respected
- [x] Contract satisfied
- [x] Independent falsable truth exists now
- [x] Invariants preserved
- [ ] Verification passed
- [x] Rollback / compensation is honest
- [x] Composition checks passed when applicable
- [x] No unrelated changes
- [x] Structural constraints respected
- [x] Traceability established
