import json
import re

import yaml
from conftest import AS_OF, INPUT_DIR, ROOT
from docx import Document

from run import run_pipeline
from xpletter.rivet_bridge import SECTIONS, load_prompt
from xpletter.validate import PLACEHOLDER


def test_albert_letter(tmp_path, claims):
    record = run_pipeline(AS_OF, True, INPUT_DIR, tmp_path)
    assert record.status == "PENDING_REVIEW"
    assert record.error is None

    letter = Document(tmp_path / "letter_albert_2025-05.docx")
    text = "\n".join(paragraph.text for paragraph in letter.paragraphs)
    assert len(letter.inline_shapes) == 2
    for expected in (
        "Prezado Albert",
        "+3,30%",
        "+R$ 1.925,97",
        "-1,34%",
        "-38,74% (-R$ 38.143,63)",
        "+11,15% (cotas de abril de 2024)",
        "Moderado",
        "AZZA3",
        "-74,58%",
        "43,6%",
        "em apuração",
        "5 de setembro de 2024",
        "Antonio Bicudo",
        "A7699",
        "Conteúdo ilustrativo",
    ):
        assert expected in text
    assert "[[" not in text

    without_claims = text
    names = ["LREN3", "MRFG3", "ARZZ3", "HAPV3", "CDB C6"]
    for known in sorted({c.display for c in claims} | set(names), key=len, reverse=True):
        without_claims = without_claims.replace(known, "")
    assert not re.search(r"\d", without_claims)


def test_run_record_has_no_personal_data(tmp_path):
    run_pipeline(AS_OF, True, INPUT_DIR, tmp_path)
    text = (tmp_path / "run_record.json").read_text(encoding="utf-8")
    record = json.loads(text)
    assert record["client_id"] == "client-001"
    assert set(record["input_hashes"]) == {"portfolio", "risk_profile", "macro_report", "prices"}
    for personal in ("Albert", "da Silva", "792854", "Bicudo"):
        assert personal not in text


def test_saved_sections_have_no_typed_digits(saved_sections):
    assert list(saved_sections) == SECTIONS
    for text in saved_sections.values():
        bare = PLACEHOLDER.sub("", text)
        for name in ("LREN3", "MRFG3", "ARZZ3", "HAPV3", "CDB C6"):
            bare = bare.replace(name, "")
        assert not re.search(r"\d", bare)


def test_rivet_prompt_matches_the_prompt_file():
    project = yaml.safe_load((ROOT / "rivet" / "xp_letter.rivet-project").read_text("utf-8"))
    [graph] = [
        g for g in project["data"]["graphs"].values() if g["metadata"]["name"] == "write_section"
    ]
    [prompt] = [node for key, node in graph["nodes"].items() if "]:prompt " in key]
    assert prompt["data"]["promptText"].startswith(load_prompt("Shared rules") + "\n\n")


def test_prompts_have_no_digits():
    for heading in ["Shared rules", *(f"Section: {name}" for name in SECTIONS)]:
        assert not re.search(r"\d", load_prompt(heading))
