"""Replay source offsets and paired comparisons from compact, text-free predictions."""

from __future__ import annotations

import gzip
import json
from collections import Counter
from pathlib import Path

import numpy as np
from rank_data import TEST
from rank_metrics import LIGHT, Report, comparisons, evaluate, read_reports, rules
from verify_local import restore

from xgrammar_issue.evidence import FIELDS
from xgrammar_issue.ranking.model import Head, select
from xgrammar_issue.step_policy import STEPS


def replay_one(report: Report, trace: dict, cuts: dict) -> dict:
    if report.item["id"] != trace["id"]:
        raise ValueError("unexpected prediction ID")
    if [[p.start, p.end] for p in report.parts] != trace["offsets"]:
        raise ValueError(f"source interval mismatch for {trace['id']}")
    if trace["scores"].keys() != cuts.keys():
        raise ValueError("incomplete score archive")
    methods = rules(report)
    for name, values in trace["scores"].items():
        scores = np.array(values)
        methods[name] = (select(report.item, report.parts, scores, cuts[name]), scores[:, 2])
    if "original" in trace:
        row = trace["original"]
        restore([row], [report.item], headings=False)
        mask = np.zeros(len(report.mask), dtype=bool)
        for span in row[STEPS]:
            mask[span["start"] : span["end"]] = True
        methods["original"] = (
            row,
            np.array([float(mask[p.start : p.end].any()) for p in report.parts]),
        )
    return methods


def aggregate(reports: list[Report], methods: list[dict], winner: str, groups: list[int]) -> dict:
    evaluations = {name: evaluate(reports, [row[name] for row in methods]) for name in methods[0]}
    return {
        "methods": {name: row.summary for name, row in evaluations.items()},
        "comparisons": comparisons(evaluations, winner, groups),
    }


def latency(traces: list[dict]) -> dict:
    measurements = {}
    for name in traces[0]["elapsed_ns"]:
        samples = np.array([row["elapsed_ns"][name] for row in traces]) / 1e6
        measurements[name] = {
            "median_ms": float(np.median(samples)),
            "p95_ms": float(np.quantile(samples, 0.95)),
            "total_s": float(samples.sum() / 1000),
        }
    return measurements


def load_cuts(folder: Path, fit: dict) -> dict:
    thresholds = {name: np.array(fit["light"][name]["thresholds"]) for name in LIGHT}
    for name in fit["heads"]:
        thresholds[name] = Head.load(folder / f"{name}.npz").thresholds
    return thresholds


def group_rows(split: Path, folder: Path, project: str, cuts: dict) -> tuple[list, list, list]:
    reports = read_reports(split, project)
    with gzip.open(folder / f"{project}.json.gz", "rt", encoding="utf-8") as source:
        rows = json.load(source)
    if any(("original" in t) != (project == "docker") for t in rows):
        raise ValueError("generation control must cover exactly Docker")
    outputs = [replay_one(r, t, cuts) for r, t in zip(reports, rows, strict=True)]
    return reports, outputs, rows


def gates(main: dict, cross: dict, winner: str) -> dict:
    system = main["methods"][winner]
    steps = system["fields"][STEPS]
    rules = main["comparisons"]["rules"]
    learned = main["comparisons"]["light"]
    transfer = cross["comparisons"]["light"]
    generated = main["methods"]["original"]["fields"]

    def passes(check: dict, margin: float) -> bool:
        return check["delta"] is not None and check["delta"] >= margin and check["ci"][0] > 0

    quality = (
        steps["f1"] is not None
        and steps["f1"] >= 0.4
        and (steps["precision"] or 0) >= 0.35
        and (steps["recall"] or 0) >= 0.6
        and system["negative"] > 0
        and 5 * system["fp"] <= system["negative"]
        and not system["review"]
    )
    beats_rules = quality and all(passes(row, 0.05) for row in rules.values())
    beats_light = all(
        row["delta"] is not None and row["delta"] > 0
        for group in (learned, transfer)
        for row in group.values()
    ) and any(passes(row, 0.03) for row in learned.values())
    field_floor = all(
        system["fields"][f]["f1"] is not None
        and generated[f]["f1"] is not None
        and system["fields"][f]["f1"] >= generated[f]["f1"] - 0.02
        for f in FIELDS
    )
    return {
        "quality": quality,
        "beats_rules": beats_rules,
        "added_llm_value": beats_rules and beats_light,
        "three_field_floor": field_floor,
    }


def summarize(split: Path, folder: Path) -> dict:
    fit = json.loads((folder / "development.json").read_text())
    winner = fit["selected"]
    cuts = load_cuts(folder, fit)
    metrics = {}
    pooled = []
    for name in TEST:
        reports, outputs, traces = group_rows(split, folder, name, cuts)
        group = aggregate(reports, outputs, winner, [len(reports)])
        group["latency"] = latency(traces)
        group["candidates"] = sum(len(r.parts) for r in reports)
        group["errors"] = dict(
            Counter(
                error["code"] for t in traces for error in t.get("original", {}).get("errors", [])
            )
        )
        indices = [i for i, row in enumerate(outputs) if not row["section_only"][0][STEPS]]
        if indices:
            group["without_section"] = aggregate(
                [reports[i] for i in indices], [outputs[i] for i in indices], winner, [len(indices)]
            )
        metrics[name] = group
        if name != "docker":
            pooled.append((reports, outputs))
    metrics["transfer"] = aggregate(
        [r for reports, _ in pooled for r in reports],
        [row for _, rows in pooled for row in rows],
        winner,
        [len(reports) for reports, _ in pooled],
    )
    return {
        "winner": winner,
        "gates": gates(metrics["docker"], metrics["transfer"], winner),
        "groups": metrics,
    }
