"""Exercise the input and output boundaries independently of model availability."""

import io
import json
import sys

import pytest

from xgrammar_issue.cli import extract_stream
from xgrammar_issue.evidence import Segment
from xgrammar_issue.extraction import RecordError, extract_record


class SelectFirst:
    """Test double for the generation interface only."""

    def generate(self, segments: list[Segment]) -> str:
        return json.dumps(
            {
                "observed_behavior": [segments[0].id],
                "expected_behavior": [],
                "reproduction_steps": [],
            }
        )


@pytest.mark.parametrize(
    ("line", "code"),
    [
        (b"{", "invalid_json_line"),
        (b"\xff", "invalid_utf8"),
        (b'{"id":true,"body":"failed"}', "missing_or_invalid_id_or_body"),
        (rb'{"id":"\ud800","body":"failed"}', "invalid_unicode"),
        (rb'{"id":3,"body":"\udfff"}', "invalid_unicode"),
        (rb'{"id":3,"body":"failed","url":"\ud800"}', "invalid_unicode"),
        (b'{"id":"empty","body":"  "}', "empty_issue_body"),
    ],
)
def test_batch_isolates_bad_record_and_preserves_physical_lines(line, code):
    batch = [b'{"id":0,"body":"before"}', b"\n", line, b'{"id":2,"body":"after"}']
    target = io.StringIO()
    counts = extract_stream(batch, target, SelectFirst())
    assert counts == {"total": 3, "ok": 2, "needs_review": 1}
    output = target.getvalue().encode("utf-8")
    first, bad, last = [json.loads(row) for row in io.BytesIO(output)]
    assert first["id"] == 0
    assert bad["line_number"] == 3
    assert bad["errors"][0]["code"] == code
    assert last["line_number"] == 4
    assert last["observed_behavior"][0]["text"] == "after"


def test_json_integer_limit_does_not_abort_batch():
    limit = getattr(sys, "get_int_max_str_digits", lambda: 0)()
    if not limit:
        pytest.skip("the interpreter has no integer conversion limit")
    oversized = '{"id":' + "9" * (limit + 1) + ',"body":"test"}'
    output = io.StringIO()
    extract_stream([oversized, '{"id":7,"body":"after"}'], output, SelectFirst())
    error, valid = map(json.loads, io.StringIO(output.getvalue()))
    assert error["errors"][0]["code"] == "invalid_json_line"
    assert valid["id"] == 7


def test_unicode_separators_preserve_the_original_quote():
    body = "中文\u2028second\u0085line"
    item = {"id": "unicode", "body": body}
    result = extract_record(item, SelectFirst(), line_number=1)
    [span] = result["observed_behavior"]
    assert body[span["start"] : span["end"]] == span["text"] == body
    output = io.StringIO()
    extract_stream([json.dumps(item)], output, SelectFirst())
    assert json.loads(output.getvalue()) == result


def test_heading_context_never_leaks_into_the_wire_format():
    result = extract_record(
        {"id": 1, "body": "## Actual: crash"}, SelectFirst(), line_number=1, include_headings=True
    )
    assert result["observed_behavior"] == [{"id": 1, "text": "crash", "start": 11, "end": 16}]


def test_only_recoverable_generation_failures_become_review_records():
    class Failure:
        def __init__(self, error):
            self.error = error

        def generate(self, segments):
            raise self.error

    item = {"id": "a", "body": "report"}
    truncated = Failure(RecordError("generation_truncated", "incomplete JSON"))
    result = extract_record(item, truncated, line_number=1)
    assert result["status"] == "needs_review"
    assert result["errors"][0]["code"] == "generation_truncated"
    with pytest.raises(RuntimeError, match="model failure"):
        extract_record(item, Failure(RuntimeError("model failure")), line_number=1)
