import re

from xpletter.models import Asset, Claim, Recommendation, ValidationFailure
from xpletter.parse import PT_MONTHS

MAX_WORDS = 750
SNIPPET_MARGIN = 30
PLACEHOLDER = re.compile(r"\[\[claim:([^\[\]]+)\]\]")
SMALL_NUMBERS = r"dois|duas|três|quatro|cinco|seis|sete|oito|nove|dez"
MONTHS = "|".join(PT_MONTHS)
NUMBER_WORDS = (
    r"onze|doze|treze|quatorze|catorze|quinze|dezesseis|dezessete|dezoito|dezenove"
    r"|vinte|trinta|quarenta|cinquenta|sessenta|setenta|oitenta|noventa|cem|cento"
    r"|duzent[oa]s|trezent[oa]s|quinhent[oa]s|(?:quatro|seis|sete|oito|nove)cent[oa]s"
    r"|mil|(?:mi|bi|tri)lh(?:ão|ões)|vírgula"
    rf"|(?:{SMALL_NUMBERS})\s+(?:reais|real|centavos?|dólar(?:es)?|pontos?\s+percentua(?:l|is))"
    rf"|(?:{SMALL_NUMBERS}|um|primeiro)\s+de\s+(?:{MONTHS})"
)
NUMBER_LEAK = re.compile(rf"\d|%|R\$|\b(?:{NUMBER_WORDS})\b", re.I)
GREETING = re.compile(
    r"^\W*(?:Prezad[oa]|Car[oa]|Estimad[oa]|Olá)(?:\(a\))?,?\s+(?:Sra?\.?\s+)?(\w+)", re.M
)
REINVESTMENT = re.compile(r"\b(?:reinvest|reaplic)\w*", re.I)
# The model may not describe a return in words: the placeholder already carries its sign.
DIRECTION_WORDS = re.compile(
    r"\b(?:perdas?|ganhos?|positiv\w*|negativ\w*|quedas?|altas?|sub(?:iu|iram|indo)"
    r"|ca(?:iu|íram|indo)|(?:des)?valoriz\w*|preju[ií]zos?|lucros?|recu(?:ou|aram|o)"
    r"|avanç(?:ou|aram|o))\b",
    re.I,
)
ORDER_WORDS = re.compile(
    r"\b(?:vend(?:a|am|er|endo)|compr(?:e|em|ar|ando)|zer(?:e|ar)|liquid(?:e|ar))\b", re.I
)
PROMISE_WORDS = re.compile(
    r"\b(?:garantid\w*|sem\s+risco|livre\s+de\s+risco|risco\s+zero|certamente"
    r"|com\s+certeza)\b",
    re.I,
)
# The name that must come last before each of these placeholders, within its sentence.
INDICATOR_ANCHORS = {
    "macro.selic": ["Selic"],
    "macro.ipca": ["IPCA", "inflação"],
    "macro.usd_brl": ["dólar", "câmbio"],
    "macro.fed": ["EUA", "Estados Unidos", "Fed"],
}
SENTENCE_END = re.compile(r"[.!?](?=\s)|\n")
REQUIRED_PERFORMANCE_ROLES = {
    "stock_sleeve_monthly_return",
    "stock_sleeve_monthly_pnl",
    "stock_monthly_list",
    "stock_since_purchase_list",
    "stock_total_since_purchase",
    "fund_total_since_purchase",
    "stock_sleeve_monthly_return_excluding",
}


def fill_placeholders(text: str, claims: list[Claim]) -> str:
    displays = {claim.id: claim.display for claim in claims}
    return PLACEHOLDER.sub(lambda match: displays[match[1]], text)


def _snippet(text: str, start: int, end: int) -> str:
    excerpt = text[max(0, start - SNIPPET_MARGIN) : end + SNIPPET_MARGIN]
    return " ".join(excerpt.split())


