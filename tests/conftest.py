import json
import sys
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from xpletter.checks import run_checks  # noqa: E402
from xpletter.claims import build_claims, load_benchmarks, load_macro_facts  # noqa: E402
from xpletter.parse import (  # noqa: E402
    load_asset_master,
    parse_macro_report_date,
    parse_portfolio,
    parse_prices,
)
from xpletter.performance import sleeve_result, stock_results  # noqa: E402
from xpletter.recommend import reconcile_matured  # noqa: E402
from xpletter.rivet_bridge import SECTIONS_FIXTURE  # noqa: E402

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


@pytest.fixture
def letter_inputs(portfolio, prices, assets):
    """Claims and recommendations for Albert, built from the challenge inputs."""
    text = MACRO.read_text(encoding="utf-8")
    report_date = parse_macro_report_date(text)
    claims = build_claims(
        portfolio,
        stock_results(portfolio, prices),
        sleeve_result(portfolio, prices),
        load_macro_facts(ROOT / "config" / "macro_facts.json", text, report_date),
        report_date,
        assets,
        run_checks(portfolio, prices, assets, report_date, AS_OF),
        load_benchmarks(ROOT / "config" / "benchmarks.json", AS_OF),
    )
    return claims, reconcile_matured(portfolio, assets, AS_OF)


@pytest.fixture
def claims(letter_inputs):
    return letter_inputs[0]


@pytest.fixture
def saved_sections():
    return json.loads(SECTIONS_FIXTURE.read_text(encoding="utf-8"))
