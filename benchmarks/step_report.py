"""Reconstruct decisions from frozen base margins and rescore without Qwen."""

from __future__ import annotations

import gzip
import json
from pathlib import Path

import numpy as np
from rank_metrics import Report, evaluate, read_reports
from rank_report import load_cuts, replay_one
from step_data import PROJECTS
from step_folds import BASE, HEADS
from step_metrics import METHODS, NEW, OLD, Sample, gates, multiple, paired

from xgrammar_issue.evidence import FIELDS
from xgrammar_issue.steps.context import make_context
from xgrammar_issue.steps.decision import Policy, resolve


class Replay:
    def __init__(self, parameters: Path):
        base = json.loads((BASE / "development.json").read_text())
        self.cuts = load_cuts(BASE, base)
        fit = json.loads(parameters.read_text())["methods"]
        self.policies = {k: Policy.from_record(v["policy"]) for k, v in fit.items()}
        self.local = Policy.from_record(fit["qwen"]["local"])

    def process(self, report: Report, trace: dict) -> dict:
        outputs = replay_one(report, trace, self.cuts)
        for name, policy in self.policies.items():
            key = OLD if name == "qwen" else name
            base = np.asarray(trace["scores"][key])
            scores = (
                np.column_stack([trace["scores"][k] for k in HEADS]) if name == "qwen" else base
            )
            context = make_context(scores, report.signals, neighbors=True)
            decision = policy.score(context)
            inputs = (report.item, report.parts, base, self.cuts[key])
            row = resolve(*inputs, policy, decision)
            output = NEW if name == "qwen" else f"context_{name}"
            outputs[output] = row, decision.scores
            if name == "qwen":
                off = resolve(*inputs, policy, decision, use_gate=False)
                outputs["no_gate"] = off, decision.scores
                local = self.local.score(make_context(scores, report.signals, neighbors=False))
                outputs["local"] = resolve(*inputs, self.local, local), local.scores
                if any(row[f] != outputs[OLD][0][f] for f in FIELDS[:2]):
                    raise ValueError("a non-step field changed")
        return outputs

    def sample(self, project: str, split: Path, archive: Path) -> Sample:
        reports = read_reports(split, project)
        with gzip.open(archive / f"{project}.json.gz", "rt", encoding="utf-8") as source:
            traces = json.load(source)
        outputs = [self.process(r, t) for r, t in zip(reports, traces, strict=True)]
        return Sample(reports, outputs)


def summarize(samples: list[Sample], *, bootstrap: bool) -> dict:
    reports = [r for sample in samples for r in sample.reports]
    outputs = [row for sample in samples for row in sample.outputs]
    names = (*METHODS, "original") if "original" in outputs[0] else METHODS
    evaluations = {}
    for key in names:
        rows = [row[key] for row in outputs]
        result = evaluate(reports, rows)
        result.summary["multiple"] = multiple(reports, [row for row, _ in rows])
        evaluations[key] = result
    table = {
        "methods": {k: v.summary for k, v in evaluations.items()},
        "gate_effect": Sample(reports, outputs).gate_effect(),
    }
    if bootstrap:
        table["paired"] = paired(evaluations, [len(s.reports) for s in samples if s.reports])
        table["gates"] = gates(table)
    return table


def comparison(samples: list[Sample]) -> dict:
    result = summarize(samples, bootstrap=True)
    subset = [sample.without_section() for sample in samples]
    if any(sample.reports for sample in subset):
        result["without_section"] = summarize(subset, bootstrap=True)
    return result


def report(previous: Path, split: Path, folder: Path) -> dict:
    replay = Replay(folder / "parameters.json")
    regression = comparison([replay.sample("docker", previous, BASE)])
    fresh = {k: replay.sample(k, split, folder) for k in PROJECTS}
    combined = comparison(list(fresh.values()))
    detail = {k: summarize([sample], bootstrap=False) for k, sample in fresh.items()}
    original = regression["methods"]["original"]["fields"]
    fields = regression["methods"][NEW]["fields"]
    floor = all(fields[k]["f1"] >= original[k]["f1"] - 0.02 for k in FIELDS)
    accepted = all(regression["gates"].values()) and all(combined["gates"].values()) and floor
    return {
        "accepted": accepted,
        "field_floor": floor,
        "docker": regression,
        "fresh": combined,
        "projects": detail,
    }
