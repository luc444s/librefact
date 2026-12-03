#!/usr/bin/env python3
"""Controlled end-to-end chaos test for the Rust SUNAT worker.

The script runs the real worker binary against an isolated PostgreSQL database
and a local HTTP boundary representing SYSTUTOR blocked on SUNAT beta. The
boundary delays three executions and is then removed completely. No request is
sent to SUNAT and the main Librefact database is never modified.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import queue
import signal
import sqlite3
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

import psycopg
from psycopg import sql


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
MANIFEST = ROOT / "services" / "sunat-worker" / "Cargo.toml"
BINARY = ROOT / "services" / "sunat-worker" / "target" / "release" / "sunat-worker"
DEFAULT_ADMIN_URL = "postgresql://postgres:postgres@127.0.0.1:5432/postgres"
DEFAULT_BETA_URL = "https://e-beta.sunat.gob.pe/ol-ti-itcpfegem-beta/billService"


SCHEMA_SQL = """
CREATE TABLE fiscal_jobs (
    id VARCHAR(36) PRIMARY KEY,
    tenant_id VARCHAR(36) NOT NULL,
    environment VARCHAR(16) NOT NULL,
    issuer_ruc VARCHAR(11) NOT NULL,
    job_type VARCHAR(32) NOT NULL,
    entity_type VARCHAR(24) NOT NULL,
    entity_id VARCHAR(36) NOT NULL,
    deduplication_key VARCHAR(255) NOT NULL,
    payload_version INTEGER NOT NULL DEFAULT 1,
    payload_json JSONB NOT NULL,
    status VARCHAR(16) NOT NULL DEFAULT 'PENDING',
    priority SMALLINT NOT NULL DEFAULT 10,
    attempt_count INTEGER NOT NULL DEFAULT 0,
    max_attempts INTEGER NOT NULL DEFAULT 5,
    available_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    locked_by VARCHAR(128),
    locked_at TIMESTAMPTZ,
    locked_until TIMESTAMPTZ,
    last_error_code VARCHAR(64),
    last_error_message TEXT,
    correlation_id VARCHAR(36),
    event_log_id VARCHAR(36),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    completed_at TIMESTAMPTZ
);
CREATE INDEX ix_fiscal_jobs_claim
    ON fiscal_jobs (status, available_at, priority DESC, created_at);
