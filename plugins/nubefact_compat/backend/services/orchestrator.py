"""Nubefact-compatible orchestration over the existing fiscal domain.

Invoices/boletas are SalesOrder + FiscalEmission, notes are
FiscalCreditNote/FiscalDebitNote and annulments are FiscalAnnulment.  There is
no parallel document table.
"""

from __future__ import annotations

import base64
import json
from contextlib import contextmanager

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from plugins.nubefact_compat.backend.models import NubefactExternalIdentity
from plugins.nubefact_compat.backend.services import mapper
from plugins.nubefact_compat.backend.services.contract import (
    ContractError,
    canonical,
    digest,
)
from plugins.nubefact_compat.backend.services.note_bridge import (
    consult_note,
    create_note_from_nubefact,
    note_sunat_type,
    response_from_note,
)
from plugins.nubefact_compat.backend.services.order_bridge import (
    CompatibilityConflict,
    create_order_from_nubefact,
    find_emission_by_identity,
    payload_matches_emission,
    response_base,
    response_from_emission,
)

_ACCEPTED = ("ACCEPTED", "ACCEPTED_WITH_OBSERVATIONS")
_BASE = response_base


@contextmanager
def _identity_lock(db: Session, key: str):
    """Serialize one fiscal identity while the transaction is alive.

    A unique constraint detects the loser of a race only after both callers may
    have opened transport.  Advisory locks close that window on PostgreSQL.
    """
    bind = db.get_bind() if db is not None else None
    postgres = bind is not None and bind.dialect.name == "postgresql"
    if postgres:
        db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:identity))"), {"identity": key})
    yield


def _identity(integration, data: dict, *, kind: str) -> str:
    return ":".join(
        (
            str(integration.tenant_id),
            str(integration.environment),
            kind,
            str(data.get("tipo_de_comprobante")),
            str(data.get("_external_series", data.get("serie"))),
            str(data.get("_external_number", data.get("numero"))),
        )
    )


def _emission_response(data: dict, emission) -> dict:
    return response_from_emission(data, emission)


def _ensure_persisted_emission(db: Session, integration, data: dict, emission):
    from plugins.ventas.facturacion.backend.models import FiscalEmission
    from plugins.ventas.facturacion.backend.services import (
        emission_items,
        emissions,
        sales_mapper,
    )

    persisted = emissions.get_emission(
        db, tenant_id=integration.tenant_id, emission_id=emission.id
    )
    if persisted is not None:
        return persisted

    # A pre-transport failure may have rolled back the emission row while the
    # adapter never opened transport.  Persist an explicit ERROR document so
    # the identity stays replayable instead of silently disappearing.
    try:
        status = emission.status or "ERROR"
        error = emission.sunat_error_message
        payload = emission.request_payload
    except Exception:  # noqa: BLE001 - detached instance after rollback
        status, error, payload = "ERROR", "No se pudo preparar el comprobante", None

    order = create_order_from_nubefact(db, integration, data)
    if not payload:
        payload = json.dumps({
            **sales_mapper.map_order_to_adapter_payload(db, order=order),
            "environment": str(integration.environment).upper(),
        })
    failed = FiscalEmission(
        tenant_id=integration.tenant_id,
        order_id=order.id,
        document_type=order.document_type,
        document_series=order.document_series or "",
        document_number=order.document_number or 0,
        status=status if status in ("ERROR", "UNKNOWN", "PENDING") else "ERROR",
        environment=str(integration.environment).upper(),
        request_payload=payload,
        sunat_error_message=error,
        attempt_count=1,
    )
    db.add(failed)
    db.flush()
    try:
        emission_items.materialize(db, emission=failed)
    except ValueError:
        pass
    return failed


def _emit_document(db: Session, integration, data: dict) -> dict:
    with _identity_lock(db, _identity(integration, data, kind="COM")):
        emission = find_emission_by_identity(db, integration, data)
        if emission is not None:
            if not payload_matches_emission(emission, data):
                raise CompatibilityConflict(
                    "La identidad fiscal ya existe con otro contenido"
                )
            return _emission_response(data, emission)

        order = create_order_from_nubefact(db, integration, data)
        from plugins.ventas.facturacion.backend.services import emissions

        emission = emissions.emit_order(
            db, tenant_id=integration.tenant_id, order_id=order.id
        )
        emission = _ensure_persisted_emission(db, integration, data, emission)
        return _emission_response(data, emission)


def _emit_note(db: Session, integration, data: dict) -> dict:
    with _identity_lock(db, _identity(integration, data, kind="NOTE")):
        note = create_note_from_nubefact(db, integration, data)
        return response_from_note(data, note, data["tipo_de_comprobante"])


