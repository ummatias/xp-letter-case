import pytest

from xpletter.validate import validate_sections


@pytest.fixture
def validate(letter_inputs, assets, saved_sections):
    claims, recommendations = letter_inputs

    def run(section=None, text=None, append=""):
        sections = dict(saved_sections)
        if section:
            sections[section] = (sections[section] if text is None else text) + append
        return validate_sections(sections, claims, recommendations, assets, "Albert")

    return run


def test_saved_sections_pass(validate):
    assert validate() == []


@pytest.mark.parametrize(
    ("section", "added", "code"),
    [
        ("outlook", " Veja [[claim:macro.gdp]].", "UNKNOWN_PLACEHOLDER"),
        ("outlook", " Veja [[claim:macro.selic]", "UNKNOWN_PLACEHOLDER"),
        ("outlook", " Caixa de [[claim:cash.pct_total]].", "PLACEHOLDER_NOT_ALLOWED"),
        ("closing", " Conta [[claim:client.account]].", "PLACEHOLDER_NOT_ALLOWED"),
        ("performance", " Fundos: [[claim:funds.monthly_return]].", "MISSING_CLAIM_USED"),
        ("outlook", " Isso vale para 2025.", "NUMBER_LEAK"),
        ("outlook", " Um valor em R$ alto.", "NUMBER_LEAK"),
        ("outlook", " Um ganho em % alto.", "NUMBER_LEAK"),
        ("outlook", " Subiu quinze por cento.", "NUMBER_LEAK"),
        ("outlook", " Em maio de dois mil e vinte e cinco.", "NUMBER_LEAK"),
        ("outlook", " Um ganho de dois mil reais.", "NUMBER_LEAK"),
        ("outlook", " Perto de seis vírgula um.", "NUMBER_LEAK"),
        ("outlook", " Um leve ganho de cinco centavos.", "NUMBER_LEAK"),
        ("outlook", " Venceu em cinco de setembro.", "NUMBER_LEAK"),
        ("performance", " A ação XPTO3 segue na carteira.", "NUMBER_LEAK"),
        ("recommendations", " Avalie também LREN3.", "UNAPPROVED_RECOMMENDATION"),
        ("recommendations", " Avalie as ações da Hapvida.", "UNAPPROVED_RECOMMENDATION"),
        ("recommendations", " Sugerimos reinvestir o valor.", "UNAPPROVED_RECOMMENDATION"),
        ("outlook", " palavra" * 751, "TOO_LONG"),
    ],
)
def test_each_check_fails(validate, section, added, code):
    failures = validate(section, append=added)
    assert {f.code for f in failures} == {code}
    assert {f.section for f in failures} == {section}
    assert all(f.snippet for f in failures)


@pytest.mark.parametrize(
    "opening",
    ["Prezado João,\n\nSegue a carta.", "Prezada Sra. Ana, segue a carta.", "Segue a sua carta."],
)
def test_wrong_or_absent_name_fails(validate, opening):
    assert {f.code for f in validate("opening", opening)} == {"WRONG_NAME"}


def test_instrument_names_with_digits_are_not_leaks(validate):
    assert validate("performance", append=" HAPV3 e o CDB C6 seguem na carteira.") == []


def test_small_counts_in_words_are_not_leaks(validate):
    assert validate("outlook", append=" São três pontos, e um deles trata de juros reais.") == []


def test_number_leak_records_the_offending_text(validate):
    [failure] = validate("outlook", "O cenário para 5 anos.")
    assert "para 5 anos" in failure.snippet


@pytest.mark.parametrize(
    ("section", "claim_id"),
    [
        ("performance", "stocks.since_purchase_returns"),
        ("performance", "stocks.monthly_returns"),
        ("performance", "stock_sleeve.monthly_pnl"),
        ("performance", "stocks.total_since_purchase"),
        ("performance", "funds.total_since_purchase"),
        ("performance", "stock_sleeve.monthly_return_excluding"),
        ("recommendations", "client.risk_profile"),
        ("recommendations", "band.private_credit.share"),
        ("recommendations", "position.CDB_C6.maturity_date"),
    ],
)
def test_missing_required_figure_fails(validate, saved_sections, section, claim_id):
    placeholder = f"[[claim:{claim_id}]]"
    text = saved_sections[section].replace(placeholder, "este valor")
    failures = validate(section, text)
    assert [(f.code, f.snippet) for f in failures] == [("MISSING_REQUIRED_CLAIM", placeholder)]


def _swap(text, first, second):
    a, b = f"[[claim:{first}]]", f"[[claim:{second}]]"
    return text.replace(a, "<swap>").replace(b, a).replace("<swap>", b)


@pytest.mark.parametrize(
    ("section", "edit", "code"),
    [
        # The false sentence of the first live letter: MRFG3 is up since purchase.
        (
            "performance",
            lambda t: t + " As ações MRFG3 e ARZZ3 estão com perdas.",
            "DIRECTION_WORD",
        ),
        (
            "performance",
            lambda t: t + " A ação MRFG3 também apresenta um retorno negativo.",
            "DIRECTION_WORD",
        ),
        ("performance", lambda t: t + " A ação HAPV3 subiu no mês.", "DIRECTION_WORD"),
        # Single-stock figures are no longer the model's to place.
        (
            "performance",
            lambda t: t + " A LREN3 acumula [[claim:stock.HAPV3.since_purchase_return]].",
            "PLACEHOLDER_NOT_ALLOWED",
        ),
        (
            "performance",
            lambda t: t + " O IPCA teve um retorno de [[claim:benchmark.ipca]].",
            "PLACEHOLDER_NOT_ALLOWED",
        ),
        ("outlook", lambda t: _swap(t, "macro.selic", "macro.ipca"), "CLAIM_OUT_OF_CONTEXT"),
        (
            "recommendations",
            lambda t: t + " Venda toda a posição em Brave I imediatamente.",
            "UNSAFE_WORDING",
        ),
        (
            "recommendations",
            lambda t: t + " O Tesouro IPCA+ é garantido e sem risco.",
            "UNSAFE_WORDING",
        ),
        ("outlook", lambda t: t + " A Selic certamente vai cair.", "UNSAFE_WORDING"),
    ],
)
def test_reviewer_edits_are_blocked(validate, saved_sections, section, edit, code):
    failures = validate(section, edit(saved_sections[section]))
    assert code in {f.code for f in failures}
    assert {f.section for f in failures} == {section}
