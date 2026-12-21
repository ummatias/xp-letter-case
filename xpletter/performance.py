from xpletter.models import Flag, Portfolio, Price, SleeveResult, StockResult


def stock_results(portfolio: Portfolio, prices: dict[str, Price]) -> list[StockResult]:
    results = []
    for position in portfolio.by_class("stock"):
        price = prices[position.name]
        results.append(
            StockResult(
                ticker=position.name,
                monthly_return=price.current / price.previous - 1,
                monthly_pnl=position.quantity * (price.current - price.previous),
                since_purchase_return=price.current / position.average_price - 1,
            )
        )
    return results


def sleeve_result(
    portfolio: Portfolio, prices: dict[str, Price], exclude: frozenset[str] = frozenset()
) -> SleeveResult:
    stocks = [p for p in portfolio.by_class("stock") if p.name not in exclude]
    current = sum(p.quantity * prices[p.name].current for p in stocks)
    previous = sum(p.quantity * prices[p.name].previous for p in stocks)
    return SleeveResult(monthly_return=current / previous - 1, monthly_pnl=current - previous)


def sleeve_excluding(
    portfolio: Portfolio, prices: dict[str, Price], flags: list[Flag]
) -> SleeveResult | None:
    """The sleeve without stocks whose move is under verification, if there are any."""
    outliers = frozenset(f.instrument for f in flags if f.code == "OUTLIER_MOVE")
    if not outliers or all(p.name in outliers for p in portfolio.by_class("stock")):
        return None
    return sleeve_result(portfolio, prices, exclude=outliers)
