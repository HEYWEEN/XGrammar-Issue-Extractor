"""Measure synchronous prewarming on a different batch from the profiling batch."""

from __future__ import annotations

import argparse
import hashlib
import json
import time
from pathlib import Path

from replay_masks import read_issue_traces
from transformers import AutoTokenizer

from xgrammar_issue import CompiledDecoder
from xgrammar_issue.tokenizer import model_vocabulary


def profile_order(profile: dict) -> list[int]:
    # Lazy runs expose costs only for visited nodes. Use the full development batch.
    run = next(r for r in profile["runs"] if r["policy"] == "lazy" and r["repeat"] == 0)
    costs = run["node_build_ns"]
    visited = [node for node, cost in enumerate(costs) if cost is not None]
    return sorted(visited, key=lambda node: costs[node], reverse=True)


def replay(decoder: CompiledDecoder, rows: list[list[int]]) -> dict:
    digest = hashlib.sha256()
    times = []
    for index, tokens in enumerate(rows):
        session = decoder.new_session()
        for step, token in enumerate(tokens):
            start = time.perf_counter_ns()
            mask = session.mask()
            times.append(time.perf_counter_ns() - start)
            bits = mask.bits
            if not bits[token // 8] & (1 << (token % 8)) or not session.accept(token):
                raise RuntimeError(f"token rejected at row {index}, step {step}")
            digest.update(bits)
            digest.update(bytes([session.can_end, session.terminated]))
    return {"mask_sha256": digest.hexdigest(), "mask_ns": times}


def run(args: argparse.Namespace) -> dict:
    profile = json.loads(args.profile.read_text(encoding="utf-8"))
    target = json.loads(args.traces.read_text(encoding="utf-8"))
    training_ids = {row["id"] for row in profile["traces"]}
    if any(row["id"] in training_ids for row in target["traces"]):
        raise ValueError("use disjoint development and replay batches")
    model = args.model_dir
    digest = hashlib.sha256((model / "tokenizer.json").read_bytes()).hexdigest()
    if profile["tokenizer_sha256"] != digest:
        raise ValueError("profile tokenizer mismatch")
    tokenizer = AutoTokenizer.from_pretrained(model, local_files_only=True)
    vocab, stops = model_vocabulary(tokenizer, model)
    rows = read_issue_traces(args.traces, digest, stops, None)
    ranked = profile_order(profile)
    if max(args.counts) > len(ranked):
        raise ValueError("prewarm count exceeds the number of profiled nodes")
    trials = []
    for index in range(args.repeats):
        offset = index % len(args.counts)
        for count in args.counts[offset:] + args.counts[:offset]:
            start = time.perf_counter_ns()
            decoder = CompiledDecoder("issue", vocab, stops, cache_policy="lazy")
            decoder.prewarm(ranked[:count])
            setup = time.perf_counter_ns() - start
            trial = replay(decoder, rows)
            trials.append({"k": count, "repeat": index, "setup_ns": setup, **trial})
            del decoder
    if len({r["mask_sha256"] for r in trials}) != 1:
        raise RuntimeError("prewarming changed a mask or termination state")
    return {
        "profile_input": profile["input_sha256"],
        "target_input": target["input_sha256"],
        "tokenizer_sha256": digest,
        "ranked_nodes": ranked,
        "trials": trials,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir", required=True, type=Path)
    parser.add_argument("--profile", required=True, type=Path)
    parser.add_argument("--traces", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--counts", nargs="+", type=int, default=[0, 5, 10])
    parser.add_argument("--repeats", type=int, default=3)
    args = parser.parse_args()
    if args.repeats < 1 or min(args.counts) != 0 or len(set(args.counts)) != len(args.counts):
        parser.error("use positive repeats and distinct nonnegative counts including zero")
    if args.output.resolve() in (args.profile.resolve(), args.traces.resolve()):
        parser.error("output must be distinct from both inputs")
    report = run(args)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
