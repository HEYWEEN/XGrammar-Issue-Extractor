import json

import pytest

from xgrammar_issue import Matcher


@pytest.mark.parametrize(
    "value",
    [
        None,
        -5.125,
        "",
        '中文🙂\nquote:"\u0000',
        {"outer": [{"inner": []}, False], "positive": 1e30},
        [True, {}, {"empty": ""}],
    ],
)
def test_json_prefixes_are_accepted_incrementally(value):
    matcher = Matcher()
    payload = json.dumps(value, ensure_ascii=False).encode()
    for byte in payload:
        assert matcher.accept(bytes([byte]))
    assert matcher.can_end
    assert matcher.accept(b" \t\n\r")
    assert matcher.can_end
    assert not matcher.accept(b",")


@pytest.mark.parametrize(
    "payload",
    [
        b"[1,]",
        b'{"a":}',
        b'{"a":0,}',
        b"012",
        b"true false",
        b'["bad\\q"]',
        b'"\xc0\x80"',
        b'"\xed\xa0\x80"',
        b'"\xf4\x90\x80\x80"',
    ],
)
def test_invalid_bytes_do_not_advance_the_state(payload):
    matcher = Matcher()
    assert not matcher.accept(payload)
    assert matcher.accept(b"{}")
    assert matcher.can_end


def test_token_can_finish_value_and_continue_on_parent():
    matcher = Matcher()
    assert matcher.accept(b'{"items":["hello')
    assert not matcher.can_end
    assert matcher.allows(b'",')
    assert matcher.allows(b'"]}')
    assert not matcher.allows(b'"}')
    assert matcher.accept(b'","another"]}')
    assert matcher.can_end


def test_issue_grammar_restricts_keys_and_value_types():
    matcher = Matcher("issue")
    assert not matcher.allows(b'{"unknown"')
    assert not matcher.allows(b'{"observed_behavior":[-')
    assert not matcher.allows(b'{"observed_behavior":[00')
    assert not matcher.allows(b'{"observed_behavior":["')
    assert matcher.accept(
        b'{"observed_behavior":[0], "expected_behavior": [], "reproduction_steps":[12, 3]}'
    )
    assert matcher.can_end
