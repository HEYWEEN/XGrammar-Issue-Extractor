import json

import pytest
from issue_metrics import Counts
from score_study import micro_f1, paired_interval, score
from study_archive import compact_row, data_hashes, validate_settings, verify_metrics

from xgrammar_issue.evidence import FIELDS


def test_bootstrap_resamples_whole_reports_in_pairs():
    counts = [Counts(1, 5, 1), Counts(9, 9, 9)]
    assert micro_f1(counts, [0, 1]) == pytest.approx(20 / 24)
    assert micro_f1(counts, [0, 0]) == pytest.approx(2 / 6)
    sources = [{"id": "a"}, {"id": "b"}]
    equal = paired_interval(counts, counts, sources)
    assert equal["ci95"] == [0, 0]
    changed = paired_interval(counts, [Counts(1, 1, 1), counts[1]], sources)
    assert changed["delta"] == pytest.approx(1 - 20 / 24)
    assert changed["ci95"] == pytest.approx([0, 1 - 2 / 6])
    assert changed["lowest_leave_one_out"] == (0, "a")


def test_undefined_resamples_remain_visible():
    empty = [Counts()]
    interval = paired_interval(empty, empty, [{"id": 1}])
    assert interval["delta"] is interval["ci95"] is None
    assert interval["defined_resamples"] == 0
    with pytest.raises(ValueError, match="paired"):
        paired_interval([], empty, [{"id": 1}])


def test_archive_omits_text_and_detects_changed_inputs_and_offsets(tmp_path):
    inputs = tmp_path / "issues.jsonl"
    targets = tmp_path / "gold.jsonl"
    inputs.write_text(json.dumps({"id": 1, "body": "private"}))
    targets.write_text(json.dumps({"id": 1, **{key: [] for key in FIELDS}}))
    span = {"id": 1, "text": "private", "start": 0, "end": 7}
    prediction = {
        "id": 1,
        "status": "ok",
        "errors": [],
        "expected_behavior": [],
        "observed_behavior": [],
        "reproduction_steps": [span],
    }
    details = {
        "id": 1,
        "elapsed_ns": 1000,
        "fallback": None,
        "calls": [{"text": "private", "input_tokens": 1, "output_tokens": 2, "stopped": True}],
    }
    row = compact_row(prediction, details)
    row["refinement_ns"] = {"section_first": 30, "refined": 50}
    archive = {
        **data_hashes(inputs, targets),
        "device": "cpu",
        "settings": {"original": {}},
        "offsets": {"original": [row]},
    }
    assert "private" not in json.dumps(archive)
    result = score(archive, inputs, targets)
    assert result["modes"]["refined"]["median_ms"] == 1050 / 1e6
    assert "private" not in json.dumps(archive)
    row["reproduction_steps"][0]["end"] = 4
    with pytest.raises(ValueError, match="interval"):
        score(archive, inputs, targets)
    inputs.write_text(json.dumps({"id": 1, "body": "changed"}))
    with pytest.raises(ValueError, match="hashes"):
        score(archive, inputs, targets)


def test_budget_must_share_the_original_prompt():
    original = {
        "limit": 192,
        "instruction": "original",
        "draft": None,
        "constrained": True,
        "headings": False,
        "relabel": False,
    }
    settings = {"original": original, "budget": {**original, "limit": 288}}
    validate_settings(settings)
    settings["budget"]["instruction"] = "different"
    with pytest.raises(ValueError, match="budget"):
        validate_settings(settings)


def test_legacy_archive_may_lack_token_totals_but_cannot_change_scores():
    current = {"records": 15, "total_input_tokens": 100, "total_output_tokens": 20}
    verify_metrics(current, {"records": 15})
    with pytest.raises(ValueError, match="records"):
        verify_metrics(current, {"records": 14})
    with pytest.raises(ValueError, match="records"):
        verify_metrics(current, {"total_output_tokens": 20})
    with pytest.raises(ValueError, match="total_input_tokens"):
        verify_metrics(current, {"records": 15, "total_input_tokens": 40})
