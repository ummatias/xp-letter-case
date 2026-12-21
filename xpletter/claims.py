import json
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from xpletter.models import Asset, Claim, Flag, Portfolio, SleeveResult, StockResult
from xpletter.parse import PT_MONTHS, ParseError

CLASS_LABELS = {"stock": "Ações", "fund": "Fundos", "fixed_income": "Renda fixa", "cash": "Caixa"}
PORTFOLIO_SOURCE = "XP portfolio statement"


def _to_pt_br(number: Decimal, decimals: int) -> str:
    rounded = abs(number).quantize(Decimal(1).scaleb(-decimals), rounding=ROUND_HALF_UP)
    return f"{rounded:,}".translate(str.maketrans(",.", ".,"))


def _sign(number: Decimal, signed: bool) -> str:
    if number < 0:
        return "-"
    return "+" if signed and number > 0 else ""


def format_money(amount: Decimal, signed: bool = False) -> str:
    return f"{_sign(amount, signed)}R$ {_to_pt_br(amount, 2)}"


def format_pct(percentage: Decimal, decimals: int = 2, signed: bool = True) -> str:
    return f"{_sign(percentage, signed)}{_to_pt_br(percentage, decimals)}%"


def format_month(day: date) -> str:
    return f"{PT_MONTHS[day.month - 1]} de {day.year}"


def format_date(day: date) -> str:
    return f"{day.day} de {format_month(day)}"


def load_macro_facts(path: Path, macro_text: str, report_date: date) -> dict:
    macro = json.loads(path.read_text(encoding="utf-8"))
    if macro["report_date"] != report_date.isoformat():
        raise ParseError(
            f"macro_facts.json covers the report of {macro['report_date']}, input is {report_date}"
        )
    normalized = " ".join(macro_text.split())
    for fact in macro["facts"]:
        if fact["quote"] not in normalized:
            raise ParseError(f"Macro quote for {fact['indicator']} is not in the report")
    return macro


