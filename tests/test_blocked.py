import shutil

import pytest
from conftest import AS_OF, INPUT_DIR

from run import INPUT_FILES, run_pipeline

ADDED_SUMMARY = ("-74,58%\n", "-74,58%\n\nXPTO3\n\nR$1,000.00\n\n0.32%\n\n10,00%\n")
ADDED_DETAIL = ("1547\n", "1547\n\n02/11/2022\n\nR$ 9,09\n\nR$ 10,00\n\n100\n")


def run_with_edits(tmp_path, *edits):
    input_dir = tmp_path / "input"
    shutil.copytree(INPUT_DIR, input_dir)
    portfolio = input_dir / INPUT_FILES["portfolio"]
    text = portfolio.read_text(encoding="utf-8")
    for old, new in edits:
        assert text.count(old) == 1
        text = text.replace(old, new)
    portfolio.write_text(text, encoding="utf-8")
    output_dir = tmp_path / "output"
    output_dir.mkdir()
    (output_dir / "letter_albert_2025-05.docx").write_text("left over from an earlier run")
    return run_pipeline(AS_OF, True, input_dir, output_dir), output_dir


def assert_blocked(record, output_dir):
    assert record.status == "REQUIRES_MANUAL_REVIEW"
    assert not list(output_dir.glob("*.docx"))
    assert '"REQUIRES_MANUAL_REVIEW"' in (output_dir / "run_record.json").read_text()


def test_added_unknown_ticker_is_blocked(tmp_path):
    record, output_dir = run_with_edits(tmp_path, ADDED_SUMMARY, ADDED_DETAIL)
    assert_blocked(record, output_dir)
    assert "Expected 4 stock positions, found 5" in record.error
    assert "XPTO3" in record.error


@pytest.mark.parametrize("ticker", ["XPTO3", "GGBR4"])
def test_swapped_ticker_is_blocked_as_unknown_instrument(tmp_path, ticker):
    record, output_dir = run_with_edits(tmp_path, ("LREN3\n", f"{ticker}\n"))
    assert_blocked(record, output_dir)
    assert "UNKNOWN_INSTRUMENT" in {f.code for f in record.flags if f.severity == "blocking"}


def test_other_snapshot_date_is_blocked(tmp_path):
    record, output_dir = run_with_edits(tmp_path, ("| 07/05/2025", "| 07/04/2025"))
    assert_blocked(record, output_dir)
