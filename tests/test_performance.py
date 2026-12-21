from decimal import Decimal

from xpletter.performance import sleeve_result, stock_results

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
