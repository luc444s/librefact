#!/usr/bin/env python3
"""Live SUNAT beta preparation + absolute chaos for notes 07 and 08.

The harness is deliberately honest about what it proves:

1. Live phase: two new invoices are created and emitted to SUNAT beta (one for
   the credit note and one for the debit note). Each invoice and each note must
   be accepted with CDR code 0, and their XML/CDR artifacts are downloaded and
   hashed from the API. No pre-existing accepted document is reused.
2. Chaos phase: only after both notes are really accepted, the worker runs
   against an isolated PostgreSQL database and a local boundary that simulates
   API slowness, lost responses and a total outage. Recovery is allowed only by
   consultation; re-emission is never performed.
3. The final job is COMPLETED only if the restored consultation returns CDR
   code 0. Rejected, unknown or non-zero CDR is a FAIL, not a completed job.

Run ``python scripts/test-notes-sunat-chaos.py --prepare-live`` with the live
environment configured, or pass explicit ``--credit-note-id``/``--debit-note-id``
for an already prepared pair.
"""

from __future__ import annotations

import argparse
import base64
import copy
import hashlib
import importlib.util
import json
import os
import queue
import signal
import socket
import subprocess
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx
import psycopg

ROOT = Path(__file__).resolve().parents[1]
GENERIC_PATH = ROOT / "scripts" / "test-sunat-worker-chaos.py"
ACCEPTED_TAX_STATUSES = ("ACCEPTED", "ACCEPTED_WITH_OBSERVATIONS")
NOTE_TABLE = {"07": "fiscal_credit_notes", "08": "fiscal_debit_notes"}
NOTE_BASE = {
    "07": "/api/v1/plugins/ventas/fiscal/notes",
    "08": "/api/v1/plugins/ventas/fiscal/debit-notes",
}
NOTE_JOB = {
    "07": ("CREDIT_NOTE_RECONCILIATION", "CREDIT_NOTE"),
    "08": ("DEBIT_NOTE_RECONCILIATION", "DEBIT_NOTE"),
}
CREATE_NOTE_PATH = {
    "07": "/api/v1/plugins/ventas/fiscal/credit-notes",
    "08": "/api/v1/plugins/ventas/fiscal/debit-notes",
}
MODE_BETA = "BETA"
MODE_CONTROLLED = "CONTROLLED"
MODE_PRODUCTION = "PRODUCTION"
MODES = (MODE_BETA, MODE_CONTROLLED, MODE_PRODUCTION)
CONTROLLED_ACCEPTED = {
    "success": True,
    "status": "accepted",
    "cdr_code": "0",
    "cdr_notes": [],
}


