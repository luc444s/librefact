from __future__ import annotations

import base64
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException

from plugins.ventas.facturacion.backend.routers import emissions as router


class EmissionZipDownloadTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.root = Path(self.temp_dir.name)
        self.zip_bytes = b"PK\x03\x04stored-cdr-bytes"
        self.relative_path = Path("storage/sunat/cdr/20123456789/01/F001-7/cdr.zip")
        target = self.root / self.relative_path
        target.parent.mkdir(parents=True)
        target.write_bytes(self.zip_bytes)

    def test_download_returns_stored_bytes_and_document_name(self) -> None:
        emission = SimpleNamespace(cdr_zip_path=str(self.relative_path))
        db = object()
        with (
            patch.object(router, "_PROJECT_ROOT", self.root),
            patch.object(router.emissions, "get_emission", return_value=emission) as get_emission,
        ):
            result = router.download_emission_zip_endpoint(
                "emission-1", db=db, tenant_context=SimpleNamespace(current_tenant_id="tenant-a")
            )

        get_emission.assert_called_once_with(db, tenant_id="tenant-a", emission_id="emission-1")
        self.assertEqual(result["filename"], "cdr.zip")
        self.assertEqual(result["mime_type"], "application/zip")
        self.assertEqual(base64.b64decode(result["content_base64"]), self.zip_bytes)

    def test_other_tenant_or_missing_zip_returns_not_found(self) -> None:
        for emission in (None, SimpleNamespace(cdr_zip_path=None)):
            with patch.object(router.emissions, "get_emission", return_value=emission):
                with self.assertRaises(HTTPException) as raised:
                    router.download_emission_zip_endpoint(
                        "emission-1", db=object(), tenant_context=SimpleNamespace(current_tenant_id="tenant-b")
                    )
            self.assertEqual(raised.exception.status_code, 404)


if __name__ == "__main__":
    unittest.main()
