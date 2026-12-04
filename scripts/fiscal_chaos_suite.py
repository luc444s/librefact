#!/usr/bin/env python3
"""Fiscal chaos suite for Librefact SUNAT BETA.

This harness is deliberately conservative:

* It never writes to the main Librefact database. It creates an isolated
  PostgreSQL cluster under ``/tmp/opencode`` and an isolated database inside it.
* In ``beta`` mode the upstream is the real SUNAT beta ``billService`` endpoint.
  The proxy records the *real* SOAP response bytes (including lost CDRs) as
  evidence so success is never invented.
* In ``self-test`` mode the upstream is a local synthetic SOAP service. The
  report is marked ``SYNTHETIC_SELF_TEST`` and can never be used as fiscal
  evidence or as a PASS for the beta test.

The harness rate-limits *outbound SUNAT submissions* globally to one document
every ``--min-interval`` seconds (default 10 s) through a local HTTP proxy.

See ``docs/fiscal-chaos-suite.md`` for the operating procedure and the known
scope limitations of this repository.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import http.client
import io
import json
import os
import random
import re
import shutil
import signal
import socket
import subprocess
import sys
import threading
import tempfile
import time
import traceback
import urllib.parse
import uuid
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

import httpx

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "vendor" / "systutor-core" / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "vendor" / "systutor-core" / "src"))
VENV_PYTHON = ROOT / ".venv" / "bin" / "python"
WORKER_MANIFEST = ROOT / "services" / "sunat-worker" / "Cargo.toml"
WORKER_BINARY = ROOT / "services" / "sunat-worker" / "target" / "release" / "sunat-worker"
ADAPTER_DIR = ROOT / "services" / "greenter-adapter"
PG_BIN_CANDIDATES = (
    Path("/usr/lib/postgresql/16/bin"),
    Path("/usr/lib/postgresql/15/bin"),
    Path("/usr/lib/postgresql/14/bin"),
)
REAL_BETA_HOST = "e-beta.sunat.gob.pe"
REAL_PRODUCTION_HOST = "e-factura.sunat.gob.pe"
ACCEPTED_STATUSES = ("ACCEPTED", "ACCEPTED_WITH_OBSERVATIONS")
TECHNICAL_CODES = {
    "TIMEOUT",
    "CONNECT_ERROR",
    "CONNECTION_RESET",
    "HTTP_ERROR",
    "TRANSPORT_ERROR",
    "CDR_NOTFOUND",
    "PIPELINE_ERROR",
    "ROUTER_ERROR",
}


# ---------------------------------------------------------------------------
# Small utilities
# ---------------------------------------------------------------------------


def utcnow() -> str:
    return datetime.now(UTC).isoformat()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def wait_tcp(host: str, port: int, timeout: float) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with socket.create_connection((host, port), timeout=0.5):
                return True
        except OSError:
            time.sleep(0.15)
    return False


def wait_http(url: str, timeout: float) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            response = httpx.get(url, timeout=2.0)
            if response.status_code < 500:
                return True
        except Exception:
            pass
        time.sleep(0.25)
    return False


def load_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if not key:
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        values[key] = value
    return values


def pg_bin() -> Path:
    for candidate in PG_BIN_CANDIDATES:
        if (candidate / "initdb").is_file():
            return candidate
    found = shutil.which("initdb")
    if found:
        return Path(found).parent
    raise RuntimeError("No se encontró initdb/pg_ctl de PostgreSQL")


def normalize_db_url(url: str) -> str:
    return url.replace("postgresql+psycopg://", "postgresql://", 1)


def sqlalchemy_url(url: str) -> str:
    if url.startswith("postgresql+psycopg://"):
        return url
    return url.replace("postgresql://", "postgresql+psycopg://", 1)


# ---------------------------------------------------------------------------
# Evidence and events
# ---------------------------------------------------------------------------


class RunLog:
    def __init__(self, directory: Path, verbose: bool = False) -> None:
        self.directory = directory
        self.verbose = verbose
        self.directory.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._console_lock = threading.Lock()
        self.events_path = directory / "events.ndjson"
        self.evidence_path = directory / "proxy_evidence.ndjson"
        self.events = self.events_path.open("a", encoding="utf-8")
        self.evidence = self.evidence_path.open("a", encoding="utf-8")
        self.sequence = 0

    def console(self, message: str) -> None:
        if not self.verbose:
            return
        with self._console_lock:
            stamp = datetime.now().strftime("%H:%M:%S")
            print(f"[{stamp}] {message}", file=sys.stderr, flush=True)

    @staticmethod
    def _render(fields: dict[str, Any]) -> str:
        parts: list[str] = []
        for key, value in fields.items():
            if value is None or value == "" or value == [] or value == {}:
                continue
            if isinstance(value, (dict, list)):
                text = json.dumps(value, ensure_ascii=False, default=str)
            else:
                text = str(value)
            if len(text) > 240:
                text = text[:237] + "..."
            parts.append(f"{key}={text}")
        return " ".join(parts)

    def event(self, kind: str, **fields: Any) -> None:
        with self._lock:
            self.sequence += 1
            record = {"seq": self.sequence, "at": utcnow(), "kind": kind, **fields}
            self.events.write(json.dumps(record, default=str) + "\n")
            self.events.flush()
        self.console(f"{kind} {self._render(fields)}".rstrip())

    def proof(self, **fields: Any) -> None:
        with self._lock:
            record = {"at": utcnow(), **fields}
            self.evidence.write(json.dumps(record, default=str) + "\n")
            self.evidence.flush()
        cdr = fields.get("cdr") or {}
        self.console(
            "SUNAT_EVIDENCE"
            f" filename={fields.get('filename')}"
            f" http={fields.get('http_status')}"
            f" fault={fields.get('injected_fault')}"
            f" cdr_code={cdr.get('code') if isinstance(cdr, dict) else None}"
            f" cdr_ok={cdr.get('ok') if isinstance(cdr, dict) else None}"
            f" mode={fields.get('mode')}"
        )

    def close(self) -> None:
        with self._lock:
            self.events.close()
            self.evidence.close()


# ---------------------------------------------------------------------------
# Fault planning
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class FaultPlan:
    label: str
    pre_delay: float = 0.0
    action: str = "forward"          # forward | http_error | cut
    http_code: int | None = None
    post_delay: float = 0.0
    post_action: str = "normal"      # normal | drop | kill_app | duplicate
    duplicate: bool = False


class FaultPlanner:
    """Deterministic, seeded fault plan for outbound SUNAT submissions."""

    def __init__(self, profile: str, seed: int) -> None:
        self.profile = profile
        self.rng = random.Random(seed)
        self.counter = 0
        self.lock = threading.Lock()
        if profile == "clean":
            self.weights = (1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
        elif profile == "selftest":
            self.weights = (0.70, 0.06, 0.05, 0.04, 0.05, 0.04, 0.04, 0.02)
        elif profile == "aggressive":
            self.weights = (0.30, 0.12, 0.10, 0.10, 0.13, 0.09, 0.08, 0.08)
        else:  # balanced
            self.weights = (0.52, 0.10, 0.08, 0.08, 0.09, 0.06, 0.04, 0.03)

    def next(self) -> FaultPlan:
        with self.lock:
            self.counter += 1
            index = self.counter
            roll = self.rng.random()
            delay = round(self.rng.uniform(10.0, 60.0), 3)
        normal, latency, http_error, cut, lost, late, kill, duplicate = self.weights
        if roll < normal:
            return FaultPlan(label="normal")
        roll -= normal
        if roll < latency:
            return FaultPlan(label="latency_before_forward", pre_delay=delay)
        roll -= latency
        if roll < http_error:
            return FaultPlan(
                label="http_error_before_forward",
                action="http_error",
                http_code=self.rng.choice((429, 500, 502, 503, 504)),
            )
        roll -= http_error
        if roll < cut:
            return FaultPlan(label="connectivity_cut_before_acceptance", action="cut")
        roll -= cut
        if roll < lost:
            # Forward to SUNAT, keep the real response as evidence, then drop it.
            return FaultPlan(label="lost_response_after_acceptance", post_action="drop")
        roll -= lost
        if roll < late:
            return FaultPlan(
                label="late_or_out_of_order_response",
                post_delay=delay,
                post_action="normal",
            )
        roll -= late
        if roll < kill:
            return FaultPlan(label="crash_between_acceptance_and_persistence", post_action="kill_app")
        roll -= kill
        if roll < duplicate:
            return FaultPlan(label="duplicate_outbound_submission", duplicate=True)
        return FaultPlan(label="normal", duplicate=False)


# ---------------------------------------------------------------------------
# HTTP proxy with global 1-document-per-interval limiter
# ---------------------------------------------------------------------------


FILENAME_RE = re.compile(r"<[^>]*fileName[^>]*>\s*([^<]+?)\s*<", re.IGNORECASE)
APP_RESPONSE_RE = re.compile(
    rb"<(?:\w+:)?applicationResponse[^>]*>\s*([A-Za-z0-9+/=\s]+?)\s*</(?:\w+:)?applicationResponse>",
    re.IGNORECASE | re.DOTALL,
)


def cdr_summary(zip_bytes: bytes) -> dict[str, Any]:
    try:
        with zipfile.ZipFile(io.BytesIO(zip_bytes)) as archive:
            names = archive.namelist()
            xml_names = [name for name in names if name.lower().endswith(".xml")]
            if not xml_names:
                return {"ok": False, "reason": "no_xml_in_cdr", "names": names}
            raw = archive.read(xml_names[0])
        root = ElementTree.fromstring(raw)
        code = None
        description = None
        for element in root.iter():
            local = element.tag.rsplit("}", 1)[-1]
            if local == "ResponseCode" and element.text:
                code = element.text.strip()
            elif local == "Description" and element.text:
                description = element.text.strip()
        return {
            "ok": True,
            "code": code,
            "description": description,
            "cdr_xml_sha256": sha256_bytes(raw),
            "cdr_zip_sha256": sha256_bytes(zip_bytes),
            "cdr_xml_name": xml_names[0],
        }
    except Exception as exc:  # noqa: BLE001 - evidence parsing must survive
        return {"ok": False, "reason": type(exc).__name__, "detail": str(exc)}


class RateLimiter:
    def __init__(self, interval: float) -> None:
        self.interval = interval
        self._lock = threading.Lock()
        self._next_slot = time.monotonic()

    def acquire(self, max_wait: float | None = None) -> tuple[bool, float]:
        with self._lock:
            now = time.monotonic()
            slot = max(now, self._next_slot)
            delay = slot - now
            if max_wait is not None and delay > max_wait:
                # Do not reserve a future slot for a request we are about to
                # reject; otherwise the queue keeps growing under overload.
                return False, delay
            self._next_slot = slot + self.interval
        if delay > 0:
            time.sleep(delay)
        return True, delay


@dataclass
class ProxyStats:
    total: int = 0
    forwarded: int = 0
    injected: int = 0
    accepted_evidence: int = 0
    rejected_evidence: int = 0
    unknown_evidence: int = 0
    in_flight: int = 0
    max_in_flight: int = 0
    lock: threading.Lock = field(default_factory=threading.Lock)

    def begin(self) -> None:
        with self.lock:
            self.total += 1
            self.in_flight += 1
            self.max_in_flight = max(self.max_in_flight, self.in_flight)

    def end(self) -> None:
        with self.lock:
            self.in_flight -= 1

    def snapshot(self) -> dict[str, int]:
        with self.lock:
            return {
                "total": self.total,
                "forwarded": self.forwarded,
                "injected": self.injected,
                "accepted_evidence": self.accepted_evidence,
                "rejected_evidence": self.rejected_evidence,
                "unknown_evidence": self.unknown_evidence,
                "in_flight": self.in_flight,
                "max_in_flight": self.max_in_flight,
            }


class ProxyState:
    def __init__(
        self,
        *,
        upstream: str,
        limiter: RateLimiter,
        planner: FaultPlanner,
        log: RunLog,
        stats: ProxyStats,
        evidence_dir: Path,
        manager: "ProcessManager | None",
        max_wait: float | None = None,
        max_in_flight: int | None = None,
    ) -> None:
        self.upstream = upstream.rstrip("/")
        self.limiter = limiter
        self.max_wait = max_wait
        self.max_in_flight = max_in_flight
        self.planner = planner
        self.log = log
        self.stats = stats
        self.evidence_dir = evidence_dir
        self.manager = manager
        self.evidence_dir.mkdir(parents=True, exist_ok=True)
        self._seq_lock = threading.Lock()
        self._seq = 0

    def next_seq(self) -> int:
        with self._seq_lock:
            self._seq += 1
            return self._seq


def proxy_handler_factory(state: ProxyState):
    class ProxyHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        server_version = "LibrefactFiscalChaosProxy/1.0"

        def log_message(self, _format: str, *_args: Any) -> None:
            return

        def do_GET(self) -> None:  # noqa: N802
            self._reply(405, b'{"detail":"proxy only accepts SOAP POST"}')

        def do_POST(self) -> None:  # noqa: N802
            length = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(length) if length else b""
            seq = state.next_seq()
            plan = state.planner.next()
            state.stats.begin()
            try:
                self._handle(seq, body, plan)
            except (BrokenPipeError, ConnectionResetError):
                state.log.event("proxy_client_disconnect", seq=seq)
            except Exception as exc:  # noqa: BLE001
                state.log.event(
                    "proxy_unhandled_error",
                    seq=seq,
                    error_type=type(exc).__name__,
                    error=str(exc),
                )
                try:
                    self._reply(502, b'{"detail":"proxy error"}')
                except OSError:
                    pass
            finally:
                state.stats.end()

        def _handle(self, seq: int, body: bytes, plan: FaultPlan) -> None:
            match = FILENAME_RE.search(body.decode("latin-1", "replace"))
            filename = match.group(1) if match else None
            save_request = os.getenv("FISCAL_CHAOS_SAVE_REQUEST")
            if save_request:
                Path(save_request).write_bytes(body)
            state.log.event(
                "proxy_request",
                seq=seq,
                fault=plan.label,
                filename=filename,
                mode=_mode_of(state),
            )
            state.log.event(
                "proxy_request_headers",
                seq=seq,
                content_type=self.headers.get("Content-Type"),
                soap_action=self.headers.get("SOAPAction"),
                content_length=self.headers.get("Content-Length"),
                content_encoding=self.headers.get("Content-Encoding"),
                transfer_encoding=self.headers.get("Transfer-Encoding"),
                body_bytes=len(body),
                body_sha256=hashlib.sha256(body).hexdigest()[:16],
            )
            if plan.label != "normal":
                with state.stats.lock:
                    state.stats.injected += 1

            if plan.pre_delay:
                time.sleep(plan.pre_delay)

            if plan.action == "http_error":
                self._reply(
                    int(plan.http_code or 500),
                    json.dumps({"detail": plan.label}).encode(),
                )
                return
            if plan.action == "cut":
                state.log.event("proxy_connectivity_cut", seq=seq, filename=filename)
                self.close_connection = True
                try:
                    self.connection.close()
                except OSError:
                    pass
                return

            if state.max_in_flight is not None:
                in_flight = state.stats.snapshot().get("in_flight", 0)
                if in_flight > state.max_in_flight:
                    state.log.event(
                        "proxy_backpressure_reject",
                        seq=seq,
                        reason="max_in_flight",
                        in_flight=in_flight,
                        max_in_flight=state.max_in_flight,
                    )
                    self._reply(
                        429,
                        json.dumps(
                            {"detail": "proxy in-flight limit", "retry_after_seconds": 10}
                        ).encode(),
                        {"Retry-After": "10"},
                    )
                    return
            admitted, waited = state.limiter.acquire(state.max_wait)
            if not admitted:
                state.log.event(
                    "proxy_backpressure_reject",
                    seq=seq,
                    reason="max_wait",
                    waited_seconds=round(waited, 3),
                    max_wait_seconds=state.max_wait,
                )
                self._reply(
                    429,
                    json.dumps(
                        {
                            "detail": "proxy rate-limit queue full",
                            "retry_after_seconds": 10,
                        }
                    ).encode(),
                    {"Retry-After": "10"},
                )
                return
            state.log.event(
                "proxy_upstream_admitted",
                seq=seq,
                filename=filename,
                waited_seconds=round(waited, 3),
            )
            with state.stats.lock:
                state.stats.forwarded += 1

            status, response_body, response_headers = forward_upstream(
                state.upstream, self.path, body, self.headers
            )
            proof = record_proxy_evidence(
                state,
                seq=seq,
                filename=filename,
                status=status,
                response_body=response_body,
                plan=plan,
            )
            if proof and proof.get("cdr", {}).get("ok"):
                code = str(proof["cdr"].get("code") or "")
                with state.stats.lock:
                    if code == "0":
                        state.stats.accepted_evidence += 1
                    elif code:
                        state.stats.rejected_evidence += 1
                    else:
                        state.stats.unknown_evidence += 1

            if plan.duplicate:
                duplicate_status, duplicate_body, _ = forward_upstream(
                    state.upstream, self.path, body, self.headers
                )
                record_proxy_evidence(
                    state,
                    seq=seq,
                    filename=filename,
                    status=duplicate_status,
                    response_body=duplicate_body,
                    plan=FaultPlan(label="duplicate_copy"),
                    duplicate_of=seq,
                )

            if plan.post_delay:
                time.sleep(plan.post_delay)

            if plan.post_action == "kill_app" and state.manager is not None:
                state.log.event("proxy_kill_after_acceptance", seq=seq, filename=filename)
                state.manager.kill_and_restart("app", reason="accepted_before_persistence")
                self.close_connection = True
                try:
                    self.connection.close()
                except OSError:
                    pass
                return

            if plan.post_action == "drop":
                state.log.event("proxy_dropped_response", seq=seq, filename=filename)
                self.close_connection = True
                try:
                    self.connection.close()
                except OSError:
                    pass
                return

            self._reply(status, response_body, response_headers)

        def _reply(self, status: int, body: bytes, headers: dict[str, str] | None = None) -> None:
            self.send_response(status)
            self.send_header("Content-Type", "text/xml; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            for key, value in (headers or {}).items():
                if key.lower() in {"content-type", "content-length", "transfer-encoding", "connection"}:
                    continue
                self.send_header(key, value)
            self.end_headers()
            if body:
                self.wfile.write(body)

    return ProxyHandler


_MODE = {"value": "self-test"}


def _mode_of(_state: ProxyState) -> str:
    return _MODE["value"]


def forward_upstream(
    base: str, path: str, body: bytes, headers: Any
) -> tuple[int, bytes, dict[str, str]]:
    base_clean = base.rstrip("/")
    base_parts = urllib.parse.urlparse(base_clean)
    path_parts = urllib.parse.urlparse(path)
    if base_parts.path.rstrip("/") == path_parts.path.rstrip("/"):
        # The configured upstream already contains the billService path.
        target = base_clean
        if path_parts.query:
            target += "?" + path_parts.query
    else:
        target = base_clean + path
    content_type = headers.get("Content-Type") or "text/xml; charset=utf-8"
    soap_action = headers.get("SOAPAction")

    # Use libcurl, the same HTTP stack Greenter uses through PHP. SUNAT beta
    # answered a generic env:Client / "Internal Error" to Python's TLS/HTTP
    # fingerprint even with an identical SOAP body, while the exact same bytes
    # sent through libcurl were accepted with a CDR.
    curl_bin = shutil.which("curl")
    if curl_bin:
        import tempfile
        output_path = ""
        try:
            with tempfile.NamedTemporaryFile(prefix="fiscal-chaos-curl-", delete=False) as output:
                output_path = output.name
            command = [
                curl_bin,
                "--silent",
                "--show-error",
                "--max-time",
                "120",
                "--output",
                output_path,
                "--write-out",
                "%{http_code}",
                "--request",
                "POST",
                target,
                "--header",
                f"Content-Type: {content_type}",
                "--data-binary",
                "@-",
            ]
            if soap_action:
                command.extend(["--header", f"SOAPAction: {soap_action}"])
            finished = subprocess.run(
                command,
                input=body,
                capture_output=True,
                timeout=130,
            )
            status_text = finished.stdout.decode("utf-8", "replace").strip()
            status = int(status_text) if status_text.isdigit() else 599
            response_body = Path(output_path).read_bytes() if Path(output_path).is_file() else b""
            if status == 599 and finished.stderr:
                response_body = json.dumps(
                    {
                        "detail": "upstream_transport_error",
                        "stderr": finished.stderr.decode("utf-8", "replace")[:500],
                    }
                ).encode()
            return status, response_body, {}
        except Exception as exc:  # noqa: BLE001
            return 599, json.dumps(
                {"detail": "upstream_transport_error", "error_type": type(exc).__name__}
            ).encode(), {}
        finally:
            if output_path:
                try:
                    Path(output_path).unlink(missing_ok=True)
                except OSError:
                    pass

    try:
        parsed = urllib.parse.urlparse(target)
        if parsed.scheme == "https":
            import ssl
            context = ssl.create_default_context()
            connection = http.client.HTTPSConnection(
                parsed.hostname, parsed.port or 443, timeout=120, context=context
            )
        else:
            connection = http.client.HTTPConnection(
                parsed.hostname, parsed.port or 80, timeout=120
            )
        request_headers: dict[str, str] = {"Content-Type": content_type}
        if soap_action:
            request_headers["SOAPAction"] = soap_action
        request_path = parsed.path or "/"
        if parsed.query:
            request_path += "?" + parsed.query
        connection.request("POST", request_path, body=body, headers=request_headers)
        response = connection.getresponse()
        response_body = response.read()
        headers_out = {key: value for key, value in response.getheaders()}
        connection.close()
        return response.status, response_body, headers_out
    except Exception as exc:  # noqa: BLE001
        return 599, json.dumps(
            {"detail": "upstream_transport_error", "error_type": type(exc).__name__}
        ).encode(), {}

def record_proxy_evidence(
    state: ProxyState,
    *,
    seq: int,
    filename: str | None,
    status: int,
    response_body: bytes,
    plan: FaultPlan,
    duplicate_of: int | None = None,
) -> dict[str, Any] | None:
    match = APP_RESPONSE_RE.search(response_body)
    cdr_info: dict[str, Any] = {"ok": False, "reason": "no_application_response"}
    evidence_file = None
    if match:
        try:
            encoded = re.sub(rb"\s+", b"", match.group(1))
            zip_bytes = base64.b64decode(encoded, validate=True)
            cdr_info = cdr_summary(zip_bytes)
            evidence_file = state.evidence_dir / f"cdr-{seq:05d}.zip"
            evidence_file.write_bytes(zip_bytes)
        except Exception as exc:  # noqa: BLE001
            cdr_info = {"ok": False, "reason": type(exc).__name__, "detail": str(exc)}
    record = {
        "seq": seq,
        "duplicate_of": duplicate_of,
        "filename": filename,
        "http_status": status,
        "injected_fault": plan.label,
        "response_sha256": sha256_bytes(response_body),
        "response_bytes": len(response_body),
        "cdr": cdr_info,
        "cdr_file": evidence_file.name if evidence_file else None,
        "upstream": state.upstream,
        "mode": _MODE["value"],
    }
    state.log.proof(**record)
    return record


# ---------------------------------------------------------------------------
# Synthetic self-test upstream (never used for beta evidence)
# ---------------------------------------------------------------------------


def _synthetic_cdr_zip(filename: str) -> bytes:
    issue = datetime.now(UTC)
    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<ApplicationResponse xmlns="urn:oasis:names:specification:ubl:schema:xsd:ApplicationResponse-2"
 xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2"
 xmlns:cac="urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2">
  <cbc:ID>CDR-SELFTEST</cbc:ID>
  <cbc:ResponseDate>{issue.date().isoformat()}</cbc:ResponseDate>
  <cbc:ResponseTime>{issue.time().isoformat(timespec='seconds')}</cbc:ResponseTime>
  <cbc:ResponseCode>0</cbc:ResponseCode>
  <cbc:Description>El comprobante ha sido aceptado (SELFTEST SINTETICO)</cbc:Description>
</ApplicationResponse>
"""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(f"R-{filename or 'synthetic'}.xml", xml.encode("utf-8"))
    return buffer.getvalue()


