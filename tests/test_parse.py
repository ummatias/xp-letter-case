from collections import Counter
from datetime import date
from decimal import Decimal

import pytest
from conftest import AS_OF, MACRO, PORTFOLIO, RISK_PROFILE

from xpletter.checks import run_checks
from xpletter.parse import (
    ParseError,
    parse_macro_report_date,
    parse_money,
    parse_pct,
    parse_portfolio,
)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("R$ 30.000,00", "30000.00"),
        ("R$27,812.04", "27812.04"),
        ("R$305.44", "305.44"),
        ("R$ 29,05", "29.05"),
        ("R$ 1.234.567,89", "1234567.89"),
    ],
)
def test_parse_money(text, expected):
    assert parse_money(text) == Decimal(expected)


@pytest.mark.parametrize("text", ["30.000,00", "R$ 1.23.456,00", "R$ 30.000", "R$ abc"])
def test_parse_money_rejects_ambiguous_text(text):
    with pytest.raises(ParseError):
        parse_money(text)


@pytest.mark.parametrize(
    ("text", "expected"), [("-41,7%", "-41.7"), ("8.91%", "8.91"), ("43,5%", "43.5")]
)
def test_parse_pct(text, expected):
    assert parse_pct(text) == Decimal(expected)


def test_albert_portfolio(portfolio):
    counts = Counter(p.asset_class for p in portfolio.positions)
    assert counts == {"stock": 4, "fund": 7, "fixed_income": 1}
    assert portfolio.total == Decimal("386858.82")
    assert portfolio.invested + portfolio.cash == portfolio.total
    assert sum(p.value for p in portfolio.positions) == portfolio.invested
    assert portfolio.snapshot_date == AS_OF
    assert portfolio.client.risk_profile == "Moderado"
    assert portfolio.client.advisor_code == "A7699"


def test_values_before_name_are_paired_with_the_right_fund(portfolio):
    ibiuna = next(p for p in portfolio.positions if p.name.startswith("Ibiuna"))
    assert ibiuna.value == Decimal("11601.02")
    assert ibiuna.applied_value == Decimal("8674.51")


def test_cdb_dates(portfolio):
    [cdb] = portfolio.by_class("fixed_income")
    assert cdb.application_date == date(2021, 9, 6)
    assert cdb.maturity_date == date(2024, 9, 5)


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("R$74,672.62", "R$74,672.63"),
        ("R$27,812.04", "R$27,912.04"),
        ("8.91%", "9.91%"),
        ("R$27,812.04\n", ""),
        ("1547\n", ""),
        ("ARZZ3\n", ""),
    ],
)
def test_corrupted_portfolio_fails_loudly(tmp_path, old, new):
    text = PORTFOLIO.read_text(encoding="utf-8")
    assert old in text
    corrupted = tmp_path / "portfolio.txt"
    corrupted.write_text(text.replace(old, new, 1), encoding="utf-8")
    with pytest.raises(ParseError):
        parse_portfolio(corrupted, RISK_PROFILE, "client-001")


def test_flags_for_albert(portfolio, prices, assets):
    macro_date = parse_macro_report_date(MACRO.read_text(encoding="utf-8"))
    flags = run_checks(portfolio, prices, assets, macro_date, AS_OF)
    assert not [f for f in flags if f.severity == "blocking"]
    assert Counter(f.code for f in flags) == {
        "STALE_DATA": 8,
        "OUTLIER_MOVE": 1,
        "MATURITY_PASSED": 1,
        "CASH_HIGH": 1,
    }
    assert next(f.instrument for f in flags if f.code == "OUTLIER_MOVE") == "HAPV3"


@pytest.mark.parametrize(
    ("field", "value"), [("quantity", 1700), ("name", "lren3"), ("name", "WXYZ3")]
)
def test_bad_stock_is_blocking(portfolio, prices, assets, field, value):
    setattr(portfolio.positions[0], field, value)
    flags = run_checks(portfolio, prices, assets, AS_OF, AS_OF)
    assert "POSITION_MISMATCH" in {f.code for f in flags if f.severity == "blocking"}


def test_unknown_instrument_is_blocking(portfolio, prices, assets):
    portfolio.positions[5].name = "Fundo Desconhecido"
    flags = run_checks(portfolio, prices, assets, AS_OF, AS_OF)
    assert [f.code for f in flags if f.severity == "blocking"] == ["UNKNOWN_INSTRUMENT"]


def test_fund_value_mismatch_is_blocking(portfolio, prices, assets):
    portfolio.positions[4].net_value = Decimal("10")
    flags = run_checks(portfolio, prices, assets, AS_OF, AS_OF)
    assert [f.code for f in flags if f.severity == "blocking"] == ["POSITION_MISMATCH"]
