import csv
import re
from collections.abc import Callable
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from xpletter.models import Asset, Client, Portfolio, Position, Price

EXPECTED_COUNTS = {"stock": 4, "fund": 7, "fixed_income": 1}
SECTION_TITLES = {"stock": "Ações", "fund": "Fundos de Investimentos", "fixed_income": "Renda Fixa"}
COLUMN_LABELS = {
    "Posição",
    "Posição a mercado",
    "% Alocação",
    "Rentabilidade",
    "Rentabilidade (%)",
    "Valor aplicado",
    "Valor líquido",
    "Data do investimento",
    "Data da cota",
    "Preço médio",
    "Último preço (R$)",
    "Qtd. total",
    "Taxa a mercado",
    "Data aplicação",
    "Data vencimento",
}
PT_MONTHS = [
    "janeiro",
    "fevereiro",
    "março",
    "abril",
    "maio",
    "junho",
    "julho",
    "agosto",
    "setembro",
    "outubro",
    "novembro",
    "dezembro",
]
CENT = Decimal("0.01")
PCT_TOLERANCE = Decimal("0.1")

_EN_NUMBER = re.compile(r"(\d{1,3}(,\d{3})+|\d+)\.\d+")
_PT_NUMBER = re.compile(r"(\d{1,3}(\.\d{3})+|\d+),\d+")
_VALUE_LINE = re.compile(r"(R\$|[+-]?\d).*")


class ParseError(ValueError):
    pass


def _parse_number(text: str) -> Decimal:
    if _EN_NUMBER.fullmatch(text):
        return Decimal(text.replace(",", ""))
    if _PT_NUMBER.fullmatch(text):
        return Decimal(text.replace(".", "").replace(",", "."))
    raise ParseError(f"Not a pt-BR or en-US decimal number: {text!r}")


def parse_money(text: str) -> Decimal:
    match = re.fullmatch(r"(-?)\s*R\$\s*(\S+)", text.strip())
    if not match or not re.search(r"[.,]\d{2}$", match[2]):
        raise ParseError(f"Not a monetary amount: {text!r}")
    amount = _parse_number(match[2])
    return -amount if match[1] else amount


def parse_pct(text: str) -> Decimal:
    match = re.fullmatch(r"([+-]?)(\S+)%", text.strip())
    if not match:
        raise ParseError(f"Not a percentage: {text!r}")
    number = _parse_number(match[2])
    return -number if match[1] == "-" else number


def parse_date(text: str) -> date:
    try:
        return datetime.strptime(text.strip(), "%d/%m/%Y").date()
    except ValueError as exc:
        raise ParseError(f"Not a dd/mm/yyyy date: {text!r}") from exc


def _parse_quantity(text: str) -> int:
    if not text.isdigit():
        raise ParseError(f"Not a whole quantity: {text!r}")
    return int(text)


def _read_lines(path: Path) -> list[str]:
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    return [line.strip() for line in lines if line.strip()]


def _index(lines: list[str], text: str) -> int:
    if text not in lines:
        raise ParseError(f"Expected line not found: {text!r}")
    return lines.index(text)


def _is_value(line: str) -> bool:
    return bool(_VALUE_LINE.fullmatch(line))


def _parse_summary(lines: list[str], asset_class: str) -> list[dict]:
    tokens = [line for line in lines if line not in COLUMN_LABELS]
    names = [token for token in tokens if not _is_value(token)]
    expected = EXPECTED_COUNTS[asset_class]
    if len(names) != expected:
        raise ParseError(
            f"Expected {expected} {asset_class} positions, found {len(names)}: {', '.join(names)}"
        )
    if len(tokens) != 4 * len(names):
        raise ParseError(f"{asset_class}: names and values do not pair up ({len(tokens)} lines)")
    rows = []
    for start in range(0, len(tokens), 4):
        chunk = tokens[start : start + 4]
        # The Ibiuna row lists its values before its name; every other row starts with the name.
        row_names = [token for token in chunk if not _is_value(token)]
        if len(row_names) != 1:
            raise ParseError(f"{asset_class}: expected one name in the block {chunk}")
        values = [token for token in chunk if _is_value(token)]
        row = {
            "name": row_names[0],
            "asset_class": asset_class,
            "value": parse_money(values[0]),
            "allocation_pct": parse_pct(values[1]),
        }
        if asset_class == "fixed_income":
            row["applied_value"] = parse_money(values[2])
        else:
            row["stated_return_pct"] = parse_pct(values[2])
        rows.append(row)
    return rows


DETAIL_FIELDS: dict[str, list[tuple[str, Callable]]] = {
    "stock": [
        ("investment_date", parse_date),
        ("average_price", parse_money),
        ("last_price", parse_money),
        ("quantity", _parse_quantity),
    ],
    "fund": [
        ("investment_date", parse_date),
        ("applied_value", parse_money),
        ("net_value", parse_money),
        ("quote_date", parse_date),
    ],
    "fixed_income": [
        ("investment_date", parse_date),
        ("market_rate", str),
        ("application_date", parse_date),
        ("maturity_date", parse_date),
    ],
}