def _find_gre_document(db: Session, integration, data: dict):
    from plugins.gre.backend.models import GreDocument

    document_type = "09" if data["tipo_de_comprobante"] == 7 else "31"
    environment = str(getattr(integration, "environment", "") or "").upper()
    return db.scalar(
        select(GreDocument).where(
            GreDocument.tenant_id == integration.tenant_id,
            GreDocument.environment == environment,
            GreDocument.document_type == document_type,
            GreDocument.series == data["serie"],
            GreDocument.number == int(data["numero"]),
        )
    )


def _gre_failure(exc, environment: str) -> ContractError:
    """Translate a GRE domain failure into the Nubefact ``errors`` contract."""
    code = str(getattr(exc, "code", "GRE_ERROR"))
    if code == "GRE_CREDENTIALS_NOT_FOUND":
        detail = (
            f"faltan las credenciales GRE para el entorno {environment}. "
            "Configúralas en Configuración → Facturación → Credenciales GRE "
            "(en BETA corresponden al sandbox de Nubefact)."
        )
    elif code == "CERTIFICATE_NOT_CONFIGURED":
        detail = "primero configura el certificado SUNAT en Configuración."
    elif code in {"CERTIFICATE_EXPIRED", "CERTIFICATE_UNREADABLE"}:
        detail = "el certificado SUNAT no es válido o está vencido."
    else:
        detail = str(exc)
    return ContractError(f"No se pudo emitir la guía: {detail} [{code}]")


def _gre(db: Session, integration, data: dict) -> dict:
    from plugins.gre.backend.errors import GreConflict, GreError
    from plugins.gre.backend.services import documents

    request = mapper.to_gre(data, integration.issuer_ruc, integration.environment)
    requested_number = data["numero"]
    try:
        document = documents.create_document(
            db,
            tenant_id=integration.tenant_id,
            idempotency_key=f"nubefact:gre:{data['tipo_de_comprobante']}:{data['serie']}:{requested_number}",
            request=request,
            emit=False,
        )
        if document.number != requested_number:
            raise CompatibilityConflict(
                "El correlativo GRE no coincide con la serie fiscal configurada"
            )
        document = documents.emit_document(
            db, tenant_id=integration.tenant_id, document_id=document.id
        )
    except GreConflict as exc:
        raise CompatibilityConflict(str(exc)) from exc
    except GreError as exc:
        raise _gre_failure(exc, str(integration.environment)) from exc
    response = _BASE(data, status=document.tax_status)
    response.update(
        {
            "sunat_description": (
                "Guía enviada; consulte el estado posteriormente"
                if document.ticket
                else (
                    "Estado GRE desconocido; consultar sin reenviar"
                    if document.tax_status == "UNKNOWN"
                    else "Guía pendiente de envío a SUNAT"
                )
            ),
            "sunat_ticket_numero": document.ticket or "",
            "sunat_responsecode": document.cdr_code,
        }
    )
    return response


def _consult_gre(db: Session, integration, data: dict) -> dict:
    from plugins.gre.backend.services import artifacts, documents

    document = _find_gre_document(db, integration, data)
    if document is None:
        raise LookupError("Guía no encontrada")
    if document.ticket and document.tax_status not in documents.FINAL_TAX_STATES:
        try:
            document = documents.reconcile_document(
                db, tenant_id=integration.tenant_id, document_id=document.id
            )
        except Exception:  # noqa: BLE001 - consultation never re-sends
            pass  # keep the last known PENDING/UNKNOWN state
    response = _BASE(data, status=document.tax_status)
    observations = None
    if document.cdr_observations_json:
        try:
            items = json.loads(document.cdr_observations_json).get("observations") or []
            observations = "\n".join(str(item) for item in items) or None
        except (TypeError, ValueError):
            observations = None
    xml_zip = artifacts.read(document, "zip")
    cdr_zip = artifacts.read(document, "cdr")
    response.update(
        {
            "sunat_description": document.cdr_description or response["sunat_description"],
            "sunat_note": observations,
            "sunat_responsecode": (
                document.cdr_code
                if document.tax_status in documents.FINAL_TAX_STATES
                else None
            ),
            "sunat_soap_error": "",
            "sunat_ticket_numero": document.ticket or "",
            "xml_zip_base64": base64.b64encode(xml_zip[2]).decode("ascii") if xml_zip else None,
            "cdr_zip_base64": base64.b64encode(cdr_zip[2]).decode("ascii") if cdr_zip else None,
            "pdf_zip_base64": None,
        }
    )
    return response


