import itertools
import json

import pytest

from xgrammar_issue import CompiledDecoder

VOCABULARY = [
    b'{"items":["',
    b"hello",
    b'",',
    b'"another"]}',
    b'"}',
    b'"]}',
    b" ",
    b"\xe4",
    b"\xb8\xad",
    b"\xc0",
    b"\n",
    None,
    b"",
    None,
    b"invalid",
]
STOP = 11


def allowed(mask, token_id):
    return bool(mask.bits[token_id // 8] & (1 << (token_id % 8)))


def test_same_mask_for_nested_json_and_partial_utf8():
    decoders = [
        CompiledDecoder("json", VOCABULARY, [STOP], mode) for mode in ("scan", "fixed", "adaptive")
    ]
    sessions = [decoder.new_session() for decoder in decoders]
    for token_id in [0, 1, 7, 8, 2, 3, 10, STOP]:
        masks = [session.mask() for session in sessions]
        assert masks[0].bits == masks[1].bits == masks[2].bits
        assert masks[0].bits == sessions[0].mask().bits
        assert allowed(masks[0], token_id)
        assert not allowed(masks[0], 12)
        assert not allowed(masks[0], 13)
        assert not allowed(masks[0], 15)
        for session in sessions:
            assert session.accept(token_id)

    for session in sessions:
        assert session.terminated
        assert not session.accept(10)
        with pytest.raises(RuntimeError):
            session.mask()


def test_token_needs_different_caller_context():
    session = CompiledDecoder("json", VOCABULARY, [STOP]).new_session()
    assert not session.accept(STOP)
    assert session.accept(0)
    assert session.accept(1)
    mask = session.mask()
    assert allowed(mask, 2)
    assert not allowed(mask, 4)
    assert allowed(mask, 5)
    assert not allowed(mask, 9)
    assert not allowed(mask, STOP)
    assert session.accept(5)
    assert allowed(session.mask(), STOP)


def test_adaptive_storage_counts_only_compiled_nodes():
    vocabulary = [bytes([v]) for v in range(256)] + [None]
    fixed = CompiledDecoder("json", vocabulary, [256], "fixed").cache_stats
    adaptive = CompiledDecoder("json", vocabulary, [256], "adaptive").cache_stats
    assert adaptive.accept_lists
    assert adaptive.payload_bytes < fixed.payload_bytes
    assert adaptive.accept_lists + adaptive.reject_lists + adaptive.bitmaps == fixed.bitmaps


@pytest.mark.parametrize(
    ("start", "valid", "invalid"),
    [
        (b'{"value":12', b"3}", b"3]"),
        (b"[12", b"3]", b"3}"),
        (b'{"items":[12', b"3]}", b"3}}"),
    ],
)
def test_numeric_token_respects_callers_and_concurrent_sessions(start, valid, invalid):
    vocab = [start, valid, invalid, b"{}", b"3", None]
    stop = len(vocab) - 1
    masks = []
    for mode in ("scan", "fixed", "adaptive"):
        decoder = CompiledDecoder("json", vocab, [stop], mode)
        current = decoder.new_session()
        independent = decoder.new_session()
        assert current.accept(0)
        assert independent.accept(3)
        assert independent.accept(stop)
        mask = current.mask()
        masks.append(mask.bits)
        assert allowed(mask, 1)
        assert not allowed(mask, 2)
        assert not current.accept(2)
        assert current.mask().bits == mask.bits
        assert current.accept(1)
        assert current.accept(stop)
    assert masks[0] == masks[1] == masks[2]


@pytest.mark.parametrize("mode", ["fixed", "adaptive"])
def test_zero_byte_returns_do_not_force_a_vocabulary_rescan(mode):
    # At the end of a number, the parent array can already consume the comma.
    # A token containing another digit *and* a comma still needs the caller.
    vocab = [b"[1", b",", b"2,", b"2}", b"]", b" ", b"invalid", None]
    decoder = CompiledDecoder("json", vocab, [7], mode)
    session = decoder.new_session()
    assert session.accept(0)
    mask = session.mask()
    assert allowed(mask, 1) and allowed(mask, 2)
    assert not allowed(mask, 3)
    assert mask.runtime_checks < len(vocab) - 1
    assert session.accept(4)
    end = session.mask()
    assert end.runtime_checks == 0
    assert allowed(end, 5) and allowed(end, 7)
    assert not session.accept(1)
    assert session.mask().bits == end.bits


@pytest.mark.parametrize("grammar", ["json", "issue"])
def test_token_can_cross_multiple_rule_boundaries(grammar):
    tokens = [
        b'{"observed_behavior":[1',
        b'2,3],"expected_behavior":[',
        b'],"reproduction_steps":[4',
        b"5]} ",
    ]
    vocab = [*tokens, b"2}", b"5]}}", b"5,", b"\n", None]
    stop = len(vocab) - 1
    sessions = [
        CompiledDecoder(grammar, vocab, [stop], mode).new_session()
        for mode in ("scan", "fixed", "adaptive")
    ]
    for token in [*range(len(tokens)), stop]:
        masks = [session.mask() for session in sessions]
        assert masks[0].bits == masks[1].bits == masks[2].bits
        assert allowed(masks[0], token)
        assert all(session.accept(token) for session in sessions)
        assert len({session.can_end for session in sessions}) == 1


@pytest.mark.parametrize("mode", ["fixed", "adaptive"])
def test_lazy_cache_is_shared_but_does_not_advance_another_session(mode):
    lazy = CompiledDecoder("json", VOCABULARY, [STOP], mode, cache_policy="lazy")
    reference = CompiledDecoder("json", VOCABULARY, [STOP], mode)
    first, second = lazy.new_session(), lazy.new_session()
    before = lazy.cache_stats
    assert before.eligible_nodes == reference.cache_stats.eligible_nodes
    assert before.payload_bytes == 0
    visited = set()
    for session in (first, second):
        eager = reference.new_session()
        for token in [0, 1, 2, 3, STOP]:
            visited.update(session.active_nodes)
            assert session.mask().bits == eager.mask().bits
            assert session.accept(token) and eager.accept(token)
            assert session.can_end == eager.can_end
        if session is first:
            initial = lazy.cache_stats
            assert visited == {i for i, t in enumerate(initial.build_ns) if t is not None}
            assert len(visited) < initial.eligible_nodes
    assert before.payload_bytes == 0
    assert lazy.cache_stats.build_ns == initial.build_ns
    assert lazy.cache_stats.payload_bytes == initial.payload_bytes
    assert initial.accept_lists + initial.reject_lists + initial.bitmaps == len(visited)


@pytest.mark.parametrize(("mode", "policy"), [("scan", "lazy"), ("adaptive", "unknown")])
def test_reject_incompatible_policy(mode, policy):
    with pytest.raises(ValueError, match="cache policy"):
        CompiledDecoder("json", VOCABULARY, [STOP], mode, cache_policy=policy)


def test_prewarm_validates_all_nodes_and_does_not_recompile():
    lazy = CompiledDecoder("json", VOCABULARY, [STOP], cache_policy="lazy")
    current = lazy.new_session()
    nodes = current.active_nodes
    with pytest.raises(ValueError, match="node"):
        lazy.prewarm([*nodes, len(lazy.cache_stats.build_ns)])
    assert lazy.cache_stats.payload_bytes == 0
    lazy.prewarm(nodes)
    warmed = lazy.cache_stats.build_ns
    assert all(warmed[node] is not None for node in nodes)
    lazy.prewarm(nodes)
    assert (
        current.mask().bits == CompiledDecoder("json", VOCABULARY, [STOP]).new_session().mask().bits
    )
    assert warmed == lazy.cache_stats.build_ns


def test_short_array_prefixes_agree_with_scan_and_json_parser():
    alphabet = [b"[", b"]", b",", b"0", b"1", b" ", b"2,", b"3]"]
    stop = len(alphabet)
    vocab = [*alphabet, None]
    decoders = [CompiledDecoder("json", vocab, [stop], "scan")]
    for mode, policy in itertools.product(("fixed", "adaptive"), ("eager", "lazy")):
        decoders.append(CompiledDecoder("json", vocab, [stop], mode, cache_policy=policy))
    # Starting inside an array exercises number returns, commas and closing
    # brackets, including tokens that span a return and the next delimiter.
    for suffix in itertools.product(range(stop), repeat=3):
        sessions = [d.new_session() for d in decoders]
        raw = b""
        for token in (0, *suffix):
            masks = [s.mask().bits for s in sessions]
            assert len(set(masks)) == 1, raw
            permitted = bool(masks[0][token // 8] & (1 << (token % 8)))
            assert all(s.accept(token) == permitted for s in sessions)
            if not permitted:
                break
            raw += alphabet[token]
            try:
                json.loads(raw)
            except json.JSONDecodeError:
                complete = False
            else:
                complete = True
            assert all(s.can_end == complete for s in sessions), raw