def load_generic():
    spec = importlib.util.spec_from_file_location("librefact_worker_chaos", GENERIC_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot load worker chaos helpers")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


CHAOS = load_generic()


def normalize_database_url(url: str) -> str:
    return url.replace("postgresql+psycopg://", "postgresql://", 1)


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _artifact_path(note: dict, kind: str) -> Path:
    return ROOT / str(note[f"{kind}_path"])


def fetch_note(source_url: str, note_type: str, note_id: str) -> dict:
    table = NOTE_TABLE[note_type]
    with psycopg.connect(normalize_database_url(source_url)) as connection:
        row = connection.execute(
            f"""
            SELECT id, tenant_id, issuer_ruc, environment, series, number,
                   snapshot_json, xml_path, xml_hash, cdr_path, cdr_hash,
                   tax_status, cdr_code, response_json
            FROM {table}
            WHERE id = %s
            """,
            (note_id,),
        ).fetchone()
    if row is None:
        raise RuntimeError(f"note {note_type} not found: {note_id}")
    note = {
        "id": row[0],
        "tenant_id": row[1],
        "issuer_ruc": row[2],
        "environment": row[3],
        "series": row[4],
        "number": row[5],
        "snapshot": json.loads(row[6]),
        "xml_path": row[7],
        "xml_hash": row[8],
        "cdr_path": row[9],
        "cdr_hash": row[10],
        "tax_status": row[11],
        "cdr_code": row[12],
        "response": json.loads(row[13]) if row[13] else {},
        "document_type": note_type,
    }
    if note["environment"] != "BETA":
        raise RuntimeError(f"note {note_id} is not BETA: {note['environment']}")
    if note["tax_status"] not in ACCEPTED_TAX_STATUSES:
        raise RuntimeError(f"note {note_id} is not accepted: {note['tax_status']}")
    if str(note["cdr_code"] or "") != "0":
        raise RuntimeError(f"note {note_id} has no CDR 0: {note['cdr_code']!r}")
    for kind in ("xml", "cdr"):
        if not note[f"{kind}_path"]:
            raise RuntimeError(f"note {note_id} has no {kind} artifact")
        path = _artifact_path(note, kind)
        if not path.is_file():
            raise RuntimeError(f"missing {kind} artifact: {path}")
        digest = _sha256(path.read_bytes())
        if digest != note[f"{kind}_hash"]:
            raise RuntimeError(f"{kind} hash mismatch before chaos for note {note_id}")
    return note


def note_identity_stats(source_url: str, note: dict) -> dict:
    table = NOTE_TABLE[note["document_type"]]
    with psycopg.connect(normalize_database_url(source_url)) as connection:
        count, max_number = connection.execute(
            f"""
            SELECT count(*), COALESCE(MAX(number), 0)
            FROM {table}
            WHERE tenant_id = %s AND environment = 'BETA' AND series = %s
            """,
            (note["tenant_id"], note["series"]),
        ).fetchone()
    return {"count": int(count), "max_number": int(max_number)}


class State:
    def __init__(
        self,
        note: dict,
        delays: list[float],
        adapter_url: str,
        *,
        mode: str,
    ) -> None:
        self.note = note
        self.delays = delays
        self.adapter_url = adapter_url.rstrip("/")
        self.mode = mode
        self.calls = 0
        self.cut = False
        self.restored = False
        self.events: list[dict] = []

    def record(self, **event) -> None:
        self.events.append({"at": time.time(), **event})

    def consult(self) -> dict:
        if self.mode == MODE_CONTROLLED:
            # Controlled mode deliberately does not claim a live SUNAT
            # consultation. It replays the CDR evidence already accepted during
            # emission to exercise the worker recovery path.
            return dict(CONTROLLED_ACCEPTED)
        response = httpx.post(
            self.adapter_url + "/documents/status",
            json=self.note["snapshot"],
            timeout=120,
        )
        response.raise_for_status()
        return response.json()


def handler_factory(state: State):
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            if self.path.endswith("/internal/fiscal-jobs/sweep"):
                self.reply(200, {"enqueued": 0}); return
            if not self.path.endswith("/execute"):
                self.reply(404, {"detail": "not found"}); return
            state.calls += 1
            call = state.calls
            if not state.restored:
                if call <= len(state.delays):
                    delay = state.delays[call - 1]
                    state.record(event="api_slowness_started", attempt=call, delay_seconds=delay)
                    time.sleep(delay)
                    try:
                        result = state.consult()
                    except Exception as exc:  # noqa: BLE001 - boundary must survive chaos
                        state.record(event="consult_failed_during_slowness", attempt=call, error=repr(exc))
                        result = {}
                    state.record(
                        event="sunat_beta_note_consulted_response_lost", attempt=call,
                        document_type=state.note["document_type"],
                        identity=f"{state.note['series']}-{state.note['number']}",
                        cdr_code=result.get("cdr_code"), status=result.get("status"),
                    )
                    self.reply(503, {"detail": f"SUNAT beta delayed {delay:g}s; response lost"})
                    if call == len(state.delays):
                        state.cut = True
                        state.record(event="absolute_outage_started")
                    return
                # Every call after the slow window is a total outage, even if a
                # previous slow handler is still sleeping.
                state.cut = True
                state.record(event="absolute_outage_connection_reset", attempt=call)
                try:
                    self.connection.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
                finally:
                    self.connection.close()
                return
            try:
                result = state.consult()
            except Exception as exc:  # noqa: BLE001
                state.record(event="consult_failed_after_restore", error=repr(exc))
                self.reply(503, {"detail": "status consultation unavailable"}); return
            code = str(result.get("cdr_code") or "")
            status = result.get("status")
            errors = result.get("errors") or []
            accepted = code == "0"
            if accepted:
                outcome = "completed"
            elif state.mode == MODE_BETA:
                # Beta has no consultation service. The honest outcome is
                # uncertainty, which must exhaust retries into MANUAL_REVIEW.
                outcome = "retry"
            else:
                outcome = "manual_review"
            job_id = self.path.split("/internal/fiscal-jobs/", 1)[1].split("/", 1)[0]
            state.record(
                event="sunat_beta_access_restored_note_consulted",
                cdr_code=code, status=status, outcome=outcome, errors=errors,
                identity=f"{state.note['series']}-{state.note['number']}",
            )
            self.reply(200, {"job_id": job_id, "outcome": outcome,
                             "reason_code": f"SUNAT_CDR_{code or 'UNKNOWN'}",
                             "retry_after_seconds": None if accepted else 2})

        def reply(self, status: int, payload: dict) -> None:
            body = json.dumps(payload).encode(); self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body))); self.end_headers()
            try: self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError): pass

        def log_message(self, _format: str, *_args) -> None: return
    return Handler


