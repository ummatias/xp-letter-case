import pytest
from conftest import AS_OF

from xpletter.recommend import reconcile_matured
from xpletter.validate import validate_sections

VALID_SECTIONS = {
    "opening": "Prezado Albert,\n\nEsta é a sua carta de [[claim:report.month]].",
    "performance": (
        "A parcela em ações teve retorno de [[claim:stock_sleeve.monthly_return]] no mês, "
        "um resultado de [[claim:stock_sleeve.monthly_pnl]]. A HAPV3 variou "
        "[[claim:stock.HAPV3.monthly_return]], movimento em verificação com o assessor. "
        "O retorno mensal dos fundos está em apuração."
    ),
    "outlook": (
        "O relatório da XP de [[claim:macro.report_date]] projeta a Selic em "
        "[[claim:macro.selic]] e o IPCA em [[claim:macro.ipca]]."
    ),
    "recommendations": (
        "O CDB C6 venceu em [[claim:position.CDB_C6.maturity_date]], mas ainda aparece no "
        "extrato. Confirme com o seu assessor se ele foi resgatado."
    ),
    "closing": "O seu assessor [[claim:advisor.name]] está à disposição.\n\nAtenciosamente,",
}


@pytest.fixture
def validate(portfolio, claims, assets):
    recommendations = reconcile_matured(portfolio, assets, AS_OF)

    def run(section=None, text=None, append=""):
        sections = dict(VALID_SECTIONS)
        if section:
            sections[section] = (sections[section] if text is None else text) + append
        return validate_sections(sections, claims, recommendations, assets, "Albert")

    return run


def test_valid_sections_pass(validate):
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
        ("performance", " A ação XPTO3 subiu.", "NUMBER_LEAK"),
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
    assert validate("performance", "HAPV3 e o CDB C6 seguem na carteira.") == []


def test_number_leak_records_the_offending_text(validate):
    [failure] = validate("outlook", "O cenário para 5 anos.")
    assert "para 5 anos" in failure.snippet
