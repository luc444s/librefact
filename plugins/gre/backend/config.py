from __future__ import annotations

import os
from pathlib import Path

from systutor.core.config import load_env_file

REPO_ENV_FILE = Path(__file__).resolve().parents[3] / ".env"
DEFAULT_GRE_ENVIRONMENT = "BETA"
GRE_ENVIRONMENTS = {
    "BETA",
    "PRODUCTION",
    "LOCAL_MOCK",
    "NUBEFACT_SANDBOX",
    "SUNAT_PRODUCTION",
}


def configured_environment() -> str:
    """Return the GRE environment fixed by deployment configuration.

    The frontend never chooses this value; it only displays what the server
    reports. Invalid values fall back to BETA instead of silently targeting
    production.
    """
    load_env_file(REPO_ENV_FILE)
    value = os.getenv("LIBREFACT_GRE_ENVIRONMENT", DEFAULT_GRE_ENVIRONMENT).strip().upper()
    return value if value in GRE_ENVIRONMENTS else DEFAULT_GRE_ENVIRONMENT