def insert_job(database_url: str, note: dict) -> str:
    job_id = str(uuid.uuid4())
    kind, entity = NOTE_JOB[note["document_type"]]
    payload = {"note_id": note["id"], "expected_tax_status": "UNKNOWN",
               "expected_payload_hash": note["xml_hash"]}
    with psycopg.connect(database_url) as connection:
        connection.execute(
            """INSERT INTO fiscal_jobs
            (id,tenant_id,environment,issuer_ruc,job_type,entity_type,entity_id,
             deduplication_key,payload_json,status,priority,max_attempts,correlation_id)
            VALUES (%s,%s,'BETA',%s,%s,%s,%s,%s,%s::jsonb,'PENDING',50,5,%s)""",
            (job_id,note["tenant_id"],note["issuer_ruc"],kind,entity,note["id"],
             f"note-chaos:{note['id']}",json.dumps(payload),str(uuid.uuid4())),
        )
    return job_id


def requeue(database_url: str, job_id: str) -> None:
    with psycopg.connect(database_url) as connection:
        connection.execute(
            """UPDATE fiscal_jobs SET status='PENDING',attempt_count=0,max_attempts=3,
            available_at=now(),locked_by=NULL,locked_at=NULL,locked_until=NULL,
            completed_at=NULL,last_error_code=NULL,last_error_message=NULL,updated_at=now()
            WHERE id=%s AND status='MANUAL_REVIEW'""", (job_id,)
        )


def verify_artifacts(note: dict) -> None:
    for kind in ("xml", "cdr"):
        if _sha256(_artifact_path(note, kind).read_bytes()) != note[f"{kind}_hash"]:
            raise AssertionError(f"{kind} changed during chaos for note {note['id']}")


# --------------------------------------------------------------------------
# Live SUNAT beta preparation
# --------------------------------------------------------------------------


def live_client(args) -> httpx.Client:
    if not args.api_url or not args.api_token:
        raise RuntimeError("live preparation requires --api-url and --api-token "
                           "(or LIBREFACT_API_URL / LIBREFACT_API_TOKEN)")
    return httpx.Client(
        base_url=args.api_url.rstrip("/"),
        headers={"Authorization": f"Bearer {args.api_token}"},
        timeout=args.live_http_timeout,
    )


def download_and_verify(client: httpx.Client, path: str, expected_hash: str | None, label: str) -> str:
    response = client.get(path)
    response.raise_for_status()
    raw = base64.b64decode(response.json()["content_base64"])
    digest = _sha256(raw)
    if expected_hash and digest != expected_hash:
        raise AssertionError(f"{label} hash mismatch: {digest} != {expected_hash}")
    return digest


