from __future__ import annotations

import os
from pathlib import Path

from systutor.core.config import load_env_file

REPO_ENV_FILE = Path(__file__).resolve().parents[3] / ".env"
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
    reports. There is no fallback: a missing or invalid value is a
    configuration error, so a deployment cannot silently target an unintended
    environment.
    """
    load_env_file(REPO_ENV_FILE)
    value = (os.getenv("LIBREFACT_GRE_ENVIRONMENT") or "").strip().upper()
    if value not in GRE_ENVIRONMENTS:
        raise ValueError(
            "LIBREFACT_GRE_ENVIRONMENT debe estar definido como BETA, PRODUCTION, "
            "LOCAL_MOCK, NUBEFACT_SANDBOX o SUNAT_PRODUCTION."
        )
    return value
