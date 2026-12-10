#!/usr/bin/env python3
"""Replay the declarative legacy corpus through the public Nubefact API."""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

CORPUS = ROOT / "plugins" / "nubefact_compat" / "tests" / "fixtures" / "legacy"


def _cases() -> list[tuple[str, dict]]:
    return [(path.stem, json.loads(path.read_text(encoding="utf-8"))) for path in sorted(CORPUS.glob("*.json"))]


def _embedded_client():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine, text
    from sqlalchemy.orm import Session, sessionmaker
    from sqlalchemy.pool import StaticPool

    from plugins.nubefact_compat.backend import router
    from plugins.nubefact_compat.backend.models import NubefactIntegration
    from plugins.nubefact_compat.backend.services import auth, series
    from systutor.api.deps import get_db_session

    os.environ.setdefault("NUBEFACT_TOKEN_PEPPER", "embedded-legacy-replay-pepper")
    engine = create_engine("sqlite+pysqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    statements = (
        "CREATE TABLE tenants (id VARCHAR(36) PRIMARY KEY, slug VARCHAR(100))",
        "CREATE TABLE nubefact_integrations (id VARCHAR(36) PRIMARY KEY, tenant_id VARCHAR(36) UNIQUE NOT NULL, issuer_ruc VARCHAR(11) NOT NULL, environment VARCHAR(16) NOT NULL, enabled BOOLEAN NOT NULL, rate_limit_per_minute INTEGER NOT NULL, compat_mode VARCHAR(24) NOT NULL, created_at DATETIME)",
        "CREATE TABLE nubefact_tokens (id VARCHAR(36) PRIMARY KEY, integration_id VARCHAR(36) NOT NULL, selector VARCHAR(16) NOT NULL, token_hash VARCHAR(64) NOT NULL, label VARCHAR(100), revoked_at DATETIME, last_used_at DATETIME, created_at DATETIME, UNIQUE(integration_id, selector))",
        "CREATE TABLE nubefact_rate_windows (id VARCHAR(36) PRIMARY KEY, integration_id VARCHAR(36) NOT NULL, window_start DATETIME NOT NULL, request_count INTEGER NOT NULL, UNIQUE(integration_id, window_start))",
        "CREATE TABLE nubefact_audit (id VARCHAR(36) PRIMARY KEY, integration_id VARCHAR(36) NOT NULL, token_id VARCHAR(36), action VARCHAR(40) NOT NULL, outcome VARCHAR(16) NOT NULL, detail_json TEXT NOT NULL, created_at DATETIME)",
        "CREATE TABLE nubefact_series_aliases (id VARCHAR(36) PRIMARY KEY, integration_id VARCHAR(36) NOT NULL, document_type VARCHAR(24) NOT NULL, legacy_series VARCHAR(255) NOT NULL, canonical_series VARCHAR(4) NOT NULL, is_default BOOLEAN NOT NULL, created_at DATETIME, UNIQUE(integration_id, document_type, legacy_series))",
        "CREATE TABLE nubefact_external_identities (id VARCHAR(36) PRIMARY KEY, integration_id VARCHAR(36) NOT NULL, environment VARCHAR(16) NOT NULL, document_type VARCHAR(8) NOT NULL, external_series VARCHAR(255) NOT NULL, external_number INTEGER NOT NULL, canonical_series VARCHAR(4) NOT NULL, canonical_number INTEGER NOT NULL, payload_hash VARCHAR(64) NOT NULL, response_json TEXT NOT NULL, created_at DATETIME, UNIQUE(integration_id, environment, document_type, external_series, external_number))",
    )
    with engine.begin() as connection:
        for statement in statements:
            connection.execute(text(statement))
    factory = sessionmaker(engine, class_=Session, expire_on_commit=False)
    with factory() as db:
        db.execute(text("INSERT INTO tenants(id, slug) VALUES ('embedded-tenant', 'embedded-tenant')"))
        integration = NubefactIntegration(tenant_id="embedded-tenant", issuer_ruc="20123456789", environment="BETA", compat_mode="legacy_permissive", rate_limit_per_minute=100)
        db.add(integration); db.flush()
        _, token = auth.issue(db, integration, label="embedded-replay")
        db.commit(); integration_id = integration.id
    series.resolve = lambda db, integration, **kwargs: "B001"
    app = FastAPI(); app.include_router(router.public_router)
    def dependency():
        with factory() as db:
            yield db
    app.dependency_overrides[get_db_session] = dependency
    return TestClient(app), integration_id, token, engine


def _send(client, base_url: str, integration: str, token: str, payload: dict):
    path = f"/api/v1/{integration}"
    headers = {"Authorization": f'Token token="{token}"'}
    if not base_url.startswith("embedded:"):
        return client.post(f"{base_url.rstrip('/')}{path}", headers=headers, json=payload, timeout=30)
    return client.post(path, headers=headers, json=payload)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url")
    parser.add_argument("--integration")
    parser.add_argument("--token")
    parser.add_argument("--mode", choices=("dry-run",), default="dry-run")
    parser.add_argument("--expect-no-format-errors", action="store_true")
    args = parser.parse_args()
    external_values = (args.base_url, args.integration, args.token)
    if any(external_values) and not all(external_values):
        parser.error("--base-url, --integration y --token deben indicarse juntos")

    engine = None
    if all(external_values):
        client, base_url, integration, token, mode = httpx.Client(), args.base_url, args.integration, args.token, "external"
    else:
        client, integration, token, engine = _embedded_client()
        base_url, mode = "embedded://testclient", "embedded"

    results = []
    try:
        for name, original in _cases():
            payload = dict(original); payload["dry_run"] = True
            try:
                response = _send(client, base_url, integration, token, payload)
                try:
                    body = response.json()
                except ValueError:
                    body = {"errors": response.text}
                result = {
                    "case": name, "input": original, "profile": "legacy_permissive",
                    "external_series": original.get("serie"), "canonical_series": body.get("serie"),
                    "http": response.status_code, "fiscal_result": body.get("sunat_description"),
                    "reason": body.get("errors") if response.status_code >= 400 else None,
                }
            except httpx.HTTPError as exc:
                result = {
                    "case": name, "input": original, "profile": "legacy_permissive",
                    "external_series": original.get("serie"), "canonical_series": None,
                    "http": None, "fiscal_result": None, "reason": type(exc).__name__,
                }
            results.append(result)
            print(f"{name:32} HTTP={result['http']} externa={result['external_series']!r} canonica={result['canonical_series']!r} motivo={result['reason'] or '-'}")
    finally:
        client.close()
        if engine is not None:
            engine.dispose()

    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    output = ROOT / "artifacts" / f"nubefact-legacy-{stamp}"
    output.mkdir(parents=True, exist_ok=True)
    report_path = output / "report.json"
    report = {"generated_at": datetime.now(UTC).isoformat(), "mode": mode, "base_url": base_url, "profile": "legacy_permissive", "cases": results}
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"REPORT: {report_path}")

    format_errors = [item for item in results if item["http"] == 422]
    failures = [item for item in results if item["http"] is None or (item["http"] and item["http"] >= 500)]
    if format_errors or failures:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