def wait_invoice_accepted(client: httpx.Client, emission: dict, timeout: float) -> dict:
    deadline = time.monotonic() + timeout
    current = emission
    while True:
        status = current.get("status")
        code = str(current.get("cdr_response_code") or current.get("sunat_code") or "")
        if status in ACCEPTED_TAX_STATUSES and code == "0":
            return current
        if status in ("REJECTED", "ERROR"):
            raise AssertionError(f"invoice rejected: status={status} code={code} "
                                 f"description={current.get('sunat_description')}")
        if time.monotonic() > deadline:
            raise TimeoutError(f"invoice {current.get('id')} not accepted: status={status} code={code}")
        time.sleep(2)
        response = client.get(f"/api/v1/plugins/ventas/emissions/{current['id']}")
        response.raise_for_status()
        current = response.json()


def create_and_emit_invoice(client: httpx.Client, args, tag: str) -> dict:
    if not args.order_create_path:
        raise RuntimeError("live preparation requires --order-create-path "
                           "(or LIBREFACT_LIVE_ORDER_CREATE_PATH)")
    if not os.environ.get("LIBREFACT_LIVE_ORDER_PAYLOAD_JSON"):
        raise RuntimeError("live preparation requires LIBREFACT_LIVE_ORDER_PAYLOAD_JSON")
    unique = uuid.uuid4().hex
    payload = copy.deepcopy(json.loads(os.environ["LIBREFACT_LIVE_ORDER_PAYLOAD_JSON"]))
    payload["notes"] = f"live-{tag}-{unique}"
    if payload.get("items"):
        payload["items"][0]["description"] = f"Prueba SUNAT {tag} {unique}"
        if "product_code" in payload["items"][0]:
            payload["items"][0]["product_code"] = f"LIVE-{tag.upper()}-{unique[:10]}"

    response = client.post(args.order_create_path, json=payload)
    response.raise_for_status()
    order = response.json()
    order_id = order["id"]

    confirm = client.post(f"/api/v1/plugins/ventas/orders/{order_id}/confirm")
    if confirm.is_error and order.get("status") not in ("CONFIRMED", "DISPATCHED"):
        confirm.raise_for_status()

    response = client.post(
        f"/api/v1/plugins/ventas/orders/{order_id}/emit-sunat",
        json={"series": args.invoice_series} if args.invoice_series else {},
    )
    response.raise_for_status()
    emission = wait_invoice_accepted(client, response.json(), args.live_timeout)
    identity = f"{emission['document_series']}-{emission['document_number']}"
    if not emission.get("xml_signed_hash") or not emission.get("cdr_zip_hash"):
        raise AssertionError(f"invoice {identity} is accepted but lacks XML/CDR hashes")
    xml_hash = download_and_verify(
        client, f"/api/v1/plugins/ventas/emissions/{emission['id']}/xml",
        emission.get("xml_signed_hash"), f"invoice {identity} XML",
    )
    cdr_hash = download_and_verify(
        client, f"/api/v1/plugins/ventas/emissions/{emission['id']}/zip",
        emission.get("cdr_zip_hash"), f"invoice {identity} CDR",
    )
    return {
        "id": emission["id"], "order_id": order_id, "identity": identity,
        "document_series": emission["document_series"],
        "document_number": emission["document_number"],
        "status": emission["status"],
        "cdr_code": str(emission.get("cdr_response_code") or emission.get("sunat_code") or ""),
        "xml_hash": xml_hash, "cdr_hash": cdr_hash,
    }


def wait_note_accepted(client: httpx.Client, note_type: str, note: dict, timeout: float) -> dict:
    base = NOTE_BASE[note_type]
    deadline = time.monotonic() + timeout
    current = note
    while True:
        tax_status = current.get("tax_status")
        code = str(current.get("cdr_code") or "")
        if tax_status in ACCEPTED_TAX_STATUSES and code == "0":
            return current
        if tax_status == "REJECTED":
            raise AssertionError(f"note {note_type} rejected: cdr={code} response={current.get('response_json')}")
        if time.monotonic() > deadline:
            raise TimeoutError(f"note {note_type} {current.get('id')} not accepted: "
                               f"tax_status={tax_status} cdr={code}")
        if tax_status == "UNKNOWN":
            reconciled = client.post(f"{base}/{current['id']}/reconcile")
            if reconciled.is_success:
                current = reconciled.json()
            else:
                repaired = client.post(f"{base}/{current['id']}/repair-artifacts")
                if repaired.is_success:
                    current = repaired.json()
        time.sleep(2)
        response = client.get(f"{base}/{current['id']}")
        response.raise_for_status()
        current = response.json()


