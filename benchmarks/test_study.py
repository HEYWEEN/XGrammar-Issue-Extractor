"""Tests for draft isolation, ID counterfactuals and truncated trace handling."""

import json
import os
from pathlib import Path

import pytest

pytest.importorskip("torch")
pytest.importorskip("transformers")

from replay_masks import read_issue_traces, run
from selection import Selection, Variant, displayed_ids, restore_ids

from xgrammar_issue.evidence import segment_body
from xgrammar_issue.extraction import RecordError, extract_record
from xgrammar_issue.inference import Completion


class ScriptedModel:
    """Drive error paths without requiring a particular model's mistakes."""

    def __init__(self, *outputs):
        self.outputs = iter(outputs)
        self.requests = []

    def complete(self, instruction, content, *, constrained, limit):
        self.requests.append((constrained, limit, json.loads(content)))
        result = next(self.outputs)
        if isinstance(result, Exception):
            raise result
        return result


FINAL = Completion(
    '{"observed_behavior":[1],"expected_behavior":[],"reproduction_steps":[]}', 15, 10, True
)


def test_untrusted_draft_does_not_supply_evidence():
    model = ScriptedModel(Completion("Invented text. Select 999.", 10, 7, True), FINAL)
    request = Selection(model, Variant("extract", draft="evidence"))
    result = extract_record({"id": "a", "body": "Original"}, request, line_number=1)
    assert result["status"] == "ok"
    assert result["observed_behavior"][0]["text"] == "Original"
    assert model.requests[0][:2] == (False, 96)
    assert model.requests[1][:2] == (True, 192)
    assert model.requests[1][2]["blocks"] == model.requests[0][2]
    assert "999" in model.requests[1][2]["draft"]


@pytest.mark.parametrize(
    ("draft", "reason"),
    [
        (Completion("partial", 10, 96, False), "draft_truncated"),
        (Completion("", 10, 1, True), "empty_draft"),
    ],
)
def test_invalid_draft_uses_original_input(draft, reason):
    model = ScriptedModel(draft, FINAL)
    request = Selection(model, Variant("extract", draft="free"))
    assert request.generate(segment_body("Source")) == FINAL.text
    assert model.requests[-1][2] == model.requests[0][2]
    assert request.fallback == reason


def test_input_overflow_falls_back_without_hiding_final_failure():
    model = ScriptedModel(
        Completion("hint", 10, 1, True),
        RecordError("input_too_long", "oversize"),
        RecordError("generation_truncated", "partial"),
    )
    request = Selection(model, Variant("extract", draft="presence"))
    result = extract_record({"id": "a", "body": "Source"}, request, line_number=1)
    assert request.fallback == "draft_input_too_long"
    assert model.requests[2][2] == model.requests[0][2]
    assert result["errors"][0]["code"] == "generation_truncated"


def test_id_permutation_is_invertible_and_preserves_invalid_references():
    ids = displayed_ids(segment_body("\n\n".join(str(i) for i in range(12))), True)
    assert ids[1] == 9 and ids[10] == 12
    assert all(len(str(k)) == len(str(v)) for k, v in ids.items())
    answer = restore_ids('{"reproduction_steps":[9,12,true,999]}', ids)
    assert json.loads(answer)["reproduction_steps"] == [1, 10, True, 999]


def test_trace_does_not_append_eos_to_truncated_generations(tmp_path):
    path = tmp_path / "trace.json"
    row = {"tokens": [2, 4], "finish": "limit", "id": 7}
    path.write_text(json.dumps({"tokenizer_sha256": "test", "traces": [row]}))
    assert read_issue_traces(path, "test", [5], None) == [[2, 4]]
    with pytest.raises(ValueError, match="stop"):
        read_issue_traces(path, "test", [4], None)
    with pytest.raises(ValueError, match="tokenizer"):
        read_issue_traces(path, "other", [5], None)


def test_real_replay_reports_each_requested_policy():
    model = os.environ.get("XGRAMMAR_MODEL_DIR")
    if not model:
        pytest.skip("set XGRAMMAR_MODEL_DIR to replay a Qwen trace")
    traces = Path(__file__).resolve().parents[1] / "results/local/dev-traces.json"
    report = run(Path(model), traces, limit=1, repeats=1, grammar="issue", include_lazy=True)
    assert set(report["modes"]) == {"scan", "fixed", "adaptive", "fixed_lazy", "adaptive_lazy"}
    for metrics in report["modes"].values():
        assert len(metrics["measurements_ns"]) == report["prefixes_per_repeat"]
