"""Partition excess step characters by source block, without rerunning the model."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

from evaluate_issues import extract_headings, first_block, read_jsonl
from issue_metrics import Counts, measure
from verify_local import LOCAL, load_samples, verify_development

STEPS = "reproduction_steps"


def decompose(prediction: dict, target: dict) -> dict:
    """An overlapping character belongs to a relevant block if any such block covers it."""
    expected = {i for start, end in target[STEPS] for i in range(start, end)}
    relevant: set[int] = set()
    unrelated: set[int] = set()
    for span in prediction[STEPS]:
        positions = range(span["start"], span["end"])
        if expected.isdisjoint(positions):
            unrelated.update(positions)
        else:
            relevant.update(positions)
    matched = len(relevant & expected)
    return {
        "id": target["id"],
        "errors": sorted({error["code"] for error in prediction["errors"]}),
        "matched": matched,
        "missed": len(expected) - matched,
        "inside_block": len(relevant) - matched,
        "unrelated_block": len(unrelated - relevant),
    }


def diagnose(predictions: list[dict], gold: list[dict], records: list[dict]) -> dict:
    metrics = measure(predictions, gold, records)
    if metrics["source_match_spans"] != metrics["emitted_spans"]:
        raise ValueError("invalid source quote in predictions")
    rows = [decompose(p, g) for p, g in zip(predictions, gold, strict=True)]
    failures = Counter(code for row in rows for code in row["errors"])
    counts = ("missed", "inside_block", "unrelated_block")
    affected = sum(bool(r["errors"]) or any(r[k] for k in counts) for r in rows)
    totals = {key: sum(row[key] for row in rows) for key in (*counts, "matched")}
    retained = totals["matched"] + totals["inside_block"]
    scores = metrics["field_metrics"][STEPS]["character_overlap"]
    if retained + totals["unrelated_block"] != scores["predicted"]:
        raise ValueError("step partition does not cover the prediction union")
    filtered = Counts(totals["matched"], retained, scores["gold"])
    return {
        "records": len(rows),
        "affected": affected,
        "errors_by_report": dict(failures),
        "reports_with": {key: sum(row[key] > 0 for row in rows) for key in counts},
        "wholly_missed": sum(r["missed"] > 0 and not r["matched"] for r in rows),
        "characters": totals,
        "steps": scores,
        "if_unrelated_removed": filtered.scores(),
        "by_report": rows,
    }


def development(folder: Path, name: str) -> dict:
    report = json.loads((LOCAL / "development.json").read_text(encoding="utf-8"))[name]
    offsets = load_samples("development-offsets.json.gz")[name]
    verify_development(folder, report, offsets)
    records = read_jsonl(folder / "development-issues.jsonl")
    gold = read_jsonl(folder / "development-gold.jsonl")
    predictions = {
        "original": offsets["original"],
        "plain": offsets["plain"],
        "first_block": [first_block(row) for row in records],
        "headings": extract_headings(records),
    }
    return {mode: diagnose(rows, gold, records) for mode, rows in predictions.items()}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--previous", required=True, type=Path)
    parser.add_argument("--frozen", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    results = {
        "previous": development(args.previous, "single"),
        "extra": development(args.frozen, "extra"),
    }
    with args.output.open("x", encoding="utf-8") as out:
        json.dump(results, out, indent=2)
        out.write("\n")


if __name__ == "__main__":
    main()