def verify_note_artifacts(client: httpx.Client, note_type: str, note: dict) -> dict:
    base = NOTE_BASE[note_type]
    hashes = {}
    for kind in ("xml", "pdf", "cdr"):
        expected = note.get(f"{kind}_hash")
        if not expected:
            raise AssertionError(f"note {note['id']} has no {kind} hash")
        response = client.get(f"{base}/{note['id']}/artifacts/{kind}")
        response.raise_for_status()
        raw = base64.b64decode(response.json()["content_base64"])
        digest = _sha256(raw)
        if digest != expected:
            raise AssertionError(f"note {note['id']} {kind} hash mismatch: {digest} != {expected}")
        hashes[kind] = digest
    return hashes


def create_live_note(client: httpx.Client, args, note_type: str, invoice: dict) -> dict:
    headers = {"Idempotency-Key": f"live-{note_type}-{invoice['id']}-{uuid.uuid4().hex}"}
    if note_type == "07":
        payload = {
            "affected_document_id": invoice["id"],
            "series": args.credit_series,
            "reason_code": "01",
            "reason": "ANULACION DE LA OPERACION",
        }
    else:
        payload = {
            "affected_document_id": invoice["id"],
            "series": args.debit_series,
            "reason_code": "02",
            "reason": "AUMENTO EN EL VALOR",
            "amount": args.debit_amount,
        }
    response = client.post(CREATE_NOTE_PATH[note_type], headers=headers, json=payload)
    response.raise_for_status()
    note = wait_note_accepted(client, note_type, response.json(), args.live_timeout)
    hashes = verify_note_artifacts(client, note_type, note)
    affected_id = note.get("affected_document_id") or note.get("affected_emission_id")
    if affected_id != invoice["id"]:
        raise AssertionError(f"note {note['id']} references {affected_id}, expected {invoice['id']}")
    return {
        "id": note["id"],
        "identity": f"{note['series']}-{note['number']}",
        "affected_identity": invoice["identity"],
        "affected_document_id": invoice["id"],
        "tax_status": note["tax_status"],
        "cdr_code": str(note["cdr_code"]),
        "xml_hash": hashes["xml"],
        "pdf_hash": hashes["pdf"],
        "cdr_hash": hashes["cdr"],
    }


def prepare_live(args, types: list[str]) -> dict:
    invoices: dict[str, dict] = {}
    notes: dict[str, dict] = {}
    with live_client(args) as client:
        if "07" in types:
            invoices["07"] = create_and_emit_invoice(client, args, "credit")
            notes["07"] = create_live_note(client, args, "07", invoices["07"])
        if "08" in types:
            invoices["08"] = create_and_emit_invoice(client, args, "debit")
            notes["08"] = create_live_note(client, args, "08", invoices["08"])
    return {
        "invoices": invoices,
        "notes": notes,
        "note_ids": {note_type: note["id"] for note_type, note in notes.items()},
    }


# --------------------------------------------------------------------------
# Absolute chaos per accepted note
# --------------------------------------------------------------------------


