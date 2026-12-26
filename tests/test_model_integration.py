"""Opt-in CPU inference with the local Qwen reference model and the installed CLI."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from xgrammar_issue.evidence import FIELDS, segment_body

MODEL_DIR = os.getenv("XGRAMMAR_MODEL_DIR")


@pytest.mark.parametrize("refine", [False, True])
@pytest.mark.skipif(not MODEL_DIR, reason="set XGRAMMAR_MODEL_DIR to run real Qwen inference")
def test_cli_runs_local_model_and_recovers_after_invalid_input(tmp_path, refine):
    examples = Path(__file__).resolve().parents[1] / "examples" / "issues.jsonl"
    with examples.open(encoding="utf-8") as source:
        first, last = [json.loads(line) for line in source]
    batch = tmp_path / "batch.jsonl"
    output = tmp_path / "predictions.jsonl"
    batch.write_text(f"{json.dumps(first)}\nnot a record\n{json.dumps(last)}\n", encoding="utf-8")
    cli = Path(sys.executable).with_name(
        "xgrammar-issue.exe" if os.name == "nt" else "xgrammar-issue"
    )
    subprocess.run(
        [
            str(cli),
            "--model-dir",
            MODEL_DIR,
            "--input",
            str(batch),
            "--output",
            str(output),
            "--device",
            "cpu",
            *(["--refine-steps", "--cache-policy", "lazy"] if refine else []),
        ],
        check=True,
    )
    with output.open(encoding="utf-8") as source:
        begin, error, end = [json.loads(line) for line in source]
    assert error["status"] == "needs_review"
    assert error["errors"][0]["code"] == "invalid_json_line"
    assert error["line_number"] == 2
    if refine:
        assert begin["step_source"] == "section"
        assert [span["id"] for span in begin["reproduction_steps"]] == [1, 2]
    else:
        assert "step_source" not in begin
    for item, result in ((first, begin), (last, end)):
        assert result["id"] == item["id"]
        assert result["status"] == "ok", result["errors"]
        segments = {block.id: block for block in segment_body(item["body"])}
        quotes = [quote for field in FIELDS for quote in result[field]]
        assert quotes, "the reference reports should yield some evidence"
        for quote in quotes:
            block = segments[quote["id"]]
            assert (quote["start"], quote["end"]) == (block.start, block.end)
            assert quote["text"] == item["body"][block.start : block.end]
