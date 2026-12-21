from io import BytesIO
from pathlib import Path

import matplotlib
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

from xpletter.models import Claim, Recommendation
from xpletter.validate import fill_placeholders

matplotlib.use("Agg")
from matplotlib import pyplot as plt  # noqa: E402

HEADINGS = {
    "performance": "Desempenho no mês",
    "outlook": "Cenário econômico",
    "recommendations": "Pontos para conversar",
}
DISCLAIMER = (
    "Material informativo, sujeito à revisão do assessor. Não constitui oferta nem ordem de compra "
    "ou venda. Rentabilidade passada não garante resultados futuros."
)
ILLUSTRATIVE_NOTE = (
    "Conteúdo ilustrativo: as faixas de alocação e a lista de pesquisa citadas nesta seção são "
    "fictícias, criadas para este protótipo. Não são política nem recomendação da XP."
)
INK = RGBColor(0x1F, 0x1F, 0x1F)
MUTED = RGBColor(0x59, 0x59, 0x59)
GAIN_COLOR, LOSS_COLOR = "#2a78d6", "#e34948"
CHART_INK, AXIS_COLOR = "#1f1f1f", "#b5b5b5"


def _bar_chart(title: str, labels: list[str], claims: list[Claim]) -> BytesIO:
    values = [claim.value for claim in claims]
    figure, axes = plt.subplots(figsize=(3.3, 1.65), dpi=220)
    colors = [LOSS_COLOR if value < 0 else GAIN_COLOR for value in values]
    axes.barh(labels, values, height=0.55, color=colors)
    axes.invert_yaxis()
    axes.set_title(title, fontsize=8.5, color=CHART_INK, loc="left", fontweight="bold")
    axes.axvline(0, color=AXIS_COLOR, linewidth=0.8)
    axes.set_xticks([])
    axes.tick_params(axis="y", length=0, labelsize=8, labelcolor=CHART_INK)
    axes.spines[:].set_visible(False)

    span = max(max(values), 0) - min(min(values), 0)
    for index, claim in enumerate(claims):
        negative = claim.value < 0
        axes.text(
            claim.value + (-0.02 if negative else 0.02) * span,
            index,
            claim.display,
            va="center",
            ha="right" if negative else "left",
            fontsize=7.5,
            color=CHART_INK,
        )
    label_room = 0.6 * span
    left_limit = min(values) - label_room if min(values) < 0 else 0
    axes.set_xlim(left_limit, max(values) + label_room)
    figure.tight_layout(pad=0.4)
    image = BytesIO()
    figure.savefig(image, format="png")
    plt.close(figure)
    image.seek(0)
    return image


def _add_text(
    document: Document,
    text: str,
    size: float = 10.5,
    color: RGBColor = INK,
    bold: bool = False,
    space_before: float = 0,
    space_after: float = 5,
    keep_with_next: bool = False,
):
    paragraph = document.add_paragraph()
    paragraph.paragraph_format.space_before = Pt(space_before)
    paragraph.paragraph_format.space_after = Pt(space_after)
    paragraph.paragraph_format.line_spacing = 1.1
    paragraph.paragraph_format.keep_with_next = keep_with_next
    run = paragraph.add_run(text)
    run.font.size = Pt(size)
    run.font.color.rgb = color
    run.bold = bold
    return paragraph


def _add_rule_below(paragraph) -> None:
    borders = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    for name, value in {"val": "single", "sz": "6", "space": "4", "color": "1F1F1F"}.items():
        bottom.set(qn(f"w:{name}"), value)
    borders.append(bottom)
    paragraph._p.get_or_add_pPr().insert_element_before(
        borders, "w:shd", "w:tabs", "w:spacing", "w:ind", "w:jc", "w:rPr"
    )


def _add_charts(document: Document, claims: list[Claim]) -> None:
    pnl = [claim for claim in claims if claim.role == "stock_monthly_pnl"]
    allocation = [claim for claim in claims if claim.role == "class_allocation"]
    charts = [
        (
            _bar_chart("Resultado por ação no mês", [c.instruments[0] for c in pnl], pnl),
            "Gráfico de barras: "
            + "; ".join(f"{claim.instruments[0]} {claim.display}" for claim in pnl),
        ),
        (
            _bar_chart("Patrimônio por classe", [c.context for c in allocation], allocation),
            "Gráfico de barras: "
            + "; ".join(f"{claim.context} {claim.display}" for claim in allocation),
        ),
    ]
    paragraph = document.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    paragraph.paragraph_format.space_after = Pt(6)
    for image, alternative_text in charts:
        picture = paragraph.add_run().add_picture(image, width=Cm(7.6))
        picture._inline.docPr.set("descr", alternative_text)


def render_letter(
    sections: dict[str, str],
    claims: list[Claim],
    recommendations: list[Recommendation],
    path: Path,
) -> None:
    displays = {claim.id: claim.display for claim in claims}
    document = Document()
    document.core_properties.title = "Carta mensal XP"
    document.core_properties.author = displays["advisor.name"]
    document.styles["Normal"].font.name = "Calibri"
    for page in document.sections:
        page.page_width, page.page_height = Cm(21), Cm(29.7)
        page.left_margin = page.right_margin = Cm(2.2)
        page.top_margin = page.bottom_margin = Cm(1.6)

    header = f"XP  |  {displays['letter.date']}  |  Conta {displays['client.account']}"
    _add_rule_below(_add_text(document, header, size=9, color=MUTED, space_after=8))
    key_numbers = (
        f"Ações no último mês: {displays['stock_sleeve.monthly_return']} "
        f"({displays['stock_sleeve.monthly_pnl']})"
    )
    if "benchmark.cdi" in displays:
        key_numbers += f"   |   CDI no último mês: {displays['benchmark.cdi']}"
    _add_text(document, key_numbers, size=11, bold=True, space_after=2)
    excluding = next((c for c in claims if c.id == "stock_sleeve.monthly_return_excluding"), None)
    if excluding:
        names = " e ".join(excluding.instruments)
        _add_text(
            document,
            f"Sem {names}, em verificação com o assessor: {excluding.display}",
            size=9.5,
            color=MUTED,
            space_after=8,
        )

    for section, text in sections.items():
        if section in HEADINGS:
            _add_text(
                document,
                HEADINGS[section],
                size=12.5,
                bold=True,
                space_before=8,
                space_after=3,
                keep_with_next=True,
            )
        for paragraph in fill_placeholders(text, claims).split("\n\n"):
            _add_text(document, paragraph.strip())
        if section == "performance":
            _add_charts(document, claims)
        if section == "recommendations" and any(item.illustrative for item in recommendations):
            _add_text(document, ILLUSTRATIVE_NOTE, size=8.5, color=MUTED, space_after=6)

    advisor = f"{displays['advisor.name']}\nCódigo do assessor: {displays['advisor.code']}"
    _add_text(document, advisor, space_after=8)
    _add_text(document, DISCLAIMER, size=8, color=MUTED)
    document.save(path)
