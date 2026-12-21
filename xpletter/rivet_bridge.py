import json
import re
import subprocess
import tempfile
from pathlib import Path

import yaml

from xpletter.claims import claims_for
from xpletter.models import Claim, Recommendation

ROOT = Path(__file__).resolve().parents[1]
RUNNER = ROOT / "rivet" / "run_graph.mjs"
PROJECT = ROOT / "rivet" / "xp_letter.rivet-project"
PROMPTS = ROOT / "prompts" / "section_prompts.md"
SECTIONS_FIXTURE = ROOT / "tests" / "fixtures" / "sections_albert.json"
MACRO_FIXTURE = ROOT / "tests" / "fixtures" / "extract_macro.json"
SECTIONS = ["opening", "performance", "outlook", "recommendations", "closing"]
TIMEOUT_SECONDS = 60


class RivetError(RuntimeError):
    pass


def project_model() -> str:
    project = yaml.safe_load(PROJECT.read_text(encoding="utf-8"))
    models = {
        node["data"]["model"]
        for graph in project["data"]["graphs"].values()
        for key, node in graph["nodes"].items()
        if "]:chat " in key
    }
    return ", ".join(sorted(models))


def load_prompt(heading: str) -> str:
    text = PROMPTS.read_text(encoding="utf-8")
    match = re.search(rf"^## {re.escape(heading)}\n\n```\n(.*?)\n```", text, re.S | re.M)
    if not match:
        raise RivetError(f"No prompt under the heading {heading!r} in {PROMPTS.name}")
    return match[1]


def run_graph(name: str, inputs: dict[str, str]) -> dict:
    with tempfile.TemporaryDirectory() as folder:
        inputs_path = Path(folder) / "inputs.json"
        outputs_path = Path(folder) / "outputs.json"
        inputs_path.write_text(json.dumps(inputs, ensure_ascii=False), encoding="utf-8")
        command = ["node", str(RUNNER), name, str(inputs_path), str(outputs_path)]
        try:
            result = subprocess.run(
                command, cwd=ROOT, capture_output=True, text=True, timeout=TIMEOUT_SECONDS
            )
        except subprocess.TimeoutExpired as exc:
            raise RivetError(f"Graph {name} exceeded {TIMEOUT_SECONDS} seconds") from exc
        except FileNotFoundError as exc:
            raise RivetError("Node.js was not found. Install Node 18 or newer.") from exc
        if result.returncode != 0:
            lines = result.stderr.strip().splitlines()
            raise RivetError(lines[-1] if lines else f"Graph {name} failed without a message")
        return json.loads(outputs_path.read_text(encoding="utf-8"))


def extract_macro(macro_text: str, no_llm: bool) -> str | dict:
    if no_llm:
        return MACRO_FIXTURE.read_text(encoding="utf-8")
    return run_graph("extract_macro", {"macro_text": macro_text}).get("facts") or ""


def _claims_payload(
    claims: list[Claim], section: str, recommendations: list[Recommendation]
) -> str:
    used = {claim_id for item in recommendations for claim_id in item.claim_ids}
    payload = []
    for claim in claims_for(claims, section):
        if section == "recommendations" and claim.id not in used:
            continue
        item = {
            "role": claim.role,
            "period": claim.period,
            "status": claim.status,
            "instruments": claim.instruments,
            "context": claim.context,
        }
        if claim.status == "verified":
            # The model never sees a figure, so it has none to copy into the text.
            item["placeholder"] = f"[[claim:{claim.id}]]"
            is_name = claim.role == "advisor_name"
            item["shape"] = "name" if is_name else re.sub(r"\d", "#", claim.display)
        payload.append(item)
    return json.dumps(payload, ensure_ascii=False, indent=1)


def section_inputs(
    section: str, claims: list[Claim], recommendations: list[Recommendation], first_name: str
) -> dict[str, str]:
    items = []
    if section == "recommendations":
        # Each item carries the exact placeholders it must cite, so the model need not match ids.
        items = [
            {
                **r.model_dump(exclude={"source", "claim_ids"}),
                "placeholders": [f"[[claim:{claim_id}]]" for claim_id in r.claim_ids],
            }
            for r in recommendations
        ]
    return {
        "section_id": section,
        "instructions": load_prompt(f"Section: {section}"),
        "claims": _claims_payload(claims, section, recommendations),
        "recommendations": json.dumps(items, ensure_ascii=False, indent=1),
        "client_first_name": first_name,
    }


def write_sections(
    claims: list[Claim],
    recommendations: list[Recommendation],
    first_name: str,
    no_llm: bool,
) -> dict[str, str]:
    if no_llm:
        return json.loads(SECTIONS_FIXTURE.read_text(encoding="utf-8"))
    sections = {}
    for section in SECTIONS:
        outputs = run_graph(
            "write_section", section_inputs(section, claims, recommendations, first_name)
        )
        if not outputs.get("text"):
            raise RivetError(f"The model returned no text for the section {section}")
        sections[section] = outputs["text"].strip()
    return sections
