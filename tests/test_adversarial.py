import json
import re

from xpletter.rivet_bridge import SECTIONS, section_inputs


def test_figures_never_reach_the_writer(letter_inputs):
    claims, recommendations = letter_inputs
    for section in SECTIONS:
        payload = section_inputs(section, claims, recommendations, "Albert")["claims"]
        assert "Bicudo" not in payload
        for item in json.loads(payload):
            assert "display" not in item
            assert not re.search(r"\d", item.get("shape", ""))
