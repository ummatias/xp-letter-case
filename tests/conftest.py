import sys
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from xpletter.parse import (
    parse_portfolio,
    parse_prices,
)

INPUT_DIR = ROOT / "data" / "input"
PORTFOLIO = INPUT_DIR / "XP - Albert_s portfolio.txt"
RISK_PROFILE = INPUT_DIR / "XP - Albert_s risk profile.txt"
AS_OF = date(2025, 5, 7)


@pytest.fixture
def portfolio():
    return parse_portfolio(PORTFOLIO, RISK_PROFILE, "client-001")


@pytest.fixture
def prices():
    return parse_prices(INPUT_DIR / "profitability_calc_wip.csv")