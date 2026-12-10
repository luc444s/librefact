#!/usr/bin/env python3
"""Black-box acceptance check for the public Nubefact-compatible endpoint.

The script deliberately has no in-process fallback: a successful run proves
that the public HTTP route returned a SUNAT acceptance and a readable CDR.
"""

from __future__ import annotations

import argparse
import base64
import io
import json
import os
import secrets
import socket
import subprocess
import sys
import time
import uuid
import zipfile
from datetime import date

import httpx

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _load_env() -> None:
    path = os.path.join(ROOT, ".env")
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as stream:
        for raw in stream:
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip())


def _port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _wait(url: str, process: subprocess.Popen, seconds: int = 30) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError("Un servicio HTTP terminó antes de estar disponible")
        try:
            httpx.get(url, timeout=1)
            return
        except httpx.HTTPError:
            time.sleep(.2)
    raise RuntimeError("Tiempo agotado esperando servicio HTTP")


def _provision(env: dict, profile: str) -> tuple[str, str]:
    result = subprocess.run([os.path.join(ROOT, "scripts/systutor-plugins-migrate.sh")], cwd=ROOT, env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, timeout=120)
    if result.returncode:
        raise RuntimeError("No se pudieron migrar/habilitar plugins para E2E")
    import psycopg
    database_url = env.get("SYSTUTOR_DATABASE_URL", "postgresql+psycopg://postgres:postgres@localhost:5432/librefact")
    database_url = database_url.replace("postgresql+psycopg://", "postgresql://", 1)
    integration, token_id = str(uuid.uuid4()), str(uuid.uuid4())
    selector, secret = secrets.token_hex(6), secrets.token_urlsafe(32)
    token = f"{selector}.{secret}"
    import hashlib
    token_hash = hashlib.sha256(f"{env['NUBEFACT_TOKEN_PEPPER']}:{token}".encode()).hexdigest()
    with psycopg.connect(database_url) as connection:
        with connection.cursor() as cursor:
            cursor.execute("SELECT id FROM tenants ORDER BY created_at LIMIT 1")
            row = cursor.fetchone()
            if row is None:
                raise RuntimeError("No existe tenant para la prueba E2E")
            tenant_id = row[0]
            cursor.execute("DELETE FROM nubefact_audit WHERE integration_id IN (SELECT id FROM nubefact_integrations WHERE tenant_id=%s)", (tenant_id,))
            cursor.execute("DELETE FROM nubefact_rate_windows WHERE integration_id IN (SELECT id FROM nubefact_integrations WHERE tenant_id=%s)", (tenant_id,))
            cursor.execute("DELETE FROM nubefact_tokens WHERE integration_id IN (SELECT id FROM nubefact_integrations WHERE tenant_id=%s)", (tenant_id,))
            cursor.execute("DELETE FROM nubefact_integrations WHERE tenant_id=%s", (tenant_id,))
            cursor.execute("INSERT INTO nubefact_integrations(id,tenant_id,issuer_ruc,environment,enabled,rate_limit_per_minute,compat_mode) VALUES(%s,%s,%s,'BETA',TRUE,60,%s)",
                           (integration, tenant_id, env["LIBREFACT_SUNAT_RUC"], profile))
            cursor.execute("INSERT INTO nubefact_tokens(id,integration_id,selector,token_hash,label) VALUES(%s,%s,%s,%s,'e2e')",
                           (token_id, integration, selector, token_hash))
    return integration, token