def preflight_consult(args, note: dict) -> dict:
    """Validate the selected status source before spending a chaos cycle.

    BETA must return UNKNOWN (SUNAT has no beta consultation service).
    CONTROLLED replays persisted acceptance evidence, explicitly simulated.
    PRODUCTION must return a real CDR 0 from the production consult service.
    """
    try:
        result = State(note, [], args.adapter_url, mode=args.mode).consult()
    except Exception as exc:
        raise RuntimeError(f"status consultation failed before chaos: {exc!r}") from exc
    status = str(result.get("status") or "").lower()
    code = str(result.get("cdr_code") or "")
    if args.mode == MODE_BETA:
        if status == "rejected" or code not in ("", "0"):
            raise RuntimeError(
                f"BETA consultation for {note['series']}-{note['number']} was classified as a "
                f"fiscal rejection (status={status!r}, cdr_code={code!r}); technical errors must "
                "remain UNKNOWN."
            )
        return result
    if code != "0":
        raise RuntimeError(
            f"status consultation for {note['series']}-{note['number']} did not return CDR 0 "
            f"(status={status!r}, cdr_code={code!r}, errors={result.get('errors')!r})."
        )
    return result


def run_one(args, note_type: str, note_id: str) -> dict:
    note = fetch_note(args.source_database_url, note_type, note_id)
    if not args.skip_consult_preflight:
        preflight_consult(args, note)
    stats_before = note_identity_stats(args.source_database_url, note)
    database = "librefact_note_chaos_" + uuid.uuid4().hex[:10]
    database_url = ""; worker = None; server = None
    logs: queue.Queue[str] = queue.Queue(); captured: list[str] = []
    state = State(note, args.delays, args.adapter_url, mode=args.mode); started = time.monotonic()
    try:
        database_url = CHAOS.create_database(args.admin_database_url, database)
        job_id = insert_job(database_url, note); port = CHAOS.free_port(); health = CHAOS.free_port()
        server = ThreadingHTTPServer(("127.0.0.1", port), handler_factory(state))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        env = {**os.environ, "LIBREFACT_DATABASE_URL":database_url,
               "LIBREFACT_FISCAL_API_URL":f"http://127.0.0.1:{port}",
               "LIBREFACT_FISCAL_WORKER_TOKEN":"note-chaos-token",
               "LIBREFACT_FISCAL_WORKER_INSTANCE":f"note-{note_type}-chaos-worker",
               "LIBREFACT_FISCAL_WORKER_CONCURRENCY":"1",
               "LIBREFACT_FISCAL_WORKER_IDENTITY_CONCURRENCY":"1",
               "LIBREFACT_FISCAL_WORKER_BATCH_SIZE":"1",
               "LIBREFACT_FISCAL_WORKER_LEASE_SECONDS":"90",
               "LIBREFACT_FISCAL_WORKER_HEARTBEAT_SECONDS":"10",
               "LIBREFACT_FISCAL_WORKER_POLL_INTERVAL_MS":"100",
               "LIBREFACT_FISCAL_WORKER_REAPER_INTERVAL_SECONDS":"5",
               "LIBREFACT_FISCAL_WORKER_SWEEPER_INTERVAL_SECONDS":"3600",
               "LIBREFACT_FISCAL_WORKER_MAX_BACKOFF_SECONDS":"5",
               "LIBREFACT_FISCAL_WORKER_HTTP_TIMEOUT_SECONDS":"75",
               "LIBREFACT_FISCAL_WORKER_POOL_SIZE":"6",
               "LIBREFACT_FISCAL_WORKER_HEALTH_BIND":f"127.0.0.1:{health}",
               "RUST_LOG":"sunat_worker=info"}
        worker = subprocess.Popen([str(CHAOS.BINARY)],cwd=ROOT,env=env,stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT,text=True,bufsize=1)
        threading.Thread(target=CHAOS.stream_reader,args=(worker,logs),daemon=True).start()
        manual = False; requeued = False; final = None
        while time.monotonic()-started < args.timeout:
            while not logs.empty(): captured.append(logs.get_nowait())
            final = CHAOS.job_snapshot(database_url,job_id)
            if final["status"] == "MANUAL_REVIEW" and not manual:
                manual=True; state.record(event="manual_review_reached"); state.restored=True
                requeue(database_url,job_id); requeued=True
            elif manual and final["status"] == "COMPLETED" or requeued and final["status"] == "MANUAL_REVIEW": break
            if worker.poll() is not None: raise RuntimeError(f"worker exited {worker.returncode}")
            time.sleep(.25)
        else: raise TimeoutError(f"note {note_type} chaos timed out")
        if not manual:
            raise AssertionError("worker never reached MANUAL_REVIEW under absolute chaos")
        if not state.restored:
            raise AssertionError("chaos never restored access for reconciliation")
        worker.send_signal(signal.SIGTERM); worker.wait(timeout=15); time.sleep(.2)
        while not logs.empty(): captured.append(logs.get_nowait())
        verify_artifacts(note)
        stats_after = note_identity_stats(args.source_database_url, note)
        if stats_after != stats_before:
            raise AssertionError(f"note identity changed during chaos: {stats_before} -> {stats_after}")
        restored = [event for event in state.events
                    if event.get("event") == "sunat_beta_access_restored_note_consulted"]
        if args.mode == MODE_BETA:
            if final["status"] != "MANUAL_REVIEW":
                raise AssertionError(f"BETA uncertain recovery must end in MANUAL_REVIEW: {final}")
            if final.get("last_error_code") != "SUNAT_CDR_UNKNOWN":
                raise AssertionError(f"BETA recovery did not record SUNAT_CDR_UNKNOWN: {final}")
            if not restored:
                raise AssertionError("BETA chaos never consulted after restoring access")
            if any(str(event.get("status") or "").lower() == "rejected" for event in restored):
                raise AssertionError(f"BETA technical consultation was misclassified as rejected: {restored}")
            if any(str(event.get("cdr_code") or "") == "0" for event in restored):
                raise AssertionError(f"BETA cannot prove CDR 0 through consultation: {restored}")
            proof = "live_emission_cdr + no_reemission + safe_manual_review"
        else:
            if final["status"] != "COMPLETED":
                raise AssertionError(f"final job is not COMPLETED: {final}")
            if final.get("last_error_code") != "SUNAT_CDR_0":
                raise AssertionError(f"final job did not complete with CDR 0: {final}")
            if not restored or any(str(event.get("cdr_code")) != "0" for event in restored):
                raise AssertionError(f"restored consultation was not CDR 0: {restored}")
            proof = (
                "worker_recovery_with_persisted_cdr (controlled, not live consultation)"
                if args.mode == MODE_CONTROLLED
                else "live_emission_cdr + live_consultation_cdr + no_reemission"
            )
        return {"result":"PASS","mode":args.mode,"proves":proof,"document_type":note_type,
                "identity":f"{note['series']}-{note['number']}","same_job_id":job_id,
                "xml_hash":note["xml_hash"],"cdr_hash":note["cdr_hash"],
                "source_count_before":stats_before["count"],
                "source_count_after":stats_after["count"],
                "manual_review_seen":manual,"access_restored":state.restored,
                "final_job":final,"events":state.events,
                "elapsed_seconds":round(time.monotonic()-started,3),"rust_logs":captured}
    finally:
        if worker is not None and worker.poll() is None: worker.terminate(); worker.wait(timeout=10)
        if server is not None: server.shutdown(); server.server_close()
        if database_url: CHAOS.drop_database(args.admin_database_url,database)


