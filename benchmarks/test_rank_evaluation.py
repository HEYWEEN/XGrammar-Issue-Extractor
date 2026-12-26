"""Guard against optimistic scores from overlap, spillover, ties, or slicing a budget."""

import pytest

# Optional dependencies must be checked before importing the ranking modules.
# ruff: noqa: E402
np = pytest.importorskip("numpy")
pytest.importorskip("sklearn")

from rank_fit import targets, threshold
from rank_metrics import Report, evaluate, reading, resample, rules
from rank_report import replay_one

from xgrammar_issue.evidence import FIELDS
from xgrammar_issue.step_policy import STEPS


def issue(key: int, body: str, ranges: list) -> Report:
    item = {"id": key, "body": body}
    gold = {"id": key, **{field: [] for field in FIELDS}, STEPS: ranges}
    return Report.make(item, gold)


def test_candidate_training_and_partial_budget_use_unions():
    report = issue(1, "abcde\n🚀def", [[2, 5], [3, 5], [6, 8]])
    assert report.matched[:, 2].tolist() == [3, 2]
    assert targets([report])[:, 2].tolist() == [True, True]
    assert reading(report, np.array([0, 1]), 3) == 2
    assert reading(report, np.array([1, 1]), 3) == 1
    assert reading(report, np.array([1, 1]), 300) == 5
    scores = evaluate([report], [rules(report)["first_block"]])
    assert scores.counts.tolist() == [[5, 10, 5, 5]]


def test_threshold_counts_one_negative_report_only_once_and_does_not_break_ties():
    reports = [issue(i, "a\nb", []) for i in range(5)] + [issue(5, "c\nd", [[0, 1], [2, 3]])]
    scores = np.array([8.0, 7.0, *([2.0] * 8), 6.0, 2.0])
    limit = threshold(reports, scores, 2)
    assert 2 < limit <= 6
    scores[-1] = 5.0
    limit = threshold(reports, scores, 2)
    assert 2 < limit <= 5


def test_failed_request_gets_no_reading_credit_and_keeps_gold():
    report = issue(1, "run\nit", [[0, 3]])
    row, scores = rules(report)["section_only"]
    row.update(status="needs_review", errors=[{"code": "input_limit"}])
    metric = evaluate([report], [(row, scores)])
    assert metric.summary["coverage"]["300"] == 0
    assert metric.summary["review"] == 1
    assert metric.counts.tolist() == [[0, 0, 3, 0]]


def test_stale_archive_offsets_are_rejected():
    report = issue(4, "run", [[0, 3]])
    with pytest.raises(ValueError, match="interval"):
        replay_one(report, {"id": 4, "offsets": [[0, 2]]}, {})


def test_resampling_preserves_project_sizes_and_seed():
    weights = resample([3, 7])
    assert np.array_equal(weights, resample([3, 7]))
    assert (weights[:, :3].sum(axis=1) == 3).all()
    assert (weights[:, 3:].sum(axis=1) == 7).all()
