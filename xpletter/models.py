from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict

AssetClass = Literal["stock", "fund", "fixed_income"]
Severity = Literal["blocking", "review", "info"]
RunStatus = Literal["PENDING_REVIEW", "REQUIRES_MANUAL_REVIEW"]


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Client(Model):
    client_id: str
    full_name: str
    first_name: str
    account: str
    risk_profile: str
    advisor_name: str
    advisor_code: str


class Position(Model):
    name: str
    asset_class: AssetClass
    value: Decimal
    allocation_pct: Decimal
    stated_return_pct: Decimal | None = None
    investment_date: date
    applied_value: Decimal | None = None
    net_value: Decimal | None = None
    quote_date: date | None = None
    average_price: Decimal | None = None
    last_price: Decimal | None = None
    quantity: int | None = None
    market_rate: str | None = None
    application_date: date | None = None
    maturity_date: date | None = None


class Portfolio(Model):
    client: Client
    snapshot_date: date
    total: Decimal
    invested: Decimal
    cash: Decimal
    positions: list[Position]

    def by_class(self, asset_class: AssetClass) -> list[Position]:
        return [p for p in self.positions if p.asset_class == asset_class]


class Asset(Model):
    instrument_id: str
    source_name: str
    display_name: str
    aliases: list[str]
    asset_class: str
    band_class: str
    dividend_payer: str

    @property
    def names(self) -> list[str]:
        return [self.source_name, self.display_name, *self.aliases]


class Price(Model):
    current: Decimal
    previous: Decimal


class Flag(Model):
    code: str
    severity: Severity
    instrument: str | None
    message: str


class StockResult(Model):
    ticker: str
    monthly_return: Decimal
    monthly_pnl: Decimal
    since_purchase_return: Decimal


class SleeveResult(Model):
    monthly_return: Decimal
    monthly_pnl: Decimal


class Claim(Model):
    id: str
    role: str
    value: float | str
    display: str
    period: Literal["monthly", "since_purchase", "n/a"]
    source: str
    status: Literal["verified", "missing"]
    sections: list[str]
    instruments: list[str] = []
    context: str = ""


class Recommendation(Model):
    action: Literal["reconcile", "review", "buy_candidate"]
    instruments: list[str]
    reason_code: str
    reason: str
    source: str
    illustrative: bool
    claim_ids: list[str] = []


class ValidationFailure(Model):
    code: str
    section: str
    snippet: str
    message: str


class RunRecord(Model):
    timestamp: datetime
    client_id: str
    as_of: date
    status: RunStatus
    model: str
    input_hashes: dict[str, str]
    prompt_hash: str
    rivet_project_hash: str
    flags: list[Flag] = []
    recommendations: list[Recommendation] = []
    validation_failures: list[ValidationFailure] = []
    error: str | None = None
