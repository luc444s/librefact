from __future__ import annotations

import os
from pathlib import Path

from systutor.core.config import load_env_file

REPO_ENV_FILE = Path(__file__).resolve().parents[4] / ".env"
SUPPORTED_ENVIRONMENTS = ("BETA", "PRODUCTION")


class SunatConfigurationError(RuntimeError):
    """Raised when the deployment SUNAT environment is missing or invalid."""


def configured_environment() -> str:
    """Return the deployment SUNAT environment from ``LIBREFACT_SUNAT_ENV``.

    The environment is deployment-owned: there is no fallback. A missing or
    invalid value fails closed instead of silently selecting an environment.
    """
    load_env_file(REPO_ENV_FILE)
    value = (os.getenv("LIBREFACT_SUNAT_ENV") or "").strip().upper()
    if value not in SUPPORTED_ENVIRONMENTS:
        raise SunatConfigurationError(
            "LIBREFACT_SUNAT_ENV debe estar definido como BETA o PRODUCTION."
        )
    return value
