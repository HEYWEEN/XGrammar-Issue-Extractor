"""Rank original Issue excerpts locally. Never execute Issue content."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import BinaryIO, TextIO

from ..extraction import RecordError, _valid_text, parse_json, review_record
from .encoder import Encoder
from .model import Head, Ranker


def rank_line(line: bytes, number: int, ranker: Ranker) -> dict:
    try:
        item = parse_json(line.decode("utf-8"), "invalid_json_line")
    except UnicodeDecodeError as exc:
        return review_record(number, {"code": "invalid_utf8", "detail": str(exc)})
    except RecordError as exc:
        return review_record(number, {"code": exc.code, "detail": str(exc)})
    if not isinstance(item, dict):
        return review_record(number, {"code": "invalid_record"})
    key = item.get("id")
    if type(key) is not int and not (isinstance(key, str) and key):
        key = None
    for field in ("id", "body", "url"):
        if isinstance(item.get(field), str) and not _valid_text(item[field]):
            return review_record(
                number,
                {"code": "invalid_unicode", "field": field},
                issue_id=None if field == "id" else key,
            )
    if key is None or not isinstance(item.get("body"), str):
        return review_record(number, {"code": "missing_or_invalid_id_or_body"}, issue_id=key)
    if not item["body"].strip():
        return review_record(number, {"code": "empty_issue_body"}, issue_id=key)
    return {"line_number": number, **ranker.predict(item)}


def rank_stream(source: BinaryIO, target: TextIO, ranker: Ranker) -> dict[str, int]:
    counts = {"ok": 0, "needs_review": 0}
    for number, line in enumerate(source, 1):
        row = rank_line(line, number, ranker)
        counts[row["status"]] += 1
        target.write(json.dumps(row, ensure_ascii=False) + "\n")
    return counts


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("model-dir", "head", "input", "output"):
        parser.add_argument("--" + option, type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists() or args.output.is_symlink():
        parser.error("choose a new output file")
    if not args.input.is_file() or not args.head.is_file():
        parser.error("input and head files must exist")
    head = Head.load(args.head)
    ranker = Ranker(Encoder(args.model_dir), head)
    args.output.parent.mkdir(exist_ok=True, parents=True)
    with (
        args.input.open("rb") as source,
        NamedTemporaryFile(
            dir=args.output.parent, mode="w", encoding="utf-8", delete=False
        ) as target,
    ):
        temporary = Path(target.name)
        try:
            counts = rank_stream(source, target, ranker)
            target.flush()
            args.output.hardlink_to(temporary)
        finally:
            temporary.unlink(missing_ok=True)
    print(json.dumps(counts), file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
