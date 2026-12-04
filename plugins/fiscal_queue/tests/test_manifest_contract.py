from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def test_manifest_declares_a_permission_and_worker_contract_dependencies():
    manifest = json.loads(
        (ROOT / "plugins" / "fiscal_queue" / "plugin.json").read_text()
    )

    assert manifest["permissions"] == ["fiscal_queue.jobs.manage"]
    assert "gre" in manifest["requires"]
    assert "ventas" in manifest["requires"]
    assert manifest["id"] == "fiscal_queue"


def test_fiscal_queue_does_not_depend_on_dramatiq():
    package = (ROOT / "plugins" / "fiscal_queue" / "backend" / "plugin.py").read_text()
    executor = (
        ROOT / "plugins" / "fiscal_queue" / "backend" / "services" / "executor.py"
    ).read_text()

    assert "dramatiq" not in package.lower()
    assert "dramatiq" not in executor.lower()
