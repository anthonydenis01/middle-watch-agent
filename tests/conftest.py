import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
# Tests never read the private name list from a local .env (D-032): same results everywhere.
os.environ["MW_EXCLUDED_VESSEL_PREFIXES"] = ""
FIXTURES = ROOT / "tests" / "fixtures"


@pytest.fixture(scope="session")
def cfg():
    from mw.config import load_config

    return load_config()


@pytest.fixture(scope="session")
def ports(cfg):
    from mw.geo import load_ports

    return load_ports(cfg)
