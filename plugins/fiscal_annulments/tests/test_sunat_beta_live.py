import os
import pytest

pytestmark = pytest.mark.sunat_beta_live


@pytest.mark.skipif(os.getenv("FISCAL_ANNULMENTS_ALLOW_REAL_SUNAT_BETA") != "1", reason="NOT_RUN: real SUNAT BETA not authorized")
def test_ra_and_rc_are_confirmed_by_ticket():
    pytest.skip("NOT_RUN: live credentials/evidence fixture is not configured in this environment")
