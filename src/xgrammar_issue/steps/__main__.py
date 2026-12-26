"""Opt-in JSONL extraction with report-level abstention and contextual step evidence."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile

from ..ranking.__main__ import rank_stream
from ..ranking.encoder import Encoder
from .extractor import StepExtractor


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir", type=Path, required=True)
    parser.add_argument(
        "--base", type=Path, required=True, help="directory with the original ranking heads"
    )
    parser.add_argument(
        "--parameters", type=Path, required=True, help="fitted step policies (JSON)"
    )
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True, help="new JSONL file")
    args = parser.parse_args()
    if args.output.exists() or args.output.is_symlink():
        parser.error("choose a new output file")
    if not args.input.is_file() or not args.parameters.is_file():
        parser.error("input and policy files must exist")
    extractor = StepExtractor(Encoder(args.model_dir), args.base, args.parameters)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with (
        args.input.open("rb") as source,
        NamedTemporaryFile(dir=args.output.parent, mode="w", encoding="utf-8") as target,
    ):
        counts = rank_stream(source, target, extractor)
        target.flush()
        args.output.hardlink_to(Path(target.name))
    print(json.dumps(counts), file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