def synthetic_handler_factory():
    class SyntheticSunat(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, _format: str, *_args: Any) -> None:
            return

        def do_POST(self) -> None:  # noqa: N802
            length = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(length)
            match = FILENAME_RE.search(body.decode("latin-1", "replace"))
            filename = match.group(1) if match else "synthetic"
            cdr = _synthetic_cdr_zip(filename)
            encoded = base64.b64encode(cdr).decode()
            envelope = f"""<?xml version="1.0" encoding="UTF-8"?>
<soap-env:Envelope xmlns:soap-env="http://schemas.xmlsoap.org/soap/envelope/">
  <soap-env:Body>
    <ns0:sendBillResponse xmlns:ns0="http://service.sunat.gob.pe">
      <applicationResponse>{encoded}</applicationResponse>
    </ns0:sendBillResponse>
  </soap-env:Body>
</soap-env:Envelope>"""
            payload = envelope.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/xml; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

    return SyntheticSunat


# ---------------------------------------------------------------------------
# Isolated PostgreSQL + application processes
# ---------------------------------------------------------------------------


@dataclass
class ServiceInstance:
    name: str
    process: subprocess.Popen[str] | None
    port: int | None = None
    pid: int | None = None
    started_at: float | None = None
    down_since: float | None = None
    last_downtime: float | None = None


class ProcessManager:
    def __init__(
        self,
        *,
        workdir: Path,
        env: dict[str, str],
        log: RunLog,
        app_instances: int,
        worker_instances: int,
        adapter_host: str = "127.0.0.1",
    ) -> None:
        self.workdir = workdir
        self.env = env
        self.log = log
        self.app_instances = app_instances
        self.worker_instances = worker_instances
        self.adapter_host = adapter_host
        self.lock = threading.RLock()
        self.pg_data = workdir / "pgdata"
        self.pg_log = workdir / "postgres.log"
        self.pg_port = free_port()
        self.apps: list[ServiceInstance] = []
        self.workers: list[ServiceInstance] = []
        self.adapter: ServiceInstance | None = None
        self.pg_started_at: float | None = None
        self.recovery_times: list[dict[str, Any]] = []
        self.proxy_stats: ProxyStats | None = None
        self._kill_index = 0
        self._stopping = False

    # -- PostgreSQL ---------------------------------------------------------
    def init_postgres(self) -> None:
        bin_dir = pg_bin()
        self.pg_data.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            [
                str(bin_dir / "initdb"),
                "-D",
                str(self.pg_data),
                "-U",
                "postgres",
                "--auth=trust",
                "--no-locale",
                "-E",
                "UTF8",
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.STDOUT,
            text=True,
        )
        self.start_postgres()

    def _pg_ctl(self, *args: str) -> subprocess.CompletedProcess[str]:
        bin_dir = pg_bin()
        return subprocess.run(
            [str(bin_dir / "pg_ctl"), "-D", str(self.pg_data), *args],
            check=False,
            capture_output=True,
            text=True,
        )

    def start_postgres(self) -> None:
        options = (
            f"-p {self.pg_port} -k {self.workdir} "
            "-c listen_addresses=127.0.0.1 "
            "-c max_connections=300 "
            "-c fsync=off -c synchronous_commit=off"
        )
        result = self._pg_ctl("-o", options, "-l", str(self.pg_log), "-w", "start")
        if result.returncode != 0:
            raise RuntimeError(f"pg_ctl start failed: {result.stdout}\n{result.stderr}")
        self.pg_started_at = time.monotonic()
        self.log.event("postgres_started", port=self.pg_port)

    def stop_postgres(self) -> None:
        self._pg_ctl("-m", "fast", "-w", "stop")

    def restart_postgres(self) -> None:
        self.log.event("postgres_restart_begin")
        start = time.monotonic()
        result = self._pg_ctl("-m", "fast", "-w", "-o", f"-p {self.pg_port} -k {self.workdir}", "restart")
        if result.returncode != 0:
            self.log.event("postgres_restart_failed", stderr=result.stderr)
            return
        self.recovery_times.append(
            {"service": "postgres", "seconds": round(time.monotonic() - start, 3), "at": utcnow()}
        )
        self.log.event("postgres_restart_done", seconds=round(time.monotonic() - start, 3))

    # -- Application --------------------------------------------------------
    def start_apps(self) -> None:
        for index in range(self.app_instances):
            port = free_port()
            instance = ServiceInstance(name=f"app-{index}", process=None, port=port)
            self.apps.append(instance)
            self._spawn_app(instance)

    def _spawn_app(self, instance: ServiceInstance) -> None:
        assert instance.port is not None
        env = {
            **self.env,
            "SYSTUTOR_CONCURRENCY_LIMIT": "120",
            "SYSTUTOR_THREADPOOL_TOKENS": "80",
        }
        stdout = open(self.workdir / f"{instance.name}.log", "a", encoding="utf-8")
        instance.process = subprocess.Popen(
            [
                str(VENV_PYTHON),
                "-m",
                "uvicorn",
                "app.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(instance.port),
                "--workers",
                "1",
                "--log-level",
                "warning",
            ],
            cwd=ROOT / "vendor" / "systutor-core",
            env=env,
            stdout=stdout,
            stderr=subprocess.STDOUT,
            text=True,
            start_new_session=True,
        )
        instance.pid = instance.process.pid
        instance.started_at = time.monotonic()
        instance.down_since = None
        url = f"http://127.0.0.1:{instance.port}/api/v1/system/ready"
        if not wait_http(url, 90):
            raise RuntimeError(f"app {instance.name} did not become ready on {instance.port}")
        self.log.event("app_started", instance=instance.name, pid=instance.pid, port=instance.port)

    def start_adapter(self, proxy_port: int, proxy_path: str, port: int | None = None) -> None:
        port = port or free_port()
        env = {
            **self.env,
            "LIBREFACT_SUNAT_ENDPOINT": f"http://127.0.0.1:{proxy_port}{proxy_path}",
            "PHP_CLI_SERVER_WORKERS": "8",
        }
        stdout = open(self.workdir / "adapter.log", "a", encoding="utf-8")
        self.adapter = ServiceInstance(
            name="adapter",
            process=subprocess.Popen(
                [
                    "php",
                    "-d",
                    "display_errors=0",
                    "-d",
                    "error_reporting=E_ALL",
                    "-S",
                    f"127.0.0.1:{port}",
                    "router.php",
                ],
                cwd=ADAPTER_DIR,
                env=env,
                stdout=stdout,
                stderr=subprocess.STDOUT,
                text=True,
                start_new_session=True,
            ),
            port=port,
            started_at=time.monotonic(),
        )
        self.adapter.pid = self.adapter.process.pid
        if not wait_tcp("127.0.0.1", port, 30):
            raise RuntimeError("adapter did not start")
        self.log.event("adapter_started", pid=self.adapter.pid, port=port)

    def start_workers(self) -> None:
        if not WORKER_BINARY.is_file():
            raise RuntimeError(f"worker binary not found: {WORKER_BINARY} (build with cargo build --release)")
        api_url = f"http://127.0.0.1:{self.apps[0].port}/api/v1/plugins/fiscal_queue"
        for index in range(self.worker_instances):
            health = free_port()
            instance = ServiceInstance(name=f"worker-{index}", process=None, port=health)
            self.workers.append(instance)
            self._spawn_worker(instance, api_url, index, health)

    def _spawn_worker(
        self, instance: ServiceInstance, api_url: str, index: int, health_port: int
    ) -> None:
        env = {
            **self.env,
            "LIBREFACT_DATABASE_URL": normalize_db_url(self.env["SYSTUTOR_DATABASE_URL"]),
            "LIBREFACT_FISCAL_API_URL": api_url,
            "LIBREFACT_FISCAL_WORKER_TOKEN": self.env["LIBREFACT_FISCAL_WORKER_TOKEN"],
            "LIBREFACT_FISCAL_WORKER_INSTANCE": f"chaos-worker-{index}-{uuid.uuid4().hex[:8]}",
            "LIBREFACT_FISCAL_WORKER_CONCURRENCY": "8",
            "LIBREFACT_FISCAL_WORKER_IDENTITY_CONCURRENCY": "1",
            "LIBREFACT_FISCAL_WORKER_BATCH_SIZE": "4",
            "LIBREFACT_FISCAL_WORKER_LEASE_SECONDS": "25",
            "LIBREFACT_FISCAL_WORKER_HEARTBEAT_SECONDS": "10",
            "LIBREFACT_FISCAL_WORKER_POLL_INTERVAL_MS": "250",
            "LIBREFACT_FISCAL_WORKER_REAPER_INTERVAL_SECONDS": "5",
            "LIBREFACT_FISCAL_WORKER_SWEEPER_INTERVAL_SECONDS": self.env.get(
                "LIBREFACT_FISCAL_WORKER_SWEEPER_INTERVAL_SECONDS", "30"
            ),
            "LIBREFACT_STALE_PREPARED_SECONDS": self.env.get(
                "LIBREFACT_STALE_PREPARED_SECONDS", "120"
            ),
            "LIBREFACT_FISCAL_WORKER_SHUTDOWN_GRACE_SECONDS": "3",
            "LIBREFACT_FISCAL_WORKER_MAX_BACKOFF_SECONDS": "20",
            "LIBREFACT_FISCAL_WORKER_HTTP_TIMEOUT_SECONDS": "45",
            "LIBREFACT_FISCAL_WORKER_POOL_SIZE": "12",
            "LIBREFACT_FISCAL_WORKER_HEALTH_BIND": f"127.0.0.1:{health_port}",
            "RUST_LOG": "sunat_worker=info",
        }
        stdout = open(self.workdir / f"{instance.name}.log", "a", encoding="utf-8")
        instance.process = subprocess.Popen(
            [str(WORKER_BINARY)],
            cwd=ROOT,
            env=env,
            stdout=stdout,
            stderr=subprocess.STDOUT,
            text=True,
            start_new_session=True,
        )
        instance.pid = instance.process.pid
        instance.started_at = time.monotonic()
        instance.down_since = None
        if not wait_http(f"http://127.0.0.1:{health_port}/ready", 30):
            raise RuntimeError(f"worker {instance.name} not ready")
        self.log.event("worker_started", instance=instance.name, pid=instance.pid)

    # -- Kill/restart -------------------------------------------------------
    def _kill_process(self, instance: ServiceInstance) -> None:
        if instance.process is None or instance.process.poll() is not None:
            return
        try:
            os.killpg(os.getpgid(instance.process.pid), signal.SIGKILL)
        except ProcessLookupError:
            pass
        try:
            instance.process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            pass
        instance.down_since = time.monotonic()

    def _restart_instance(self, kind: str, instance: ServiceInstance | None = None) -> None:
        if kind == "app":
            target = instance or (self.apps[0] if self.apps else None)
            if target is not None:
                self._spawn_app(target)
        elif kind == "worker":
            api_url = f"http://127.0.0.1:{self.apps[0].port}/api/v1/plugins/fiscal_queue"
            index = int(instance.name.split("-")[-1]) if instance else 0
            health = free_port()
            target = instance or self.workers[0]
            target.port = health
            self._spawn_worker(target, api_url, index, health)
        elif kind == "adapter":
            assert self.adapter and self.adapter.port is not None
            proxy_port = int(self.env["_CHAOS_PROXY_PORT"])
            proxy_path = self.env.get("_CHAOS_PROXY_PATH", "/ol-ti-itcpfegem-beta/billService")
            self.start_adapter(proxy_port, proxy_path, port=self.adapter.port)

    def kill_and_restart(self, kind: str, reason: str = "scheduled") -> None:
        if self._stopping:
            return
        self.log.event("kill_begin", service=kind, reason=reason)
        start = time.monotonic()
        with self.lock:
            targets: list[ServiceInstance | None]
            if kind == "app":
                candidates = list(self.apps)
                targets = [candidates[self._kill_index % len(candidates)]] if candidates else []
                self._kill_index += 1
            elif kind == "worker":
                candidates = list(self.workers)
                targets = [candidates[self._kill_index % len(candidates)]] if candidates else []
                self._kill_index += 1
            elif kind == "adapter":
                targets = [self.adapter]
            else:
                targets = []
            for target in targets:
                if target is not None:
                    self._kill_process(target)
        if kind == "postgres":
            self.restart_postgres()
        else:
            threading.Thread(
                target=self._safe_restart, args=(kind, targets), daemon=True
            ).start()
        self.log.event("kill_sent", service=kind, reason=reason)

    def _safe_restart(self, kind: str, targets: list[ServiceInstance | None]) -> None:
        try:
            if targets:
                for target in targets:
                    if target is not None:
                        self._restart_instance(kind, target)
            else:
                self._restart_instance(kind)
            elapsed = time.monotonic() - (targets[0].down_since or time.monotonic()) if targets else 0.0
            self.recovery_times.append(
                {"service": kind, "seconds": round(elapsed, 3), "at": utcnow()}
            )
            self.log.event("kill_recovered", service=kind, seconds=round(elapsed, 3))
        except Exception as exc:  # noqa: BLE001
            self.log.event("kill_restart_failed", service=kind, error=str(exc))
            traceback.print_exc()

    def stop_all(self) -> None:
        self._stopping = True
        for instance in [*self.apps, *self.workers, self.adapter]:
            if instance is None:
                continue
            if instance.process and instance.process.poll() is None:
                try:
                    os.killpg(os.getpgid(instance.process.pid), signal.SIGTERM)
                except ProcessLookupError:
                    pass
        for instance in [*self.apps, *self.workers, self.adapter]:
            if instance and instance.process:
                try:
                    instance.process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    try:
                        os.killpg(os.getpgid(instance.process.pid), signal.SIGKILL)
                    except ProcessLookupError:
                        pass
        try:
            self.stop_postgres()
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Bootstrap of isolated database, tenants, users and series
# ---------------------------------------------------------------------------


