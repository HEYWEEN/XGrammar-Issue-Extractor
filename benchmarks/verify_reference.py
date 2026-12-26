"""Recompute archived BEE scores from pinned sources and offsets, without inference."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from evaluate_issues import extract_headings, read_jsonl
from issue_metrics import measure, validate_inputs

from xgrammar_issue.evidence import FIELDS, segment_body

REFERENCE = Path(__file__).resolve().parents[1] / "results" / "reference" / "bee-test"


def restore_predictions(mode: str, records: list[dict], saved: list[dict]) -> None:
    """Check every saved ID and interval against segments rebuilt from the source."""
    headings = extract_headings(records) if mode == "headings" else None
    for index, (item, row) in enumerate(zip(records, saved, strict=True)):
        if row["id"] != item["id"]:
            raise ValueError(f"ID mismatch at row {index + 1} in {mode}")
        if headings is None:
            segments = segment_body(item["body"])
            intervals = {s.id: (s.start, s.end) for s in segments}
        else:
            # The rule baseline numbers only the segments in recognized sections.
            intervals = {
                s["id"]: (s["start"], s["end"]) for field in FIELDS for s in headings[index][field]
            }
        for field in FIELDS:
            for span in row[field]:
                start, end = span["start"], span["end"]
                if intervals.get(span["id"]) != (start, end):
                    raise ValueError(f"segment mismatch in {mode}, {row['id']}, {field}")
                span["text"] = item["body"][start:end]
            if headings is not None and row[field] != headings[index][field]:
                raise ValueError(f"heading prediction changed for {row['id']}, {field}")


def verify(data_dir: Path, reference: Path) -> None:
    metrics = json.loads((reference / "metrics.json").read_text(encoding="utf-8"))
    issues_path = data_dir / "test-issues.jsonl"
    gold_path = data_dir / "test-gold.jsonl"
    for path, key in ((issues_path, "input_sha256"), (gold_path, "gold_sha256")):
        if hashlib.sha256(path.read_bytes()).hexdigest() != metrics["sources"][key]:
            raise ValueError(f"{path.name} does not match the original evaluation split")

    records = read_jsonl(issues_path)
    gold = read_jsonl(gold_path)
    validate_inputs(records, gold)
    for mode in ("headings", "prompt", "adaptive"):
        saved = read_jsonl(reference / f"{mode}-offsets.jsonl")
        restore_predictions(mode, records, saved)
        report = measure(saved, gold, records)
        expected = metrics["modes"][mode]
        for key, value in report.items():
            if expected[key] != value:
                raise ValueError(f"{mode}: archived {key} does not match the recomputed result")
        scores = report["field_metrics"]
        f1 = [scores[name]["character_overlap"]["f1"] for name in FIELDS]
        print(f"{mode}: {len(records)} records, {report['emitted_spans']} spans, F1 = {f1}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--reference-dir", type=Path, default=REFERENCE)
    args = parser.parse_args()
    verify(args.data_dir, args.reference_dir)


if __name__ == "__main__":
    main()
