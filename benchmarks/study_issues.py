"""Evaluate frozen extraction variants, retaining failed requests in all denominators."""

from __future__ import annotations

import argparse
import hashlib
import json
import time
from dataclasses import asdict, replace
from pathlib import Path

from evaluate_issues import extract_headings, first_block, read_jsonl
from issue_metrics import summarize, validate_inputs
from selection import SINGLE_PASS, Selection, Variant

from xgrammar_issue.extraction import extract_record
from xgrammar_issue.inference import IssueModel


def run_variant(model: IssueModel, variant: Variant, records: list[dict]) -> tuple[list, list]:
    predictions = []
    diagnostics = []
    for n, item in enumerate(records, 1):
        request = Selection(model, variant)
        start = time.perf_counter_ns()
        result = extract_record(item, request, line_number=n, include_headings=variant.headings)
        elapsed = time.perf_counter_ns() - start
        predictions.append(result)
        diagnostics.append(
            {
                "id": item["id"],
                "elapsed_ns": elapsed,
                "fallback": request.fallback,
                "calls": [asdict(call) for call in request.calls],
            }
        )
    return predictions, diagnostics


def build_variants(base: str) -> dict[str, Variant]:
    prompt = SINGLE_PASS[base]
    return {
        **SINGLE_PASS,
        "budget": replace(prompt, limit=288),
        **{name: replace(prompt, draft=name) for name in ("free", "presence", "evidence")},
    }


def run(args: argparse.Namespace) -> None:
    records = read_jsonl(args.input)
    gold = read_jsonl(args.gold)
    validate_inputs(records, gold)
    args.output_dir.mkdir(parents=True, exist_ok=False)
    variants = build_variants(args.base)
    model = IssueModel(
        args.model_dir,
        device=args.device,
        mode="adaptive",
        max_input_tokens=8192,
        max_new_tokens=288,
    )
    report = {
        "input_sha256": hashlib.sha256(args.input.read_bytes()).hexdigest(),
        "gold_sha256": hashlib.sha256(args.gold.read_bytes()).hexdigest(),
        "device": str(model.device),
        "base": args.base,
        "settings": {name: asdict(variants[name]) for name in args.variants},
        "modes": {},
    }
    rules = {
        "first_block": [first_block(item) for item in records],
        "headings": extract_headings(records),
    }
    for name, predictions in rules.items():
        report["modes"][name] = summarize(predictions, gold, records, [])
    for name in args.variants:
        predictions, details = run_variant(model, variants[name], records)
        scores = summarize(predictions, gold, records, details)
        report["modes"][name] = scores
        for suffix, rows in (("predictions", predictions), ("details", details)):
            with (args.output_dir / f"{name}-{suffix}.jsonl").open("w", encoding="utf-8") as out:
                for row in rows:
                    out.write(json.dumps(row, ensure_ascii=False) + "\n")
        (args.output_dir / "metrics.json").write_text(
            json.dumps(report, indent=2) + "\n", encoding="utf-8"
        )
        print(name, scores["valid_structure"], scores["total_seconds"], flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir", type=Path, required=True)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--gold", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--device", choices=("auto", "cpu", "cuda"), default="auto")
    parser.add_argument(
        "--base",
        choices=("plain", "guided", "sections", "guided_sections", "original"),
        default="guided",
    )
    parser.add_argument(
        "--variants", nargs="+", choices=tuple(build_variants("guided")), required=True
    )
    args = parser.parse_args()
    if args.output_dir.exists() or len(set(args.variants)) != len(args.variants):
        parser.error("use a new output directory and distinct variants")
    run(args)


if __name__ == "__main__":
    main()
