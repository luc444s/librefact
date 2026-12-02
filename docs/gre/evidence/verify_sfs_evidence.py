#!/usr/bin/env python3
"""Fail unless recorded SFS evidence proves one accepted and one rejected GRE 31."""

import json
import re
from pathlib import Path

path = Path(__file__).resolve().parent / "sfs-e2e-evidence.json"
data = json.loads(path.read_text())
assert data["sfs_version"] == "2.6"
assert data["production_traffic"] is False
assert re.fullmatch(r"[0-9a-f]{64}", data["jar_sha256"])
cases = {case["case"]: case for case in data["cases"]}
assert cases["positive"]["status"] == "02", cases["positive"]
assert cases["negative"]["status"] == "06", cases["negative"]
assert cases["positive"]["identity"] != "20111111111-31-V001-1"
assert cases["negative"]["identity"] != "20111111111-31-V001-2"
for case in cases.values():
    assert re.fullmatch(r"20123456789-31-V\d{3}-\d+", case["identity"])
    assert re.fullmatch(r"[0-9a-f]{64}", case["input_xml_sha256"])
    assert re.fullmatch(r"[0-9a-f]{64}", case["input_zip_sha256"])
print("SFS evidence verified: positive=02 negative=06")
