"""Replay tokenized reference completions through all native mask implementations."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import platform
import statistics
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

from transformers import AutoTokenizer, PreTrainedTokenizerBase

from xgrammar_issue import CompiledDecoder, DecoderSession
from xgrammar_issue.tokenizer import model_vocabulary

MODES = ("scan", "fixed", "adaptive")


def read_completions(path: Path) -> Iterator[str]:
    if path.suffix == ".parquet":
        import pyarrow.parquet as parquet

        source = parquet.ParquetFile(path)
        for batch in source.iter_batches(columns=["completion"]):
            yield from batch.column(0).to_pylist()
    elif path.suffix == ".jsonl":
        with path.open(encoding="utf-8") as source:
            for row in source:
                yield json.loads(row)["completion"]
    else:
        raise ValueError(f"expected parquet or JSONL completions: {path}")


def encode_traces(
    tokenizer: PreTrainedTokenizerBase,
    vocab: list[bytes | None],
    stop_id: int,
    traces: Path,
    limit: int | None,
) -> list[list[int]]:
    """Verify that the raw vocabulary reconstructs each reference before timing."""
    encoded = []
    for completion in read_completions(traces):
        token_ids = tokenizer.encode(completion, add_special_tokens=False)
        decoded_bytes = b"".join(vocab[token_id] or b"" for token_id in token_ids)
        if decoded_bytes != completion.encode("utf-8"):
            raise ValueError(
                "the model tokenizer did not round-trip a reference completion through byte tokens"
            )
        encoded.append([*token_ids, stop_id])
        if limit is not None and len(encoded) >= limit:
            break
    if not encoded:
        raise ValueError("the trace dataset has no completions")

    return encoded


def read_issue_traces(
    path: Path, tokenizer_sha256: str, stop_ids: list[int], limit: int | None
) -> list[list[int]]:
    """Keep exact generation boundaries. A truncated trace must never gain a synthetic EOS."""
    report = json.loads(path.read_text(encoding="utf-8"))
    if report["tokenizer_sha256"] != tokenizer_sha256:
        raise ValueError("Issue trace tokenizer does not match the selected model")
    encoded = []
    for row in report["traces"][:limit]:
        tokens = row["tokens"]
        if not tokens or any(type(t) is not int or t < 0 for t in tokens):
            raise ValueError(f"invalid generated tokens for {row['id']}")
        finish = "eos" if tokens[-1] in stop_ids else "limit"
        if finish != row["finish"] or any(t in stop_ids for t in tokens[:-1]):
            raise ValueError(f"unexpected stop in trace for {row['id']}")
        encoded.append(tokens)
    if not encoded:
        raise ValueError("no generated Issue tokens")
    return encoded


@dataclass
class Measurements:
    compile_ms: float
    measurements_ns: list[int] = field(default_factory=list)
    runtime_checks: int = 0

    def summary(self, decoder: CompiledDecoder) -> dict:
        stats = decoder.cache_stats
        ordered = sorted(self.measurements_ns)
        return {
            "eligible_nodes": stats.eligible_nodes,
            "node_build_ns": stats.build_ns,
            "p95_us": ordered[math.ceil(0.95 * len(ordered)) - 1] / 1e3,
            "p99_us": ordered[math.ceil(0.99 * len(ordered)) - 1] / 1e3,
            "max_us": ordered[-1] / 1e3,
            "compile_ms": self.compile_ms,
            "cache_payload_bytes": stats.payload_bytes,
            "entry_counts": {
                "accept_list": stats.accept_lists,
                "reject_list": stats.reject_lists,
                "bitmap": stats.bitmaps,
            },
            "measurements_ns": self.measurements_ns,
            "runtime_checks": self.runtime_checks,
            "median_us": statistics.median(self.measurements_ns) / 1e3,
            "mean_us": statistics.fmean(self.measurements_ns) / 1e3,
            "mean_runtime_checks": self.runtime_checks / len(self.measurements_ns),
        }


class ReplayAudit:
    """Record one pass in input order, independent of the timed mode rotation."""

    def __init__(self) -> None:
        self.first_visits: dict[int, tuple[int, int]] = {}
        self.digest = hashlib.sha256()

    def record(self, bits: bytes, session: DecoderSession) -> None:
        self.digest.update(bits)
        self.digest.update(bytes([session.can_end, session.terminated]))


def compare_step(
    sessions: dict[str, DecoderSession],
    token_id: int,
    measurements: dict[str, Measurements] | None,
    location: str,
) -> bytes:
    reference = b""
    for mode, session in sessions.items():
        start = time.perf_counter_ns()
        mask = session.mask()
        elapsed_ns = time.perf_counter_ns() - start

        bits = mask.bits
        if not reference:
            reference = bits
        elif reference != bits:
            raise RuntimeError(f"mask mismatch at {location}, mode {mode}")
        if token_id >= len(bits) * 8 or not (bits[token_id // 8] & (1 << (token_id % 8))):
            raise RuntimeError(f"reference token {token_id} rejected at {location}, mode {mode}")
        if not session.accept(token_id):
            raise RuntimeError(f"mask and matcher disagree at {location}, mode {mode}")
        if measurements is not None:
            measurements[mode].measurements_ns.append(elapsed_ns)
            measurements[mode].runtime_checks += mask.runtime_checks
    return reference


def replay_sequence(
    row: int,
    token_ids: list[int],
    sessions: dict[str, DecoderSession],
    measurements: dict[str, Measurements] | None,
    *,
    audit: ReplayAudit,
    expect_stop: bool,
) -> None:
    """Compare complete masks and termination even on the unmeasured warm-up pass."""
    reference = sessions["scan"]
    for position, token_id in enumerate(token_ids):
        if measurements is None:
            for node in reference.active_nodes:
                audit.first_visits.setdefault(node, (row, position))
        bits = compare_step(sessions, token_id, measurements, f"row {row}, position {position}")
        if measurements is None:
            audit.record(bits, reference)
        if len({s.can_end for s in sessions.values()}) != 1:
            raise RuntimeError(f"termination mismatch at row {row}, position {position}")
    if any(session.terminated != expect_stop for session in sessions.values()):
        raise RuntimeError(f"unexpected termination at row {row}")


def run(
    model_dir: Path,
    traces: Path,
    limit: int | None,
    repeats: int,
    *,
    grammar: str,
    include_lazy: bool,
) -> dict:
    tokenizer = AutoTokenizer.from_pretrained(model_dir, local_files_only=True)
    vocab, stop_ids = model_vocabulary(tokenizer, model_dir)
    tokenizer_sha256 = hashlib.sha256((model_dir / "tokenizer.json").read_bytes()).hexdigest()
    if grammar == "issue":
        encoded = read_issue_traces(traces, tokenizer_sha256, stop_ids, limit)
    else:
        encoded = encode_traces(tokenizer, vocab, stop_ids[0], traces, limit)
    modes = MODES + (("fixed_lazy", "adaptive_lazy") if include_lazy else ())
    audit = ReplayAudit()

    compiled = {}
    measurements = {}
    for mode in modes:
        representation, _, policy = mode.partition("_")
        start = time.perf_counter_ns()
        decoder = CompiledDecoder(
            grammar, vocab, stop_ids, representation, cache_policy=policy or "eager"
        )
        elapsed_ns = time.perf_counter_ns() - start
        compiled[mode] = decoder
        measurements[mode] = Measurements(compile_ms=elapsed_ns / 1e6)

    for repeat in range(repeats + 1):
        # Rotate the first implementation to reduce measurement order effects.
        offset = repeat % len(modes)
        order = modes[offset:] + modes[:offset]
        for row, token_ids in enumerate(encoded):
            sessions = {mode: compiled[mode].new_session() for mode in order}
            replay_sequence(
                row,
                token_ids,
                sessions,
                measurements if repeat else None,
                audit=audit,
                expect_stop=token_ids[-1] in stop_ids,
            )

    return {
        "hardware": platform.platform(),
        "input": str(traces),
        "input_sha256": hashlib.sha256(traces.read_bytes()).hexdigest(),
        "tokenizer_sha256": tokenizer_sha256,
        "grammar": grammar,
        "first_visits": audit.first_visits,
        "scan_mask_and_state_sha256": audit.digest.hexdigest(),
        "records": len(encoded),
        "prefixes_per_repeat": sum(map(len, encoded)),
        "timed_repeats": repeats,
        "timing": "Python call to native mask; bitset copy and token acceptance excluded",
        "modes": {mode: measurements[mode].summary(compiled[mode]) for mode in modes},
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir", type=Path, required=True)
    parser.add_argument("--traces", type=Path, required=True)
    parser.add_argument("--grammar", choices=("json", "issue"), default="json")
    parser.add_argument("--include-lazy", action="store_true")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.resolve() == args.traces.resolve():
        parser.error("choose an output file distinct from the input traces")
    if args.repeats < 1 or (args.limit is not None and args.limit < 1):
        parser.error("limits and repeats must be positive")
    result = run(
        args.model_dir,
        args.traces,
        args.limit,
        args.repeats,
        grammar=args.grammar,
        include_lazy=args.include_lazy,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(f"Verified {result['prefixes_per_repeat']} prefixes per repeat. Results: {args.output}")


if __name__ == "__main__":
    main()
