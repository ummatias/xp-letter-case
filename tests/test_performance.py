import json
from datetime import timedelta
from decimal import Decimal

import pytest
from conftest import AS_OF, MACRO, ROOT

from xpletter.claims import claims_for, format_money, format_pct, load_macro_facts
from xpletter.parse import ParseError, parse_macro_report_date
from xpletter.performance import sleeve_result, stock_results
from xpletter.recommend import build_recommendations, reconcile_matured

GOLDEN = {
    "LREN3": ("8.94", "2282.38"),
    "MRFG3": ("-16.38", "-3023.04"),
    "ARZZ3": ("0.05", "5.79"),
    "HAPV3": ("76.44", "2660.84"),
}


def as_percent(value):
    return (value * 100).quantize(Decimal("0.01"))


def test_golden_stock_results(portfolio, prices):
    actual = {
        r.ticker: (as_percent(r.monthly_return), r.monthly_pnl)
        for r in stock_results(portfolio, prices)
    }
    assert actual == {t: (Decimal(r), Decimal(p)) for t, (r, p) in GOLDEN.items()}


def test_golden_sleeve(portfolio, prices):
    sleeve = sleeve_result(portfolio, prices)
    assert as_percent(sleeve.monthly_return) == Decimal("3.30")
    assert sleeve.monthly_pnl == Decimal("1925.97")


def test_since_purchase_return_matches_the_statement(portfolio, prices):
    stated = {p.name: p.stated_return_pct for p in portfolio.by_class("stock")}
    for result in stock_results(portfolio, prices):
        difference = result.since_purchase_return * 100 - stated[result.ticker]
        assert abs(difference) < Decimal("0.05")


def test_pt_br_formatting():
    assert format_money(Decimal("1925.97")) == "R$ 1.925,97"
    assert format_money(Decimal("-3023.04"), signed=True) == "-R$ 3.023,04"
    assert format_pct(Decimal("3.2989")) == "+3,30%"
    assert format_pct(Decimal("19.302"), decimals=1, signed=False) == "19,3%"


def test_claim_displays(claims):
    displays = {c.id: c.display for c in claims}
    assert displays["stock_sleeve.monthly_return"] == "+3,30%"
    assert displays["stock_sleeve.monthly_pnl"] == "+R$ 1.925,97"
    assert displays["report.month"] == "maio de 2025"
    assert displays["macro.report_date"] == "fevereiro de 2025"
    assert displays["position.CDB_C6.maturity_date"] == "5 de setembro de 2024"
    assert displays["cash.pct_total"] == "19,3%"
    assert len(displays) == len(claims)


def test_account_never_reaches_a_section(claims):
    for section in ("opening", "performance", "outlook", "recommendations", "closing"):
        section_claims = claims_for(claims, section)
        assert section_claims
        assert "792854" not in json.dumps([c.model_dump() for c in section_claims])


def test_no_total_portfolio_return(claims):
    monthly = {c.role for c in claims if c.period == "monthly" and c.status == "verified"}
    assert monthly == {
        "stock_sleeve_monthly_return",
        "stock_sleeve_monthly_pnl",
        "stock_monthly_return",
        "stock_monthly_pnl",
        "stock_monthly_list",
        "stock_sleeve_monthly_return_excluding",
        "benchmark_monthly",
        "benchmark_summary",
    }


def test_each_ticker_is_printed_next_to_its_own_figure(claims):
    displays = {c.id: c.display for c in claims}
    assert displays["stocks.monthly_returns"] == (
        "LREN3 +8,94%, MRFG3 -16,38%, ARZZ3 (atual AZZA3) +0,05% e HAPV3 +76,44%"
    )
    assert displays["stocks.since_purchase_returns"] == (
        "LREN3 -41,69%, MRFG3 +43,50%, ARZZ3 (atual AZZA3) -31,05% e HAPV3 -74,58%"
    )
    assert displays["benchmarks.summary"] == (
        "CDI +1,00%, Ibovespa +6,22% e IPCA +0,56% em março de 2025"
    )


def test_totals_and_sleeve_without_the_outlier(claims):
    displays = {c.id: c.display for c in claims}
    assert displays["stock_sleeve.monthly_return_excluding"] == "-1,34%"
    assert displays["stocks.total_since_purchase"] == "-38,74% (-R$ 38.143,63)"
    assert displays["funds.total_since_purchase"] == "+11,15% (cotas de abril de 2024)"
    assert displays["client.risk_profile"] == "Moderado"


def test_no_outlier_means_no_excluded_sleeve(portfolio, prices):
    from xpletter.performance import sleeve_excluding

    assert sleeve_excluding(portfolio, prices, []) is None


def test_model_gets_no_single_stock_or_benchmark_figure(claims):
    allowed = {c.role for c in claims_for(claims, "performance")}
    assert not allowed & {
        "stock_monthly_return",
        "stock_since_purchase_return",
        "benchmark_monthly",
    }


def test_fund_monthly_return_is_missing(claims):
    [claim] = [c for c in claims if c.role == "fund_monthly_return"]
    assert (claim.status, claim.display) == ("missing", "em apuração")


def test_macro_quote_must_be_in_the_report():
    path = ROOT / "config" / "macro_facts.json"
    text = MACRO.read_text(encoding="utf-8").replace("6,1%", "4,0%")
    with pytest.raises(ParseError, match="ipca"):
        load_macro_facts(path, text, parse_macro_report_date(text))


def test_matured_position_is_reconciled(portfolio, assets, claims):
    [item] = reconcile_matured(portfolio, assets, AS_OF)
    assert (item.action, item.instruments, item.illustrative) == ("reconcile", ["CDB C6"], False)
    assert set(item.claim_ids) <= {c.id for c in claims}


@pytest.mark.parametrize("days_left", [0, 1])
def test_position_not_past_maturity_is_not_reconciled(portfolio, assets, days_left):
    [cdb] = portfolio.by_class("fixed_income")
    cdb.maturity_date = AS_OF + timedelta(days=days_left)
    assert reconcile_matured(portfolio, assets, AS_OF) == []


def test_recommendations_for_albert(portfolio, assets):
    items = build_recommendations(portfolio, assets, AS_OF, ROOT / "config")
    assert [(r.action, r.instruments, r.illustrative) for r in items] == [
        ("reconcile", ["CDB C6"], False),
        ("review", ["Riza Lotus Plus", "Brave I"], True),
        ("buy_candidate", ["Tesouro IPCA+"], True),
    ]


def test_no_buy_candidate_without_excess_cash(portfolio, assets):
    portfolio.cash = Decimal(0)
    items = build_recommendations(portfolio, assets, AS_OF, ROOT / "config")
    assert "buy_candidate" not in {r.action for r in items}


def test_other_risk_profile_gets_no_illustrative_items(portfolio, assets):
    portfolio.client.risk_profile = "Conservador"
    items = build_recommendations(portfolio, assets, AS_OF, ROOT / "config")
    assert [r.action for r in items] == ["reconcile"]
