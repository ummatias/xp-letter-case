import sys
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


from xpletter.parse import (  # noqa: E402
    load_asset_master,
    parse_portfolio,
    parse_prices,
)
INPUT_DIR = ROOT / "data" / "input"
PORTFOLIO = INPUT_DIR / "XP - Albert_s portfolio.txt"
RISK_PROFILE = INPUT_DIR / "XP - Albert_s risk profile.txt"
MACRO = INPUT_DIR / "XP - Macro analysis.txt"
AS_OF = date(2025, 5, 7)


@pytest.fixture
def portfolio():
    return parse_portfolio(PORTFOLIO, RISK_PROFILE, "client-001")


@pytest.fixture
def prices():
    return parse_prices(INPUT_DIR / "profitability_calc_wip.csv")


@pytest.fixture
def assets():
    return load_asset_master(ROOT / "config" / "asset_master.csv")
