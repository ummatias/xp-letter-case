from xpletter.models import Portfolio, Price, SleeveResult, StockResult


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


def sleeve_result(portfolio: Portfolio, prices: dict[str, Price]) -> SleeveResult:
    stocks = portfolio.by_class("stock")
    current = sum(p.quantity * prices[p.name].current for p in stocks)
    previous = sum(p.quantity * prices[p.name].previous for p in stocks)
    return SleeveResult(monthly_return=current / previous - 1, monthly_pnl=current - previous)
