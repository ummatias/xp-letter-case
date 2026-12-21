from datetime import date
from decimal import Decimal
from pathlib import Path

import yaml

from xpletter.models import Asset, Portfolio, Recommendation

MAX_RECOMMENDATIONS = 3
RATING_SCALE = [
    "AAA", "AA+", "AA", "AA-", "A+", "A", "A-",
    "BBB+", "BBB", "BBB-", "BB+", "BB", "BB-", "B+", "B", "B-",
]  # fmt: skip
MINIMUM_RATING = "BB+"
BAND_REASONS = {
    "equity": "The share in stocks and equity funds is above the illustrative band.",
    "private_credit": (
        "The share in private-credit funds is above the illustrative band for this profile. "
        "Review the concentration and what these funds hold."
    ),
    "fixed_income": "The share in fixed income is above the illustrative band.",
    "multimarket": "The share in multimarket funds is above the illustrative band.",
    "cash": "The uninvested cash share is above the illustrative band.",
}


def reconcile_matured(
    portfolio: Portfolio, assets: list[Asset], as_of: date
) -> list[Recommendation]:
    names = {asset.source_name: asset.display_name for asset in assets}
    return [
        Recommendation(
            action="reconcile",
            instruments=[names[position.name]],
            reason_code="MATURITY_PASSED",
            reason=(
                "The position is past its maturity date but still appears in the statement. "
                "Confirm with the advisor whether it was redeemed and where the money is."
            ),
            source="portfolio statement",
            illustrative=False,
            claim_ids=[f"position.{names[position.name].replace(' ', '_')}.maturity_date"],
        )
        for position in portfolio.positions
        if position.maturity_date and position.maturity_date < as_of
    ]


def band_shares(portfolio: Portfolio, assets: list[Asset]) -> dict[str, Decimal]:
    classes = {asset.source_name: asset.band_class for asset in assets}
    shares = {"cash": portfolio.cash / portfolio.total}
    for position in portfolio.positions:
        band_class = classes[position.name]
        shares[band_class] = shares.get(band_class, Decimal(0)) + position.value / portfolio.total
    return shares


def _excess(shares: dict[str, Decimal], bands: dict) -> dict[str, Decimal]:
    return {
        name: shares[name] * 100 - band["max"]
        for name, band in bands.items()
        if shares.get(name, Decimal(0)) * 100 > band["max"]
    }


def review_items(
    portfolio: Portfolio, assets: list[Asset], shares: dict[str, Decimal], bands: dict
) -> list[Recommendation]:
    names = {asset.source_name: asset for asset in assets}
    excess = _excess(shares, bands)
    items = []
    for band_class in sorted(excess, key=excess.get, reverse=True):
        claim_id = "cash.pct_total" if band_class == "cash" else f"band.{band_class}.share"
        items.append(
            Recommendation(
                action="review",
                instruments=[
                    names[p.name].display_name
                    for p in portfolio.positions
                    if names[p.name].band_class == band_class
                ],
                reason_code=f"ABOVE_BAND_{band_class.upper()}",
                reason=BAND_REASONS[band_class],
                source="target_bands.yaml (ILLUSTRATIVE)",
                illustrative=True,
                claim_ids=[claim_id, "client.risk_profile"],
            )
        )
    return items


def fits_profile(candidate: dict, risk_profile: str) -> bool:
    if risk_profile not in candidate["profiles"]:
        return False
    if candidate["asset_class"] == "equity":
        return candidate["dividend_payer"] is True
    if candidate["issuer_type"] == "government":
        return True
    rating = candidate["rating"]
    return rating in RATING_SCALE and RATING_SCALE.index(rating) <= RATING_SCALE.index(
        MINIMUM_RATING
    )


def buy_candidates(
    risk_profile: str, shares: dict[str, Decimal], bands: dict, research: list[dict]
) -> list[Recommendation]:
    if "cash" not in _excess(shares, bands):
        return []
    below = {
        name for name, band in bands.items() if shares.get(name, Decimal(0)) * 100 < band["min"]
    }
    return [
        Recommendation(
            action="buy_candidate",
            instruments=[candidate["instrument"]],
            reason_code="BELOW_BAND_WITH_CASH",
            reason=(
                f"The {candidate['asset_class'].replace('_', ' ')} share is below the illustrative "
                "band while the cash share is above it. This instrument is on the illustrative "
                "research list and fits the risk profile. Suggest discussing whether part of the "
                "available cash could go to it."
            ),
            source="mock_research.yaml (MOCK)",
            illustrative=True,
            claim_ids=["cash.pct_total"],
        )
        for candidate in research
        if candidate["asset_class"] in below and fits_profile(candidate, risk_profile)
    ]


def build_recommendations(
    portfolio: Portfolio, assets: list[Asset], as_of: date, config_dir: Path
) -> list[Recommendation]:
    target = yaml.safe_load((config_dir / "target_bands.yaml").read_text(encoding="utf-8"))
    research = yaml.safe_load((config_dir / "mock_research.yaml").read_text(encoding="utf-8"))
    reconcile = reconcile_matured(portfolio, assets, as_of)
    if target["risk_profile"] != portfolio.client.risk_profile:
        return reconcile[:MAX_RECOMMENDATIONS]

    shares = band_shares(portfolio, assets)
    bands = target["bands"]
    buys = buy_candidates(portfolio.client.risk_profile, shares, bands, research["approved"])[:1]
    reviews = review_items(portfolio, assets, shares, bands)
    free_slots = max(MAX_RECOMMENDATIONS - len(reconcile) - len(buys), 0)
    return (reconcile + reviews[:free_slots] + buys)[:MAX_RECOMMENDATIONS]