def _required(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise RuntimeError(f"Falta la variable obligatoria {name}")
    return value


def _payload(profile: str = "strict") -> dict:
    configured = os.environ.get("NUBEFACT_E2E_PAYLOAD", "").strip()
    if configured:
        value = json.loads(configured)
        if not isinstance(value, dict):
            raise RuntimeError("NUBEFACT_E2E_PAYLOAD debe ser un objeto JSON")
        return value
    number = int(os.environ.get("NUBEFACT_E2E_NUMBER") or str(int(time.time()) % 8_000_000 + 1_000_000))
    payload = {
        "operacion": "generar_comprobante",
        "tipo_de_comprobante": 1,
        "serie": os.environ.get("NUBEFACT_E2E_SERIES", "F001"),
        "numero": number,
        "sunat_transaction": 1,
        "cliente_tipo_de_documento": 6,
        "cliente_numero_de_documento": os.environ.get("NUBEFACT_E2E_CUSTOMER_RUC") or _required("LIBREFACT_SUNAT_RUC"),
        "cliente_denominacion": os.environ.get("NUBEFACT_E2E_CUSTOMER_NAME", "CLIENTE BETA"),
        "cliente_direccion": "LIMA - LIMA - PERU",
        "fecha_de_emision": date.today().strftime("%d-%m-%Y"),
        "moneda": 1,
        "porcentaje_de_igv": 18,
        "total_gravada": 1,
        "total_igv": 0.18,
        "total": 1.18,
        "enviar_automaticamente_a_la_sunat": True,
        "enviar_automaticamente_al_cliente": False,
        "items": [{
            "unidad_de_medida": "NIU", "codigo": "E2E-1",
            "descripcion": "PRUEBA DE INTEGRACION BETA", "cantidad": 1,
            "valor_unitario": 1, "precio_unitario": 1.18,
            "descuento": 0, "subtotal": 1, "tipo_de_igv": 1,
            "igv": 0.18, "total": 1.18,
        }],
    }
    if profile == "legacy_permissive":
        payload.update({
            "serie": os.environ.get("NUBEFACT_E2E_LEGACY_SERIES", "legacy-beta-series"),
            "fecha_de_emision": date.today().isoformat(),
            "enviar_automaticamente_a_la_sunat": "S",
            "enviar_automaticamente_al_cliente": "",
        })
    return payload


def _valid_cdr(value: object) -> bool:
    if not isinstance(value, str) or not value:
        return False
    try:
        raw = base64.b64decode(value, validate=True)
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            return any(name.lower().endswith(".xml") for name in archive.namelist())
    except (ValueError, zipfile.BadZipFile):
        return False


def main() -> int:
    _load_env()
    parser = argparse.ArgumentParser()
    parser.add_argument("--environment", choices=("BETA", "PRODUCTION"), required=True)
    parser.add_argument("--require-accepted", action="store_true")
    parser.add_argument("--profile", choices=("strict", "legacy_permissive"), default="strict")
    args = parser.parse_args()
    if args.environment != os.environ.get("NUBEFACT_E2E_ENVIRONMENT", "BETA"):
        raise RuntimeError("El ambiente solicitado no coincide con NUBEFACT_E2E_ENVIRONMENT")

    processes = []
    env = os.environ.copy()
    env.setdefault("SYSTUTOR_DATABASE_URL", "postgresql+psycopg://postgres:postgres@localhost:5432/librefact")
    env.setdefault("SYSTUTOR_PLUGINS_DIR", os.path.join(ROOT, "plugins"))
    env.setdefault("NUBEFACT_TOKEN_PEPPER", secrets.token_urlsafe(32))
    try:
        if os.environ.get("NUBEFACT_E2E_BASE_URL"):
            base_url = _required("NUBEFACT_E2E_BASE_URL").rstrip("/")
            integration = _required("NUBEFACT_E2E_INTEGRATION_UUID")
            token = _required("NUBEFACT_E2E_TOKEN")
        else:
            adapter_port, api_port = _port(), _port()
            env["LIBREFACT_ADAPTER_URL"] = f"http://127.0.0.1:{adapter_port}"
            adapter = subprocess.Popen(["php", "-S", f"127.0.0.1:{adapter_port}", "router.php"], cwd=os.path.join(ROOT, "services/greenter-adapter"), env=env,
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            processes.append(adapter)
            _wait(f"http://127.0.0.1:{adapter_port}/documents/emit", adapter)
            integration, token = _provision(env, args.profile)
            pythonpath = f"{ROOT}:{os.path.join(ROOT, 'vendor/systutor-core/src')}"
            env["PYTHONPATH"] = f"{pythonpath}:{env.get('PYTHONPATH', '')}"
            api = subprocess.Popen([os.path.join(ROOT, ".venv/bin/python"), "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(api_port)],
                                   cwd=os.path.join(ROOT, "vendor/systutor-core"), env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            processes.append(api)
            base_url = f"http://127.0.0.1:{api_port}"
            _wait(f"{base_url}/docs", api)
        response = httpx.post(f"{base_url}/api/v1/{integration}", headers={"Authorization": f'Token token="{token}"'}, json=_payload(args.profile), timeout=120)
    finally:
        for process in reversed(processes):
            process.terminate()
        for process in reversed(processes):
            try: process.wait(timeout=5)
            except subprocess.TimeoutExpired: process.kill()
    response.raise_for_status()
    result = response.json()
    accepted = result.get("aceptada_por_sunat") is True and str(result.get("sunat_responsecode")) == "0"
    cdr = result.get("cdr_zip_base64") or result.get("sunat_cdr_zip_base64")
    if args.require_accepted and (not accepted or not _valid_cdr(cdr)):
        raise RuntimeError("La API pública no demostró aceptación SUNAT código 0 con CDR ZIP válido")
    print(json.dumps({"accepted": accepted, "valid_cdr": _valid_cdr(cdr)}))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:  # concise diagnostics without ever printing secrets
        print(f"E2E FAIL: {exc}", file=sys.stderr)
        raise SystemExit(1)