def _consult_document(db: Session, integration, data: dict) -> dict:
    emission = find_emission_by_identity(db, integration, data)
    if emission is None:
        raise LookupError("Comprobante no encontrado")
    if emission.status == "UNKNOWN":
        from plugins.ventas.facturacion.backend.services import emissions

        try:
            emission = emissions.reconcile_emission(
                db, tenant_id=integration.tenant_id, emission_id=emission.id
            )
        except Exception:  # noqa: BLE001 - consultation never re-sends
            pass
    return _emission_response(data, emission)


def _annulment_response(data: dict, item) -> dict:
    status = item.tax_status
    response = _BASE(data, status=status)
    descriptions = {
        "PENDING": "Anulación pendiente de respuesta de SUNAT",
        "UNKNOWN": "Estado de anulación desconocido; consultar sin reenviar",
    }
    response.update(
        {
            "sunat_ticket_numero": item.ticket or "",
            "sunat_description": item.cdr_description
            or descriptions.get(status, response["sunat_description"]),
            "sunat_responsecode": item.cdr_code if status != "UNKNOWN" else None,
            "cdr_zip_base64": item.cdr_zip_base64,
            "anulado": status in _ACCEPTED,
        }
    )
    return response


def _annul(db: Session, integration, data: dict) -> dict:
    from plugins.fiscal_annulments.backend.errors import AnnulmentConflict
    from plugins.fiscal_annulments.backend.services import annulments

    if data.get("tipo_de_comprobante") in (7, 8):
        raise CompatibilityConflict("La anulación de GRE no está disponible por API")
    emission = find_emission_by_identity(db, integration, data)
    if emission is None:
        raise LookupError("Comprobante no encontrado")
    reason = str(data.get("motivo") or data.get("observaciones") or "ANULACION")
    reason_code = str(data.get("codigo_de_motivo") or "01")
    try:
        item = annulments.create(
            db,
            tenant_id=integration.tenant_id,
            idempotency_key=(
                f"nubefact:annulment:{note_sunat_type(data)}:"
                f"{data['serie']}:{int(data['numero'])}"
            ),
            original_document_id=emission.id,
            reason=reason,
            reason_code=reason_code,
        )
        item = annulments.transmit(db, item)
    except AnnulmentConflict as exc:
        raise CompatibilityConflict(str(exc)) from exc
    response = _annulment_response(data, item)
    return response


def _consult_annulment(db: Session, integration, data: dict) -> dict:
    from plugins.fiscal_annulments.backend.services import annulments

    emission = find_emission_by_identity(db, integration, data)
    if emission is None:
        raise LookupError("Comprobante no encontrado")
    item = annulments.get_by_original(
        db, tenant_id=integration.tenant_id, original_document_id=emission.id
    )
    if item is None:
        raise LookupError("Anulación no encontrada")
    if item.ticket and item.tax_status not in _ACCEPTED + ("REJECTED",):
        try:
            item = annulments.reconcile(
                db, tenant_id=integration.tenant_id, annulment_id=item.id
            )
        except Exception:  # noqa: BLE001 - never resend
            pass
    return _annulment_response(data, item)


def _execute_core(db: Session, integration, data: dict) -> dict:
    operation = data["operacion"]
    if operation == "generar_comprobante":
        if data["tipo_de_comprobante"] in (1, 2):
            return _emit_document(db, integration, data)
        return _emit_note(db, integration, data)
    if operation == "consultar_comprobante":
        if data["tipo_de_comprobante"] in (1, 2):
            return _consult_document(db, integration, data)
        note = consult_note(db, integration, data)
        return response_from_note(data, note, data["tipo_de_comprobante"])
    if operation == "generar_anulacion":
        return _annul(db, integration, data)
    if operation == "consultar_anulacion":
        return _consult_annulment(db, integration, data)
    if operation == "generar_guia":
        return _gre(db, integration, data)
    if operation == "consultar_guia":
        return _consult_gre(db, integration, data)
    raise ContractError("operacion no soportada")


def _legacy_hash(data: dict) -> str:
    comparable = {
        key: value for key, value in data.items()
        if not key.startswith("_") and key != "dry_run"
    }
    comparable["serie"] = data.get("_external_series", data.get("serie"))
    comparable["numero"] = data.get("_external_number", data.get("numero"))
    return digest(comparable)


def _external_identity(db: Session, integration, data: dict):
    return db.scalar(
        select(NubefactExternalIdentity).where(
            NubefactExternalIdentity.integration_id == integration.id,
            NubefactExternalIdentity.environment == str(integration.environment).upper(),
            NubefactExternalIdentity.document_type == str(data["tipo_de_comprobante"]),
            NubefactExternalIdentity.external_series == data["_external_series"],
            NubefactExternalIdentity.external_number == int(data["_external_number"]),
        )
    )