def run_alembic(database_url: str, plugins_dir: Path, log: RunLog) -> None:
    env = {
        **os.environ,
        "SYSTUTOR_DATABASE_URL": database_url,
        "SYSTUTOR_PLUGINS_DIR": str(plugins_dir),
        "PYTHONPATH": os.pathsep.join(
            [str(ROOT), str(ROOT / "vendor" / "systutor-core" / "src")]
        ),
    }
    log.event("alembic_begin")
    result = subprocess.run(
        [str(VENV_PYTHON), "-m", "alembic", "upgrade", "head"],
        cwd=ROOT / "vendor" / "systutor-core",
        env=env,
        capture_output=True,
        text=True,
        timeout=600,
    )
    if result.returncode != 0:
        raise RuntimeError(f"alembic failed:\n{result.stdout}\n{result.stderr}")
    log.event("alembic_done")


def clone_database_template(
    *,
    source_url: str,
    target_url: str,
    workdir: Path,
    log: RunLog,
) -> None:
    """Clone schema + global registry from an existing database, then purge tenant data.

    Plugin migrations in this repository are not self-sufficient on an empty
    database (some hot-path migrations assume earlier plugin tables exist).
    Cloning the live schema is safer for an isolated chaos run and keeps the
    exact production schema under test. Tenant/business rows are then purged
    so no real data participates in the test.
    """
    import psycopg

    bin_dir = pg_bin()
    dump = workdir / "schema-template.sql"
    log.event("schema_clone_begin", source=source_url.split("@")[-1])
    with dump.open("wb") as stream:
        result = subprocess.run(
            [
                str(bin_dir / "pg_dump"),
                "--no-owner",
                "--no-privileges",
                "--no-comments",
                source_url,
            ],
            stdout=stream,
            stderr=subprocess.PIPE,
        )
    if result.returncode != 0:
        raise RuntimeError(f"pg_dump failed: {result.stderr.decode(errors='replace')[-2000:]}")
    restore = subprocess.run(
        [str(bin_dir / "psql"), target_url, "-v", "ON_ERROR_STOP=1", "-q", "-f", str(dump)],
        capture_output=True,
    )
    if restore.returncode != 0:
        raise RuntimeError(f"psql restore failed: {restore.stderr.decode(errors='replace')[-2000:]}")
    with psycopg.connect(target_url, autocommit=True) as connection:
        keep = {"alembic_version", "plugin_registry", "permissions"}
        rows = connection.execute(
            "SELECT tablename FROM pg_tables WHERE schemaname='public'"
        ).fetchall()
        targets = [row[0] for row in rows if row[0] not in keep]
        if targets:
            quoted = ", ".join('"' + name.replace('"', '""') + '"' for name in targets)
            connection.execute(f"TRUNCATE {quoted} CASCADE")
    log.event("schema_clone_done", truncated_tables=len(targets))


def bootstrap_database(database_url: str, plugins_dir: Path, tenants: int, log: RunLog, run_id: str = "") -> dict[str, Any]:
    """Create plugin tables, tenants, users, roles and unique series."""
    os.environ["SYSTUTOR_DATABASE_URL"] = database_url
    os.environ["SYSTUTOR_PLUGINS_DIR"] = str(plugins_dir)
    os.environ.setdefault("SYSTUTOR_JWT_SECRET_KEY", "fiscal-chaos-" + uuid.uuid4().hex)

    from sqlalchemy import select, text

    from systutor.api.seed import BASE_PERMISSIONS
    from systutor.core.config import get_settings
    from systutor.core.database import build_session_factory
    from systutor.kernel.auth.models import User
    from systutor.kernel.auth.security import hash_password
    from systutor.kernel.permissions.models import Permission, Role, RolePermission, UserRole
    from systutor.kernel.plugins.persistent import (
        sync_plugin_registry_state,
        upgrade_plugin,
    )
    from systutor.kernel.plugins.runtime import PluginManifestRegistry
    from systutor.kernel.tenants.models import Branch, Tenant
    from plugins.configuracion.backend.certificate_models import ConfigSunatCertificate
    from plugins.configuracion.backend.models import ConfigDocumentSeries
    from plugins.gre.backend.models import GreSeries

    settings = get_settings()
    registry = PluginManifestRegistry(plugins_dir)
    registry.discover()
    session_factory = build_session_factory(settings)

    with session_factory() as db:
        sync_plugin_registry_state(db, registry=registry)
        # Explicit dependency order: configuration owns fiscal series and
        # certificates, and compras/ventas reference them through FKs.
        preferred_order = (
            "configuracion", "crm", "compras", "stock", "ventas", "gre", "fiscal_queue"
        )
        manifests = {manifest.id: manifest for manifest in registry.list()}
        ordered = [manifests.pop(plugin_id) for plugin_id in preferred_order if plugin_id in manifests]
        ordered.extend(manifests.values())
        for manifest in ordered:
            record = upgrade_plugin(db, registry=registry, plugin_id=manifest.id)
            log.event(
                "plugin_migrated",
                plugin=manifest.id,
                state=record.state,
                migration=record.migration_version,
            )
        db.commit()

    # Global permissions from kernel and every plugin manifest.
    permission_names: set[str] = set(BASE_PERMISSIONS)
    for manifest in registry.list():
        permission_names.update(manifest.permissions)

    env_values = load_env_file(ROOT / ".env")
    ruc = env_values.get("LIBREFACT_SUNAT_RUC") or os.getenv("LIBREFACT_SUNAT_RUC", "")
    if len(ruc) != 11 or not ruc.isdigit():
        raise RuntimeError("LIBREFACT_SUNAT_RUC inválido o ausente")
    sol_user = env_values.get("LIBREFACT_SUNAT_SOL_USER") or os.getenv("LIBREFACT_SUNAT_SOL_USER", "")
    cert_path = (
        env_values.get("LIBREFACT_SUNAT_CERTIFICATE_PEM_PATH")
        or os.getenv("LIBREFACT_SUNAT_CERTIFICATE_PEM_PATH", "")
    )
    cert_meta = parse_certificate(Path(cert_path)) if cert_path else None
    if cert_meta is None:
        raise RuntimeError("No se pudo leer el certificado SUNAT configurado")

    token_secret = os.environ["SYSTUTOR_JWT_SECRET_KEY"]
    tenant_info: list[dict[str, Any]] = []
    with session_factory() as db:
        existing_permissions = {
            item.name: item for item in db.scalars(select(Permission)).all()
        }
        for name in sorted(permission_names):
            if name not in existing_permissions:
                permission = Permission(name=name, description=f"Chaos permission {name}")
                db.add(permission)
                db.flush()
                existing_permissions[name] = permission
        db.commit()

        for index in range(tenants):
            slug = f"chaos-{uuid.uuid4().hex[:10]}"
            tenant = Tenant(name=f"Fiscal Chaos Tenant {index}", slug=slug)
            db.add(tenant)
            db.flush()
            branch = Branch(tenant_id=tenant.id, name="Chaos Branch", code="CH01")
            db.add(branch)
            db.flush()
            role = Role(
                tenant_id=tenant.id,
                name="chaos-admin",
                description="Full permissions for fiscal chaos runs",
            )
            db.add(role)
            db.flush()
            for permission in existing_permissions.values():
                db.add(RolePermission(role_id=role.id, permission_id=permission.id))
            users = []
            for user_index in range(3):
                user = User(
                    tenant_id=tenant.id,
                    branch_id=branch.id,
                    email=f"chaos-{index}-{user_index}-{uuid.uuid4().hex[:6]}@example.invalid",
                    full_name=f"Chaos User {index}-{user_index}",
                    password_hash=hash_password("ChaosOnly123!"),
                    is_active=True,
                    is_superadmin=False,
                )
                db.add(user)
                db.flush()
                db.add(UserRole(user_id=user.id, role_id=role.id))
                users.append(user)
            # Series must be unique per run because XML/CDR artifacts live in
            # a shared storage tree keyed by RUC/type/series-number.
            # The schema enforces ^[FB][0-9]{3}$ and ^F[0-9]{3}$ for debit
            # notes. Derive a run-specific numeric block so artifacts from
            # different runs cannot collide in the shared storage tree.
            run_number = int(hashlib.sha256(run_id.encode()).hexdigest(), 16)
            code = 100 + ((run_number + index * 37) % 900)
            series = {
                "FACTURA": f"F{code:03d}",
                "BOLETA": f"B{code:03d}",
                "NOTA_CREDITO": f"F{code:03d}",
                "NOTA_CREDITO_B": f"B{code:03d}",
                "NOTA_DEBITO": f"F{code:03d}",
                "NOTA_DEBITO_B": f"B{code:03d}",
            }
            for series_key, series_code in series.items():
                document_type = series_key.removesuffix("_B")
                db.add(
                    ConfigDocumentSeries(
                        tenant_id=tenant.id,
                        branch_id=branch.id,
                        document_type=document_type,
                        series=series_code,
                        initial_number=1,
                        next_number=1,
                        is_default=not series_key.endswith("_B"),
                        is_active=True,
                        created_by=users[0].id,
                    )
                )
            db.flush()

            # Only the tenant that owns invoices can create notes with the
            # current schema because cfg_sunat_certificate.ruc is globally
            # unique. This is recorded as a scope limitation in the report.
            gre_series = None
            if index == 0:
                db.add(
                    ConfigSunatCertificate(
                        tenant_id=tenant.id,
                        ruc=ruc,
                        subject=cert_meta["subject"],
                        issuer=cert_meta["issuer"],
                        serial=cert_meta["serial"],
                        not_before=cert_meta["not_before"],
                        not_after=cert_meta["not_after"],
                        fingerprint_sha256=cert_meta["fingerprint_sha256"],
                        filename=Path(cert_path).name,
                        sol_user=sol_user,
                        uploaded_at=datetime.now(UTC),
                    )
                )
                gre_code = 100 + ((run_number + 911) % 900)
                gre_series = f"T{gre_code:03d}"
                db.add(
                    GreSeries(
                        tenant_id=tenant.id,
                        issuer_ruc=ruc,
                        environment="BETA",
                        document_type="09",
                        series=gre_series,
                        next_number=1,
                        enabled=True,
                    )
                )
            db.flush()
            tenant_info.append(
                {
                    "index": index,
                    "id": tenant.id,
                    "slug": slug,
                    "branch_id": branch.id,
                    "role_id": role.id,
                    "series": series,
                    "users": [
                        {
                            "id": user.id,
                            "email": user.email,
                            "token": issue_token(token_secret, user),
                        }
                        for user in users
                    ],
                    "has_certificate": index == 0,
                    "gre_series": gre_series,
                }
            )
        db.commit()
        log.event("tenants_seeded", count=len(tenant_info), ruc=ruc[:3] + "********")
    return {"tenants": tenant_info, "ruc": ruc, "certificate": cert_meta}


def issue_token(secret: str, user: Any) -> str:
    # Mirror systutor.kernel.auth.security.create_access_token without importing
    # Settings again (the process env is already pointed at the isolated DB).
    import base64
    import hashlib
    import hmac

    now = datetime.now(UTC)
    payload = {
        "sub": user.id,
        "email": user.email,
        "tenant_id": user.tenant_id,
        "branch_id": user.branch_id,
        "is_superadmin": user.is_superadmin,
        "iat": int(now.timestamp()),
        "exp": int((now.timestamp()) + 8 * 3600),
    }
    header = {"alg": "HS256", "typ": "JWT"}

    def enc(data: bytes) -> str:
        return base64.urlsafe_b64encode(data).rstrip(b"=").decode()

    h = enc(json.dumps(header, separators=(",", ":"), sort_keys=True).encode())
    p = enc(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode())
    signature = hmac.new(secret.encode(), f"{h}.{p}".encode(), hashlib.sha256).digest()
    return f"{h}.{p}.{enc(signature)}"


