import pytest
from evaluate_issues import extract_headings
from issue_metrics import measure, summarize

from xgrammar_issue.evidence import resolve_references, segment_body
from xgrammar_issue.extraction import result_record


def test_heading_baseline_keeps_section_offsets_without_blank_lines():
    body = (
        "Actual behavior\r\nThe app crashes.\r\n"
        "**Expected behavior**\r\nThe app should start.\r\n"
        "### Steps to reproduce\r\n```text\r\nActual behavior\r\nlaunch\r\n```\r\n"
    )
    [result] = extract_headings([{"id": "report", "body": body}])
    expected = {
        "observed_behavior": "The app crashes.",
        "expected_behavior": "The app should start.",
        "reproduction_steps": "```text\r\nActual behavior\r\nlaunch\r\n```",
    }
    for field, text in expected.items():
        [span] = result[field]
        assert span["text"] == text == body[span["start"] : span["end"]]


def test_scores_union_overlaps_and_count_unknown_references():
    body = "first\n\nsecond"
    source = {"id": "example", "body": body}
    gold = {
        "id": "example",
        "observed_behavior": [[0, 3], [2, 5]],
        "expected_behavior": [],
        "reproduction_steps": [],
    }
    answer = {
        "observed_behavior": [1, 1, 99],
        "expected_behavior": [],
        "reproduction_steps": [],
    }
    resolved = resolve_references(answer, segment_body(body), body)
    record = result_record("example", resolved)
    report = measure([record], [gold], [source])
    assert report["valid_structure"] == 1
    assert report["review_records"] == report["invalid_references"] == 1
    scores = report["field_metrics"]["observed_behavior"]["character_overlap"]
    assert scores["matched"] == scores["predicted"] == scores["gold"] == 5
    assert scores["f1"] == 1.0
    assert report["field_metrics"]["expected_behavior"]["presence"]["f1"] is None


@pytest.mark.parametrize("record", [{"id": 1}, {"id": 1, "body": None}])
def test_invalid_source_is_never_scored_as_valid(record):
    with pytest.raises(ValueError, match="body"):
        measure([], [{"id": 1}], [record])


def test_negative_step_characters_are_unioned_before_subtraction():
    span = {"id": 1, "start": 0, "end": 3, "text": "run"}
    predicted = {
        "id": 7,
        "status": "ok",
        "errors": [],
        "observed_behavior": [],
        "expected_behavior": [],
        "reproduction_steps": [span, span],
    }
    source = {"id": 7, "body": "run"}
    target = {**predicted, "reproduction_steps": []}
    report = summarize([predicted], [target], [source], [])
    assert report["steps_extra_chars_on_positives"] == 0