def _name_pattern(names: list[str]) -> re.Pattern:
    ordered = sorted(set(names), key=len, reverse=True)
    return re.compile(rf"(?<!\w)(?:{'|'.join(map(re.escape, ordered))})(?!\w)", re.I)


def _check_placeholders(section: str, text: str, claims: list[Claim]) -> list[ValidationFailure]:
    by_id = {claim.id: claim for claim in claims}
    failures = []
    for match in PLACEHOLDER.finditer(text):
        claim = by_id.get(match[1])
        if claim is None:
            code, message = "UNKNOWN_PLACEHOLDER", f"No claim has the id {match[1]}"
        elif claim.status == "missing":
            code, message = "MISSING_CLAIM_USED", f"{claim.id} is missing and has no figure"
        elif section not in claim.sections:
            code, message = "PLACEHOLDER_NOT_ALLOWED", f"{claim.id} is not allowed in {section}"
        else:
            continue
        failures.append(
            ValidationFailure(code=code, section=section, snippet=match[0], message=message)
        )
    for match in re.finditer(r"\[\[|\]\]", PLACEHOLDER.sub(" ", text)):
        failures.append(
            ValidationFailure(
                code="UNKNOWN_PLACEHOLDER",
                section=section,
                snippet=_snippet(PLACEHOLDER.sub(" ", text), *match.span()),
                message="Malformed placeholder",
            )
        )
    return failures


def _check_numbers(section: str, text: str, names: re.Pattern) -> list[ValidationFailure]:
    masked = names.sub("<name>", PLACEHOLDER.sub("<claim>", text))
    return [
        ValidationFailure(
            code="NUMBER_LEAK",
            section=section,
            snippet=_snippet(masked, *match.span()),
            message=f"{match[0]!r} was typed instead of using a placeholder",
        )
        for match in NUMBER_LEAK.finditer(masked)
    ]


def _check_greeting(section: str, text: str, first_name: str) -> list[ValidationFailure]:
    greetings = list(GREETING.finditer(text))
    failures = [
        ValidationFailure(
            code="WRONG_NAME",
            section=section,
            snippet=" ".join(match[0].split()),
            message="The greeting does not use the client's name",
        )
        for match in greetings
        if match[1] != first_name
    ]
    if section == "opening" and not greetings:
        failures.append(
            ValidationFailure(
                code="WRONG_NAME",
                section=section,
                snippet=_snippet(text, 0, 0),
                message="The opening has no greeting",
            )
        )
    return failures


def _check_recommendations(
    text: str, recommendations: list[Recommendation], assets: list[Asset], names: re.Pattern
) -> list[ValidationFailure]:
    canonical = {name.casefold(): asset.display_name for asset in assets for name in asset.names}
    approved = {name for item in recommendations for name in item.instruments}
    failures = [
        ValidationFailure(
            code="UNAPPROVED_RECOMMENDATION",
            section="recommendations",
            snippet=_snippet(text, *match.span()),
            message=f"{canonical[match[0].casefold()]} has no recommendation record",
        )
        for match in names.finditer(PLACEHOLDER.sub(lambda m: " " * len(m[0]), text))
        if canonical[match[0].casefold()] not in approved
    ]
    failures += [
        ValidationFailure(
            code="UNAPPROVED_RECOMMENDATION",
            section="recommendations",
            snippet=_snippet(text, *match.span()),
            message="Reinvestment is never an approved action",
        )
        for match in REINVESTMENT.finditer(text)
    ]
    return failures


