"""Tests for report-level folds, tied cut points, multiple spans and frozen criteria."""

import pytest

# ruff: noqa: E402
np = pytest.importorskip("numpy")
pytest.importorskip("sklearn")
from rank_metrics import Report
from step_fit import Choice, tune
from step_folds import project_folds
from step_metrics import disjoint, interval, multiple, supported

from xgrammar_issue.evidence import FIELDS
from xgrammar_issue.step_policy import STEPS
from xgrammar_issue.steps.decision import Decision


def sample(i, intervals):
    item = {"id": f"bee:project{i % 6}:{i}", "body": "open\nrun\ncheck"}
    target = {"id": item["id"], **{field: [] for field in FIELDS}, STEPS: intervals}
    return Report.make(item, target)


def test_groups_never_straddle_folds():
    folds = project_folds([sample(i, []) for i in range(12)])
    assert len(set(folds)) == 5
    assert np.array_equal(folds[:6], folds[6:])


def test_nested_labels_and_fractional_hits():
    spans = [[0, 4], [1, 3], [5, 8], [6, 7]]
    assert disjoint(spans) == [(0, 4), (5, 8)]
    predicted = {STEPS: [{"start": 0, "end": 2}, {"start": 5, "end": 6}]}
    metric = multiple([sample(1, spans), sample(2, [[0, 4]])], [predicted, predicted])
    assert metric == {"documents": 1, "complete": 0, "hits": 1, "intervals": 2, "rate": 0.5}


def test_joint_threshold_does_not_split_equal_scores():
    reports = [sample(1, [[0, 4]]), sample(2, [])]
    choices = [Decision(score, np.array([2.0, 2.0, 0.0])) for score in (1.0, 0.0)]
    selected = tune(reports, choices, 0.5)
    assert selected.precision == 4 / 7 and selected.fp == 0 and selected.recall == 1
    assert 0 < selected.report_cut <= 1


def test_precision_is_a_hard_condition():
    high = Choice(0.6, 0.9, 0.72, 0, 50, 0.1, -1.0)
    low = Choice(0.66, 0.5, 0.569, 5, 50, 0.1, -1.0)
    assert low.priority(0.65) > high.priority(0.65)


def test_missing_denominator_never_passes():
    result = interval(np.array([np.nan, np.nan]))
    assert result["valid"] == 0
    assert not supported(result, 0.05)
