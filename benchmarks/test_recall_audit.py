"""Check veto attribution, development-only controls and the single rescue budget."""

from types import SimpleNamespace

import pytest

# ruff: noqa: E402
np = pytest.importorskip("numpy")
pytest.importorskip("sklearn")

from recall_audit import Observation, paired, summarize
from recall_probe import selections

from xgrammar_issue.steps.decision import Decision

POLICY = SimpleNamespace(report_cut=0.5, span_cut=0.4)


def trial(doc: float, development: bool = False):
    scores = np.zeros((4, 6))
    scores[:, 5] = [2, 2, 2, 2]
    scores[:, 2] = [0, 1, 1, 1]
    decision = Decision(doc, np.array([2.0, 0.5, 0.5, 0.3]))
    return selections(scores, decision, POLICY, np.array([1.0, 1.0]), development=development)


def test_joint_support_and_stable_ties_stop_after_first_eligible():
    result = trial(0.1, True)
    assert not result["current"].any()
    assert result["two_votes"].tolist() == [True, False, False, False]
    assert result["rescue"].tolist() == [False, True, False, False]
    assert "two_votes" not in trial(0.1)


def test_rescue_never_replaces_a_passing_decision():
    result = trial(0.5)
    assert result["rescue"].tolist() == [True, True, True, False]
    np.testing.assert_array_equal(result["current"], result["rescue"])


def test_veto_requires_an_actual_overlap_and_denominators_stay_intact():
    rows = [
        Observation(
            "a",
            10,
            {"current": (0, 0), "prior": (4, 8), "ungated": (6, 9)},
            True,
            1,
            False,
            False,
            np.zeros(4),
        ),
        Observation(
            "b",
            20,
            {"current": (0, 0), "prior": (0, 0), "ungated": (0, 5)},
            True,
            5,
            True,
            True,
            np.zeros(4),
        ),
    ]
    summary = summarize(rows)
    assert summary["strata"]["all"]["blocked"] == 1
    assert summary["strata"]["all"]["lost_characters"] == 6
    assert summary["methods"]["current"]["recall"] == 0
    assert summary["methods"]["current"]["precision"] is None
    assert summary["methods"]["ungated"]["recall"] == 0.2
    assert paired([[r] for r in rows], "current", "prior", projects=True)["precision"]["valid"] == 0
