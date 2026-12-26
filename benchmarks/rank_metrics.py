"""Compare fixed-threshold extraction with reading the same number of characters."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from evaluate_issues import extract_headings, first_block, read_jsonl
from issue_metrics import measure, validate_inputs
from rank_data import SEED, digest

from xgrammar_issue.evidence import FIELDS, Segment
from xgrammar_issue.ranking.candidates import candidates
from xgrammar_issue.ranking.model import select
from xgrammar_issue.ranking.signals import Signal, structure
from xgrammar_issue.step_policy import STEPS, section_prediction

BUDGETS = (150, 300, 600)
RULES = ("first_block", "headings", "section_only", "section_else_first", "actions")
LIGHT = ("structure", "tfidf")
DRAWS = 2000


@dataclass
class Report:
    item: dict
    gold: dict
    parts: list[Segment]
    signals: np.ndarray
    mask: np.ndarray
    matched: np.ndarray

    @classmethod
    def make(cls, item: dict, gold: dict) -> Report:
        body = item["body"]
        parts = candidates(body)
        mask = np.zeros((len(body), len(FIELDS)), dtype=bool)
        for j, field in enumerate(FIELDS):
            for start, end in gold[field]:
                if not 0 <= start < end <= len(body):
                    raise ValueError("invalid gold interval")
                mask[start:end, j] = True
        matched = np.array([mask[p.start : p.end].sum(axis=0) for p in parts])
        return cls(item, gold, parts, structure(body, parts), mask, matched)


def read_reports(directory: Path, name: str) -> list[Report]:
    info = json.loads((directory / "manifest.json").read_text())["splits"][name]
    for kind in ("issues", "gold"):
        if digest(directory / f"{name}-{kind}.jsonl") != info[f"{kind}_sha256"]:
            raise ValueError(f"{name}: changed {kind} bytes")
    items = read_jsonl(directory / f"{name}-issues.jsonl")
    gold = read_jsonl(directory / f"{name}-gold.jsonl")
    validate_inputs(items, gold)
    if [row["id"] for row in items] != info["ids"]:
        raise ValueError("manifest ID mismatch")
    return [Report.make(item, target) for item, target in zip(items, gold, strict=True)]


def action_scores(features: np.ndarray) -> np.ndarray:
    """Prioritize an explicit section, then lists and actions outside diagnostics."""
    signal = Signal
    step = (
        5 * features[:, signal.SECTION]
        + 2 * features[:, signal.LIST]
        + 3 * features[:, signal.ACTION]
        + 3 * features[:, signal.COMMAND]
        + 2 * features[:, signal.TRIGGER]
        - 3 * features[:, signal.LOG]
        - features[:, signal.EXPECT]
    )
    return np.column_stack((features[:, signal.OBSERVE], features[:, signal.EXPECT], step))


def rules(report: Report) -> dict[str, tuple[dict, np.ndarray]]:
    item = report.item
    section = section_prediction(item)
    first = first_block(item)
    raw = {
        "first_block": first,
        "headings": extract_headings([item])[0],
        "section_only": section,
        "section_else_first": section if section[STEPS] else first,
    }
    methods = {}
    for name, row in raw.items():
        hits = np.zeros(len(item["body"]), dtype=bool)
        for span in row[STEPS]:
            hits[span["start"] : span["end"]] = True
        scores = np.array([float(hits[p.start : p.end].any()) for p in report.parts])
        methods[name] = (row, scores)
    scores = action_scores(report.signals)
    row = select(item, report.parts, scores, np.array([1, 1, 2]))
    methods["actions"] = (row, np.where(scores[:, 2] >= 2, scores[:, 2], 0))
    return methods


def reading(report: Report, scores: np.ndarray, budget: int) -> int:
    hits = 0
    for idx in np.argsort(-scores, kind="stable"):
        part = report.parts[idx]
        count = min(budget, part.end - part.start)
        hits += int(report.mask[part.start : part.start + count, 2].sum())
        budget -= count
        if not budget:
            break
    return hits


@dataclass
class Evaluation:
    summary: dict
    # Per issue columns are hits, predicted, gold and reading hits at 300.
    counts: np.ndarray


def evaluate(reports: list[Report], outputs: list[tuple[dict, np.ndarray]]) -> Evaluation:
    predictions = [row for row, _ in outputs]
    base = measure(predictions, [r.gold for r in reports], [r.item for r in reports])
    if base["source_match_spans"] != base["emitted_spans"]:
        raise ValueError("unmatched source excerpt")
    negative = false_positive = empty = 0
    read = {budget: 0 for budget in BUDGETS}
    counts = []
    for report, (row, scores) in zip(reports, outputs, strict=True):
        mask = np.zeros(len(report.mask), dtype=bool)
        for span in row[STEPS]:
            mask[span["start"] : span["end"]] = True
        expected = report.mask[:, 2]
        if not expected.any():
            negative += 1
            false_positive += int(mask.any())
        empty += int(not mask.any() and row["status"] == "ok")
        coverage = {b: reading(report, scores, b) if row["status"] == "ok" else 0 for b in BUDGETS}
        for b in BUDGETS:
            read[b] += coverage[b]
        counts.append([np.sum(mask & expected), mask.sum(), expected.sum(), coverage[300]])
    matrix = np.array(counts, dtype=np.int64)
    fields = {f: base["field_metrics"][f]["character_overlap"] for f in FIELDS}
    actual = matrix[:, :3].sum(axis=0).tolist()
    if actual != [fields[STEPS][k] for k in ("matched", "predicted", "gold")]:
        raise ValueError("per-report counts disagree with the original scorer")
    summary = {
        "fields": fields,
        "reports": len(reports),
        "negative": negative,
        "fp": false_positive,
        "empty_steps": empty,
        "review": base["review_records"],
        "spans": base["emitted_spans"],
        "coverage": {str(b): read[b] / actual[2] if actual[2] else None for b in BUDGETS},
    }
    return Evaluation(summary, matrix)


def resample(groups: list[int]) -> np.ndarray:
    rng = np.random.default_rng(SEED)
    return np.column_stack(
        [rng.multinomial(count, np.full(count, 1 / count), size=DRAWS) for count in groups]
    )


def ratios(totals: np.ndarray) -> np.ndarray:
    matched, predicted, gold, hits = totals.T
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.column_stack((2 * matched / (predicted + gold), hits / gold))


def comparisons(results: dict[str, Evaluation], winner: str, groups: list[int]) -> dict:
    samples = resample(groups)
    scores = {
        name: ratios(np.vstack((row.counts.sum(axis=0), samples @ row.counts)))
        for name, row in results.items()
    }
    checks = {}
    for group, others in (("rules", RULES), ("light", LIGHT)):
        values = np.array([scores[name] for name in others])
        delta = scores[winner] - np.max(values, axis=0)
        checks[group] = {}
        for i, metric in enumerate(("f1", "coverage300")):
            valid = delta[1:, i][np.isfinite(delta[1:, i])]
            observed = delta[0, i]
            checks[group][metric] = {
                "vs": others[int(np.argmax(values[:, 0, i]))] if np.isfinite(observed) else None,
                "delta": float(observed) if np.isfinite(observed) else None,
                "ci": np.quantile(valid, [0.025, 0.975]).tolist() if len(valid) else None,
                "valid": len(valid),
            }
    return checks
