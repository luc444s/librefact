from __future__ import annotations

import json
import py_compile
import tempfile
import unittest
from pathlib import Path

from deterministics_tools.split_py import build_plan, main

ROOT = Path(__file__).resolve().parent
FIXTURES = ROOT / "fixtures"


class SplitPyTests(unittest.TestCase):
    def test_build_plan_is_deterministic(self) -> None:
        source = FIXTURES / "sample.py"
        config = FIXTURES / "split.yaml"

        first = build_plan(source, config)
        second = build_plan(source, config)

        self.assertEqual(first, second)
        self.assertEqual(first["schema_version"], 1)
        self.assertEqual(first["pinned"][0]["reason"], "SIDE_EFFECT")
        self.assertEqual(
            [symbol["name"] for symbol in first["symbols"]],
            ["__future__:annotations", "os", "VALUE", "helper", "Thing"],
        )

    def test_plan_and_verify_commands(self) -> None:
        source = FIXTURES / "sample.py"
        config = FIXTURES / "split.yaml"
        with tempfile.TemporaryDirectory() as temp_dir:
            plan_path = Path(temp_dir) / "split-plan.json"
            self.assertEqual(
                main(["plan", str(source), "--config", str(config), "--out", str(plan_path)]),
                0,
            )
            plan = json.loads(plan_path.read_text(encoding="utf-8"))
            self.assertEqual(plan["moves"], [])
            self.assertEqual(main(["verify", str(plan_path)]), 0)
            self.assertEqual(main(["apply", str(plan_path)]), 0)

    def test_fastapi_routes_generate_dry_run_moves(self) -> None:
        source = FIXTURES / "fastapi_router.py"
        config = FIXTURES / "fastapi_split.yaml"

        plan = build_plan(source, config)

        self.assertEqual(
            [(move["symbol"], move["group"], move["to"]) for move in plan["moves"]],
            [
                ("list_products", "products", "endpoints/products.py"),
                ("post_price", "pricing", "endpoints/pricing.py"),
                ("list_categories", "categories", "endpoints/categories.py"),
            ],
        )
        self.assertEqual(
            [(target["path"], target["symbols"]) for target in plan["targets"]],
            [
                ("endpoints/categories.py", ["list_categories"]),
                ("endpoints/pricing.py", ["post_price"]),
                ("endpoints/products.py", ["list_products"]),
            ],
        )

    def _apply_fixture(self, temp_dir: str) -> tuple[Path, Path]:
        root = Path(temp_dir)
        source = root / "fastapi_router.py"
        config = root / "fastapi_split.yaml"
        source.write_text((FIXTURES / "fastapi_router.py").read_text(encoding="utf-8"), encoding="utf-8")
        config.write_text((FIXTURES / "fastapi_split.yaml").read_text(encoding="utf-8"), encoding="utf-8")
        plan_path = root / "plan.json"
        self.assertEqual(main(["plan", str(source), "--config", str(config), "--out", str(plan_path)]), 0)
        self.assertEqual(main(["apply", str(plan_path)]), 0)
        return source, root / "endpoints"

    def test_apply_fastapi_generates_importable_modules(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            source, endpoints = self._apply_fixture(temp_dir)

            shared = (endpoints / "_shared.py").read_text(encoding="utf-8")
            self.assertIn("router = APIRouter()", shared)
            self.assertIn('"router"', shared)
            for name in ("products", "pricing", "categories"):
                text = (endpoints / f"{name}.py").read_text(encoding="utf-8")
                self.assertIn("from endpoints._shared import", text)
                self.assertIn("router", text)
                self.assertNotIn("router = APIRouter()", text)

            orchestrator = source.read_text(encoding="utf-8")
            self.assertIn("from endpoints import (", orchestrator)
            self.assertIn("    categories,", orchestrator)
            self.assertIn("    products,", orchestrator)
            self.assertIn('"router"', orchestrator)

            for path in [source, *endpoints.glob("*.py")]:
                py_compile.compile(str(path), doraise=True)

    def test_apply_fastapi_is_idempotent_after_apply(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            source, _ = self._apply_fixture(temp_dir)
            config = Path(temp_dir) / "fastapi_split.yaml"
            plan_path = Path(temp_dir) / "second-plan.json"
            self.assertEqual(main(["plan", str(source), "--config", str(config), "--out", str(plan_path)]), 0)
            second = json.loads(plan_path.read_text(encoding="utf-8"))
            self.assertEqual(second["moves"], [])


if __name__ == "__main__":
    unittest.main()
