from datetime import date

from xpletter.models import Asset, Portfolio, Recommendation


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
