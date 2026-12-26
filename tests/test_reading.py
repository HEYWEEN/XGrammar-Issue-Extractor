"""A reading suggestion can survive abstention and must retain exact source coordinates."""

import pytest

# ruff: noqa: E402
np = pytest.importorskip("numpy")

from xgrammar_issue.ranking.candidates import candidates
from xgrammar_issue.reading import excerpts


def test_budget_keeps_source_positions_and_labels_low_scoring_suggestions():
    body = "Open file.\r\n点击按钮。\nthird"
    parts = candidates(body)
    quotes = excerpts(parts, np.array([0.3, 0.8, 0.3]), 0.5, 7)
    assert [q["text"] for q in quotes] == ["点击按钮。", "Op"]
    assert [q["above_threshold"] for q in quotes] == [True, False]
    assert [q["partial"] for q in quotes] == [False, True]
    assert all(body[q["start"] : q["end"]] == q["text"] for q in quotes)


def test_short_body_and_invalid_inputs():
    parts = candidates("No details")
    assert excerpts(parts, np.array([0.0]), 1.0, 300)[0]["text"] == "No details"
    with pytest.raises(ValueError):
        excerpts(parts, np.array([0.0]), 1.0, 0)
    with pytest.raises(ValueError):
        excerpts(parts, np.array([float("nan")]), 1.0, 300)