def load_benchmarks(path: Path, as_of: date) -> list[dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return data["benchmarks"] if data["month"] == f"{as_of:%Y-%m}" else []


def extraction_flags(extracted: str | dict, macro: dict, macro_text: str) -> list[Flag]:
    """Compare model-extracted forecasts with the report text and the hand-checked values."""
    try:
        facts = json.loads(extracted) if isinstance(extracted, str) else extracted
        found = {fact["indicator"]: fact for fact in facts["facts"]}
    except (json.JSONDecodeError, KeyError, TypeError):
        found = {}
    normalized = " ".join(macro_text.split()).casefold()
    flags = []
    for reference in macro["facts"]:
        if isinstance(reference["value"], str):
            continue
        fact = found.get(reference["indicator"], {})
        # Models often capitalize the first letter of a quote or end it with a full stop.
        quote = " ".join(str(fact.get("quote", "")).split()).casefold().strip(" .")
        value = str(fact.get("value", ""))
        try:
            same_value = float(value.replace(",", ".")) == reference["value"]
        except ValueError:
            same_value = False
        if not (quote and quote in normalized and value in quote and same_value):
            flags.append(
                Flag(
                    code="MACRO_EXTRACTION",
                    severity="review",
                    instrument=None,
                    message=(
                        f"Extracted {reference['indicator']} was not confirmed by the report; "
                        "the hand-checked value is used"
                    ),
                )
            )
    return flags


def _join(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " e " + items[-1]


def _stock_lists(
    results: list[StockResult], outliers: set[str], names: dict[str, str]
) -> list[Claim]:
    """Python writes each ticker next to its own figure, so the model cannot pair them wrongly."""
    context = (
        "Each ticker is already printed next to its own return. Do not repeat or describe them."
    )
    flagged = [r.ticker for r in results if r.ticker in outliers]
    if flagged:
        context += (
            f" {_join(flagged)} had an unusual move, under verification with the advisor:"
            " say so in its own sentence, naming the stock."
        )
    common = {"source": "performance.py", "status": "verified", "sections": ["performance"]}
    return [
        Claim(
            id="stocks.monthly_returns",
            role="stock_monthly_list",
            value="; ".join(f"{r.ticker} {float(r.monthly_return)}" for r in results),
            display=_join(
                [
                    f"{names.get(r.ticker, r.ticker)} {format_pct(r.monthly_return * 100)}"
                    for r in results
                ]
            ),
            period="monthly",
            instruments=[r.ticker for r in results],
            context=context,
            **common,
        ),
        Claim(
            id="stocks.since_purchase_returns",
            role="stock_since_purchase_list",
            value="; ".join(f"{r.ticker} {float(r.since_purchase_return)}" for r in results),
            display=_join(
                [
                    f"{names.get(r.ticker, r.ticker)} {format_pct(r.since_purchase_return * 100)}"
                    for r in results
                ]
            ),
            period="since_purchase",
            instruments=[r.ticker for r in results],
            context="Each ticker is already printed next to its own return since purchase. "
            "Do not repeat or describe them.",
            **common,
        ),
    ]


def _stock_claims(
    results: list[StockResult], flags: list[Flag], names: dict[str, str]
) -> list[Claim]:
    outliers = {f.instrument for f in flags if f.code == "OUTLIER_MOVE"}
    claims = _stock_lists(results, outliers, names)
    for result in results:
        context = ""
        if result.ticker in outliers:
            context = "Unusual move, under verification with the advisor. Say so when citing it."
        common = {
            "source": "performance.py",
            "status": "verified",
            # Used by the charts. The model cites the lists above instead.
            "sections": ["charts"],
            "instruments": [result.ticker],
        }
        claims += [
            Claim(
                id=f"stock.{result.ticker}.monthly_return",
                role="stock_monthly_return",
                value=float(result.monthly_return),
                display=format_pct(result.monthly_return * 100),
                period="monthly",
                context=context,
                **common,
            ),
            Claim(
                id=f"stock.{result.ticker}.monthly_pnl",
                role="stock_monthly_pnl",
                value=float(result.monthly_pnl),
                display=format_money(result.monthly_pnl, signed=True),
                period="monthly",
                context=context,
                **common,
            ),
            Claim(
                id=f"stock.{result.ticker}.since_purchase_return",
                role="stock_since_purchase_return",
                value=float(result.since_purchase_return),
                display=format_pct(result.since_purchase_return * 100),
                period="since_purchase",
                **common,
            ),
        ]
    return claims


def _totals_since_purchase(portfolio: Portfolio) -> list[Claim]:
    """Cost against current value, so the client sees the size of the loss or gain."""
    stocks = portfolio.by_class("stock")
    cost = sum(p.quantity * p.average_price for p in stocks)
    value = sum(p.value for p in stocks)
    funds = portfolio.by_class("fund")
    applied = sum(p.applied_value for p in funds)
    gross = sum(p.value for p in funds)
    latest_quote = max(p.quote_date for p in funds)
    stock_return = value / cost - 1
    fund_return = gross / applied - 1
    return [
        Claim(
            id="stocks.total_since_purchase",
            role="stock_total_since_purchase",
            value=float(stock_return),
            display=f"{format_pct(stock_return * 100)} ({format_money(value - cost, signed=True)})",
            period="since_purchase",
            source=f"{PORTFOLIO_SOURCE}: quantity x average price against position value",
            status="verified",
            sections=["performance"],
            context="Total of all the stocks since purchase: current value against what they cost.",
        ),
        Claim(
            id="funds.total_since_purchase",
            role="fund_total_since_purchase",
            value=float(fund_return),
            display=f"{format_pct(fund_return * 100)} (cotas de {format_month(latest_quote)})",
            period="since_purchase",
            source=f"{PORTFOLIO_SOURCE}: gross value against applied value, before tax",
            status="verified",
            sections=["performance"],
            context="Total of all the funds since investment, before tax. The quotes are old, "
            "and the display already says from when.",
        ),
    ]


def _fund_claims(portfolio: Portfolio, names: dict[str, str]) -> list[Claim]:
    funds = portfolio.by_class("fund")
    claims = [
        Claim(
            id=f"fund.{names[fund.name].replace(' ', '_')}.since_inception_return",
            role="fund_since_inception_return",
            value=float(fund.stated_return_pct / 100),
            display=f"{format_pct(fund.stated_return_pct)} (cota de {format_date(fund.quote_date)})",
            period="since_purchase",
            source=PORTFOLIO_SOURCE,
            status="verified",
            sections=["performance"],
            instruments=[names[fund.name]],
        )
        for fund in funds
    ]
    claims.append(
        Claim(
            id="funds.monthly_return",
            role="fund_monthly_return",
            value="missing",
            display="em apuração",
            period="monthly",
            source="not available in the inputs",
            status="missing",
            sections=["performance"],
            instruments=[names[fund.name] for fund in funds],
        )
    )
    return claims


def _macro_claims(macro: dict, report_date: date) -> list[Claim]:
    claims = [
        Claim(
            id="macro.report_date",
            role="macro_report_date",
            value=report_date.isoformat(),
            display=format_month(report_date),
            period="n/a",
            source=macro["source"],
            status="verified",
            sections=["opening", "outlook"],
        )
    ]
    for fact in macro["facts"]:
        claims.append(
            Claim(
                id=f"macro.{fact['indicator']}",
                role="macro_forecast",
                value=fact["value"],
                display=fact["display"],
                period="n/a",
                source=macro["source"],
                status="verified",
                sections=["outlook", "recommendations"],
                instruments=fact["instruments"],
                context=fact["context"],
            )
        )
    return claims


def _benchmark_claims(benchmarks: list[dict]) -> list[Claim]:
    claims = [
        Claim(
            id=f"benchmark.{item['id']}",
            role="benchmark_monthly",
            value=item["value"],
            display=item["display"],
            period="monthly",
            source=item["source"],
            status="verified",
            sections=["header"],
            context=f"{item['label']}. {item['context']}",
        )
        for item in benchmarks
    ]
    if benchmarks:
        claims.append(
            Claim(
                id="benchmarks.summary",
                role="benchmark_summary",
                value="; ".join(f"{item['label']} {item['value']}" for item in benchmarks),
                display=_join([f"{item['label']} {item['display']}" for item in benchmarks]),
                period="monthly",
                source="benchmarks.json",
                status="verified",
                sections=["performance"],
                context="Market context, each name already next to its own figure. Inflation is "
                "not a return. Do not compare the stocks with these figures.",
            )
        )
    return claims


def _band_claims(shares: dict[str, Decimal]) -> list[Claim]:
    return [
        _fact(
            f"band.{name}.share",
            "band_class_share",
            float(share),
            format_pct(share * 100, decimals=1, signed=False),
            ["recommendations"],
        ).model_copy(update={"context": "Share of total assets, cash included."})
        for name, share in shares.items()
        if name != "cash"
    ]


def _allocation_claims(portfolio: Portfolio) -> list[Claim]:
    amounts = {
        key: sum(p.value for p in portfolio.by_class(key))
        for key in ("stock", "fund", "fixed_income")
    }
    amounts["cash"] = portfolio.cash
    return [
        Claim(
            id=f"allocation.{key}",
            role="class_allocation",
            value=float(amount / portfolio.total),
            display=format_pct(amount / portfolio.total * 100, decimals=1, signed=False),
            period="n/a",
            source=PORTFOLIO_SOURCE,
            status="verified",
            sections=["charts"],
            context=CLASS_LABELS[key],
        )
        for key, amount in amounts.items()
    ]


def _fact(id: str, role: str, value: float | str, display: str, sections: list[str]) -> Claim:
    return Claim(
        id=id,
        role=role,
        value=value,
        display=display,
        period="n/a",
        source=PORTFOLIO_SOURCE,
        status="verified",
        sections=sections,
    )


def build_claims(
    portfolio: Portfolio,
    results: list[StockResult],
    sleeve: SleeveResult,
    macro: dict,
    macro_report_date: date,
    assets: list[Asset],
    flags: list[Flag],
    benchmarks: list[dict],
    shares: dict[str, Decimal],
    sleeve_excluding: SleeveResult | None = None,
) -> list[Claim]:
    names = {asset.source_name: asset.display_name for asset in assets}
    client = portfolio.client
    snapshot = portfolio.snapshot_date
    cash_share = portfolio.cash / portfolio.total

    claims = [
        _fact(
            "letter.date", "letter_date", snapshot.isoformat(), format_date(snapshot), ["header"]
        ),
        _fact("client.account", "client_account", client.account, client.account, ["header"]),
        _fact("advisor.code", "advisor_code", client.advisor_code, client.advisor_code, ["header"]),
        _fact(
            "advisor.name", "advisor_name", client.advisor_name, client.advisor_name, ["closing"]
        ),
        _fact(
            "report.month",
            "report_month",
            f"{snapshot:%Y-%m}",
            format_month(snapshot),
            ["opening", "outlook"],
        ),
        _fact(
            "client.risk_profile",
            "client_risk_profile",
            client.risk_profile,
            client.risk_profile,
            ["recommendations"],
        ),
        _fact(
            "cash.pct_total",
            "cash_pct_total",
            float(cash_share),
            format_pct(cash_share * 100, decimals=1, signed=False),
            ["performance", "recommendations"],
        ),
        Claim(
            id="stock_sleeve.monthly_return",
            role="stock_sleeve_monthly_return",
            value=float(sleeve.monthly_return),
            display=format_pct(sleeve.monthly_return * 100),
            period="monthly",
            source="performance.py",
            status="verified",
            sections=["performance"],
        ),
        Claim(
            id="stock_sleeve.monthly_pnl",
            role="stock_sleeve_monthly_pnl",
            value=float(sleeve.monthly_pnl),
            display=format_money(sleeve.monthly_pnl, signed=True),
            period="monthly",
            source="performance.py",
            status="verified",
            sections=["performance"],
        ),
    ]
    claims += _stock_claims(results, flags, names)
    outliers = sorted({f.instrument for f in flags if f.code == "OUTLIER_MOVE"})
    if sleeve_excluding is not None and outliers:
        claims.append(
            Claim(
                id="stock_sleeve.monthly_return_excluding",
                role="stock_sleeve_monthly_return_excluding",
                value=float(sleeve_excluding.monthly_return),
                display=format_pct(sleeve_excluding.monthly_return * 100),
                period="monthly",
                source="performance.py",
                status="verified",
                sections=["performance"],
                instruments=outliers,
                context=f"Return of the stock sleeve in the last month without {_join(outliers)}, "
                "whose move is under verification.",
            )
        )
    claims += _totals_since_purchase(portfolio)
    claims += _fund_claims(portfolio, names)
    claims += _macro_claims(macro, macro_report_date)
    claims += _benchmark_claims(benchmarks)
    claims += _allocation_claims(portfolio)
    claims += _band_claims(shares)
    for position in portfolio.by_class("fixed_income"):
        name = names[position.name]
        claims.append(
            Claim(
                id=f"position.{name.replace(' ', '_')}.maturity_date",
                role="position_maturity_date",
                value=position.maturity_date.isoformat(),
                display=format_date(position.maturity_date),
                period="n/a",
                source=PORTFOLIO_SOURCE,
                status="verified",
                sections=["recommendations"],
                instruments=[name],
            )
        )
    return claims


def claims_for(claims: list[Claim], section: str) -> list[Claim]:
    return [claim for claim in claims if section in claim.sections]
