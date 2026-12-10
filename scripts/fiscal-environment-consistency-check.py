#!/usr/bin/env python3
"""Check canonical fiscal configuration and Nubefact cache consistency."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from sqlalchemy import text

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "vendor" / "systutor-core" / "src")]

from systutor.core.config import get_settings  # noqa: E402
from systutor.core.database import build_session_factory  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--expect", choices=("BETA", "PRODUCTION"), required=True)
    expected = parser.parse_args().expect
    factory = build_session_factory(get_settings())
    with factory() as db:
        missing = db.execute(text("SELECT t.id FROM tenants t LEFT JOIN cfg_fiscal_environment c ON c.tenant_id=t.id WHERE c.tenant_id IS NULL")).scalars().all()
        rows = db.execute(text("SELECT tenant_id, environment FROM cfg_fiscal_environment ORDER BY tenant_id")).all()
        divergent = db.execute(text("SELECT ni.tenant_id FROM nubefact_integrations ni JOIN cfg_fiscal_environment c ON c.tenant_id=ni.tenant_id WHERE ni.environment<>c.environment")).all()
    errors = []
    if missing:
        errors.append(f"tenants without configuration={len(missing)}")
    wrong = [row for row in rows if row.environment != expected]
    if wrong:
        errors.append(f"rows different from {expected}={len(wrong)}")
    if divergent:
        errors.append(f"divergent Nubefact integrations={len(divergent)}")
    if errors:
        print("FAIL: " + "; ".join(errors), file=sys.stderr)
        return 1
    print(f"PASS: tenants={len(rows)} environment={expected} integrations aligned")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