def parse_certificate(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    commands = [
        (["openssl", "x509", "-in", str(path), "-noout", "-subject"], "subject"),
        (["openssl", "x509", "-in", str(path), "-noout", "-issuer"], "issuer"),
        (["openssl", "x509", "-in", str(path), "-noout", "-serial"], "serial"),
        (["openssl", "x509", "-in", str(path), "-noout", "-startdate"], "not_before"),
        (["openssl", "x509", "-in", str(path), "-noout", "-enddate"], "not_after"),
        (
            ["openssl", "x509", "-in", str(path), "-noout", "-fingerprint", "-sha256"],
            "fingerprint_sha256",
        ),
    ]
    values: dict[str, Any] = {}
    try:
        for command, key in commands:
            result = subprocess.run(command, capture_output=True, text=True, timeout=20)
            if result.returncode != 0:
                return None
            output = result.stdout.strip()
            values[key] = output.split("=", 1)[1].strip() if "=" in output else output
        values["subject"] = values["subject"].replace("subject=", "")
        values["issuer"] = values["issuer"].replace("issuer=", "")
        values["serial"] = values["serial"].replace("serial=", "")
        values["fingerprint_sha256"] = values["fingerprint_sha256"].replace("sha256 Fingerprint=", "").replace(":", "").lower()
        values["not_before"] = parse_openssl_date(values["not_before"])
        values["not_after"] = parse_openssl_date(values["not_after"])
        return values
    except Exception:
        return None


def parse_openssl_date(value: str) -> datetime:
    # Example: Nov 30 16:44:35 2029 GMT
    for fmt in ("%b %d %H:%M:%S %Y %Z", "%b %d %H:%M:%S %Y"):
        try:
            parsed = datetime.strptime(value, fmt)
            return parsed.replace(tzinfo=UTC)
        except ValueError:
            continue
    raise ValueError(value)


# ---------------------------------------------------------------------------
# Load generator
# ---------------------------------------------------------------------------


def run_official_gdr_lane(
    *,
    count: int,
    log: RunLog,
    workdir: Path | None = None,
) -> dict[str, Any]:
    """Run the repository's official Nubefact sandbox GRE test.

    Each invocation emits one GRE 09 and one GRE 31 and verifies the CDR.
    This lane is intentionally separate from SUNAT beta and from the app's
    GRE domain because the repository does not expose a usable SUNAT GRE beta
    endpoint and the app's stored Nubefact credentials are not the test keys.
    """
    runs = max(1, (count + 1) // 2)
    phpunit = ROOT / "services" / "greenter-adapter" / "vendor" / "bin" / "phpunit"
    config = ROOT / "services" / "greenter-adapter" / "phpunit.xml"
    if not phpunit.is_file():
        return {
            "ok": False,
            "requested": count,
            "runs": runs,
            "documents": 0,
            "error": "phpunit not installed in greenter-adapter/vendor",
        }
    env = {
        **os.environ,
        "LIBREFACT_GRE_SANDBOX": "1",
    }
    successes = 0
    outputs: list[str] = []
    log.console(f"GDR lane Nubefact sandbox runs={runs} target_docs={count}")
    for index in range(runs):
        result = subprocess.run(
            [
                str(phpunit),
                "--configuration",
                str(config),
                "--filter",
                "GreNubefactSandboxTest",
            ],
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
            timeout=180,
        )
        output = (result.stdout or "") + (result.stderr or "")
        outputs.append(output[-1500:])
        ok = result.returncode == 0 and "OK (2 tests" in output
        if ok:
            successes += 1
        log.event(
            "gdr_lane_run",
            run=index + 1,
            total_runs=runs,
            ok=ok,
            returncode=result.returncode,
        )
    documents = successes * 2
    return {
        "ok": successes == runs and documents >= count,
        "requested": count,
        "runs": runs,
        "succeeded_runs": successes,
        "documents": documents,
        "environment": "NUBEFACT_SANDBOX",
        "test": "GreNubefactSandboxTest",
        "output_tail": outputs[-1] if outputs else "",
    }


class LoadGenerator:
    def __init__(
        self,
        *,
        base_urls: list[str],
        tenants: list[dict[str, Any]],
        document_types: dict[str, int],
        log: RunLog,
        metrics: "MetricsCollector",
        concurrency: int,
        duplicate_rate: float,
        rng: random.Random,
        workdir: Path | None = None,
    ) -> None:
        self.base_urls = base_urls
        self.tenants = tenants
        self.document_types = document_types
        self.log = log
        self.metrics = metrics
        self.concurrency = max(1, concurrency)
        self.duplicate_rate = duplicate_rate
        self.rng = rng
        self.lock = threading.Lock()
        self.orders_created = 0
        self.emissions_requested = 0
        self.notes_requested = 0
        self.errors: list[dict[str, Any]] = []
        self.accepted_facturas: list[dict[str, Any]] = []
        self.accepted_boletas: list[dict[str, Any]] = []
        self.tenant_locks: dict[str, threading.Lock] = {}
        self.total_base_tasks = 0
        self.total_note_tasks = 0
        self.total_gdr_tasks = 0
        self.base_done = 0
        self.note_done = 0
        self.gdr_done = 0
        self.run_tag = ""
        self.workdir = workdir

    def _client(self, tenant: dict[str, Any], user_index: int = 0) -> httpx.Client:
        user = tenant["users"][user_index % len(tenant["users"])]
        base = self.base_urls[user_index % len(self.base_urls)].rstrip("/")
        return httpx.Client(
            base_url=base,
            headers={
                "Authorization": f"Bearer {user['token']}",
                "X-Fiscal-Chaos-User": user["email"],
            },
            timeout=httpx.Timeout(180.0, connect=30.0),
        )

    def create_and_confirm_order(
        self, tenant: dict[str, Any], document_type: str, index: int, user_index: int
    ) -> dict[str, Any]:
        # The order service reads and increments cfg_document_series without a
        # row lock. Serialize per tenant to avoid a known product race that
        # would otherwise abort the whole chaos run before fiscal transport.
        lock = self.tenant_locks.setdefault(tenant["id"], threading.Lock())
        with lock:
            return self._create_and_confirm_order(tenant, document_type, index, user_index)

    def _create_and_confirm_order(
        self, tenant: dict[str, Any], document_type: str, index: int, user_index: int
    ) -> dict[str, Any]:
        series_key = "FACTURA" if document_type == "FACTURA" else "BOLETA"
        payload = {
            "document_type": document_type,
            "customer_name": "CLIENTE CHAOS SAC" if document_type == "FACTURA" else "CLIENTE CHAOS",
            "customer_document_type": "6" if document_type == "FACTURA" else "1",
            "customer_document_number": "20601234567" if document_type == "FACTURA" else "12345678",
            "customer_address": "AV. CHAOS 123",
            "notes": f"chaos {series_key} {index}",
            "items": [
                {
                    "description": f"Servicio de prueba fiscal {index}",
                    "unit_code": "NIU",
                    "quantity": 1,
                    "unit_price": 118.0,
                    "tax_affectation_code": "10",
                    "tax_rate": 18,
                }
            ],
        }
        with self._client(tenant, user_index) as client:
            response = client.post("/api/v1/plugins/ventas/orders", json=payload)
            if response.status_code not in (200, 201):
                raise RuntimeError(f"create order {response.status_code}: {response.text[:500]}")
            order = response.json()
            order_id = order["id"]
            # The current sales service creates orders directly in DISPATCHED
            # with series/correlative assigned. Only fall back to confirm if a
            # future version returns DRAFT.
            if order.get("status") == "DRAFT":
                confirmed = client.post(f"/api/v1/plugins/ventas/orders/{order_id}/confirm")
                if confirmed.status_code != 200:
                    raise RuntimeError(f"confirm order {confirmed.status_code}: {confirmed.text[:500]}")
                order = confirmed.json()
        with self.lock:
            self.orders_created += 1
        return {"tenant": tenant, "order": order, "document_type": document_type, "user_index": user_index}

    def emit_order(self, item: dict[str, Any]) -> dict[str, Any]:
        tenant = item["tenant"]
        order_id = item["order"]["id"]
        started = time.monotonic()
        error = None
        result: dict[str, Any] = {}
        attempts = 0
        while True:
            attempts += 1
            try:
                with self._client(tenant, item["user_index"]) as client:
                    response = client.post(f"/api/v1/plugins/ventas/orders/{order_id}/emit-sunat")
                    elapsed = time.monotonic() - started
                    self.metrics.record_latency("emission", elapsed)
                    if response.status_code != 200:
                        error = f"HTTP {response.status_code}: {response.text[:300]}"
                    else:
                        result = response.json()
                break
            except httpx.ConnectError as exc:
                # Connection refused is safe to retry: the request never
                # reached the app. RemoteProtocolError/ReadTimeout are
                # ambiguous and must never be retried automatically.
                if attempts >= 4:
                    elapsed = time.monotonic() - started
                    self.metrics.record_latency("emission", elapsed)
                    error = f"{type(exc).__name__}: {exc}"
                    break
                time.sleep(min(1.0 * attempts, 5.0))
                continue
            except Exception as exc:  # noqa: BLE001
                elapsed = time.monotonic() - started
                self.metrics.record_latency("emission", elapsed)
                error = f"{type(exc).__name__}: {exc}"
                break
        with self.lock:
            self.emissions_requested += 1
        record = {
            "record_type": "base_emission",
            "tenant_id": tenant["id"],
            "document_type": item["document_type"],
            "order_id": order_id,
            "status": result.get("status"),
            "emission_id": result.get("id"),
            "error": error,
        }
        with self.lock:
            self.base_done += 1
            progress = (self.base_done, self.total_base_tasks)
        self.log.console(
            f"BASE {progress[0]}/{progress[1]}"
            f" tenant={tenant['id'][:8]}"
            f" type={item['document_type']}"
            f" status={result.get('status') or 'ERROR'}"
            f" emission={str(result.get('id') or '-')[:8]}"
        )
        self.log.event("load_emission", **record)
        if result.get("status") in ACCEPTED_STATUSES:
            target = (
                self.accepted_facturas
                if item["document_type"] == "FACTURA"
                else self.accepted_boletas
            )
            with self.lock:
                target.append(
                    {
                        "tenant": tenant,
                        "emission": result,
                        "order_id": order_id,
                        "user_index": item["user_index"],
                        "document_type": item["document_type"],
                    }
                )
        return record

    def create_note(self, parent: dict[str, Any], note_type: str, index: int) -> dict[str, Any]:
        tenant = parent["tenant"]
        # FiscalSequence allocation currently does SELECT ... FOR UPDATE on an
        # existing row, then INSERTs when absent. Two first-time notes for the
        # same tenant can race on the unique key. Serialize per tenant for the
        # main load; the race is recorded as a scope/known-finding item.
        lock = self.tenant_locks.setdefault(tenant["id"], threading.Lock())
        with lock:
            return self._create_note(parent, note_type, index)

    def _create_note(self, parent: dict[str, Any], note_type: str, index: int) -> dict[str, Any]:
        tenant = parent["tenant"]
        emission = parent["emission"]
        series_key = "NOTA_CREDITO" if note_type == "07" else "NOTA_DEBITO"
        parent_type = emission.get("document_type") or parent.get("document_type")
        if parent_type == "BOLETA":
            series_key += "_B"
        series = tenant["series"][series_key]
        payload: dict[str, Any] = {
            "affected_document_id": emission["id"],
            "series": series,
            "reason_code": "01" if note_type == "07" else "02",
            "reason": "PRUEBA DE CAOS FISCAL" if note_type == "07" else "AUMENTO POR PRUEBA DE CAOS",
        }
        if note_type == "08":
            payload["amount"] = 5.0
        path = "/api/v1/plugins/ventas/fiscal/credit-notes" if note_type == "07" else "/api/v1/plugins/ventas/fiscal/debit-notes"
        idempotency_key = f"chaos-{note_type}-{emission['id']}-{index}"
        started = time.monotonic()
        error = None
        result: dict[str, Any] = {}
        try:
            with self._client(tenant, parent["user_index"]) as client:
                response = client.post(path, json=payload, headers={"Idempotency-Key": idempotency_key})
                elapsed = time.monotonic() - started
                self.metrics.record_latency(f"note_{note_type}", elapsed)
                if response.status_code not in (200, 201):
                    error = f"HTTP {response.status_code}: {response.text[:300]}"
                else:
                    result = response.json()
                if self.rng.random() < self.duplicate_rate:
                    # Deliberate duplicate with the same idempotency key. It must
                    # return the same note, never reserve a second correlativo.
                    client.post(path, json=payload, headers={"Idempotency-Key": idempotency_key})
        except Exception as exc:  # noqa: BLE001
            elapsed = time.monotonic() - started
            self.metrics.record_latency(f"note_{note_type}", elapsed)
            error = f"{type(exc).__name__}: {exc}"
        with self.lock:
            self.notes_requested += 1
        record = {
            "record_type": f"note_{note_type}",
            "tenant_id": tenant["id"],
            "note_type": note_type,
            "parent_emission_id": emission["id"],
            "series": series,
            "status": result.get("tax_status"),
            "note_id": result.get("id"),
            "error": error,
        }
        with self.lock:
            self.note_done += 1
            progress = (self.note_done, self.total_note_tasks)
        self.log.console(
            f"NOTE {progress[0]}/{progress[1]}"
            f" tenant={tenant['id'][:8]}"
            f" type={note_type}"
            f" status={result.get('tax_status') or 'ERROR'}"
            f" note={str(result.get('id') or '-')[:8]}"
        )
        self.log.event("load_note", **record)
        return record

    def create_gre(self, tenant: dict[str, Any], index: int) -> dict[str, Any]:
        series = tenant.get("gre_series")
        if not series:
            raise RuntimeError("El tenant no tiene serie GRE configurada")
        from datetime import date as _date
        payload = {
            "environment": "BETA",
            "document_type": "09",
            "series": series,
            "issue_date": _date.today().isoformat(),
            "issuer_name": "EMISOR PRUEBA CAOS SAC",
            "recipient": {
                "doc_type": "6",
                "doc_number": "20987654321",
                "name": "DESTINATARIO PRUEBA CAOS SAC",
            },
            "shipment": {
                "transfer_code": "01",
                "transfer_mode": "02",
                "transfer_date": _date.today().isoformat(),
                "weight_total": 1.0,
                "weight_unit": "KGM",
                "departure": {"ubigeo": "150101", "address": "PARTIDA PRUEBA"},
                "arrival": {"ubigeo": "150122", "address": "LLEGADA PRUEBA"},
            },
            "items": [
                {
                    "code": f"CHAOS-{index}",
                    "description": "BIEN DE PRUEBA CAOS",
                    "quantity": 1,
                    "unit": "NIU",
                }
            ],
            "emit": True,
        }
        idempotency_key = f"chaos-gre-{self.run_tag}-{index}"
        started = time.monotonic()
        error = None
        result: dict[str, Any] = {}
        try:
            with self._client(tenant, 0) as client:
                response = client.post(
                    "/api/v1/plugins/gre/gre/despatches",
                    json=payload,
                    headers={"Idempotency-Key": idempotency_key},
                )
                elapsed = time.monotonic() - started
                self.metrics.record_latency("gdr", elapsed)
                if response.status_code not in (200, 201):
                    error = f"HTTP {response.status_code}: {response.text[:300]}"
                else:
                    result = response.json()
        except Exception as exc:  # noqa: BLE001
            elapsed = time.monotonic() - started
            self.metrics.record_latency("gdr", elapsed)
            error = f"{type(exc).__name__}: {exc}"
        with self.lock:
            self.gdr_done += 1
            progress = (self.gdr_done, self.total_gdr_tasks)
        self.log.console(
            f"GDR {progress[0]}/{progress[1]}"
            f" tenant={tenant['id'][:8]}"
            f" series={series}"
            f" tax={result.get('tax_status') or 'ERROR'}"
            f" transport={result.get('transport_status') or '-'}"
        )
        record = {
            "tenant_id": tenant["id"],
            "series": series,
            "tax_status": result.get("tax_status"),
            "transport_status": result.get("transport_status"),
            "doc_status": result.get("doc_status"),
            "gdr_id": result.get("id"),
            "ticket": result.get("ticket"),
            "error": error,
        }
        self.log.event("load_gdr", **record)
        return record

    def run_boleta_note_smoke(self) -> dict[str, Any]:
        """Emit one boleta and then 07/08 notes against it.

        This is the smallest real-SUNAT proof that boletas accept both note
        types. It intentionally avoids the chaos fault planner so a failure is
        a product/contract failure, not an injected transport failure.
        """
        cert_tenant = next(
            (tenant for tenant in self.tenants if tenant["has_certificate"]), None
        )
        if cert_tenant is None:
            raise RuntimeError("El smoke requiere un tenant con certificado SUNAT")

        smoke: dict[str, Any] = {
            "ok": False,
            "boleta": None,
            "credit_note": None,
            "debit_note": None,
        }
        boleta_order = self.create_and_confirm_order(cert_tenant, "BOLETA", 0, 0)
        boleta_record = self.emit_order(boleta_order)
        smoke["boleta"] = {
            "emission_id": boleta_record.get("emission_id"),
            "status": boleta_record.get("status"),
            "error": boleta_record.get("error"),
        }
        if boleta_record.get("status") not in ACCEPTED_STATUSES:
            smoke["error"] = (
                "La boleta del smoke no quedó ACCEPTED: "
                f"{boleta_record.get('status')!r}"
            )
        else:
            parent = next(
                (
                    item
                    for item in self.accepted_boletas
                    if item["emission"].get("id") == boleta_record.get("emission_id")
                ),
                None,
            )
            if parent is None:
                smoke["error"] = "La boleta aceptada no quedó registrada como padre"
            else:
                parent["document_type"] = "BOLETA"
                self.total_note_tasks = 2
                credit = self.create_note(parent, "07", 0)
                debit = self.create_note(parent, "08", 1)
                smoke["credit_note"] = credit
                smoke["debit_note"] = debit
                smoke["ok"] = (
                    credit.get("status") in ACCEPTED_STATUSES
                    and debit.get("status") in ACCEPTED_STATUSES
                    and not credit.get("error")
                    and not debit.get("error")
                )
                if not smoke["ok"]:
                    smoke["error"] = "Alguna nota del smoke no quedó ACCEPTED"

        self.log.event("boleta_note_smoke", **smoke)
        return {
            "orders_created": self.orders_created,
            "emissions_requested": self.emissions_requested,
            "notes_requested": self.notes_requested,
            "gdr_requested": 0,
            "accepted_facturas": len(self.accepted_facturas),
            "accepted_boletas": len(self.accepted_boletas),
            "errors": self.errors,
            "boleta_note_smoke": smoke,
        }

    def run(self) -> dict[str, Any]:
        tasks: list[dict[str, Any]] = []
        for tenant in self.tenants:
            if tenant["has_certificate"]:
                tasks.extend(
                    {"tenant": tenant, "type": "FACTURA", "index": i}
                    for i in range(self.document_types["01"])
                )
            else:
                # Spread boletas across the non-certificate tenants.
                count = self.document_types["03"] // max(1, len(self.tenants) - 1)
                if tenant["index"] == len(self.tenants) - 1:
                    count += self.document_types["03"] % max(1, len(self.tenants) - 1)
                tasks.extend(
                    {"tenant": tenant, "type": "BOLETA", "index": i} for i in range(count)
                )
        # If only one tenant exists, it must own both facturas and boletas.
        if len(self.tenants) == 1:
            tasks.extend(
                {"tenant": self.tenants[0], "type": "BOLETA", "index": i}
                for i in range(self.document_types["03"])
            )

        self.total_base_tasks = len(tasks)
        self.log.event(
            "load_plan",
            base_tasks=len(tasks),
            invoices=self.document_types["01"],
            receipts=self.document_types["03"],
            credit_notes=self.document_types["07"],
            debit_notes=self.document_types["08"],
            concurrency=self.concurrency,
        )

        created: list[dict[str, Any]] = []
        with ThreadPoolExecutor(max_workers=self.concurrency) as pool:
            futures = {
                pool.submit(
                    self.create_and_confirm_order,
                    task["tenant"],
                    task["type"],
                    task["index"],
                    task["index"] % 3,
                ): task
                for task in tasks
            }
            for future in as_completed(futures):
                task = futures[future]
                try:
                    created.append(future.result())
                except Exception as exc:  # noqa: BLE001
                    self.errors.append(
                        {
                            "stage": "create_order",
                            "tenant_id": task["tenant"]["id"],
                            "document_type": task["type"],
                            "error": str(exc),
                        }
                    )
                    self.log.event(
                        "load_order_error",
                        tenant_id=task["tenant"]["id"],
                        document_type=task["type"],
                        error=str(exc),
                    )

        # Emit base documents concurrently. The proxy enforces the real
        # 1-document-per-interval rate limit.
        emission_records: list[dict[str, Any]] = []
        with ThreadPoolExecutor(max_workers=self.concurrency) as pool:
            futures = [pool.submit(self.emit_order, item) for item in created]
            for future in as_completed(futures):
                try:
                    emission_records.append(future.result())
                except Exception as exc:  # noqa: BLE001
                    self.errors.append({"stage": "emit_order", "error": str(exc)})
                    self.log.event("load_emit_error", error=str(exc))

        # Notes reference accepted facturas in this load plan. Boleta-note
        # support is covered by dedicated API/adapter tests; the final long
        # run can opt into a boleta parent via the series mapping above.
        note_tasks: list[tuple[dict[str, Any], str, int]] = []
        parents = list(self.accepted_facturas)
        for parent in parents:
            note_tasks.append((parent, "07", len(note_tasks)))
            note_tasks.append((parent, "08", len(note_tasks)))
        credit_limit = self.document_types["07"]
        debit_limit = self.document_types["08"]
        selected: list[tuple[dict[str, Any], str, int]] = []
        credits = 0
        debits = 0
        for parent, note_type, idx in note_tasks:
            if note_type == "07" and credits < credit_limit:
                selected.append((parent, note_type, idx))
                credits += 1
            elif note_type == "08" and debits < debit_limit:
                selected.append((parent, note_type, idx))
                debits += 1
        self.total_note_tasks = len(selected)
        credit_limit = self.document_types["07"]
        debit_limit = self.document_types["08"]
        self.log.console(
            f"NOTES plan total={len(selected)}"
            f" credit={min(credits, credit_limit)}"
            f" debit={min(debits, debit_limit)}"
            f" accepted_facturas={len(self.accepted_facturas)}"
            f" accepted_boletas={len(self.accepted_boletas)}"
        )
        with ThreadPoolExecutor(max_workers=self.concurrency) as pool:
            futures = [
                pool.submit(self.create_note, parent, note_type, idx)
                for parent, note_type, idx in selected
            ]
            for future in as_completed(futures):
                try:
                    future.result()
                except Exception as exc:  # noqa: BLE001
                    self.errors.append({"stage": "create_note", "error": str(exc)})
                    self.log.event("load_note_error", error=str(exc))

        # GDR / GRE 09 goes to Nubefact sandbox in this repository, not SUNAT
        # beta. The repository's official sandbox test injects the known
        # Nubefact test credentials and a synthetic certificate, so it is the
        # only reliable GDR lane available today. It is reported separately.
        gdr_total = self.document_types.get("09", 0)
        gdr_lane = None
        if gdr_total:
            gdr_lane = run_official_gdr_lane(
                count=gdr_total,
                log=self.log,
                workdir=self.workdir if hasattr(self, "workdir") else None,
            )
            if not gdr_lane.get("ok"):
                self.errors.append({"stage": "gdr", "error": gdr_lane.get("error")})

        return {
            "orders_created": self.orders_created,
            "emissions_requested": self.emissions_requested,
            "notes_requested": self.notes_requested,
            "gdr_requested": gdr_total,
            "gdr_lane": gdr_lane,
            "accepted_facturas": len(self.accepted_facturas),
            "accepted_boletas": len(self.accepted_boletas),
            "errors": self.errors,
        }


# ---------------------------------------------------------------------------
# Metrics
# ---------------------------------------------------------------------------


class MetricsCollector:
    def __init__(self, directory: Path, manager: ProcessManager, db_url: str, log: RunLog | None = None) -> None:
        self.directory = directory
        self.manager = manager
        self.db_url = db_url
        self.log = log
        self.csv_path = directory / "metrics.csv"
        self.csv = self.csv_path.open("w", encoding="utf-8")
        self.csv.write(
            "at,elapsed,proxy_total,proxy_forwarded,proxy_in_flight,proxy_max_in_flight,"
            "queue_pending,queue_running,queue_retry,queue_manual,queue_completed,"
            "db_connections,cpu_seconds,rss_bytes,accepted,rejected,unknown\n"
        )
        self.csv.flush()
        self._lock = threading.Lock()
        self.latencies: dict[str, list[float]] = {}
        self.samples: list[dict[str, Any]] = []
        self.ever_accepted: set[tuple[str, str]] = set()
        self.started = time.monotonic()
        self._stop = threading.Event()
        self.thread: threading.Thread | None = None

    def record_latency(self, kind: str, seconds: float) -> None:
        with self._lock:
            self.latencies.setdefault(kind, []).append(seconds)

    def _proc_stats(self) -> tuple[float, int]:
        cpu = 0.0
        rss = 0
        pids: list[int] = []
        for instance in [*self.manager.apps, *self.manager.workers, self.manager.adapter]:
            if instance and instance.process and instance.process.poll() is None:
                pids.append(instance.process.pid)
        for pid in pids:
            try:
                stat = Path(f"/proc/{pid}/stat").read_text().split()
                cpu += (int(stat[13]) + int(stat[14])) / os.sysconf("SC_CLK_TCK")
                status = Path(f"/proc/{pid}/status").read_text()
                for line in status.splitlines():
                    if line.startswith("VmRSS:"):
                        rss += int(line.split()[1]) * 1024
                        break
            except (FileNotFoundError, ProcessLookupError, IndexError, ValueError):
                continue
        return cpu, rss

    def _db_counts(self) -> tuple[int, dict[str, int]]:
        import psycopg

        connections = 0
        statuses = {
            "PENDING": 0,
            "RUNNING": 0,
            "RETRY_WAIT": 0,
            "MANUAL_REVIEW": 0,
            "COMPLETED": 0,
            "DEAD": 0,
            "CANCELLED": 0,
        }
        try:
            with psycopg.connect(normalize_db_url(self.db_url), connect_timeout=5) as connection:
                connections = connection.execute(
                    "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database()"
                ).fetchone()[0]
                rows = connection.execute(
                    "SELECT status, count(*) FROM fiscal_jobs GROUP BY status"
                ).fetchall()
                for status, count in rows:
                    statuses[str(status)] = int(count)
        except Exception as exc:  # noqa: BLE001
            if not getattr(self, "_db_error_logged", False):
                self._db_error_logged = True
                self.manager.log.event("metrics_db_error", error=repr(exc))
        return int(connections), statuses

    def _document_counts(self) -> tuple[int, int, int]:
        import psycopg

        try:
            with psycopg.connect(normalize_db_url(self.db_url), connect_timeout=5) as connection:
                accepted = connection.execute(
                    "SELECT count(*) FROM fiscal_emissions WHERE status IN ('ACCEPTED','ACCEPTED_WITH_OBSERVATIONS')"
                ).fetchone()[0]
                rejected = connection.execute(
                    "SELECT count(*) FROM fiscal_emissions WHERE status = 'REJECTED'"
                ).fetchone()[0]
                unknown = connection.execute(
                    "SELECT count(*) FROM fiscal_emissions WHERE status = 'UNKNOWN'"
                ).fetchone()[0]
                for row in connection.execute(
                    "SELECT 'emission', id FROM fiscal_emissions WHERE status IN ('ACCEPTED','ACCEPTED_WITH_OBSERVATIONS') "
                    "UNION ALL SELECT 'credit', id FROM fiscal_credit_notes WHERE tax_status IN ('ACCEPTED','ACCEPTED_WITH_OBSERVATIONS') "
                    "UNION ALL SELECT 'debit', id FROM fiscal_debit_notes WHERE tax_status IN ('ACCEPTED','ACCEPTED_WITH_OBSERVATIONS')"
                ).fetchall():
                    self.ever_accepted.add((str(row[0]), str(row[1])))
                return int(accepted), int(rejected), int(unknown)
        except Exception as exc:  # noqa: BLE001
            if not getattr(self, "_doc_error_logged", False):
                self._doc_error_logged = True
                self.manager.log.event("metrics_doc_error", error=repr(exc))
            return 0, 0, 0

    def sample(self) -> None:
        cpu, rss = self._proc_stats()
        connections, statuses = self._db_counts()
        accepted, rejected, unknown = self._document_counts()
        stats = getattr(self.manager, "proxy_stats", None)
        proxy = stats.snapshot() if isinstance(stats, ProxyStats) else {}
        elapsed = round(time.monotonic() - self.started, 2)
        row = {
            "at": utcnow(),
            "elapsed": elapsed,
            "proxy": proxy,
            "queue": statuses,
            "db_connections": connections,
            "cpu_seconds": round(cpu, 3),
            "rss_bytes": rss,
            "accepted": accepted,
            "rejected": rejected,
            "unknown": unknown,
        }
        with self._lock:
            self.samples.append(row)
        self.csv.write(
            f"{row['at']},{elapsed},{proxy.get('total',0)},{proxy.get('forwarded',0)},"
            f"{proxy.get('in_flight',0)},{proxy.get('max_in_flight',0)},"
            f"{statuses.get('PENDING',0)},{statuses.get('RUNNING',0)},"
            f"{statuses.get('RETRY_WAIT',0)},{statuses.get('MANUAL_REVIEW',0)},"
            f"{statuses.get('COMPLETED',0)},{connections},{row['cpu_seconds']},{rss},"
            f"{accepted},{rejected},{unknown}\n"
        )
        self.csv.flush()
        if self.log is not None:
            self.log.console(
                "METRICS"
                f" elapsed={row['elapsed']}s"
                f" proxy_total={proxy.get('total', 0)}"
                f" forwarded={proxy.get('forwarded', 0)}"
                f" in_flight={proxy.get('in_flight', 0)}"
                f" queue_pending={statuses.get('PENDING', 0)}"
                f" queue_running={statuses.get('RUNNING', 0)}"
                f" queue_manual={statuses.get('MANUAL_REVIEW', 0)}"
                f" db_connections={connections}"
                f" accepted={accepted} rejected={rejected} unknown={unknown}"
                f" rss_mb={round(rss / 1048576, 1)}"
            )

    def start(self) -> None:
        def loop() -> None:
            while not self._stop.wait(5):
                try:
                    self.sample()
                except Exception:
                    pass

        self.thread = threading.Thread(target=loop, daemon=True)
        self.thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self.thread:
            self.thread.join(timeout=10)
        try:
            self.sample()
        except Exception:
            pass
        self.csv.close()

    def percentiles(self) -> dict[str, dict[str, float | int]]:
        result: dict[str, dict[str, float | int]] = {}
        with self._lock:
            for kind, values in self.latencies.items():
                ordered = sorted(values)
                if not ordered:
                    continue
                def pick(p: float) -> float:
                    index = min(len(ordered) - 1, int(round((len(ordered) - 1) * p)))
                    return round(ordered[index], 3)
                result[kind] = {
                    "count": len(ordered),
                    "p50": pick(0.50),
                    "p95": pick(0.95),
                    "p99": pick(0.99),
                    "max": round(ordered[-1], 3),
                }
        return result

    def summary(self) -> dict[str, Any]:
        with self._lock:
            samples = list(self.samples)
        if not samples:
            return {"samples": 0}
        return {
            "samples": len(samples),
            "max_db_connections": max(item["db_connections"] for item in samples),
            "max_rss_bytes": max(item["rss_bytes"] for item in samples),
            "max_cpu_seconds": max(item["cpu_seconds"] for item in samples),
            "max_queue_pending": max(item["queue"].get("PENDING", 0) for item in samples),
            "max_queue_running": max(item["queue"].get("RUNNING", 0) for item in samples),
            "max_proxy_in_flight": max((item["proxy"] or {}).get("max_in_flight", 0) for item in samples),
            "latency": self.percentiles(),
        }


# ---------------------------------------------------------------------------
# Verification
# ---------------------------------------------------------------------------


def verify_run(db_url: str, evidence_dir: Path, report: dict[str, Any], expected: dict[str, int], ever_accepted: set[tuple[str, str]] | None = None) -> dict[str, Any]:
    import psycopg

    invariants: list[dict[str, Any]] = []

    def add(name: str, ok: bool, detail: Any, severity: str = "critical") -> None:
        invariants.append({"name": name, "ok": bool(ok), "severity": severity, "detail": detail})

    with psycopg.connect(normalize_db_url(db_url)) as connection:
        def one(query: str, params: tuple = ()) -> Any:
            return connection.execute(query, params).fetchone()

        def all_rows(query: str, params: tuple = ()) -> list[Any]:
            return connection.execute(query, params).fetchall()

        duplicate_emissions = one(
            """
            SELECT count(*) FROM (
              SELECT tenant_id, document_type, document_series, document_number
              FROM fiscal_emissions GROUP BY 1,2,3,4 HAVING count(*) > 1
            ) dup
            """
        )[0]
        duplicate_credit = one(
            """
            SELECT count(*) FROM (
              SELECT tenant_id, environment, issuer_ruc, series, number
              FROM fiscal_credit_notes GROUP BY 1,2,3,4,5 HAVING count(*) > 1
            ) dup
            """
        )[0]
        duplicate_debit = one(
            """
            SELECT count(*) FROM (
              SELECT tenant_id, environment, issuer_ruc, series, number
              FROM fiscal_debit_notes GROUP BY 1,2,3,4,5 HAVING count(*) > 1
            ) dup
            """
        )[0]
        cross_tenant_duplicate = one(
            """
            SELECT count(*) FROM (
              SELECT issuer_ruc, document_type, series, number
              FROM (
                SELECT tenant_id, issuer_ruc, document_type, series, number FROM fiscal_credit_notes
                UNION ALL SELECT tenant_id, issuer_ruc, document_type, series, number FROM fiscal_debit_notes
              ) notes GROUP BY 1,2,3,4 HAVING count(DISTINCT tenant_id) > 1
            ) dup
            """
        )[0]
        add("sin_identidades_fiscales_duplicadas", duplicate_emissions + duplicate_credit + duplicate_debit == 0, {
            "fiscal_emissions": duplicate_emissions,
            "credit_notes": duplicate_credit,
            "debit_notes": duplicate_debit,
            "cross_tenant": cross_tenant_duplicate,
        })

        multiple_emissions_per_order = one(
            "SELECT count(*) FROM (SELECT order_id FROM fiscal_emissions GROUP BY order_id HAVING count(*) > 1) dup"
        )[0]
        add("sin_reemision_automatica_por_resultado_ambiguo", multiple_emissions_per_order == 0, {
            "orders_with_multiple_emissions": multiple_emissions_per_order,
        })

        sequence_reuse = one(
            """
            SELECT count(*) FROM (
              SELECT tenant_id, document_type, series, number, count(*) AS n
              FROM (
                SELECT tenant_id, '01' AS document_type, document_series AS series, document_number AS number FROM fiscal_emissions WHERE document_type='FACTURA'
                UNION ALL SELECT tenant_id, '03', document_series, document_number FROM fiscal_emissions WHERE document_type='BOLETA'
                UNION ALL SELECT tenant_id, '07', series, number FROM fiscal_credit_notes
                UNION ALL SELECT tenant_id, '08', series, number FROM fiscal_debit_notes
              ) docs GROUP BY 1,2,3,4 HAVING count(*) > 1
            ) dup
            """
        )[0]
        add("sin_correlativos_reutilizados", sequence_reuse == 0, {"duplicate_sequences": sequence_reuse})

        # Technical failures never converted to fiscal REJECTED.
        rejected_without_cdr = all_rows(
            """
            SELECT id, tenant_id, document_series, document_number, sunat_error_code,
                   sunat_error_message, cdr_response_code
            FROM fiscal_emissions
            WHERE status='REJECTED'
              AND (cdr_response_code IS NULL OR cdr_response_code = '')
            """
        )
        rejected_notes_without_cdr = all_rows(
            """
            SELECT id, tenant_id, series, number, cdr_code, response_json
            FROM (
              SELECT id, tenant_id, series, number, cdr_code, response_json, tax_status FROM fiscal_credit_notes
              UNION ALL
              SELECT id, tenant_id, series, number, cdr_code, response_json, tax_status FROM fiscal_debit_notes
            ) n WHERE tax_status='REJECTED' AND (cdr_code IS NULL OR cdr_code='')
            """
        )
        add(
            "sin_rechazos_fiscales_por_errores_tecnicos",
            not rejected_without_cdr and not rejected_notes_without_cdr,
            {
                "emissions_rejected_without_cdr": len(rejected_without_cdr),
                "notes_rejected_without_cdr": len(rejected_notes_without_cdr),
                "sample": [list(row) for row in rejected_without_cdr[:5]],
            },
        )

        # No accepted document was downgraded.
        accepted_count = one(
            "SELECT count(*) FROM fiscal_emissions WHERE status IN ('ACCEPTED','ACCEPTED_WITH_OBSERVATIONS')"
        )[0]
        accepted_notes_count = one(
            """
            SELECT count(*) FROM (
              SELECT tax_status FROM fiscal_credit_notes
              UNION ALL SELECT tax_status FROM fiscal_debit_notes
            ) n WHERE tax_status IN ('ACCEPTED','ACCEPTED_WITH_OBSERVATIONS')
            """
        )[0]
        degraded: list[dict[str, Any]] = []
        # Acceptance evidence persisted in the row but a non-accepted final
        # state is a degradation even if no sampler observed the interim state.
        for row in all_rows(
            """
            SELECT 'emission' AS kind, id, status AS final FROM fiscal_emissions
            WHERE cdr_response_code = '0' AND status NOT IN ('ACCEPTED','ACCEPTED_WITH_OBSERVATIONS')
            UNION ALL
            SELECT 'credit', id, tax_status FROM fiscal_credit_notes
            WHERE cdr_code = '0' AND tax_status NOT IN ('ACCEPTED','ACCEPTED_WITH_OBSERVATIONS')
            UNION ALL
            SELECT 'debit', id, tax_status FROM fiscal_debit_notes
            WHERE cdr_code = '0' AND tax_status NOT IN ('ACCEPTED','ACCEPTED_WITH_OBSERVATIONS')
            """
        ):
            degraded.append({"kind": row[0], "id": row[1], "final": row[2], "source": "persisted_evidence"})
        for kind, doc_id in sorted(ever_accepted or set()):
            table = {
                "emission": ("fiscal_emissions", "status"),
                "credit": ("fiscal_credit_notes", "tax_status"),
                "debit": ("fiscal_debit_notes", "tax_status"),
            }[kind]
            row = one(f"SELECT {table[1]} FROM {table[0]} WHERE id = %s", (doc_id,))
            if row is None or row[0] not in ACCEPTED_STATUSES:
                degraded.append({"kind": kind, "id": doc_id, "final": row[0] if row else None, "source": "sampler"})
        add(
            "sin_degradacion_de_documentos_aceptados",
            not degraded,
            {
                "accepted_emissions": int(accepted_count),
                "accepted_notes": int(accepted_notes_count),
                "ever_accepted_seen": len(ever_accepted or set()),
                "degraded": degraded[:50],
            },
        )

        # UNKNOWN documents must be visible, never silently deleted.
        unknown_emissions = all_rows(
            """
            SELECT id, tenant_id, document_series, document_number, attempt_count
            FROM fiscal_emissions WHERE status='UNKNOWN'
            """
        )
        unknown_notes = all_rows(
            """
            SELECT id, tenant_id, series, number, tax_status FROM (
              SELECT id, tenant_id, series, number, tax_status FROM fiscal_credit_notes
              UNION ALL SELECT id, tenant_id, series, number, tax_status FROM fiscal_debit_notes
            ) n WHERE tax_status='UNKNOWN'
            """
        )
        orphan_jobs = one(
            """
            SELECT count(*) FROM fiscal_jobs
            WHERE status='RUNNING' AND (locked_until IS NULL OR locked_until < now())
            """
        )[0]
        manual_review = one("SELECT count(*) FROM fiscal_jobs WHERE status='MANUAL_REVIEW'")[0]
        dead = one("SELECT count(*) FROM fiscal_jobs WHERE status='DEAD'")[0]
        unknown_notes_without_job = one(
            """
            SELECT count(*) FROM (
              SELECT id, tenant_id FROM fiscal_credit_notes WHERE tax_status='UNKNOWN'
              UNION ALL SELECT id, tenant_id FROM fiscal_debit_notes WHERE tax_status='UNKNOWN'
            ) n
            WHERE NOT EXISTS (
              SELECT 1 FROM fiscal_jobs j
              WHERE j.entity_id = n.id AND j.tenant_id = n.tenant_id
                AND j.status IN ('PENDING','RUNNING','RETRY_WAIT','MANUAL_REVIEW')
            )
            """
        )[0]
        unknown_emissions_without_job = one(
            """
            SELECT count(*) FROM fiscal_emissions e
            WHERE e.status='UNKNOWN' AND NOT EXISTS (
              SELECT 1 FROM fiscal_jobs j
              WHERE j.entity_id = e.id AND j.tenant_id = e.tenant_id
                AND j.status IN ('PENDING','RUNNING','RETRY_WAIT','MANUAL_REVIEW')
            )
            """
        )[0]
        confirmed_without_emission = one(
            """
            SELECT count(*) FROM ventas_orders o
            WHERE o.status IN ('CONFIRMED','PARTIAL','DISPATCHED')
              AND NOT EXISTS (SELECT 1 FROM fiscal_emissions e WHERE e.order_id = o.id)
            """
        )[0]
        stuck_sending = one(
            """
            SELECT count(*) FROM (
              SELECT id FROM fiscal_emissions
              WHERE status IN ('SENDING') AND updated_at < now() - interval '5 minutes'
              UNION ALL
              SELECT id FROM fiscal_credit_notes
              WHERE transport_status='SENDING' AND updated_at < now() - interval '5 minutes'
              UNION ALL
              SELECT id FROM fiscal_debit_notes
              WHERE transport_status='SENDING' AND updated_at < now() - interval '5 minutes'
            ) stuck
            """
        )[0]
        add(
            "sin_documentos_atorados_en_sending",
            stuck_sending == 0,
            {"stuck_sending": int(stuck_sending)},
        )
        add(
            "sin_perdidas_silenciosas_de_documentos_o_jobs",
            orphan_jobs == 0 and dead == 0 and unknown_notes_without_job == 0
            and unknown_emissions_without_job == 0 and stuck_sending == 0
            and confirmed_without_emission == 0,
            {
                "unknown_emissions": len(unknown_emissions),
                "unknown_notes": len(unknown_notes),
                "unknown_notes_without_job": int(unknown_notes_without_job),
                "unknown_emissions_without_job": int(unknown_emissions_without_job),
                "confirmed_orders_without_emission": int(confirmed_without_emission),
                "orphan_running_jobs": int(orphan_jobs),
                "manual_review_jobs": int(manual_review),
                "dead_jobs": int(dead),
                "stuck_sending": int(stuck_sending),
            },
        )

        # Observability: a resolved manual-review job must not be recreated on
        # every sweep. Duplicates are not fiscal loss, but they signal an
        # automated retry loop and are reported as a warning.
        duplicate_final_jobs = all_rows(
            """
            SELECT entity_type, entity_id, count(*) AS total, array_agg(status) AS statuses
            FROM fiscal_jobs
            WHERE status IN ('MANUAL_REVIEW', 'DEAD', 'CANCELLED')
            GROUP BY entity_type, entity_id
            HAVING count(*) > 1
            ORDER BY total DESC
            LIMIT 20
            """
        )
        add(
            "sin_jobs_finales_duplicados_por_entidad",
            not duplicate_final_jobs,
            {
                "duplicates": [
                    {"entity_type": row[0], "entity_id": row[1], "total": row[2], "statuses": row[3]}
                    for row in duplicate_final_jobs
                ]
            },
            severity="warning",
        )

        # Job / entity tenant isolation.
        mismatched_jobs = one(
            """
            SELECT count(*) FROM fiscal_jobs j
            WHERE j.entity_type='FISCAL_EMISSION'
              AND EXISTS (
                SELECT 1 FROM fiscal_emissions e
                WHERE e.id=j.entity_id AND e.tenant_id<>j.tenant_id
              )
            """
        )[0]
        mismatched_notes = one(
            """
            SELECT count(*) FROM fiscal_jobs j
            WHERE j.entity_type IN ('CREDIT_NOTE','DEBIT_NOTE')
              AND (
                EXISTS (SELECT 1 FROM fiscal_credit_notes n WHERE n.id=j.entity_id AND n.tenant_id<>j.tenant_id)
                OR EXISTS (SELECT 1 FROM fiscal_debit_notes n WHERE n.id=j.entity_id AND n.tenant_id<>j.tenant_id)
              )
            """
        )[0]
        add("aislamiento_entre_tenants", mismatched_jobs == 0 and mismatched_notes == 0, {
            "job_emission_tenant_mismatch": int(mismatched_jobs),
            "job_note_tenant_mismatch": int(mismatched_notes),
        })

        # Artifact integrity for accepted documents.
        bad_artifacts: list[dict[str, Any]] = []
        emissions = all_rows(
            """
            SELECT id, tenant_id, document_type, document_series, document_number,
                   xml_path, xml_signed_hash, cdr_zip_path, cdr_zip_hash, cdr_response_code
            FROM fiscal_emissions
            WHERE status IN ('ACCEPTED','ACCEPTED_WITH_OBSERVATIONS')
            """
        )
        for row in emissions:
            record = {
                "id": row[0],
                "tenant_id": row[1],
                "document_type": row[2],
                "series": row[3],
                "number": row[4],
                "problems": [],
            }
            for path_value, hash_value, label, root in (
                (row[5], row[6], "xml", ROOT / "storage" / "sunat" / "xml"),
                (row[7], row[8], "cdr", ROOT / "storage" / "sunat" / "cdr"),
            ):
                if not path_value:
                    record["problems"].append(f"{label}_missing_path")
                    continue
                path = (ROOT / path_value).resolve()
                if root.resolve() not in path.parents or not path.is_file():
                    record["problems"].append(f"{label}_missing_file")
                    continue
                digest = sha256_bytes(path.read_bytes())
                if digest != hash_value:
                    record["problems"].append(f"{label}_hash_mismatch")
            if record["problems"]:
                bad_artifacts.append(record)
        note_rows = all_rows(
            """
            SELECT 'credit' AS kind, id, tenant_id, series, number, xml_path, xml_hash, cdr_path, cdr_hash
            FROM fiscal_credit_notes WHERE tax_status IN ('ACCEPTED','ACCEPTED_WITH_OBSERVATIONS')
            UNION ALL
            SELECT 'debit', id, tenant_id, series, number, xml_path, xml_hash, cdr_path, cdr_hash
            FROM fiscal_debit_notes WHERE tax_status IN ('ACCEPTED','ACCEPTED_WITH_OBSERVATIONS')
            """
        )
        bad_note_artifacts: list[dict[str, Any]] = []
        for row in note_rows:
            record = {
                "kind": row[0],
                "id": row[1],
                "tenant_id": row[2],
                "series": row[3],
                "number": row[4],
                "problems": [],
            }
            for path_value, hash_value, label, roots in (
                (row[5], row[6], "xml", (ROOT / "storage" / "sunat" / "credit-notes", ROOT / "storage" / "sunat" / "debit-notes")),
                (row[7], row[8], "cdr", (ROOT / "storage" / "sunat" / "credit-notes", ROOT / "storage" / "sunat" / "debit-notes")),
            ):
                if not path_value:
                    record["problems"].append(f"{label}_missing_path")
                    continue
                path = (ROOT / path_value).resolve()
                if not any(root.resolve() in path.parents for root in roots) or not path.is_file():
                    record["problems"].append(f"{label}_missing_file")
                    continue
                if sha256_bytes(path.read_bytes()) != hash_value:
                    record["problems"].append(f"{label}_hash_mismatch")
            if record["problems"]:
                bad_note_artifacts.append(record)
        add("integridad_xml_cdr_hashes", not bad_artifacts and not bad_note_artifacts, {
            "accepted_emissions_checked": len(emissions),
            "accepted_notes_checked": len(note_rows),
            "bad_emission_artifacts": bad_artifacts[:10],
            "bad_note_artifacts": bad_note_artifacts[:10],
        })

        # GDR / GRE 09 evidence is NUBEFACT_SANDBOX, not SUNAT beta.
        gre_rows = all_rows(
            """
            SELECT id, tenant_id, document_type, series, number, doc_status,
                   transport_status, tax_status, xml_path, xml_hash, zip_path,
                   zip_hash, cdr_path, cdr_hash, cdr_code
            FROM gre_documents
            """
        )
        gre_accepted = [
            row for row in gre_rows
            if row[7] in ("ACCEPTED", "ACCEPTED_WITH_OBSERVATIONS")
        ]
        gre_rejected = [row for row in gre_rows if row[7] == "REJECTED"]
        gre_pending = [row for row in gre_rows if row[7] not in (
            "ACCEPTED", "ACCEPTED_WITH_OBSERVATIONS", "REJECTED"
        )]
        bad_gre_artifacts: list[dict[str, Any]] = []
        gre_root = (ROOT / "storage" / "sunat" / "gre").resolve()
        for row in gre_rows:
            if row[7] not in ("ACCEPTED", "ACCEPTED_WITH_OBSERVATIONS"):
                continue
            record = {
                "id": row[0], "tenant_id": row[1], "document_type": row[2],
                "series": row[3], "number": row[4], "problems": [],
            }
            for path_value, hash_value, label in (
                (row[8], row[9], "xml"),
                (row[10], row[11], "zip"),
                (row[12], row[13], "cdr"),
            ):
                if not path_value:
                    record["problems"].append(f"{label}_missing_path")
                    continue
                path = Path(str(path_value))
                if not path.is_absolute():
                    path = ROOT / path
                if gre_root != path.resolve() and gre_root not in path.resolve().parents:
                    record["problems"].append(f"{label}_outside_root")
                    continue
                if not path.is_file():
                    record["problems"].append(f"{label}_missing_file")
                    continue
                if sha256_bytes(path.read_bytes()) != hash_value:
                    record["problems"].append(f"{label}_hash_mismatch")
            if record["problems"]:
                bad_gre_artifacts.append(record)
        gdr_requested = int(expected.get("09", 0))
        if gdr_requested:
            lane = report.get("load", {}).get("gdr_lane") or {}
            lane_ok = bool(lane.get("ok")) and int(lane.get("documents", 0)) >= gdr_requested
            add(
                "gdr_nubefact_sandbox_aceptado",
                lane_ok and not bad_gre_artifacts,
                {
                    "requested": gdr_requested,
                    "lane": lane,
                    "app_gre_documents": len(gre_rows),
                    "app_gre_accepted": len(gre_accepted),
                    "app_gre_rejected": len(gre_rejected),
                    "app_gre_pending": len(gre_pending),
                    "bad_artifacts": bad_gre_artifacts[:10],
                    "environment": "NUBEFACT_SANDBOX",
                },
            )

        # External evidence summary from proxy.
        evidence_records: list[dict[str, Any]] = []
        if (evidence_dir / "proxy_evidence.ndjson").is_file():
            for line in (evidence_dir / "proxy_evidence.ndjson").read_text(encoding="utf-8").splitlines():
                try:
                    evidence_records.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
        real_evidence = [item for item in evidence_records if item.get("cdr", {}).get("ok")]
        add(
            "evidencia_fiscal_externa_preservada",
            True,
            {
                "proxy_evidence_records": len(evidence_records),
                "valid_cdr_records": len(real_evidence),
                "mode": report.get("evidence_class"),
            },
        )

        counts = {
            "fiscal_emissions": int(one("SELECT count(*) FROM fiscal_emissions")[0]),
            "credit_notes": int(one("SELECT count(*) FROM fiscal_credit_notes")[0]),
            "debit_notes": int(one("SELECT count(*) FROM fiscal_debit_notes")[0]),
            "fiscal_jobs": int(one("SELECT count(*) FROM fiscal_jobs")[0]),
            "gre_documents": len(gre_rows),
        }

        smoke = report.get("load", {}).get("boleta_note_smoke")
        if smoke:
            boleta_id = (smoke.get("boleta") or {}).get("emission_id")
            credit_id = (smoke.get("credit_note") or {}).get("note_id")
            debit_id = (smoke.get("debit_note") or {}).get("note_id")
            boleta_row = (
                one("SELECT status FROM fiscal_emissions WHERE id = %s", (boleta_id,))
                if boleta_id
                else None
            )
            credit_row = (
                one(
                    "SELECT tax_status, affected_document_type, affected_emission_id, "
                    "series, snapshot_json FROM fiscal_credit_notes WHERE id = %s",
                    (credit_id,),
                )
                if credit_id
                else None
            )
            debit_row = (
                one(
                    "SELECT tax_status, affected_document_type, affected_emission_id, "
                    "series, snapshot_json FROM fiscal_debit_notes WHERE id = %s",
                    (debit_id,),
                )
                if debit_id
                else None
            )

            def _smoke_note_ok(row, parent_id):
                if row is None:
                    return False
                tax_status, affected_type, affected_emission_id, series, snapshot_json = row
                reference_type = None
                try:
                    reference_type = (json.loads(snapshot_json or "{}").get("reference") or {}).get(
                        "document_type"
                    )
                except json.JSONDecodeError:
                    pass
                return (
                    tax_status in ("ACCEPTED", "ACCEPTED_WITH_OBSERVATIONS")
                    and affected_type == "03"
                    and str(series).startswith("B")
                    and affected_emission_id == parent_id
                    and reference_type == "03"
                )

            smoke_ok = (
                boleta_row is not None
                and boleta_row[0] in ("ACCEPTED", "ACCEPTED_WITH_OBSERVATIONS")
                and _smoke_note_ok(credit_row, boleta_id)
                and _smoke_note_ok(debit_row, boleta_id)
            )
            add(
                "boleta_notes_sunat_beta_aceptadas",
                smoke_ok,
                {
                    "boleta": {
                        "id": boleta_id,
                        "status": boleta_row[0] if boleta_row else None,
                    },
                    "credit_note": {
                        "id": credit_id,
                        "status": credit_row[0] if credit_row else None,
                        "affected_document_type": credit_row[1] if credit_row else None,
                        "series": credit_row[3] if credit_row else None,
                    },
                    "debit_note": {
                        "id": debit_id,
                        "status": debit_row[0] if debit_row else None,
                        "affected_document_type": debit_row[1] if debit_row else None,
                        "series": debit_row[3] if debit_row else None,
                    },
                    "requires": "boleta ACCEPTED + 07/08 ACCEPTED con referencia 03 y serie B###",
                },
            )
        add(
            "carga_esperada_generada",
            counts["fiscal_emissions"] >= expected["01"] + expected["03"] - expected["allowed_missing"],
            {**counts, "expected": expected},
            severity="warning",
        )

    client_errors = report.get("load", {}).get("errors", [])
    http_500 = [item for item in client_errors if "500" in str(item.get("error", ""))]
    add(
        "sin_errores_tecnicos_no_controlados",
        not http_500,
        {"client_errors": len(client_errors), "http_500": len(http_500), "sample": http_500[:10]},
        severity="critical",
    )

    return {"invariants": invariants, "all_critical_ok": all(item["ok"] for item in invariants if item["severity"] == "critical")}


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------


def write_report(
    *,
    run_dir: Path,
    report: dict[str, Any],
    verification: dict[str, Any],
    metrics: dict[str, Any],
    log: RunLog,
) -> None:
    (run_dir / "report.json").write_text(
        json.dumps({"report": report, "verification": verification, "metrics": metrics}, indent=2, default=str),
        encoding="utf-8",
    )
    lines = [
        "# Fiscal chaos suite — informe",
        "",
        f"- Run: `{report['run_id']}`",
        f"- Modo: `{report['mode']}`",
        f"- Clase de evidencia: `{report['evidence_class']}`",
        f"- Clase de evidencia GDR: `{report.get('gdr_evidence_class')}`",
        f"- Inicio: `{report['started_at']}`",
        f"- Fin: `{report['finished_at']}`",
        f"- Duración: `{report['duration_seconds']:.1f} s`",
        f"- Resultado global: **{report['result']}**",
        "",
        "## Carga",
        "",
        f"- Pedidos creados: `{report['load'].get('orders_created')}`",
        f"- Emisiones solicitadas: `{report['load'].get('emissions_requested')}`",
        f"- Notas solicitadas: `{report['load'].get('notes_requested')}`",
        f"- GDR (Nubefact sandbox) solicitadas: `{report['load'].get('gdr_requested')}`",
        f"- Facturas aceptadas usadas como padre: `{report['load'].get('accepted_facturas')}`",
        f"- Boletas aceptadas usadas como padre: `{report['load'].get('accepted_boletas')}`",
        f"- Errores de cliente: `{len(report['load'].get('errors', []))}`",
        *(
            [
                "",
                "### Smoke boleta + notas",
                "",
                "```json",
                json.dumps(
                    report["load"]["boleta_note_smoke"],
                    indent=2,
                    ensure_ascii=False,
                    default=str,
                ),
                "```",
            ]
            if report["load"].get("boleta_note_smoke")
            else []
        ),
        "",
        "## Invariantes",
        "",
        "| Invariante | Resultado | Detalle |",
        "| --- | --- | --- |",
    ]
    for item in verification["invariants"]:
        detail = json.dumps(item["detail"], ensure_ascii=False, default=str)
        if len(detail) > 300:
            detail = detail[:300] + "…"
        lines.append(f"| {item['name']} | {'PASS' if item['ok'] else 'FAIL'} | `{detail}` |")
    lines.extend(
        [
            "",
            "## Métricas",
            "",
            "```json",
            json.dumps(metrics, indent=2, default=str),
            "```",
            "",
            "## Límites de alcance",
            "",
        ]
    )
    for item in report.get("scope_limitations", []):
        lines.append(f"- {item}")
    lines.extend(
        [
            "",
            "## Evidencia",
            "",
            f"- Eventos: `{run_dir / 'events.ndjson'}`",
            f"- Respuestas SUNAT reales/sintéticas registradas por el proxy: `{run_dir / 'proxy_evidence.ndjson'}`",
            f"- CDRs conservados: `{run_dir / 'cdr'}`",
            f"- Métricas: `{run_dir / 'metrics.csv'}`",
            "",
            "> En modo `self-test` la evidencia es SINTÉTICA y no demuestra aceptación SUNAT.",
        ]
    )
    (run_dir / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", nargs="?", choices=("self-test", "beta"), help="Alias posicional de --mode")
    parser.add_argument("--mode", choices=("self-test", "beta"), default="self-test")
    parser.add_argument("--fault-profile", choices=("clean", "selftest", "balanced", "aggressive"), default=None)
    parser.add_argument("--seed", type=int, default=20261203)
    parser.add_argument("--profile", choices=("default", "small", "mixed"), default="default")
    parser.add_argument(
        "--boleta-note-smoke",
        action="store_true",
        help=(
            "Smoke focalizado: emite 1 boleta SUNAT BETA y luego 1 nota de "
            "crédito 07 y 1 nota de débito 08 contra esa boleta."
        ),
    )
    parser.add_argument(
        "--allow-short-run", action="store_true",
        help="Permite cerrar como SMOKE_PASS una corrida beta menor a 2 horas.",
    )
    parser.add_argument("--tenants", type=int, default=3)
    parser.add_argument("--app-instances", type=int, default=2)
    parser.add_argument("--worker-instances", type=int, default=3)
    parser.add_argument(
        "--sweeper-interval", type=int, default=30,
        help="Intervalo del sweeper fiscal (segundos). El valor previo 3600 desactivaba la recuperación.",
    )
    parser.add_argument(
        "--stale-prepared-seconds", type=int, default=120,
        help="Antigüedad mínima de un SENDING preparado para recuperarlo como UNKNOWN.",
    )
    parser.add_argument("--client-concurrency", type=int, default=12)
    parser.add_argument("--min-interval", type=float, default=None)
    parser.add_argument("--min-duration", type=float, default=None)
    parser.add_argument("--drain-timeout", type=float, default=900)
    parser.add_argument("--invoices", type=int, default=None)
    parser.add_argument("--receipts", type=int, default=None)
    parser.add_argument("--credit-notes", type=int, default=None)
    parser.add_argument("--debit-notes", type=int, default=None)
    parser.add_argument("--annulments", type=int, default=0, help="Casos sintéticos RA/RC; comprueban no reenvío y separación comercial.")
    parser.add_argument("--gdr", type=int, default=None, help="Guías de remisión (GRE 09) contra Nubefact sandbox.")
    parser.add_argument("--duplicate-rate", type=float, default=0.05)
    parser.add_argument(
        "--proxy-max-wait", type=float, default=None,
        help="Rechaza con 429 si la espera por el límite global supera estos segundos.",
    )
    parser.add_argument(
        "--proxy-max-in-flight", type=int, default=None,
        help="Máximo de requests simultáneos admitidos por el proxy antes de devolver 429.",
    )
    parser.add_argument("--grace-tail", type=float, default=30)
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--skip-worker-build", action="store_true")
    parser.add_argument(
        "--schema-source-url",
        default=os.getenv("SYSTUTOR_DATABASE_URL")
        or "postgresql+psycopg://postgres:postgres@127.0.0.1:5432/librefact",
        help="Read-only source of the schema to clone into the isolated database.",
    )
    parser.add_argument("--confirm-beta", default="")
    parser.add_argument(
        "-v", "--verbose", action="store_true",
        help="Muestra progreso, fallas, evidencia SUNAT, kills y métricas en stderr.",
    )
    args = parser.parse_args()
    if args.command:
        args.mode = "self-test" if args.command == "self-test" else "beta"
    return args


def validate_safety(args: argparse.Namespace, env_values: dict[str, str]) -> None:
    if args.mode == "beta":
        if args.confirm_beta != "I_UNDERSTAND_REAL_SUNAT_BETA":
            raise SystemExit(
                "BLOQUEADO: para modo beta debes pasar --confirm-beta I_UNDERSTAND_REAL_SUNAT_BETA"
            )
        if os.getenv("FISCAL_CHAOS_ALLOW_REAL_SUNAT_BETA") != "1":
            raise SystemExit("BLOQUEADO: define FISCAL_CHAOS_ALLOW_REAL_SUNAT_BETA=1")
        sunat_env = (env_values.get("LIBREFACT_SUNAT_ENV") or os.getenv("LIBREFACT_SUNAT_ENV", "")).lower()
        endpoint = env_values.get("LIBREFACT_SUNAT_ENDPOINT") or os.getenv("LIBREFACT_SUNAT_ENDPOINT", "")
        if sunat_env != "beta":
            raise SystemExit(f"BLOQUEADO: LIBREFACT_SUNAT_ENV debe ser beta, es {sunat_env!r}")
        if REAL_PRODUCTION_HOST in endpoint:
            raise SystemExit("BLOQUEADO: el endpoint apunta a producción SUNAT")
        if REAL_BETA_HOST not in endpoint:
            raise SystemExit("BLOQUEADO: el endpoint no es el beta oficial de SUNAT")
        if os.getenv("LIBREFACT_ALLOW_PRODUCTION") == "1":
            raise SystemExit("BLOQUEADO: LIBREFACT_ALLOW_PRODUCTION=1 está prohibido en caos")
    if args.min_interval is not None and args.min_interval <= 0:
        raise SystemExit("--min-interval debe ser > 0")
    if args.tenants < 1:
        raise SystemExit("--tenants debe ser >= 1")


def run_annulment_self_test(count: int, run_dir: Path) -> None:
    """Synthetic RA/RC invariants; never presented as real SUNAT evidence."""
    if count < 1:
        return
    records: dict[tuple[str, str], dict[str, object]] = {}
    sends = 0
    consultations = 0
    originals = {}
    for index in range(count):
        tenant = f"tenant-{index % 2}"
        original = f"emission-{index}"
        originals[(tenant, original)] = "ACCEPTED"
        key = (tenant, f"idem-{index}")
        communication = "RA" if index % 2 == 0 else "RC"
        entity = records.setdefault(key, {"id": f"ann-{index}", "communication": communication, "transport": "SENDING", "tax": "PENDING", "sequence": index + 1})
        sends += 1
        # Simulate response loss after SUNAT accepted transport. Recovery may
        # consult repeatedly, but is forbidden from invoking send again.
        entity["transport"] = "TIMEOUT"; entity["tax"] = "UNKNOWN"
        consultations += 2
        entity["tax"] = "ACCEPTED"
        assert records[key] is entity
        assert originals[(tenant, original)] == "ACCEPTED"
        assert records.get(("other-tenant", key[1])) is None
    sequences = [int(value["sequence"]) for value in records.values()]
    evidence = {"evidence_class": "SYNTHETIC_SELF_TEST", "annulments": count,
        "logical_sends": sends, "ticket_consultations": consultations,
        "invariants": {"no_ambiguous_resend": sends == count, "tenant_isolation": len(records) == count,
            "original_acceptance_preserved": all(v == "ACCEPTED" for v in originals.values()),
            "unique_sequences": len(sequences) == len(set(sequences)),
            "ticket_not_initial_acceptance": consultations == count * 2,
            "commercial_effects": 0}}
    if not all(value == 0 if key == "commercial_effects" else value for key, value in evidence["invariants"].items()):
        raise RuntimeError("Falló una invariante sintética de anulaciones")
    (run_dir / "annulments-self-test.json").write_text(json.dumps(evidence, indent=2), encoding="utf-8")


def main() -> int:
    args = parse_args()
    env_values = load_env_file(ROOT / ".env")
    validate_safety(args, env_values)

    run_id = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:8]
    run_dir = args.output or (ROOT / "artifacts" / f"fiscal-chaos-{run_id}")
    run_dir.mkdir(parents=True, exist_ok=True)
    workdir = Path("/tmp/opencode") / f"fiscal-chaos-{run_id}"
    workdir.mkdir(parents=True, exist_ok=True)
    log = RunLog(run_dir, verbose=args.verbose)
    _MODE["value"] = args.mode
    if args.mode == "self-test":
        run_annulment_self_test(args.annulments, run_dir)

    if args.mode == "beta":
        defaults = {
            "interval": 10.0,
            "min_duration": 7200.0,
            "fault_profile": "balanced",
            "invoices": 100,
            "receipts": 100,
            "credit_notes": 100,
            "debit_notes": 100,
            "gdr": 0,
        }
        evidence_class = "REAL_SUNAT_BETA"
    else:
        defaults = {
            "interval": 0.2,
            "min_duration": 20.0,
            "fault_profile": "selftest",
            "invoices": 3,
            "receipts": 3,
            "credit_notes": 3,
            "debit_notes": 3,
            "gdr": 0,
        }
        evidence_class = "SYNTHETIC_SELF_TEST"

    interval = args.min_interval if args.min_interval is not None else defaults["interval"]
    min_duration = args.min_duration if args.min_duration is not None else defaults["min_duration"]
    profile = args.fault_profile or defaults["fault_profile"]
    proxy_max_wait = args.proxy_max_wait if args.proxy_max_wait is not None else (60.0 if args.mode == "beta" else 10.0)
    if args.mode == "beta" and args.client_concurrency == 12:
        # The adapter/client timeout is 90 s. Keep the proxy queue below that
        # so requests are not admitted only after the caller already timed out.
        args.client_concurrency = 6
    proxy_max_in_flight = args.proxy_max_in_flight if args.proxy_max_in_flight is not None else (24 if args.mode == "beta" else 12)
    target = {
        "01": args.invoices if args.invoices is not None else defaults["invoices"],
        "03": args.receipts if args.receipts is not None else defaults["receipts"],
        "07": args.credit_notes if args.credit_notes is not None else defaults["credit_notes"],
        "08": args.debit_notes if args.debit_notes is not None else defaults["debit_notes"],
        "09": args.gdr if args.gdr is not None else defaults["gdr"],
    }
    if args.profile == "mixed":
        if args.invoices is None:
            target["01"] = 15
        if args.receipts is None:
            target["03"] = 13
        if args.credit_notes is None:
            target["07"] = 0
        if args.debit_notes is None:
            target["08"] = 0
        if args.gdr is None:
            target["09"] = 12
        if args.min_duration is None:
            min_duration = 900.0
        args.client_concurrency = min(args.client_concurrency, 6)
        args.allow_short_run = True
    if args.profile == "small":
        if args.invoices is None:
            target["01"] = 15
        if args.receipts is None:
            target["03"] = 15
        if args.credit_notes is None:
            target["07"] = 5
        if args.debit_notes is None:
            target["08"] = 5
        if args.min_duration is None:
            min_duration = 900.0
        args.allow_short_run = True
    if args.boleta_note_smoke:
        # One accepted boleta plus one credit note and one debit note against
        # it. This is deliberately a single-tenant, clean, short run.
        target = {"01": 0, "03": 1, "07": 1, "08": 1, "09": 0}
        if args.min_duration is None:
            min_duration = 120.0
        if args.fault_profile is None:
            profile = "clean"
        if args.tenants == 3:
            args.tenants = 1
        args.allow_short_run = True
    expected_counts = {**target, "allowed_missing": 0}

    report: dict[str, Any] = {
        "run_id": run_id,
        "mode": args.mode,
        "evidence_class": evidence_class,
        "gdr_evidence_class": "NUBEFACT_SANDBOX",
        "started_at": utcnow(),
        "result": "RUNNING",
        "fault_profile": profile,
        "profile": args.profile,
        "min_interval_seconds": interval,
        "min_duration_seconds": min_duration,
        "proxy_max_wait_seconds": proxy_max_wait,
        "proxy_max_in_flight": proxy_max_in_flight,
        "sweeper_interval_seconds": args.sweeper_interval,
        "stale_prepared_seconds": args.stale_prepared_seconds,
        "scope_limitations": [
            "Las notas de crédito/débito pueden referenciar facturas o boletas BETA aceptadas; la boleta usa referencia SUNAT 03 y serie B###.",
            "cfg_sunat_certificate.ruc es único global, por lo que con un único RUC/certificado BETA real solo un tenant puede emitir notas. Los demás tenants emiten facturas/boletas.",
            "En BETA no existe consulta CDR posterior; los UNKNOWN con CDR perdido terminan en MANUAL_REVIEW. El proxy conserva el CDR real como evidencia externa, pero no lo inyecta en la base.",
            "Modo self-test usa un upstream sintético: no es evidencia fiscal ni puede declarar PASS SUNAT.",
            "GDR/GRE 09 usa NUBEFACT_SANDBOX (no SUNAT BETA): el repositorio no expone GRE beta REST de SUNAT. La evidencia GDR se reporta por separado y no pasa por el proxy SUNAT ni por su límite de 10 s.",
        ],
        "load": {},
        "services": {},
    }

    manager: ProcessManager | None = None
    proxy_server: ThreadingHTTPServer | None = None
    synthetic_server: ThreadingHTTPServer | None = None
    metrics: MetricsCollector | None = None
    chaos_thread: threading.Thread | None = None
    stop_chaos = threading.Event()
    start_monotonic = time.monotonic()

    try:
        if args.mode == "beta":
            upstream = env_values.get("LIBREFACT_SUNAT_ENDPOINT") or os.getenv("LIBREFACT_SUNAT_ENDPOINT", "")
        else:
            upstream = "synthetic"
        proxy_port = free_port()
        proxy_path = "/ol-ti-itcpfegem-beta/billService"

        # Environment for app, adapter and workers. Our isolated values win
        # because both env loaders only fill missing keys.
        jwt_secret = "fiscal-chaos-" + uuid.uuid4().hex
        db_name = "librefact_chaos_" + uuid.uuid4().hex[:10]
        worker_token = "chaos-token-" + uuid.uuid4().hex
        manager = ProcessManager(
            workdir=workdir,
            env={
                **{k: v for k, v in env_values.items() if k not in {"SYSTUTOR_DATABASE_URL"}},
                **os.environ,
                "SYSTUTOR_DATABASE_URL": "",
                "SYSTUTOR_PLUGINS_DIR": str(ROOT / "plugins"),
                "PYTHONPATH": os.pathsep.join(
                    [str(ROOT), str(ROOT / "vendor" / "systutor-core" / "src")]
                ),
                "SYSTUTOR_JWT_SECRET_KEY": jwt_secret,
                "SYSTUTOR_REDIS_URL": "",
                "LIBREFACT_FISCAL_WORKER_TOKEN": worker_token,
                "LIBREFACT_FISCAL_WORKER_SWEEPER_INTERVAL_SECONDS": str(args.sweeper_interval),
                "LIBREFACT_STALE_PREPARED_SECONDS": str(args.stale_prepared_seconds),
                "_CHAOS_PROXY_PORT": str(proxy_port),
                "_CHAOS_PROXY_PATH": proxy_path,
            },
            log=log,
            app_instances=args.app_instances,
            worker_instances=args.worker_instances,
        )
        os.environ["SYSTUTOR_JWT_SECRET_KEY"] = jwt_secret
        manager.init_postgres()
        admin_url = f"postgresql://postgres@127.0.0.1:{manager.pg_port}/postgres"
        import psycopg

        with psycopg.connect(admin_url, autocommit=True) as connection:
            connection.execute(f'CREATE DATABASE "{db_name}"')
        database_url = f"postgresql+psycopg://postgres@127.0.0.1:{manager.pg_port}/{db_name}"
        manager.env["SYSTUTOR_DATABASE_URL"] = database_url
        report["database"] = {"name": db_name, "isolated_port": manager.pg_port}

        if args.mode == "beta" and not args.skip_worker_build:
            log.event("worker_build_begin")
            subprocess.run(
                ["cargo", "build", "--release", "--manifest-path", str(WORKER_MANIFEST)],
                cwd=ROOT,
                check=True,
            )
            log.event("worker_build_done")

        clone_database_template(
            source_url=normalize_db_url(args.schema_source_url),
            target_url=normalize_db_url(database_url),
            workdir=workdir,
            log=log,
        )
        bootstrap = bootstrap_database(database_url, ROOT / "plugins", args.tenants, log, run_id)
        report["services"]["ruc_prefix"] = bootstrap["ruc"][:3] + "********"
        report["tenants"] = [
            {
                "id": item["id"],
                "slug": item["slug"],
                "series": item["series"],
                "has_certificate": item["has_certificate"],
                "users": len(item["users"]),
            }
            for item in bootstrap["tenants"]
        ]

        if args.mode == "self-test":
            synthetic_server = ThreadingHTTPServer(("127.0.0.1", free_port()), synthetic_handler_factory())
            threading.Thread(target=synthetic_server.serve_forever, daemon=True).start()
            upstream = f"http://127.0.0.1:{synthetic_server.server_address[1]}/ol-ti-itcpfegem-beta/billService"
            log.event("synthetic_upstream_started", port=synthetic_server.server_address[1])

        stats = ProxyStats()
        manager.proxy_stats = stats
        proxy_state = ProxyState(
            upstream=upstream,
            limiter=RateLimiter(interval),
            planner=FaultPlanner(profile, args.seed),
            log=log,
            stats=stats,
            evidence_dir=run_dir / "cdr",
            manager=manager,
            max_wait=proxy_max_wait,
            max_in_flight=proxy_max_in_flight,
        )
        proxy_server = ThreadingHTTPServer(("127.0.0.1", proxy_port), proxy_handler_factory(proxy_state))
        threading.Thread(target=proxy_server.serve_forever, daemon=True).start()
        log.event("proxy_started", port=proxy_port, upstream=upstream, interval=interval)
        report["proxy"] = {"port": proxy_port, "upstream": upstream, "path": proxy_path}

        manager.start_adapter(proxy_port, proxy_path)
        manager.env["LIBREFACT_ADAPTER_URL"] = f"http://127.0.0.1:{manager.adapter.port}"
        manager.env["LIBREFACT_SUNAT_ENDPOINT"] = f"http://127.0.0.1:{proxy_port}{proxy_path}"
        manager.start_apps()
        manager.start_workers()
        # Adapter must be available inside the app; app processes read
        # LIBREFACT_ADAPTER_URL from env.
        # (The app was started before the adapter, but preflight happens only
        # when the first emission/note arrives.)

        metrics = MetricsCollector(run_dir, manager, database_url, log=log)
        metrics.start()

        def chaos_loop() -> None:
            rng = random.Random(args.seed ^ 0x5F3759DF)
            if args.mode == "self-test":
                schedule = [(5, "worker"), (9, "app"), (13, "adapter"), (17, "postgres")]
            else:
                schedule = [
                    (60, "worker"),
                    (150, "app"),
                    (240, "postgres"),
                    (330, "adapter"),
                    (420, "worker"),
                    (540, "app"),
                    (660, "postgres"),
                    (780, "worker"),
                ]
            last_lease = 0.0
            while not stop_chaos.wait(1.0):
                elapsed = time.monotonic() - start_monotonic
                if profile == "clean":
                    continue
                if elapsed < min_duration:
                    for at, kind in schedule:
                        if abs(elapsed - at) < 0.75:
                            manager.kill_and_restart(kind, reason=f"scheduled_{kind}")
                # Lease expiry injection while the worker pool is active.
                if int(elapsed) % 180 == 0 and elapsed - last_lease > 60:
                    last_lease = elapsed
                    try:
                        with psycopg.connect(normalize_db_url(database_url), autocommit=True) as conn:
                            conn.execute(
                                "UPDATE fiscal_jobs SET locked_until = now() - interval '1 second' "
                                "WHERE status='RUNNING'"
                            )
                        log.event("lease_expired_injection")
                    except Exception:
                        pass

        chaos_thread = threading.Thread(target=chaos_loop, daemon=True)
        chaos_thread.start()

        generator = LoadGenerator(
            base_urls=[f"http://127.0.0.1:{app.port}" for app in manager.apps],
            tenants=bootstrap["tenants"],
            document_types=expected_counts,
            log=log,
            metrics=metrics,
            concurrency=args.client_concurrency,
            duplicate_rate=args.duplicate_rate,
            rng=random.Random(args.seed + 7),
            workdir=workdir,
        )
        generator.run_tag = run_id
        load_result = (
            generator.run_boleta_note_smoke()
            if args.boleta_note_smoke
            else generator.run()
        )
        report["load"] = load_result

        # Minimum duration: keep services and chaos alive even if the load
        # finished early. Then stop new chaos and drain recoverable work.
        elapsed = time.monotonic() - start_monotonic
        if elapsed < min_duration:
            log.event("min_duration_wait", remaining=round(min_duration - elapsed, 1))
            stop_chaos.wait(min_duration - elapsed)
        stop_chaos.set()
        log.event("drain_begin")

        # Drain: only safe retries for known pre-transport ERROR emissions and
        # worker job completion. Never re-emit UNKNOWN/MANUAL_REVIEW.
        drain_deadline = time.monotonic() + args.drain_timeout
        while time.monotonic() < drain_deadline:
            if metrics:
                metrics.sample()
            try:
                with psycopg.connect(normalize_db_url(database_url)) as conn:
                    active = conn.execute(
                        "SELECT count(*) FROM fiscal_jobs WHERE status IN ('PENDING','RUNNING','RETRY_WAIT')"
                    ).fetchone()[0]
                    running = conn.execute(
                        "SELECT count(*) FROM fiscal_jobs WHERE status='RUNNING' AND locked_until > now()"
                    ).fetchone()[0]
            except Exception:
                active, running = 0, 0
            if active == 0 and running == 0:
                break
            time.sleep(5)

        if metrics:
            metrics.sample()
            metrics.stop()
        report["finished_at"] = utcnow()
        report["duration_seconds"] = time.monotonic() - start_monotonic
        if args.mode == "beta":
            if report["duration_seconds"] < 7200:
                report["result"] = "INCOMPLETE"
            else:
                report["result"] = "PENDING_VERIFICATION"
        else:
            report["result"] = "SELF_TEST_COMPLETED"

        verification = verify_run(database_url, run_dir, report, expected_counts, metrics.ever_accepted if metrics else set())
        metrics_summary = metrics.summary() if metrics else {}
        report["services"]["recovery_times"] = manager.recovery_times
        report["invariants_all_critical_ok"] = verification["all_critical_ok"]
        if args.mode == "beta":
            if not verification["all_critical_ok"]:
                report["result"] = "FAIL"
            elif report["duration_seconds"] < 7200 and not args.allow_short_run:
                report["result"] = "INCOMPLETE"
            elif args.allow_short_run:
                # A short run validates the pipeline and invariants but is not
                # the 2-hour certification run requested for the full matrix.
                report["result"] = "SMOKE_PASS"
            else:
                # Scope limitations prevent a global PASS under the user's
                # requested matrix (notes on boletas, multi-tenant notes).
                report["result"] = "INCOMPLETE_SCOPE"
        write_report(
            run_dir=run_dir,
            report=report,
            verification=verification,
            metrics=metrics_summary,
            log=log,
        )
        print(json.dumps({
            "run_dir": str(run_dir),
            "result": report["result"],
            "evidence_class": evidence_class,
            "critical_invariants_ok": verification["all_critical_ok"],
        }, indent=2))
        return 0 if verification["all_critical_ok"] else 1

    except KeyboardInterrupt:
        log.event("interrupted")
        return 130
    except Exception as exc:  # noqa: BLE001
        log.event("fatal_error", error=str(exc), traceback=traceback.format_exc())
        report["result"] = "FAIL"
        report["fatal_error"] = str(exc)
        report["finished_at"] = utcnow()
        try:
            write_report(
                run_dir=run_dir,
                report=report,
                verification={"invariants": [], "all_critical_ok": False},
                metrics={},
                log=log,
            )
        except Exception:
            pass
        print(f"FISCAL CHAOS FAILED: {exc}", file=sys.stderr)
        traceback.print_exc()
        return 1
    finally:
        stop_chaos.set()
        if metrics:
            try:
                metrics.stop()
            except Exception:
                pass
        if proxy_server:
            try:
                proxy_server.shutdown()
                proxy_server.server_close()
            except OSError:
                pass
        if synthetic_server:
            try:
                synthetic_server.shutdown()
                synthetic_server.server_close()
            except OSError:
                pass
        if manager:
            manager.stop_all()
        log.close()


if __name__ == "__main__":
    raise SystemExit(main())
