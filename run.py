import argparse
import hashlib
import json
import sys
from datetime import date, datetime, timezone
from pathlib import Path

from xpletter.checks import run_checks
from xpletter.claims import build_claims, extraction_flags, load_benchmarks, load_macro_facts
from xpletter.models import RunRecord
from xpletter.parse import (
    ParseError,
    load_asset_master,
    parse_macro_report_date,
    parse_portfolio,
    parse_prices,
)
from xpletter.performance import sleeve_excluding, sleeve_result, stock_results
from xpletter.recommend import band_shares, build_recommendations
from xpletter.render import render_letter
from xpletter.rivet_bridge import (
    PROJECT,
    PROMPTS,
    RivetError,
    extract_macro,
    project_model,
    write_sections,
)
from xpletter.validate import validate_sections

ROOT = Path(__file__).resolve().parent
CONFIG = ROOT / "config"
CLIENT_ID = "client-001"
INPUT_FILES = {
    "portfolio": "XP - Albert_s portfolio.txt",
    "risk_profile": "XP - Albert_s risk profile.txt",
    "macro_report": "XP - Macro analysis.txt",
    "prices": "profitability_calc_wip.csv",
}


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _produce_letter(
    paths: dict[str, Path], output_dir: Path, as_of: date, no_llm: bool, record: RunRecord
) -> None:
    portfolio = parse_portfolio(paths["portfolio"], paths["risk_profile"], CLIENT_ID)
    if portfolio.snapshot_date != as_of:
        raise ParseError(f"Snapshot is from {portfolio.snapshot_date}, --as-of is {as_of}")
    prices = parse_prices(paths["prices"])
    assets = load_asset_master(CONFIG / "asset_master.csv")
    macro_text = paths["macro_report"].read_text(encoding="utf-8-sig")
    macro_date = parse_macro_report_date(macro_text)

    record.flags = run_checks(portfolio, prices, assets, macro_date, as_of)
    if any(flag.severity == "blocking" for flag in record.flags):
        return

    macro = load_macro_facts(CONFIG / "macro_facts.json", macro_text, macro_date)
    record.flags += extraction_flags(extract_macro(macro_text, no_llm), macro, macro_text)
    claims = build_claims(
        portfolio,
        stock_results(portfolio, prices),
        sleeve_result(portfolio, prices),
        macro,
        macro_date,
        assets,
        record.flags,
        load_benchmarks(CONFIG / "benchmarks.json", as_of),
        band_shares(portfolio, assets),
        sleeve_excluding(portfolio, prices, record.flags),
    )
    record.recommendations = build_recommendations(portfolio, assets, as_of, CONFIG)

    first_name = portfolio.client.first_name
    sections = write_sections(claims, record.recommendations, first_name, no_llm)
    (output_dir / "sections.json").write_text(
        json.dumps(sections, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    failures = validate_sections(sections, claims, record.recommendations, assets, first_name)
    record.validation_failures = [
        failure.model_copy(update={"snippet": failure.snippet.replace(first_name, "<client>")})
        for failure in failures
    ]
    if failures:
        return

    letter = output_dir / f"letter_{first_name.lower()}_{as_of:%Y-%m}.docx"
    render_letter(sections, claims, record.recommendations, letter)
    record.status = "PENDING_REVIEW"


def run_pipeline(as_of: date, no_llm: bool, input_dir: Path, output_dir: Path) -> RunRecord:
    output_dir.mkdir(parents=True, exist_ok=True)
    # A letter left over from an earlier run must not look like the result of a blocked one.
    for stale_letter in output_dir.glob(f"letter_*_{as_of:%Y-%m}.docx"):
        stale_letter.unlink()

    paths = {role: input_dir / name for role, name in INPUT_FILES.items()}
    record = RunRecord(
        timestamp=datetime.now(timezone.utc),
        client_id=CLIENT_ID,
        as_of=as_of,
        status="REQUIRES_MANUAL_REVIEW",
        model="saved fixture (--no-llm)" if no_llm else project_model(),
        input_hashes={role: _sha256(path) for role, path in paths.items()},
        prompt_hash=_sha256(PROMPTS),
        rivet_project_hash=_sha256(PROJECT),
    )
    try:
        _produce_letter(paths, output_dir, as_of, no_llm, record)
    except (ParseError, RivetError) as exc:
        record.error = f"{type(exc).__name__}: {exc}"
    (output_dir / "run_record.json").write_text(
        record.model_dump_json(indent=2) + "\n", encoding="utf-8"
    )
    return record


def main() -> int:
    parser = argparse.ArgumentParser(description="Write the monthly client letter.")
    parser.add_argument("--as-of", type=date.fromisoformat, required=True)
    parser.add_argument("--no-llm", action="store_true", help="use the saved section texts")
    args = parser.parse_args()
    record = run_pipeline(args.as_of, args.no_llm, ROOT / "data" / "input", ROOT / "output")

    print(f"{record.client_id}: {record.status}")
    for flag in record.flags:
        print(f"  [{flag.severity}] {flag.code} {flag.instrument or ''}: {flag.message}")
    for failure in record.validation_failures:
        print(f"  [failed] {failure.code} in {failure.section}: {failure.snippet}")
    if record.error:
        print(f"  [error] {record.error}")
    return 0 if record.status == "PENDING_REVIEW" else 1


if __name__ == "__main__":
    sys.exit(main())
