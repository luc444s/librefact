#!/usr/bin/env python3
"""Run GRE ticket chaos against the real Nubefact sandbox status endpoint."""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import queue
import signal
import socket
import subprocess
import sys
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import psycopg


ROOT = Path(__file__).resolve().parents[1]
GENERIC_PATH = ROOT / "scripts" / "test-sunat-worker-chaos.py"
HELPER = ROOT / "scripts" / "gre-nubefact-status.php"
EVIDENCE = ROOT / "docs" / "gre" / "evidence" / "nubefact-sandbox-evidence.json"


def load_generic():
    spec = importlib.util.spec_from_file_location("librefact_worker_chaos", GENERIC_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot load worker chaos helpers")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


CHAOS = load_generic()


class State:
    def __init__(self, ticket: str, delays: list[float]) -> None:
        self.ticket = ticket
        self.delays = delays
        self.calls = 0
        self.cut = False
        self.restored = False
        self.events: list[dict[str, object]] = []
        self.lock = threading.Lock()

    def record(self, **values: object) -> None:
        with self.lock:
            self.events.append({"at": time.time(), **values})

    def status(self) -> dict:
        result = subprocess.run(
            ["php", str(HELPER), self.ticket],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=60,
            check=True,
        )
        return json.loads(result.stdout)


def handler_factory(state: State):
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:  # noqa: N802
            if self.path.endswith("/internal/fiscal-jobs/sweep"):
                self.reply(200, {"enqueued": 0})
                return
            if not self.path.endswith("/execute"):
                self.reply(404, {"detail": "not found"})
                return
            state.calls += 1
            call = state.calls
            if state.cut and not state.restored:
                state.record(event="nubefact_access_denied_locally", attempt=call)
                self.connection.shutdown(socket.SHUT_RDWR)
                self.connection.close()
                return
            if not state.restored and call <= len(state.delays):
                delay = state.delays[call - 1]
                state.record(event="nubefact_delay_started", attempt=call, delay_seconds=delay)
                time.sleep(delay)
                status = state.status()
                state.record(
                    event="nubefact_ticket_consulted_response_lost",
                    attempt=call,
                    ticket=state.ticket,
                    code=status.get("code"),
                    tax_status=status.get("tax_status"),
                )
                self.reply(503, {"detail": f"Nubefact delayed {delay:g}s; response lost"})
                if call == len(state.delays):
                    state.cut = True
                    state.record(event="nubefact_access_removed_locally", ticket=state.ticket)
                return
            status = state.status()
            outcome = "completed" if str(status.get("code")) in {"0", "99"} else "retry"
            state.record(
                event="nubefact_access_restored_ticket_consulted",
                ticket=state.ticket,
                code=status.get("code"),
                outcome=outcome,
            )
            job_id = self.path.split("/internal/fiscal-jobs/", 1)[1].split("/", 1)[0]
            self.reply(
                200,
                {
                    "job_id": job_id,
                    "outcome": outcome,
                    "reason_code": "NUBEFACT_CDR_" + str(status.get("code")),
                    "retry_after_seconds": 2 if outcome == "retry" else None,
                },
            )

        def reply(self, code: int, payload: dict) -> None:
            body = json.dumps(payload).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def log_message(self, _format: str, *_args: object) -> None:
            return

    return Handler


def insert_job(database_url: str, document: dict) -> str:
    job_id = str(uuid.uuid4())
    entity_id = str(uuid.uuid4())
    tenant_id = str(uuid.uuid4())
    payload = {
        "document_id": entity_id,
        "expected_ticket": document["ticket"],
        "expected_tax_status": "PENDING",
        "expected_payload_hash": document["xml_hash"],
    }
    with psycopg.connect(database_url) as connection:
        connection.execute(
            """
            INSERT INTO fiscal_jobs (
              id, tenant_id, environment, issuer_ruc, job_type, entity_type,
              entity_id, deduplication_key, payload_json, status, priority,
              max_attempts, correlation_id
            ) VALUES (%s,%s,'BETA','20161515648','GRE_TICKET_STATUS',
              'GRE_DOCUMENT',%s,%s,%s::jsonb,'PENDING',100,5,%s)
            """,
            (
                job_id,
                tenant_id,
                entity_id,
                f"gre-chaos:{document['ticket']}",
                json.dumps(payload),
                str(uuid.uuid4()),
            ),
        )
    return job_id


def requeue_same_job(database_url: str, job_id: str) -> None:
    with psycopg.connect(database_url) as connection:
        connection.execute(
            """
            UPDATE fiscal_jobs SET status='PENDING', attempt_count=0,
              max_attempts=3, available_at=now(), locked_by=NULL,
              locked_at=NULL, locked_until=NULL, completed_at=NULL,
              last_error_code=NULL, last_error_message=NULL, updated_at=now()
            WHERE id=%s AND status='MANUAL_REVIEW'
            """,
            (job_id,),
        )


def run(args: argparse.Namespace) -> int:
    evidence = json.loads(Path(args.evidence).read_text())
    document = next(
        item for item in evidence["documents"] if item["document_type"] == args.document_type
    )
    database = "librefact_gre_chaos_" + uuid.uuid4().hex[:10]
    database_url = ""
    worker = None
    server = None
    logs: queue.Queue[str] = queue.Queue()
    captured: list[str] = []
    state = State(document["ticket"], args.delays)
    started = time.monotonic()
    try:
        database_url = CHAOS.create_database(args.admin_database_url, database)
        job_id = insert_job(database_url, document)
        port = CHAOS.free_port()
        health_port = CHAOS.free_port()
        server = ThreadingHTTPServer(("127.0.0.1", port), handler_factory(state))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        env = {
            **os.environ,
            "LIBREFACT_DATABASE_URL": database_url,
            "LIBREFACT_FISCAL_API_URL": f"http://127.0.0.1:{port}",
            "LIBREFACT_FISCAL_WORKER_TOKEN": "gre-chaos-token",
            "LIBREFACT_FISCAL_WORKER_INSTANCE": "gre-nubefact-chaos-worker",
            "LIBREFACT_FISCAL_WORKER_CONCURRENCY": "1",
            "LIBREFACT_FISCAL_WORKER_IDENTITY_CONCURRENCY": "1",
            "LIBREFACT_FISCAL_WORKER_BATCH_SIZE": "1",
            "LIBREFACT_FISCAL_WORKER_LEASE_SECONDS": "90",
            "LIBREFACT_FISCAL_WORKER_HEARTBEAT_SECONDS": "10",
            "LIBREFACT_FISCAL_WORKER_POLL_INTERVAL_MS": "100",
            "LIBREFACT_FISCAL_WORKER_REAPER_INTERVAL_SECONDS": "5",
            "LIBREFACT_FISCAL_WORKER_SWEEPER_INTERVAL_SECONDS": "3600",
            "LIBREFACT_FISCAL_WORKER_MAX_BACKOFF_SECONDS": "5",
            "LIBREFACT_FISCAL_WORKER_HTTP_TIMEOUT_SECONDS": "75",
            "LIBREFACT_FISCAL_WORKER_POOL_SIZE": "6",
            "LIBREFACT_FISCAL_WORKER_HEALTH_BIND": f"127.0.0.1:{health_port}",
            "RUST_LOG": "sunat_worker=info",
        }
        worker = subprocess.Popen(
            [str(CHAOS.BINARY)], cwd=ROOT, env=env, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True, bufsize=1,
        )
        threading.Thread(target=CHAOS.stream_reader, args=(worker, logs), daemon=True).start()
        manual_seen = False
        final = None
        while time.monotonic() - started < args.timeout:
            while not logs.empty():
                captured.append(logs.get_nowait())
            final = CHAOS.job_snapshot(database_url, job_id)
            if final["status"] == "MANUAL_REVIEW" and not manual_seen:
                manual_seen = True
                state.record(event="manual_review_reached", ticket=state.ticket)
                state.restored = True
                requeue_same_job(database_url, job_id)
            elif manual_seen and final["status"] == "COMPLETED":
                break
            if worker.poll() is not None:
                raise RuntimeError(f"worker exited early: {worker.returncode}")
            time.sleep(0.25)
        else:
            raise TimeoutError("GRE Nubefact chaos timed out")
        worker.send_signal(signal.SIGTERM)
        worker.wait(timeout=15)
        time.sleep(0.2)
        while not logs.empty():
            captured.append(logs.get_nowait())
        if not manual_seen or final is None or final["status"] != "COMPLETED":
            raise AssertionError(final)
        report = {
            "result": "PASS",
            "environment": "NUBEFACT_SANDBOX",
            "same_job_id": job_id,
            "document": document,
            "delays_seconds": args.delays,
            "manual_review_seen": manual_seen,
            "access_restored": state.restored,
            "final_job": final,
            "events": state.events,
            "elapsed_seconds": round(time.monotonic() - started, 3),
        }
        print("=== GRE NUBEFACT CHAOS REPORT ===")
        print(json.dumps(report, indent=2))
        print("=== RUST WORKER JSON LOGS ===")
        print("\n".join(captured))
        return 0
    finally:
        if worker is not None and worker.poll() is None:
            worker.terminate()
            try:
                worker.wait(timeout=10)
            except subprocess.TimeoutExpired:
                worker.kill()
        if server is not None:
            server.shutdown()
            server.server_close()
        if database_url:
            CHAOS.drop_database(args.admin_database_url, database)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence", default=str(EVIDENCE))
    parser.add_argument("--document-type", choices=["09", "31"], default="09")
    parser.add_argument("--delays", nargs="+", type=float, default=[20, 30, 60])
    parser.add_argument("--timeout", type=float, default=240)
    parser.add_argument(
        "--admin-database-url",
        default=os.getenv("LIBREFACT_CHAOS_ADMIN_DATABASE_URL", CHAOS.DEFAULT_ADMIN_URL),
    )
    return parser.parse_args()


if __name__ == "__main__":
    raise SystemExit(run(parse_args()))