def parse_args():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--type",choices=["07","08","both"],default="both")
    parser.add_argument("--mode",choices=MODES,default=MODE_BETA,
                        help="BETA: real beta emission + honest unknown recovery; "
                             "CONTROLLED: persisted-CDR recovery; "
                             "PRODUCTION: real production emission and consultation")
    parser.add_argument("--confirm-production",action="store_true",
                        help="required with --mode PRODUCTION; also needs LIBREFACT_ALLOW_PRODUCTION=1")
    parser.add_argument("--prepare-live",action="store_true",
                        help="create two new invoices and their 07/08 notes against SUNAT beta first")
    parser.add_argument("--live-only",action="store_true",
                        help="run only the SUNAT beta preparation and stop before chaos")
    parser.add_argument("--credit-note-id",help="already accepted 07 note id for chaos-only mode")
    parser.add_argument("--debit-note-id",help="already accepted 08 note id for chaos-only mode")
    parser.add_argument("--delays",nargs="+",type=float,default=[20,90,120],
                        help="API slowness seconds applied before the total outage")
    parser.add_argument("--timeout",type=float,default=600)
    parser.add_argument("--live-timeout",type=float,default=180)
    parser.add_argument("--live-http-timeout",type=float,default=180)
    parser.add_argument("--adapter-url",default="http://127.0.0.1:8099")
    parser.add_argument("--api-url",default=os.environ.get("LIBREFACT_API_URL"))
    parser.add_argument("--api-token",default=os.environ.get("LIBREFACT_API_TOKEN"))
    parser.add_argument("--order-create-path",default=os.environ.get("LIBREFACT_LIVE_ORDER_CREATE_PATH"))
    parser.add_argument("--invoice-series",default=os.environ.get("LIBREFACT_LIVE_INVOICE_SERIES"))
    parser.add_argument("--credit-series",default=os.environ.get("LIBREFACT_LIVE_CREDIT_NOTE_SERIES"))
    parser.add_argument("--debit-series",default=os.environ.get("LIBREFACT_LIVE_DEBIT_NOTE_SERIES"))
    parser.add_argument("--debit-amount",default=os.environ.get("LIBREFACT_LIVE_DEBIT_AMOUNT","1.18"))
    parser.add_argument("--source-database-url",
                        default=os.environ.get("LIBREFACT_SOURCE_DATABASE_URL",
                                               "postgresql://postgres:postgres@127.0.0.1:5432/librefact"))
    parser.add_argument("--admin-database-url",default=CHAOS.DEFAULT_ADMIN_URL)
    parser.add_argument("--skip-build",action="store_true")
    parser.add_argument("--skip-consult-preflight",action="store_true",
                        help="do not abort when the adapter consultation cannot return CDR 0")
    return parser.parse_args()