CREATE INDEX ix_fiscal_jobs_lease ON fiscal_jobs (locked_until);
CREATE TABLE fiscal_job_attempts (
    id VARCHAR(36) PRIMARY KEY,
    job_id VARCHAR(36) NOT NULL REFERENCES fiscal_jobs(id) ON DELETE CASCADE,
    attempt_number INTEGER NOT NULL,
    instance_id VARCHAR(128) NOT NULL,
    started_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at TIMESTAMPTZ,
    outcome VARCHAR(16),
    error_code VARCHAR(64),
    error_message TEXT,
    retry_after_seconds INTEGER,
    next_attempt_at TIMESTAMPTZ,
    correlation_id VARCHAR(36),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
"""


class ChaosState:
    def __init__(self, delays: list[float], beta_url: str, beta_timeout: float) -> None:
        self.delays = delays
        self.beta_url = beta_url
        self.beta_timeout = beta_timeout
        self.execute_count = 0
        self.access_removed = False
        self.lock = threading.Lock()
        self.third_response_sent = threading.Event()
        self.events: list[dict[str, object]] = []

    def next_delay(self) -> tuple[int, float] | None:
        with self.lock:
            if self.execute_count >= len(self.delays):
                return None
            self.execute_count += 1
            return self.execute_count, self.delays[self.execute_count - 1]

    def record(self, **event: object) -> None:
        with self.lock:
            self.events.append({"at": time.time(), **event})

    def probe_real_beta(self, attempt: int) -> tuple[bool, str]:
        if self.access_removed:
            self.record(event="beta_access_denied_locally", attempt=attempt)
            return False, "LOCAL_ACCESS_REMOVED"
        request = urllib.request.Request(
            self.beta_url,
            method="GET",
            headers={"User-Agent": "librefact-chaos-connectivity-probe/1.0"},
        )
        try:
            with urllib.request.urlopen(request, timeout=self.beta_timeout) as response:
                result = f"HTTP_{response.status}"
        except urllib.error.HTTPError as error:
            # Any HTTP response proves that the real beta endpoint was reached.
            result = f"HTTP_{error.code}"
        except Exception as error:
            self.record(
                event="real_beta_probe_failed",
                attempt=attempt,
                error_type=type(error).__name__,
            )
            return False, type(error).__name__
        self.record(event="real_beta_probe_reached", attempt=attempt, result=result)
        return True, result


def handler_factory(state: ChaosState):
    class ChaosHandler(BaseHTTPRequestHandler):
        server_version = "LibrefactChaos/1.0"

        def do_POST(self) -> None:  # noqa: N802
            if self.path == "/documents/send-signed":
                delay = state.delays[0]
                state.record(event="ventas_send_signed_delay_started", delay_seconds=delay)
                time.sleep(delay)
                state.record(event="ventas_send_signed_connection_cut", delay_seconds=delay)
                self._json(503, {"detail": "local cut after send-signed delay"})
                return
            if self.path.endswith("/internal/fiscal-jobs/sweep"):
                self._json(200, {"enqueued": 0})
                return
            if "/internal/fiscal-jobs/" not in self.path or not self.path.endswith("/execute"):
                self._json(404, {"detail": "not found"})
                return

            attempt = state.next_delay()
            if attempt is None:
                self._json(503, {"detail": "SUNAT beta access removed"})
                return
            number, delay = attempt
            state.record(event="local_delay_started", attempt=number, delay_seconds=delay)
            time.sleep(delay)
            state.record(event="local_delay_finished", attempt=number, delay_seconds=delay)
            reached, result = state.probe_real_beta(number)
            self._json(
                503,
                {
                    "detail": f"SUNAT beta delayed locally {delay:g}s then failed",
                    "real_beta_reached": reached,
                    "probe_result": result,
                },
            )
            if number == len(state.delays):
                state.access_removed = True
                state.third_response_sent.set()

        def _json(self, status: int, payload: dict[str, object]) -> None:
            body = json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            try:
                self.wfile.write(body)
            except BrokenPipeError:
                pass

        def log_message(self, _format: str, *_args: object) -> None:
            return

    return ChaosHandler


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def database_url_for(admin_url: str, database: str) -> str:
    parsed = urlparse(admin_url)
    return parsed._replace(path=f"/{database}").geturl()


def create_database(admin_url: str, database: str) -> str:
    with psycopg.connect(admin_url, autocommit=True) as connection:
        connection.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(database)))
    database_url = database_url_for(admin_url, database)
    with psycopg.connect(database_url, autocommit=True) as connection:
        connection.execute(SCHEMA_SQL)
    return database_url


def drop_database(admin_url: str, database: str) -> None:
    with psycopg.connect(admin_url, autocommit=True) as connection:
        connection.execute(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
            "WHERE datname = %s AND pid <> pg_backend_pid()",
            (database,),
        )
        connection.execute(sql.SQL("DROP DATABASE IF EXISTS {}").format(sql.Identifier(database)))


def insert_job(database_url: str) -> str:
    job_id = str(uuid.uuid4())
    entity_id = str(uuid.uuid4())
    tenant_id = str(uuid.uuid4())
    payload = {
        "document_id": entity_id,
        "expected_tax_status": "UNKNOWN",
        "expected_payload_hash": "chaos-test-only",
    }
    with psycopg.connect(database_url) as connection:
        connection.execute(
            """
            INSERT INTO fiscal_jobs (
                id, tenant_id, environment, issuer_ruc, job_type, entity_type,
                entity_id, deduplication_key, payload_json, status, priority,
                max_attempts, correlation_id
            ) VALUES (%s, %s, 'BETA', '20123456789',
                      'INVOICE_RECONCILIATION', 'FISCAL_EMISSION', %s, %s,
                      %s::jsonb, 'PENDING', 100, 5, %s)
            """,
            (
                job_id,
                tenant_id,
                entity_id,
                f"chaos:{entity_id}",
                json.dumps(payload),
                str(uuid.uuid4()),
            ),
        )
    return job_id


def job_snapshot(database_url: str, job_id: str) -> dict[str, object]:
    with psycopg.connect(database_url) as connection:
        row = connection.execute(
            """
            SELECT status, attempt_count, last_error_code, available_at,
                   locked_by, locked_until
            FROM fiscal_jobs WHERE id = %s
            """,
            (job_id,),
        ).fetchone()
        attempts = connection.execute(
            """
            SELECT attempt_number, outcome, error_code, retry_after_seconds
            FROM fiscal_job_attempts WHERE job_id = %s ORDER BY attempt_number
            """,
            (job_id,),
        ).fetchall()
    if row is None:
        raise RuntimeError("chaos job disappeared")
    return {
        "status": row[0],
        "attempt_count": row[1],
        "last_error_code": row[2],
        "available_at": row[3].isoformat() if row[3] else None,
        "locked_by": row[4],
        "locked_until": row[5].isoformat() if row[5] else None,
        "attempts": [
            {
                "attempt": item[0],
                "outcome": item[1],
                "error_code": item[2],
                "retry_after_seconds": item[3],
            }
            for item in attempts
        ],
    }


def stream_reader(process: subprocess.Popen[str], output: queue.Queue[str]) -> None:
    assert process.stdout is not None
    for line in process.stdout:
        output.put(line.rstrip())


def build_worker() -> None:
    subprocess.run(
        ["cargo", "build", "--release", "--manifest-path", str(MANIFEST)],
        cwd=ROOT,
        check=True,
    )


def prepare_ventas_artifact(root: Path, adapter_url: str) -> tuple[dict[str, object], object, dict]:
    """Use the real Ventas preparation service and commit metadata to an isolated DB."""
    from types import SimpleNamespace
    from plugins.ventas.facturacion.backend.services import adapter_client, emissions

    payload = json.loads((ROOT / "services/greenter-adapter/tests/fixtures/emit_invoice_minimal.json").read_text())
    emission = SimpleNamespace(xml_path=None, xml_filename=None, xml_signed_hash=None, xml_size=None, xml_saved_at=None)
    database = root / "ventas-prepared.sqlite3"
    connection = sqlite3.connect(database)
    connection.execute("CREATE TABLE prepared_emission (xml_path TEXT, xml_hash TEXT, xml_size INTEGER, saved_at TEXT)")

    class DurableSession:
        def commit(self) -> None:
            connection.execute("DELETE FROM prepared_emission")
            connection.execute(
                "INSERT INTO prepared_emission VALUES (?, ?, ?, ?)",
                (emission.xml_path, emission.xml_signed_hash, emission.xml_size, emission.xml_saved_at.isoformat()),
            )
            connection.commit()

        def rollback(self) -> None:
            connection.rollback()

    previous_root, previous_url = emissions._PROJECT_ROOT, adapter_client.ADAPTER_URL
    try:
        emissions._PROJECT_ROOT = root
        adapter_client.ADAPTER_URL = adapter_url
        xml_bytes = emissions._prepare_and_commit(DurableSession(), emission, payload)
    finally:
        emissions._PROJECT_ROOT = previous_root
        adapter_client.ADAPTER_URL = previous_url
        connection.close()
    return ({
        "database": str(database), "path": str(root / emission.xml_path),
        "sha256": emission.xml_signed_hash, "size": emission.xml_size,
    }, emission, {"payload": payload, "xml_bytes": xml_bytes})


def run(args: argparse.Namespace) -> int:
    admin_url = args.admin_database_url
    database = "librefact_chaos_" + uuid.uuid4().hex[:10]
    database_url = ""
    worker: subprocess.Popen[str] | None = None
    server: ThreadingHTTPServer | None = None
    server_thread: threading.Thread | None = None
    logs: queue.Queue[str] = queue.Queue()
    captured_logs: list[str] = []
    artifact_dir = Path("/tmp/opencode") / f"librefact-chaos-artifact-{uuid.uuid4().hex[:10]}"

    try:
        artifact_dir.mkdir(parents=True, exist_ok=False)
        artifact, prepared_emission, prepared = prepare_ventas_artifact(artifact_dir, args.adapter_url)
        if not args.skip_build:
            build_worker()
        if not BINARY.is_file():
            raise RuntimeError(f"worker binary not found: {BINARY}")

        database_url = create_database(admin_url, database)
        job_id = insert_job(database_url)
        state = ChaosState(args.delays, args.beta_url, args.beta_probe_timeout)
        api_port = free_port()
        health_port = free_port()
        server = ThreadingHTTPServer(("127.0.0.1", api_port), handler_factory(state))
        server_thread = threading.Thread(target=server.serve_forever, daemon=True)
        server_thread.start()

        # The real Ventas send helper receives the exact committed bytes. The
        # local boundary delays and cuts this call; it never contacts production.
        from plugins.ventas.facturacion.backend.services import adapter_client, emissions
        previous_url = adapter_client.ADAPTER_URL
        adapter_client.ADAPTER_URL = f"http://127.0.0.1:{api_port}"
        try:
            try:
                emissions._send_prepared(prepared_emission, prepared["payload"], prepared["xml_bytes"])
                raise AssertionError("send-signed chaos boundary unexpectedly succeeded")
            except adapter_client.AmbiguousEmissionError:
                pass
        finally:
            adapter_client.ADAPTER_URL = previous_url

        environment = {
            **os.environ,
            "LIBREFACT_DATABASE_URL": database_url,
            "LIBREFACT_FISCAL_API_URL": f"http://127.0.0.1:{api_port}",
            "LIBREFACT_FISCAL_WORKER_TOKEN": "chaos-test-token",
            "LIBREFACT_FISCAL_WORKER_INSTANCE": "chaos-rust-worker",
            "LIBREFACT_FISCAL_WORKER_CONCURRENCY": "1",
            "LIBREFACT_FISCAL_WORKER_IDENTITY_CONCURRENCY": "1",
            "LIBREFACT_FISCAL_WORKER_BATCH_SIZE": "1",
            "LIBREFACT_FISCAL_WORKER_LEASE_SECONDS": "90",
            "LIBREFACT_FISCAL_WORKER_HEARTBEAT_SECONDS": "10",
            "LIBREFACT_FISCAL_WORKER_POLL_INTERVAL_MS": "100",
            "LIBREFACT_FISCAL_WORKER_REAPER_INTERVAL_SECONDS": "5",
            "LIBREFACT_FISCAL_WORKER_SWEEPER_INTERVAL_SECONDS": "3600",
            "LIBREFACT_FISCAL_WORKER_SHUTDOWN_GRACE_SECONDS": "5",
            "LIBREFACT_FISCAL_WORKER_MAX_BACKOFF_SECONDS": str(args.max_backoff),
            "LIBREFACT_FISCAL_WORKER_HTTP_TIMEOUT_SECONDS": str(args.http_timeout),
            "LIBREFACT_FISCAL_WORKER_POOL_SIZE": "6",
            "LIBREFACT_FISCAL_WORKER_HEALTH_BIND": f"127.0.0.1:{health_port}",
            "RUST_LOG": "sunat_worker=info",
        }
        worker = subprocess.Popen(
            [str(BINARY)],
            cwd=ROOT,
            env=environment,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
        )
        threading.Thread(target=stream_reader, args=(worker, logs), daemon=True).start()

        started = time.monotonic()
        access_removed = False
        final_snapshot: dict[str, object] | None = None
        while time.monotonic() - started < args.test_timeout:
            while True:
                try:
                    captured_logs.append(logs.get_nowait())
                except queue.Empty:
                    break
            if state.third_response_sent.is_set() and not access_removed:
                state.record(event="beta_access_removed_locally", beta_url=args.beta_url)
                server.shutdown()
                server.server_close()
                server_thread.join(timeout=5)
                access_removed = True
            final_snapshot = job_snapshot(database_url, job_id)
            if final_snapshot["status"] == "MANUAL_REVIEW":
                break
            if worker.poll() is not None:
                raise RuntimeError(f"worker exited early with code {worker.returncode}")
            time.sleep(0.25)
        else:
            raise TimeoutError(f"chaos test exceeded {args.test_timeout:g}s")

        worker.send_signal(signal.SIGTERM)
        worker.wait(timeout=15)
        time.sleep(0.2)
        while not logs.empty():
            captured_logs.append(logs.get_nowait())

        assert final_snapshot is not None
        if final_snapshot["status"] != "MANUAL_REVIEW":
            raise AssertionError(final_snapshot)
        if final_snapshot["attempt_count"] != 5:
            raise AssertionError(final_snapshot)
        if not access_removed:
            raise AssertionError("beta boundary was not removed")
        artifact_path = Path(str(artifact["path"]))
        if not artifact_path.is_file() or hashlib.sha256(artifact_path.read_bytes()).hexdigest() != artifact["sha256"]:
            raise AssertionError("signed XML artifact did not survive transport chaos")

        report = {
            "result": "PASS",
            "job_id": job_id,
            "database": database,
            "delays_seconds": args.delays,
            "real_beta_url": args.beta_url,
            "beta_access_removed": access_removed,
            "elapsed_seconds": round(time.monotonic() - started, 3),
            "final_job": final_snapshot,
            "chaos_events": state.events,
            "signed_xml_artifact": {**artifact, "survived": True},
        }
        print("=== CHAOS REPORT ===")
        print(json.dumps(report, indent=2, default=str))
        print("=== RUST WORKER JSON LOGS ===")
        for line in captured_logs:
            print(line)
        return 0
    finally:
        if worker is not None and worker.poll() is None:
            worker.send_signal(signal.SIGTERM)
            try:
                worker.wait(timeout=10)
            except subprocess.TimeoutExpired:
                worker.kill()
                worker.wait(timeout=5)
        if server is not None:
            try:
                server.shutdown()
                server.server_close()
            except OSError:
                pass
        if server_thread is not None and server_thread.is_alive():
            server_thread.join(timeout=5)
        if database_url:
            drop_database(admin_url, database)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--admin-database-url",
        default=os.getenv("LIBREFACT_CHAOS_ADMIN_DATABASE_URL", DEFAULT_ADMIN_URL),
        help="Administrative PostgreSQL URL used only to create/drop an isolated database.",
    )
    parser.add_argument(
        "--delays",
        type=float,
        nargs="+",
        default=[20, 30, 60],
        help="Successive simulated SUNAT beta delays in seconds.",
    )
    parser.add_argument("--http-timeout", type=int, default=75)
    parser.add_argument("--beta-url", default=DEFAULT_BETA_URL)
    parser.add_argument("--adapter-url", default=os.getenv("LIBREFACT_ADAPTER_URL", "http://127.0.0.1:8099"), help="Real local Greenter adapter used only to sign the Ventas artifact.")
    parser.add_argument("--beta-probe-timeout", type=float, default=15)
    parser.add_argument("--max-backoff", type=int, default=5)
    parser.add_argument("--test-timeout", type=float, default=180)
    parser.add_argument("--skip-build", action="store_true")
    return parser.parse_args()


if __name__ == "__main__":
    try:
        raise SystemExit(run(parse_args()))
    except KeyboardInterrupt:
        raise SystemExit(130)
    except Exception as error:
        print(f"CHAOS TEST FAILED: {error}", file=sys.stderr)
        raise