def _parse_details(lines: list[str], rows_by_class: dict[str, list[dict]]) -> None:
    tokens = [line for line in lines if line not in COLUMN_LABELS]
    expected_tokens = sum(1 + 4 * len(rows) for rows in rows_by_class.values())
    if len(tokens) != expected_tokens:
        raise ParseError(f"Details block has {len(tokens)} values, expected {expected_tokens}")
    remaining = iter(tokens)
    for asset_class, rows in rows_by_class.items():
        class_total = parse_money(next(remaining))
        class_sum = sum(row["value"] for row in rows)
        if abs(class_sum - class_total) > CENT:
            raise ParseError(f"{asset_class} positions sum to {class_sum}, stated {class_total}")
        for row in rows:
            for field, parser in DETAIL_FIELDS[asset_class]:
                row[field] = parser(next(remaining))


def _parse_first_name(greeting: str) -> tuple[str, str]:
    match = re.fullmatch(r"(.+), este é o seu patrimônio", greeting)
    if not match:
        raise ParseError("First line does not carry the client name")
    return match[1], match[1].split()[0]


def parse_risk_profile(txt_path: Path, first_name: str) -> str:
    text = txt_path.read_text(encoding="utf-8-sig")
    owner = re.search(r"Perfil de Risco do Cliente:\s*(\S+)", text)
    profile = re.search(r"Classificação do Perfil de Investimento:\s*(\S+)", text)
    if not owner or not profile:
        raise ParseError("Risk profile has no client name or classification")
    if owner[1] != first_name:
        raise ParseError("Risk profile and portfolio belong to different clients")
    return profile[1]


def parse_portfolio(txt_path: Path, risk_profile_path: Path, client_id: str) -> Portfolio:
    lines = _read_lines(txt_path)
    if not lines:
        raise ParseError("Portfolio file is empty")
    full_name, first_name = _parse_first_name(lines[0])

    starts = {key: _index(lines, title) for key, title in SECTION_TITLES.items()}
    account_match = None
    for account_index, line in enumerate(lines):
        account_match = re.fullmatch(r"Conta: (\d+) \| (\d{2}/\d{2}/\d{4}), \d{2}:\d{2}", line)
        if account_match:
            break
    if not account_match:
        raise ParseError("Account and snapshot date line not found")

    totals = [parse_money(line) for line in lines[: starts["stock"]] if line.startswith("R$")]
    if len(totals) != 3:
        raise ParseError(f"Expected total, invested and cash amounts, found {len(totals)}")
    total, invested, cash = totals
    if invested + cash != total:
        raise ParseError(f"invested + cash is {invested + cash}, stated total is {total}")

    boundaries = [starts["stock"], starts["fund"], starts["fixed_income"], account_index]
    if boundaries != sorted(boundaries):
        raise ParseError("Portfolio sections are not in the expected order")
    rows_by_class = {}
    for position, asset_class in enumerate(SECTION_TITLES):
        start, end = boundaries[position], boundaries[position + 1]
        rows = _parse_summary(lines[start + 2 : end], asset_class)
        stated = parse_pct(lines[start + 1])
        allocated = sum(row["allocation_pct"] for row in rows)
        if abs(allocated - stated) > PCT_TOLERANCE:
            raise ParseError(f"{asset_class} allocations sum to {allocated}, stated {stated}")
        rows_by_class[asset_class] = rows

    advisor_code = lines[_index(lines, "Código do Assessor") + 1]
    advisor_index = _index(lines, "Nome do assessor") + 1
    _parse_details(lines[advisor_index + 1 :], rows_by_class)

    positions = [Position(**row) for rows in rows_by_class.values() for row in rows]
    allocation_total = sum(p.allocation_pct for p in positions)
    if abs(allocation_total - 100) > PCT_TOLERANCE:
        raise ParseError(f"Allocations sum to {allocation_total}, expected 100")
    position_total = sum(p.value for p in positions)
    if abs(position_total - invested) > CENT:
        raise ParseError(f"Positions sum to {position_total}, stated invested is {invested}")

    return Portfolio(
        client=Client(
            client_id=client_id,
            full_name=full_name,
            first_name=first_name,
            account=account_match[1],
            risk_profile=parse_risk_profile(risk_profile_path, first_name),
            advisor_name=lines[advisor_index],
            advisor_code=advisor_code,
        ),
        snapshot_date=parse_date(account_match[2]),
        total=total,
        invested=invested,
        cash=cash,
        positions=positions,
    )


def parse_prices(csv_path: Path) -> dict[str, Price]:
    with csv_path.open(encoding="utf-8-sig", newline="") as handle:
        prices = {
            row["Asset"]: Price(
                current=Decimal(row["Current price"]), previous=Decimal(row["Last month price"])
            )
            for row in csv.DictReader(handle)
        }
    invalid = [ticker for ticker, p in prices.items() if p.current <= 0 or p.previous <= 0]
    if invalid:
        raise ParseError(f"Non-positive prices for {', '.join(invalid)}")
    return prices


def load_asset_master(csv_path: Path) -> list[Asset]:
    with csv_path.open(encoding="utf-8", newline="") as handle:
        return [
            Asset(**{**row, "aliases": [a for a in row["aliases"].split("|") if a]})
            for row in csv.DictReader(handle)
        ]


def parse_macro_report_date(text: str) -> date:
    match = re.match(r"\s*(\d{1,2}) de (\w+) de (\d{4})", text)
    if not match or match[2] not in PT_MONTHS:
        raise ParseError("Macro report does not start with its publication date")
    return date(int(match[3]), PT_MONTHS.index(match[2]) + 1, int(match[1]))
