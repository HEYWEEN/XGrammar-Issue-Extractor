"""Rescore a compact study archive and bootstrap paired report-level differences."""

from __future__ import annotations

import argparse
import gzip
import json
import math
import random
from collections import Counter
from pathlib import Path

from evaluate_issues import read_jsonl
from issue_metrics import Counts, measure, summarize, validate_inputs
from study_archive import data_hashes, study_rows

from xgrammar_issue.step_policy import STEPS

BOOTSTRAP_SEED = 20261226
RESAMPLES = 2000


def report_counts(prediction: dict, target: dict, item: dict) -> Counts:
    scores = measure([prediction], [target], [item])["field_metrics"][STEPS]["character_overlap"]
    return Counts(scores["matched"], scores["predicted"], scores["gold"])


def micro_f1(counts: list[Counts], indices: list[int]) -> float | None:
    matched = 0
    total = 0
    for i in indices:
        row = counts[i]
        matched += row.matched
        total += row.predicted + row.gold
    return 2 * matched / total if total else None


def difference(before: list[Counts], after: list[Counts], indices: list[int]) -> float | None:
    left = micro_f1(before, indices)
    right = micro_f1(after, indices)
    return None if left is None or right is None else right - left


def paired_interval(before: list[Counts], after: list[Counts], records: list[dict]) -> dict:
    """Use the same sampled report IDs on both sides, and recompute micro F1."""
    if not records or len(before) != len(after) or len(records) != len(before):
        raise ValueError("expected nonempty paired reports")
    indices = list(range(len(records)))
    rng = random.Random(BOOTSTRAP_SEED)
    values = []
    for _ in range(RESAMPLES):
        sample = rng.choices(indices, k=len(indices))
        delta = difference(before, after, sample)
        if delta is not None:
            values.append(delta)
    values.sort()
    interval = None
    if values:
        interval = [values[math.ceil(q * len(values)) - 1] for q in (0.025, 0.975)]
    omitted = [
        (difference(before, after, indices[:i] + indices[i + 1 :]), records[i]["id"])
        for i in indices
    ]
    defined = [pair for pair in omitted if pair[0] is not None]
    return {
        "delta": difference(before, after, indices),
        "ci95": interval,
        "defined_resamples": len(values),
        "lowest_leave_one_out": min(defined, key=lambda p: p[0], default=None),
        "highest_leave_one_out": max(defined, key=lambda p: p[0], default=None),
    }


def subgroup_scores(rows: list, gold: list, records: list) -> dict:
    ordered = sorted(range(len(records)), key=lambda i: len(records[i]["body"]))
    middle = len(ordered) // 2
    groups = {
        "complete": [i for i in ordered if rows[i]["status"] == "ok"],
        "shorter": ordered[:middle],
        "longer": ordered[middle:],
        "without_longest": ordered[:-1],
    }
    scores = {}
    for name, indices in groups.items():
        if not indices:
            scores[name] = {"records": 0, "field_metrics": None}
            continue
        subset = measure(
            [rows[i] for i in indices],
            [gold[i] for i in indices],
            [records[i] for i in indices],
        )
        scores[name] = {"records": len(indices), "field_metrics": subset["field_metrics"]}
    return scores


def summarize_method(rows: list, gold: list, records: list, details: list) -> dict:
    result = summarize(rows, gold, records, details)
    if result["source_match_spans"] != result["emitted_spans"]:
        raise ValueError("an emitted quote does not match its source")
    result["errors_by_report"] = dict(
        Counter(code for row in rows for code in {e["code"] for e in row["errors"]})
    )
    result["step_sources"] = dict(
        Counter(row["step_source"] for row in rows if "step_source" in row)
    )
    if details:
        result["fallback_reasons"] = dict(Counter(r["fallback"] for r in details if r["fallback"]))
        result["calls_without_eos"] = sum(
            not call["stopped"] for row in details for call in row["calls"]
        )
    result["subgroups"] = subgroup_scores(rows, gold, records)
    return result


def comparisons(counts: dict[str, list[Counts]], records: list[dict]) -> dict:
    pairs = [
        ("original", "section_first"),
        ("original", "refined"),
        ("section_first", "refined"),
        ("section_only", "refined"),
        ("first_block", "refined"),
        ("prompt", "original"),
        ("refined", "budget"),
    ]
    for draft in ("free", "presence", "evidence"):
        pairs.extend([("refined", draft), ("budget", draft)])
    return {
        f"{right}_minus_{left}": paired_interval(counts[left], counts[right], records)
        for left, right in pairs
        if left in counts and right in counts
    }


def score(archive: dict, inputs: Path, targets: Path) -> dict:
    hashes = data_hashes(inputs, targets)
    if any(archive[k] != v for k, v in hashes.items()):
        raise ValueError("archive and dataset hashes differ")
    records = read_jsonl(inputs)
    gold = read_jsonl(targets)
    validate_inputs(records, gold)
    metrics, counts = {}, {}
    for name, rows, details in study_rows(archive, records):
        metrics[name] = summarize_method(rows, gold, records, details)
        counts[name] = [
            report_counts(row, target, item)
            for row, target, item in zip(rows, gold, records, strict=True)
        ]
    return {
        **hashes,
        "device": archive["device"],
        "settings": archive["settings"],
        "records": len(records),
        "longest_id": max(records, key=lambda r: len(r["body"]))["id"],
        "modes": metrics,
        "bootstrap": {"seed": BOOTSTRAP_SEED, "resamples": RESAMPLES},
        "paired": comparisons(counts, records),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--gold", type=Path, required=True)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    with gzip.open(args.archive, "rt", encoding="utf-8") as source:
        report = score(json.load(source), args.input, args.gold)
    with args.output.open("x", encoding="utf-8") as output:
        json.dump(report, output, indent=2, sort_keys=True, allow_nan=False)
        output.write("\n")


if __name__ == "__main__":
    main()
