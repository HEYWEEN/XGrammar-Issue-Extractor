"""Corpus-level presence and character overlap for Issue evidence."""

from __future__ import annotations

import statistics
from dataclasses import dataclass

from xgrammar_issue.evidence import FIELDS


@dataclass
class Counts:
    matched: int = 0
    predicted: int = 0
    gold: int = 0

    def add(self, *, matched: int, predicted: int, gold: int) -> None:
        self.matched += matched
        self.predicted += predicted
        self.gold += gold

    def scores(self) -> dict[str, int | float | None]:
        total = self.predicted + self.gold
        return {
            "matched": self.matched,
            "predicted": self.predicted,
            "gold": self.gold,
            "precision": self.matched / self.predicted if self.predicted else None,
            "recall": self.matched / self.gold if self.gold else None,
            "f1": 2 * self.matched / total if total else None,
        }


def validate_inputs(records: list[dict], gold: list[dict]) -> None:
    if not records or len(records) != len(gold):
        raise ValueError("provide equally sized, nonempty input and gold files")
    seen = set()
    for row, (item, target) in enumerate(zip(records, gold, strict=True), start=1):
        if not isinstance(item, dict) or not isinstance(item.get("body"), str):
            raise ValueError(f"invalid Issue body at row {row}")
        issue_id = item.get("id")
        if type(issue_id) is not int and not (isinstance(issue_id, str) and issue_id):
            raise ValueError(f"invalid Issue ID at row {row}")
        if issue_id in seen:
            raise ValueError(f"duplicate Issue ID at row {row}: {issue_id}")
        seen.add(issue_id)
        if not isinstance(target, dict) or target.get("id") != issue_id:
            raise ValueError(f"gold ID mismatch at row {row}")


def _gold_offsets(target: dict, field: str, body_length: int) -> set[int]:
    offsets = set()
    for start, end in target[field]:
        if not 0 <= start < end <= body_length:
            raise ValueError(f"invalid gold span in {target['id']}: {field}")
        offsets.update(range(start, end))
    return offsets


def _prediction_offsets(spans: list[dict], body: str) -> tuple[set[int], int]:
    offsets = set()
    valid_spans = 0
    for span in spans:
        start, end = span["start"], span["end"]
        if 0 <= start < end <= len(body) and body[start:end] == span["text"]:
            valid_spans += 1
            offsets.update(range(start, end))
    return offsets, valid_spans


def measure(predictions: list[dict], gold: list[dict], records: list[dict]) -> dict:
    """Union overlapping spans per field and report before summing micro counts."""
    validate_inputs(records, gold)
    if [item["id"] for item in predictions] != [item["id"] for item in records]:
        raise ValueError("predictions and source records must have identical IDs and order")

    report = {
        "records": len(records),
        "valid_structure": 0,
        "review_records": 0,
        "emitted_spans": 0,
        "source_match_spans": 0,
        "invalid_references": 0,
    }
    characters = {field: Counts() for field in FIELDS}
    presence = {field: Counts() for field in FIELDS}
    for predicted, target, item in zip(predictions, gold, records, strict=True):
        codes = [error["code"] for error in predicted["errors"]]
        unknown_ids = codes.count("unknown_segment_id")
        # An unknown ID is structurally valid. Other errors do not establish validity.
        report["valid_structure"] += int(unknown_ids == len(codes))
        report["review_records"] += int(predicted["status"] == "needs_review")
        report["invalid_references"] += unknown_ids
        body = item["body"]
        for field in FIELDS:
            spans = predicted[field]
            observed, valid = _prediction_offsets(spans, body)
            expected = _gold_offsets(target, field, len(body))
            report["emitted_spans"] += len(spans)
            report["source_match_spans"] += valid
            presence[field].add(
                matched=int(bool(observed) and bool(expected)),
                predicted=int(bool(observed)),
                gold=int(bool(expected)),
            )
            characters[field].add(
                matched=len(observed & expected), predicted=len(observed), gold=len(expected)
            )

    metrics = {
        field: {
            "presence": presence[field].scores(),
            "character_overlap": characters[field].scores(),
        }
        for field in FIELDS
    }
    return {**report, "field_metrics": metrics}


def summarize(predictions: list, gold: list, records: list, diagnostics: list) -> dict:
    metrics = measure(predictions, gold, records)
    name = "reproduction_steps"
    negatives = [
        (p, item) for p, g, item in zip(predictions, gold, records, strict=True) if not g[name]
    ]
    metrics["steps_absent"] = len(negatives)
    metrics["steps_false_positives"] = sum(bool(p[name]) for p, _ in negatives)
    metrics["all_empty"] = sum(not any(p[f] for f in FIELDS) for p in predictions)
    scores = metrics["field_metrics"][name]["character_overlap"]
    negative_chars = sum(
        len(_prediction_offsets(p[name], item["body"])[0]) for p, item in negatives
    )
    metrics["steps_extra_chars_on_positives"] = (
        scores["predicted"] - scores["matched"] - negative_chars
    )
    if diagnostics:
        times = sorted(row["elapsed_ns"] for row in diagnostics)
        metrics.update(
            total_input_tokens=sum(
                call["input_tokens"] for row in diagnostics for call in row["calls"]
            ),
            total_output_tokens=sum(
                call["output_tokens"] for row in diagnostics for call in row["calls"]
            ),
            fallbacks=sum(bool(row["fallback"]) for row in diagnostics),
            median_ms=statistics.median(times) / 1e6,
            p95_ms=times[(95 * len(times) - 1) // 100] / 1e6,
            total_seconds=sum(times) / 1e9,
        )
    return metrics
