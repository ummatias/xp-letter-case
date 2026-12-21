from pathlib import Path

from docx import Document

from xpletter.models import Claim
from xpletter.validate import fill_placeholders

HEADINGS = {
    "performance": "Desempenho no mês",
    "outlook": "Cenário econômico",
    "recommendations": "Pontos para conversar",
}
DISCLAIMER = (
    "Material informativo, sujeito à revisão do assessor. Não constitui oferta nem ordem de compra "
    "ou venda. Rentabilidade passada não garante resultados futuros."
)


def render_letter(sections: dict[str, str], claims: list[Claim], path: Path) -> None:
    displays = {claim.id: claim.display for claim in claims}
    document = Document()
    document.core_properties.title = "Carta mensal XP"
    document.core_properties.author = displays["advisor.name"]

    document.add_paragraph(
        f"XP  |  {displays['letter.date']}  |  Conta {displays['client.account']}"
    )
    for section, text in sections.items():
        if section in HEADINGS:
            document.add_heading(HEADINGS[section], level=2)
        for paragraph in fill_placeholders(text, claims).split("\n\n"):
            document.add_paragraph(paragraph.strip())
    document.add_paragraph(
        f"{displays['advisor.name']}\nCódigo do assessor: {displays['advisor.code']}"
    )
    document.add_paragraph(DISCLAIMER)
    document.save(path)