def validate_mode(args) -> None:
    environment = str(os.environ.get("LIBREFACT_SUNAT_ENV") or "beta").lower()
    if args.mode == MODE_PRODUCTION:
        if not args.confirm_production:
            raise SystemExit("--mode PRODUCTION requires --confirm-production")
        if environment != "production":
            raise SystemExit("--mode PRODUCTION requires LIBREFACT_SUNAT_ENV=production")
        if os.environ.get("LIBREFACT_ALLOW_PRODUCTION") != "1":
            raise SystemExit("--mode PRODUCTION requires LIBREFACT_ALLOW_PRODUCTION=1")
        return
    if environment == "production":
        raise SystemExit(
            f"--mode {args.mode} refuses LIBREFACT_SUNAT_ENV=production; "
            "use --mode PRODUCTION --confirm-production deliberately"
        )


def main() -> int:
    args=parse_args(); types=["07","08"] if args.type=="both" else [args.type]
    validate_mode(args)
    if args.live_only and not args.prepare_live:
        raise SystemExit("--live-only requires --prepare-live")
    if not args.skip_build and not args.live_only:
        CHAOS.build_worker()
    if args.prepare_live:
        prepared=prepare_live(args,types); ids=prepared["note_ids"]
        if args.live_only:
            print(f"=== LIVE SUNAT PREPARATION REPORT ({args.mode}) ===")
            print(json.dumps({"mode":args.mode,"preparation":prepared},indent=2,default=str))
            return 0
    else:
        ids={"07":args.credit_note_id,"08":args.debit_note_id}
        missing=[value for value in types if not ids.get(value)]
        if missing:
            raise SystemExit("chaos-only mode requires --credit-note-id and/or --debit-note-id; "
                             "use --prepare-live to emit fresh documents first")
        prepared=None
    reports=[run_one(args,value,ids[value]) for value in types]
    output={"live_preparation":prepared,"reports":reports} if prepared else reports
    print(f"=== LIVE SUNAT + ABSOLUTE CHAOS REPORT ({args.mode}) ==="); print(json.dumps(output,indent=2,default=str))
    print("=== RUST WORKER JSON LOGS ===")
    for report in reports:
        print(f"--- NOTE {report['document_type']} ---"); print("\n".join(report.pop("rust_logs")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
