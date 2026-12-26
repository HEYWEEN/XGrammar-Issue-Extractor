"""Compare section headings, prompt-only generation and native constrained extraction."""

from __future__ import annotations

import argparse
import gc
import hashlib
import json
import re
import time
from dataclasses import dataclass, replace
from importlib.util import find_spec
from pathlib import Path

from issue_metrics import measure, validate_inputs

from xgrammar_issue.evidence import FIELDS, ResolutionResult, resolve_references, segment_body
from xgrammar_issue.extraction import extract_record, result_record

_HEADINGS = {
    "actual behavior": "observed_behavior",
    "actual behaviour": "observed_behavior",
    "actual result": "observed_behavior",
    "actual results": "observed_behavior",
    "observed behavior": "observed_behavior",
    "unexpected behavior": "observed_behavior",
    "what happened": "observed_behavior",
    "expected behavior": "expected_behavior",
    "expected behaviour": "expected_behavior",
    "expected result": "expected_behavior",
    "expected results": "expected_behavior",
    "what should happen": "expected_behavior",
    "steps to reproduce": "reproduction_steps",
    "reproduction steps": "reproduction_steps",
    "how to reproduce": "reproduction_steps",
}
_LABEL_FORMAT = re.compile(
    r"(?m)^[ \t]*(?:#{1,6}[ \t]+)?(?:\*\*)?([a-zA-Z ]{3,40})(?:\*\*)?:?[ \t]*(?:\r?$)"
)


def read_jsonl(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as source:
        return [json.loads(line) for line in source if line.strip()]


def first_block(item: dict) -> dict:
    first = segment_body(item["body"])[:1]
    return result_record(item["id"], ResolutionResult({name: first for name in FIELDS}))


def extract_headings(records: list[dict]) -> list[dict]:
    outputs = []
    for item in records:
        body = item["body"]
        code_blocks = [
            segment for segment in segment_body(body) if segment.text.startswith(("```", "~~~"))
        ]
        section_markers = [
            (match.start(), match.end(), _HEADINGS.get(match[1].strip().lower()))
            for match in _LABEL_FORMAT.finditer(body)
            if not any(block.start <= match.start() < block.end for block in code_blocks)
            and (match[0].lstrip().startswith(("#", "**")) or match[1].strip().lower() in _HEADINGS)
        ]
        segments = []
        tagged_ids: dict[str, list[int]] = {field: [] for field in FIELDS}
        for i, (_, start, field) in enumerate(section_markers):
            if field is None:
                continue
            end = section_markers[i + 1][0] if i + 1 < len(section_markers) else len(body)
            for segment in segment_body(body[start:end]):
                segment_id = len(segments) + 1
                segments.append(
                    replace(
                        segment, id=segment_id, start=start + segment.start, end=start + segment.end
                    )
                )
                tagged_ids[field].append(segment_id)
        resolved = resolve_references(tagged_ids, segments, body)
        outputs.append(result_record(item["id"], resolved))
    return outputs


@dataclass
class Evaluation:
    predictions: list[dict]
    setup_seconds: float
    extraction_seconds: float


def _run_mode(mode: str, records: list[dict], args: argparse.Namespace) -> Evaluation:
    start = time.perf_counter()
    model = None
    if mode != "headings":
        from xgrammar_issue.inference import IssueModel

        model = IssueModel(
            args.model_dir,
            device=args.device,
            mode=mode,
            max_input_tokens=args.max_input_tokens,
            max_new_tokens=args.max_new_tokens,
        )
    setup_seconds = time.perf_counter() - start

    start = time.perf_counter()
    if model is None:
        predictions = extract_headings(records)
    else:
        predictions = [
            extract_record(item, model, line_number=n) for n, item in enumerate(records, start=1)
        ]
    extraction_seconds = time.perf_counter() - start
    return Evaluation(predictions, setup_seconds, extraction_seconds)


def evaluate(args: argparse.Namespace) -> None:
    records = read_jsonl(args.input)
    gold = read_jsonl(args.gold)
    validate_inputs(records, gold)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    sources = {
        "input_sha256": hashlib.sha256(args.input.read_bytes()).hexdigest(),
        "gold_sha256": hashlib.sha256(args.gold.read_bytes()).hexdigest(),
        "device": args.device,
        "max_input_tokens": args.max_input_tokens,
        "max_new_tokens": args.max_new_tokens,
    }
    if args.model_dir is not None:
        config = (args.model_dir / "config.json").read_bytes()
        sources["model_config_sha256"] = hashlib.sha256(config).hexdigest()
    summary = {
        "sources": sources,
        "timing": "in-memory record extraction, excluding file I/O and JSONL serialization",
        "modes": {},
    }
    for mode in args.modes:
        print(f"Starting {mode}", flush=True)
        run = _run_mode(mode, records, args)
        with (args.output_dir / f"{mode}.jsonl").open("w", encoding="utf-8") as target:
            for result in run.predictions:
                target.write(json.dumps(result, ensure_ascii=False) + "\n")
        summary["modes"][mode] = measure(run.predictions, gold, records)
        summary["modes"][mode].update(
            setup_seconds=run.setup_seconds,
            extraction_seconds=run.extraction_seconds,
        )
        print(
            f"{mode}: {len(run.predictions)} records in {run.extraction_seconds:.2f}s", flush=True
        )
        gc.collect()
        (args.output_dir / "metrics.json").write_text(
            json.dumps(summary, indent=2) + "\n", encoding="utf-8"
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir", type=Path, help="required for prompt and adaptive modes")
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--gold", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument(
        "--modes",
        nargs="+",
        choices=("headings", "prompt", "adaptive"),
        default=("headings", "prompt", "adaptive"),
    )
    parser.add_argument("--device", choices=("auto", "cpu", "cuda"), default="cuda")
    parser.add_argument("--max-input-tokens", type=int, default=8192)
    parser.add_argument("--max-new-tokens", type=int, default=192)
    args = parser.parse_args()
    if args.max_input_tokens < 1 or args.max_new_tokens < 1:
        parser.error("token budgets must be positive")
    if any(mode != "headings" for mode in args.modes):
        if args.model_dir is None:
            parser.error("--model-dir is required for prompt and adaptive modes")
        if find_spec("torch") is None or find_spec("transformers") is None:
            parser.error("model modes require the inference extra: pip install '.[inference]'")
    evaluate(args)


if __name__ == "__main__":
    main()
