from xgrammar_issue.evidence import resolve_references, segment_body


def test_segment_offsets_preserve_unicode_and_code_blocks():
    body = (
        "### Actual\r\n实际🙂 行为\r\n\r\n~~~python\r\n  run()\r\n~~~\r\n1. First\r\n2. Second\r\n"
    )
    segments = segment_body(body)
    assert [segment.text for segment in segments] == [
        "实际🙂 行为",
        "~~~python\r\n  run()\r\n~~~",
        "1. First",
        "2. Second",
    ]
    assert all(body[segment.start : segment.end] == segment.text for segment in segments)


def test_invalid_reference_retains_valid_source_evidence():
    body = "Result is wrong.\n\nIt should pass.\n"
    result = resolve_references(
        {"observed_behavior": [9, 1, 1], "expected_behavior": [2], "reproduction_steps": []},
        segment_body(body),
        body,
    )
    assert [item.text for item in result.evidence["observed_behavior"]] == ["Result is wrong."]
    assert [item.text for item in result.evidence["expected_behavior"]] == ["It should pass."]
    assert result.errors == [
        {"code": "unknown_segment_id", "field": "observed_behavior", "value": 9}
    ]


def test_heading_context_preserves_offsets_and_ignores_fenced_headings():
    body = "### Actual:  🐛 crash\r\n~~~\r\n## Expected\r\n~~~\r\n## 预期：成功\r\n"
    segments = segment_body(body, include_headings=True)
    assert [(s.heading, s.text) for s in segments] == [
        ("Actual", "🐛 crash"),
        ("Actual", "~~~\r\n## Expected\r\n~~~"),
        ("预期", "成功"),
    ]
    assert all(body[s.start : s.end] == s.text for s in segments)
    assert [s.text for s in segment_body(body)] == ["~~~\r\n## Expected\r\n~~~"]