def _check_required(
    sections: dict[str, str], claims: list[Claim], recommendations: list[Recommendation]
) -> list[ValidationFailure]:
    """Every stock return and every figure a recommendation relies on must be cited."""
    required = [
        ("performance", claim.id)
        for claim in claims
        if claim.role in REQUIRED_PERFORMANCE_ROLES and claim.status == "verified"
    ]
    required += [
        ("recommendations", claim_id) for item in recommendations for claim_id in item.claim_ids
    ]
    failures = []
    for section, claim_id in dict.fromkeys(required):
        cited = {match[1] for match in PLACEHOLDER.finditer(sections.get(section, ""))}
        if claim_id not in cited:
            failures.append(
                ValidationFailure(
                    code="MISSING_REQUIRED_CLAIM",
                    section=section,
                    snippet=f"[[claim:{claim_id}]]",
                    message=f"{claim_id} must be cited in {section}",
                )
            )
    return failures


def _words_failures(
    section: str, text: str, pattern: re.Pattern, code: str, message: str
) -> list[ValidationFailure]:
    bare = PLACEHOLDER.sub(lambda m: " " * len(m[0]), text)
    return [
        ValidationFailure(
            code=code,
            section=section,
            snippet=_snippet(text, *match.span()),
            message=message.format(match[0]),
        )
        for match in pattern.finditer(bare)
    ]


def _check_wording(section: str, text: str) -> list[ValidationFailure]:
    failures = _words_failures(
        section, text, PROMISE_WORDS, "UNSAFE_WORDING", "{!r} promises an outcome"
    )
    if section == "performance":
        failures += _words_failures(
            section,
            text,
            DIRECTION_WORDS,
            "DIRECTION_WORD",
            "{!r} describes a return in words; the figure already shows its sign",
        )
    if section == "recommendations":
        failures += _words_failures(
            section, text, ORDER_WORDS, "UNSAFE_WORDING", "{!r} reads as an order to trade"
        )
    return failures


def _check_context(section: str, text: str) -> list[ValidationFailure]:
    """Each macro forecast must follow its own indicator's name, not another one."""
    anchors = INDICATOR_ANCHORS
    every_name = sorted({name for keys in anchors.values() for name in keys}, key=len, reverse=True)
    names = re.compile(rf"(?<!\w)(?:{'|'.join(map(re.escape, every_name))})(?!\w)", re.I)
    failures = []
    for match in PLACEHOLDER.finditer(text):
        claim_id = match[1]
        if claim_id not in anchors:
            continue
        starts = [end.end() for end in SENTENCE_END.finditer(text, 0, match.start())]
        sentence = text[starts[-1] if starts else 0 : match.start()]
        mentioned = [m[0].casefold() for m in names.finditer(PLACEHOLDER.sub(" ", sentence))]
        expected = {name.casefold() for name in anchors[claim_id]}
        last = mentioned[-1] if mentioned else None
        if last not in expected:
            failures.append(
                ValidationFailure(
                    code="CLAIM_OUT_OF_CONTEXT",
                    section=section,
                    snippet=_snippet(text, *match.span()),
                    message=f"{claim_id} must follow its own name in the same sentence",
                )
            )
    return failures


def validate_sections(
    sections: dict[str, str],
    claims: list[Claim],
    recommendations: list[Recommendation],
    assets: list[Asset],
    first_name: str,
) -> list[ValidationFailure]:
    names = _name_pattern([name for asset in assets for name in asset.names])
    failures = []
    for section, text in sections.items():
        failures += _check_placeholders(section, text, claims)
        failures += _check_numbers(section, text, names)
        failures += _check_greeting(section, text, first_name)
        failures += _check_wording(section, text)
        failures += _check_context(section, text)
    failures += _check_recommendations(sections["recommendations"], recommendations, assets, names)
    failures += _check_required(sections, claims, recommendations)
    if not failures:
        words = sum(len(fill_placeholders(text, claims).split()) for text in sections.values())
        if words > MAX_WORDS:
            longest = max(sections, key=lambda name: len(sections[name].split()))
            failures.append(
                ValidationFailure(
                    code="TOO_LONG",
                    section=longest,
                    snippet=_snippet(sections[longest], 0, 0),
                    message=f"The letter has {words} words, the limit is {MAX_WORDS}",
                )
            )
    return failures
