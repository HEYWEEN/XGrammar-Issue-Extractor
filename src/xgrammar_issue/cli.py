"""Command-line interface for local evidence extraction."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Iterable
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import TextIO

from .extraction import IssueGenerator, RecordError, extract_record, parse_json, review_record
from .step_policy import refine_steps


def _extract_line(
    line: str | bytes, line_number: int, model: IssueGenerator, *, refine: bool
) -> dict[str, object]:
    try:
        text = line.decode("utf-8") if isinstance(line, bytes) else line
        record = parse_json(text, "invalid_json_line")
    except UnicodeDecodeError as error:
        return review_record(line_number, {"code": "invalid_utf8", "detail": str(error)})
    except RecordError as error:
        return review_record(line_number, {"code": error.code, "detail": str(error)})
    result = extract_record(record, model, line_number=line_number)
    if refine and result["status"] == "ok":
        return refine_steps(record, result)
    return result


def extract_stream(
    source: Iterable[str | bytes], target: TextIO, model: IssueGenerator, *, refine: bool = False
) -> dict[str, int]:
    counts = {"total": 0, "ok": 0, "needs_review": 0}
    for line_number, line in enumerate(source, start=1):
        if not line.strip():
            continue
        result = _extract_line(line, line_number, model, refine=refine)
        target.write(json.dumps(result, ensure_ascii=False) + "\n")
        counts["total"] += 1
        counts[str(result["status"])] += 1
    return counts


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract source evidence from local Issue JSONL.")
    parser.add_argument("--model-dir", required=True, type=Path)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument(
        "--mode", choices=("adaptive", "fixed", "scan", "prompt"), default="adaptive"
    )
    parser.add_argument("--device", choices=("auto", "cuda", "cpu"), default="auto")
    parser.add_argument(
        "--cache-policy",
        choices=("eager", "lazy"),
        default="eager",
        help="build all node masks up front or build on first use (fixed/adaptive only)",
    )
    parser.add_argument(
        "--refine-steps",
        action="store_true",
        help="prefer explicit step sections and suppress diagnostic tables outside them",
    )
    parser.add_argument("--max-input-tokens", type=int, default=8192)
    parser.add_argument("--max-new-tokens", type=int, default=192)
    args = parser.parse_args()
    if args.cache_policy == "lazy" and args.mode in ("prompt", "scan"):
        parser.error("lazy caching requires fixed or adaptive mode")
    if args.input.resolve() == args.output.resolve():
        parser.error("--output must point to a different path from --input")
    if args.max_input_tokens < 1 or args.max_new_tokens < 1:
        parser.error("token budgets must be positive")
    if not args.input.is_file() or not (args.model_dir / "config.json").is_file():
        parser.error("provide an existing input file and local model directory")

    try:
        from .inference import IssueModel
    except ModuleNotFoundError as error:
        if error.name not in {"torch", "transformers"}:
            raise
        parser.error("model inference requires the inference extra: pip install '.[inference]'")

    model = IssueModel(
        args.model_dir,
        device=args.device,
        mode=args.mode,
        cache_policy=args.cache_policy,
        max_input_tokens=args.max_input_tokens,
        max_new_tokens=args.max_new_tokens,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    temp = None
    try:
        with (
            args.input.open("rb") as source,
            NamedTemporaryFile(
                dir=args.output.parent,
                mode="w",
                encoding="utf-8",
                prefix=f".{args.output.name}.",
                delete=False,
            ) as target,
        ):
            temp = Path(target.name)
            counts = extract_stream(source, target, model, refine=args.refine_steps)
        temp.replace(args.output)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)
    print(json.dumps(counts), file=sys.stderr)
    return 0
