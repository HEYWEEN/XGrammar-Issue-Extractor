"""Boundary tests for the opt-in, source-preserving step policy."""

import io
import json

import pytest

from xgrammar_issue.cli import extract_stream
from xgrammar_issue.evidence import ResolutionResult, segment_body
from xgrammar_issue.extraction import result_record
from xgrammar_issue.step_policy import STEPS, diagnostic_block, refine_steps, section_steps


@pytest.mark.parametrize(
    "title", ["## Steps to reproduce", "**Steps to reproduce the issue:**", "复现步骤："]
)
def test_sections_preserve_unicode_offsets_and_ignore_fake_headings(title):
    body = (
        "Context 🙂\r\n\r\n" + title + "\r\n\r\n1. 启动\r\n2. Reload\r\n"
        "```sh\n# Output\necho hello\n```\n## Actual result\nCrash"
    )
    selected = section_steps(body)
    assert [s.text for s in selected] == [
        "1. 启动",
        "2. Reload",
        "```sh\n# Output\necho hello\n```",
    ]
    assert all(body[s.start : s.end] == s.text for s in selected)
    original = segment_body(body)
    assert all(original[s.id - 1] == s for s in selected)


def test_empty_section_and_fenced_headings_do_not_override_steps():
    assert not section_steps("```\nSteps to reproduce:\n```\n\nRun app")
    assert not section_steps("Steps to reproduce:\n\n## Actual behavior\nFailed")


def test_diagnostic_signature_requires_repeated_structure():
    assert diagnostic_block("key: 1\nversion: 2\ntime: 4")
    assert diagnostic_block("\n".join(f"| 0000{i} aa 10 11 42" for i in range(4)))
    assert not diagnostic_block("user: abc\npassword: xyz\nRun app")
    assert not diagnostic_block("https://example.org\n" * 4)
    assert not diagnostic_block("```sh\n" + "echo action\n" * 500 + "```")


def test_refinement_changes_only_steps_without_hiding_failures():
    item = {"id": 9, "body": "Run it\n\nKey: x\nBuild: 2\nTime: 3"}
    blocks = segment_body(item["body"])
    resolved = ResolutionResult()
    resolved.evidence[STEPS] = blocks
    resolved.evidence["observed_behavior"] = blocks
    raw = result_record(9, resolved)
    refined = refine_steps(item, raw)
    assert refined["step_source"] == "filtered_model"
    assert refined[STEPS] == raw[STEPS][:1]
    assert refined["observed_behavior"] == raw["observed_behavior"]
    assert len(raw[STEPS]) == 2
    assert refine_steps(item, raw, exclude_diagnostics=False)[STEPS] == raw[STEPS]
    broken = {**raw, "status": "needs_review", "errors": [{"code": "unknown_segment_id"}]}
    assert refine_steps(item, broken) == broken
    with pytest.raises(ValueError, match="IDs"):
        refine_steps({**item, "id": 8}, raw)


def test_batch_keeps_failed_rows_and_labels_section_source():
    class EmptySelection:
        def generate(self, segments):
            return '{"observed_behavior":[],"expected_behavior":[],"reproduction_steps":[]}'

    source = json.dumps({"id": "case", "body": "## Steps to reproduce\n\nClick submit"})
    buffer = io.StringIO()
    counts = extract_stream(["null", source], buffer, EmptySelection(), refine=True)
    assert counts == {"total": 2, "ok": 1, "needs_review": 1}
    error, result = map(json.loads, buffer.getvalue().splitlines())
    assert error["errors"] and "step_source" not in error
    assert result["step_source"] == "section"
    assert result[STEPS][0]["text"] == "Click submit"
