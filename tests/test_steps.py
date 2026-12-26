"""Safety and integration checks for opt-in report-level selection."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

# ruff: noqa: E402
np = pytest.importorskip("numpy")
from xgrammar_issue.evidence import FIELDS
from xgrammar_issue.ranking.candidates import candidates
from xgrammar_issue.ranking.model import select
from xgrammar_issue.ranking.signals import structure
from xgrammar_issue.steps.context import make_context
from xgrammar_issue.steps.decision import Classifier, Decision, Policy, resolve


def scalar():
    return Classifier(np.zeros(1), np.ones(1), (np.ones((1, 1)),), (np.zeros(1),))


def test_gate_rejects_only_steps_and_preserves_original_scores():
    item = {"id": 100, "body": "run tests\nfails\nexpected success"}
    parts = candidates(item["body"])
    base = np.eye(3)
    cuts = np.array([0.1, 0.1, 0.1])
    original = select(item, parts, base, cuts)
    policy = Policy(scalar(), scalar(), 0.5, 1.0)
    decision = Decision(0.49, np.array([1.0, 2.0, 0.0]))
    blocked = resolve(item, parts, base, cuts, policy, decision)
    assert blocked["step_decision"] == "below_report_threshold"
    assert blocked["status"] == "ok" and not blocked[FIELDS[2]]
    assert all(blocked[key] == original[key] for key in FIELDS[:2])
    allowed = resolve(item, parts, base, cuts, policy, decision, use_gate=False)
    assert allowed["ranking"][FIELDS[2]] == [2, 1]
    assert [p["id"] for p in allowed[FIELDS[2]]] == [1, 2]
    np.testing.assert_array_equal(base, np.eye(3))
    assert (cuts == 0.1).all()


def test_boundary_and_no_span_decisions():
    item = {"id": 10, "body": "one"}
    policy = Policy(scalar(), scalar(), 0.5, 1.0)
    args = item, candidates(item["body"]), np.zeros((1, 3)), np.zeros(3), policy
    assert (
        resolve(*args, Decision(0.5, np.array([0.99])))["step_decision"] == "below_span_threshold"
    )
    assert resolve(*args, Decision(0.5, np.array([1.0])))["step_decision"] == "selected"
    with pytest.raises(ValueError, match="nonfinite"):
        resolve(*args, Decision(np.nan, np.array([1.0])))


def test_context_is_local_and_handles_singletons():
    signals = structure("one", candidates("one"))
    standalone = make_context(np.ones((1, 6)), signals, neighbors=True)
    assert np.isfinite(standalone.spans).all()
    body = "first\nsecond\nthird\nfourth"
    matrix = structure(body, candidates(body))
    values = np.zeros((4, 6))
    before = make_context(values, matrix, neighbors=True)
    values[-1] = 8
    after = make_context(values, matrix, neighbors=True)
    np.testing.assert_equal(before.spans[0], after.spans[0])
    assert not np.array_equal(before.spans[2], after.spans[2])


def test_malformed_policy_is_rejected():
    document = Policy(scalar(), scalar(), -0.1, 0.5).record()
    document["selector"]["scale"] = [0.0]
    with pytest.raises(ValueError, match="normalization"):
        Policy.from_record(document)


@pytest.mark.skipif(not os.getenv("XGRAMMAR_MODEL_DIR"), reason="requires local Qwen")
def test_real_step_extraction_after_invalid_line(tmp_path):
    root = Path(__file__).resolve().parents[1]
    examples = (root / "examples/issues.jsonl").read_bytes()
    source = tmp_path / "inputs.jsonl"
    source.write_bytes(b"not json\n" + examples)
    target = tmp_path / "outputs.jsonl"
    args = [
        sys.executable,
        "-m",
        "xgrammar_issue.steps",
        "--model-dir",
        os.environ["XGRAMMAR_MODEL_DIR"],
        "--base",
        str(root / "results/ranking"),
        "--parameters",
        str(root / "results/steps/parameters.json"),
        "--input",
        str(source),
        "--output",
        str(target),
    ]
    subprocess.run(args, check=True)
    rows = list(map(json.loads, target.read_text().splitlines()))
    assert [row["status"] for row in rows] == ["needs_review", "ok", "ok"]
    for row, item in zip(rows[1:], map(json.loads, examples.splitlines()), strict=True):
        assert row["id"] == item["id"] and "step_decision" in row
        for field in FIELDS:
            assert all(item["body"][p["start"] : p["end"]] == p["text"] for p in row[field])