def _canonical_identity_taken(db: Session, integration, data: dict) -> bool:
    kind = data["tipo_de_comprobante"]
    if kind in (1, 2):
        return find_emission_by_identity(db, integration, data) is not None
    if kind in (3, 4):
        from plugins.nubefact_compat.backend.services.note_bridge import (
            find_note_by_identity,
        )
        return find_note_by_identity(db, integration, data) is not None
    if kind in (7, 8):
        return _find_gre_document(db, integration, data) is not None
    return False


def _allocate_number_if_taken(db: Session, integration, data: dict) -> None:
    """Avoid collisions when two external series share one canonical default."""
    if not _canonical_identity_taken(db, integration, data):
        return
    from plugins.configuracion.backend.models import ConfigDocumentSeries
    from plugins.nubefact_compat.backend.services.series import document_type

    dtype = document_type(data["tipo_de_comprobante"])
    if dtype in ("09", "31"):
        from plugins.gre.backend.models import GreSeries
        row = db.scalar(select(GreSeries).where(
            GreSeries.tenant_id == integration.tenant_id,
            GreSeries.issuer_ruc == integration.issuer_ruc,
            GreSeries.environment == str(integration.environment).upper(),
            GreSeries.document_type == dtype,
            GreSeries.series == data["serie"],
        ).with_for_update())
    else:
        row = db.scalar(select(ConfigDocumentSeries).where(
            ConfigDocumentSeries.tenant_id == integration.tenant_id,
            ConfigDocumentSeries.document_type == dtype,
            ConfigDocumentSeries.series == data["serie"],
        ).with_for_update())
    if row is None:
        raise CompatibilityConflict("La serie canónica resuelta dejó de estar configurada")
    candidate = max(int(row.next_number or 1), 1)
    data["numero"] = candidate
    while _canonical_identity_taken(db, integration, data):
        candidate += 1
        data["numero"] = candidate


def _dry_run(db: Session, integration, data: dict) -> dict:
    kind = data["tipo_de_comprobante"]
    if data["operacion"] in ("generar_comprobante", "generar_guia"):
        if kind in (1, 2, 3, 4):
            mapper.to_adapter(data, integration.issuer_ruc)
        elif kind in (7, 8):
            mapper.to_gre(data, integration.issuer_ruc, integration.environment)
    response = response_base(data)
    response.update({"dry_run": True, "sunat_description": "Validación dry-run completada; no se emitió el documento"})
    return response


def _execute_legacy_locked(db: Session, integration, data: dict) -> dict:
    identity = _external_identity(db, integration, data)
    generating = data["operacion"] in ("generar_comprobante", "generar_guia")
    request_hash = _legacy_hash(data)
    if identity is not None:
        data["serie"] = identity.canonical_series
        data["numero"] = identity.canonical_number
        if generating:
            if identity.payload_hash != request_hash:
                raise CompatibilityConflict("La identidad externa ya existe con otro contenido")
            try:
                stored = json.loads(identity.response_json)
            except (TypeError, ValueError):
                stored = None
            if isinstance(stored, dict) and stored:
                return stored
    if data.get("dry_run"):
        return _dry_run(db, integration, data)
    if generating and identity is None:
        _allocate_number_if_taken(db, integration, data)
    result = _execute_core(db, integration, data)
    if generating and identity is None:
        db.add(NubefactExternalIdentity(
            integration_id=integration.id,
            environment=str(integration.environment).upper(),
            document_type=str(data["tipo_de_comprobante"]),
            external_series=data["_external_series"],
            external_number=int(data["_external_number"]),
            canonical_series=data["serie"],
            canonical_number=int(data["numero"]),
            payload_hash=request_hash,
            response_json=json.dumps(result, ensure_ascii=False),
        ))
    return result


def _execute_legacy(db: Session, integration, data: dict) -> dict:
    from plugins.nubefact_compat.backend.services import series

    try:
        data["serie"] = series.resolve(
            db, integration, kind=data["tipo_de_comprobante"],
            external_series=data["_external_series"],
        )
    except series.SeriesConfigurationError as exc:
        raise CompatibilityConflict(str(exc)) from exc
    external_lock = _identity(integration, data, kind="LEGACY")
    canonical_lock = ":".join((
        str(integration.tenant_id), str(integration.environment), "CANONICAL",
        str(data["tipo_de_comprobante"]), str(data["serie"]), str(data["_external_number"]),
    ))
    with _identity_lock(db, external_lock), _identity_lock(db, canonical_lock):
        return _execute_legacy_locked(db, integration, data)


def execute(db: Session, integration, data: dict) -> dict:
    if getattr(integration, "compat_mode", "strict") == "legacy_permissive":
        return _execute_legacy(db, integration, data)
    return _execute_core(db, integration, data)


# Kept as a module attribute for callers that used the former private helper.
_base = response_base
