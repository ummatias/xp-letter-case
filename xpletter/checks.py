import re
from datetime import date
from decimal import Decimal

from xpletter.models import Asset, Flag, Portfolio, Position, Price

TICKER_FORMAT = re.compile(r"^[A-Z]{4}\d{1,2}$")
VALUE_TOLERANCE = Decimal("0.005")
RETURN_TOLERANCE_PP = Decimal("0.05")
MAX_TAX_ON_GAIN = Decimal("0.225")
FUND_QUOTE_MAX_AGE_DAYS = 30
MACRO_REPORT_MAX_AGE_DAYS = 60
OUTLIER_MONTHLY_MOVE = Decimal("0.40")
CASH_LIMIT = Decimal("0.10")


def _mismatch(position: Position, message: str) -> Flag:
    return Flag(
        code="POSITION_MISMATCH", severity="blocking", instrument=position.name, message=message
    )


def _check_stock(position: Position, prices: dict[str, Price]) -> list[Flag]:
    if not TICKER_FORMAT.fullmatch(position.name):
        return [_mismatch(position, "Ticker does not match the expected format")]
    price = prices.get(position.name)
    if price is None:
        return [_mismatch(position, "No price in the CSV for this stock")]
    flags = []
    expected = position.quantity * price.current
    if abs(expected - position.value) > VALUE_TOLERANCE * position.value:
        flags.append(
            _mismatch(position, f"Quantity x CSV price is {expected}, stated {position.value}")
        )
    move = price.current / price.previous - 1
    if abs(move) > OUTLIER_MONTHLY_MOVE:
        flags.append(
            Flag(
                code="OUTLIER_MOVE",
                severity="review",
                instrument=position.name,
                message=f"Monthly move of {move:+.2%}: check prices and corporate actions",
            )
        )
    return flags


def _check_fund(position: Position, as_of: date) -> list[Flag]:
    flags = []
    gain = position.value - position.applied_value
    lowest_net = position.value - max(gain, Decimal(0)) * MAX_TAX_ON_GAIN
    if not lowest_net <= position.net_value <= position.value:
        flags.append(
            _mismatch(
                position,
                f"Net value {position.net_value} is not explained by gross value "
                f"{position.value} less tax",
            )
        )
    implied_return = gain / position.applied_value * 100
    if abs(implied_return - position.stated_return_pct) > RETURN_TOLERANCE_PP:
        flags.append(
            _mismatch(
                position,
                f"Implied return {implied_return:.2f}% differs from stated "
                f"{position.stated_return_pct}%",
            )
        )
    if position.quote_date > as_of:
        flags.append(_mismatch(position, "Quote date is after the snapshot date"))
    age = (as_of - position.quote_date).days
    if age > FUND_QUOTE_MAX_AGE_DAYS:
        flags.append(
            Flag(
                code="STALE_DATA",
                severity="review",
                instrument=position.name,
                message=f"Fund quote is {age} days old ({position.quote_date})",
            )
        )
    return flags


def _check_fixed_income(position: Position, as_of: date) -> list[Flag]:
    if not position.application_date < position.maturity_date or position.application_date > as_of:
        return [_mismatch(position, "Application and maturity dates are inconsistent")]
    if position.maturity_date < as_of:
        return [
            Flag(
                code="MATURITY_PASSED",
                severity="review",
                instrument=position.name,
                message=f"Matured on {position.maturity_date} but still in the portfolio",
            )
        ]
    return []


def run_checks(
    portfolio: Portfolio,
    prices: dict[str, Price],
    assets: list[Asset],
    macro_report_date: date,
    as_of: date,
) -> list[Flag]:
    known_names = {asset.source_name for asset in assets}
    flags = []
    for position in portfolio.positions:
        if position.name not in known_names:
            flags.append(
                Flag(
                    code="UNKNOWN_INSTRUMENT",
                    severity="blocking",
                    instrument=position.name,
                    message="Instrument is not in asset_master.csv",
                )
            )
        if position.asset_class == "stock":
            flags += _check_stock(position, prices)
        elif position.asset_class == "fund":
            flags += _check_fund(position, as_of)
        else:
            flags += _check_fixed_income(position, as_of)

    macro_age = (as_of - macro_report_date).days
    if macro_age > MACRO_REPORT_MAX_AGE_DAYS:
        flags.append(
            Flag(
                code="STALE_DATA",
                severity="review",
                instrument=None,
                message=f"Macro report is {macro_age} days old ({macro_report_date})",
            )
        )
    cash_share = portfolio.cash / portfolio.total
    if cash_share > CASH_LIMIT:
        flags.append(
            Flag(
                code="CASH_HIGH",
                severity="info",
                instrument=None,
                message=f"Cash is {cash_share:.1%} of the total",
            )
        )
    return flags
