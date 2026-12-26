"""Replay the recall diagnostic. Label-free decisions precede all overlap accounting."""

from __future__ import annotations

import argparse
import gzip
import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from rank_data import SEED, digest
from rank_metrics import Report, read_reports, resample
from rank_study import write_json
from recall_probe import BASE, EXTRA, HEADS, STEPS_DIR, evidence_files, selections
from step_data import PROJECTS
from step_metrics import disjoint, interval
from step_study import validate

from xgrammar_issue.ranking.model import Head
from xgrammar_issue.ranking.signals import Signal
from xgrammar_issue.step_policy import STEPS
from xgrammar_issue.steps.context import make_context
from xgrammar_issue.steps.decision import STEP, Policy


@dataclass
class Observation:
    project: str
    gold: int
    counts: dict[str, tuple[int, int]]
    blocked: bool
    segments: int
    multi: bool
    structured: bool
    contributions: np.ndarray


def inspect_one(
    report: Report, row: dict, policy: Policy, cuts: np.ndarray, group: str
) -> Observation:
    if report.item["id"] != row["id"] or row["offsets"] != [[s.start, s.end] for s in report.parts]:
        raise ValueError("mismatched trace or candidate boundaries")
    scores = np.column_stack([row["scores"][name] for name in HEADS])
    context = make_context(scores, report.signals, neighbors=True)
    decision = policy.score(context)
    masks = selections(scores, decision, policy, cuts, development=group == "dev")
    if group not in ("dev", *EXTRA):
        del masks["rescue"]
    # Each term is an exact contribution to the linear gate's logit, not a causal effect.
    gate = policy.gate
    (weights,) = gate.coefficients
    terms = (context.report - gate.center) / gate.scale * weights[:, 0]
    if len(terms) != 33 or not np.isclose(terms.sum() + gate.intercepts[0][0], decision.document):
        raise ValueError("unexpected feature order or nonlinear gate")
    factors = np.array([terms[:1].sum(), terms[1:11].sum(), terms[11:17].sum(), terms[17:].sum()])
    widths = np.array([len(s.text) for s in report.parts])
    counts = {
        key: (int(report.matched[mask, STEP].sum()), int(widths[mask].sum()))
        for key, mask in masks.items()
    }
    structured = bool(report.signals[:, [Signal.SECTION, Signal.LIST]].any())
    return Observation(
        group,
        int(report.mask[:, STEP].sum()),
        counts,
        decision.document < policy.report_cut,
        len(widths),
        len(disjoint(report.gold[STEPS])) >= 2,
        structured,
        factors,
    )


def measure(rows: list[Observation], name: str) -> dict:
    gold = sum(r.gold for r in rows)
    hits = sum(r.counts[name][0] for r in rows)
    quoted = sum(r.counts[name][1] for r in rows)
    return {
        "matched": hits,
        "quoted": quoted,
        "gold": gold,
        "precision": hits / quoted if quoted else None,
        "recall": hits / gold if gold else None,
        "f1": 2 * hits / (quoted + gold) if quoted + gold else None,
        "false_alarms": sum(not r.gold and r.counts[name][1] > 0 for r in rows),
        "reports_hit": sum(r.counts[name][0] > 0 for r in rows),
    }


def breakdown(rows: list[Observation]) -> dict:
    # Condition on reports where at least one genuine span is available before the veto.
    eligible = [r for r in rows if r.counts["ungated"][0]]
    blocked = [r for r in eligible if r.blocked]
    return {
        "positive": sum(r.gold > 0 for r in rows),
        "eligible": len(eligible),
        "blocked": len(blocked),
        "gold_characters": sum(r.gold for r in rows),
        "matches": {k: sum(r.counts[k][0] for r in rows) for k in ("prior", "ungated", "current")},
        "mean_veto_terms": np.mean([r.contributions for r in blocked], axis=0).round(6).tolist()
        if blocked
        else None,
        "lost_characters": sum(r.counts["ungated"][0] for r in blocked),
        "mean_gate_terms": np.mean([r.contributions for r in eligible], axis=0).round(6).tolist()
        if eligible
        else None,
    }


def summarize(rows: list[Observation]) -> dict:
    if not rows:
        raise ValueError("empty comparison")
    positive = [r for r in rows if r.gold]
    strata = {
        "all": positive,
        "single": [r for r in positive if not r.multi],
        "multiple": [r for r in positive if r.multi],
        "short": [r for r in positive if r.segments <= 5],
        "longer": [r for r in positive if r.segments > 5],
        "section_or_list": [r for r in positive if r.structured],
        "neither": [r for r in positive if not r.structured],
        "single_plain": [r for r in positive if not r.multi and not r.structured],
        "single_structured": [r for r in positive if not r.multi and r.structured],
        "multiple_plain": [r for r in positive if r.multi and not r.structured],
        "multiple_structured": [r for r in positive if r.multi and r.structured],
    }
    return {
        "n": len(rows),
        "negative": len(rows) - len(positive),
        "methods": {name: measure(rows, name) for name in rows[0].counts},
        "strata": {key: breakdown(items) for key, items in strata.items()},
    }


def paired(groups: list[list[Observation]], left: str, right: str, *, projects: bool) -> dict:
    if projects:
        rng = np.random.default_rng(SEED)
        n = len(groups)
        weights = rng.multinomial(n, np.full(n, 1 / n), size=2000)
    else:
        weights = resample([len(g) for g in groups])
    rows = [row for group in groups for row in group]
    boundaries = np.cumsum([len(g) for g in groups])[:-1]

    def ratios(name: str) -> np.ndarray:
        values = np.array([(*row.counts[name], row.gold) for row in rows])
        if projects:
            values = np.stack([block.sum(axis=0) for block in np.split(values, boundaries)])
        totals = np.vstack([values.sum(axis=0), weights @ values])
        with np.errstate(divide="ignore", invalid="ignore"):
            return totals[:, 0:1] / totals[:, 1:]

    delta = ratios(left) - ratios(right)
    return {"precision": interval(delta[:, 0]), "recall": interval(delta[:, 1])}


def verify_historical(result: dict, previous: dict) -> None:
    for key, base in (
        ("prior", "qwen24_structure"),
        ("ungated", "no_gate"),
        ("current", "context"),
    ):
        original = previous["methods"][base]
        field = original["fields"][STEPS]
        data = result["methods"][key]
        if (data["matched"], data["quoted"], data["gold"], data["false_alarms"]) != (
            field["matched"],
            field["predicted"],
            field["gold"],
            original["fp"],
        ):
            raise ValueError(f"historical score mismatch for {base}")


def audit(work: Path, folder: Path) -> dict:
    validate(work / "split", STEPS_DIR)
    if json.loads((folder / "freeze.json").read_text()) != evidence_files():
        raise ValueError("changed diagnostic inputs")
    if digest(work / "reserve/manifest.json") != digest(folder / "manifest.json"):
        raise ValueError("reserve split mismatch")
    if digest(work / "fresh/manifest.json") != digest(STEPS_DIR / "manifest.json"):
        raise ValueError("transfer split mismatch")
    policy = Policy.from_record(
        json.loads((STEPS_DIR / "parameters.json").read_text())["methods"]["qwen"]["policy"]
    )
    cuts = np.array([Head.load(BASE / f"{name}.npz").thresholds[STEP] for name in HEADS])
    archived = json.loads((STEPS_DIR / "results.json").read_text())
    traces = {}

    def collect(name: str, split: str, archive: Path) -> list[Observation]:
        reports = read_reports(work / split, name)
        source = archive / f"{name}.json.gz"
        traces[name] = digest(source)
        if name in PROJECTS and traces[name] != archived["archives"][name]:
            raise ValueError("changed transfer trace")
        with gzip.open(source, "rt", encoding="utf-8") as file:
            rows = json.load(file)
        return [inspect_one(r, t, policy, cuts, name) for r, t in zip(reports, rows, strict=True)]

    dev = collect("dev", "split", folder)
    docker = collect("docker", "split", BASE)
    transfer = [collect(k, "fresh", STEPS_DIR) for k in PROJECTS]
    reserve = [collect(k, "reserve", folder) for k in EXTRA]
    result = {
        "dev": summarize(dev),
        "docker": summarize(docker),
        "fresh": summarize([row for group in transfer for row in group]),
        "reserve": summarize([row for group in reserve for row in group]),
        "projects": {g[0].project: summarize(g) for g in reserve},
        "project_bootstrap": paired(transfer, "current", "prior", projects=True),
        "rescue_bootstrap": paired(reserve, "rescue", "current", projects=False),
        "trace_sha256": traces,
    }
    for name in ("docker", "fresh"):
        verify_historical(result[name], archived[name])
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    result = audit(args.work, args.folder)
    path = args.folder / "diagnosis.json"
    if args.verify:
        if result != json.loads(path.read_text()):
            raise ValueError("diagnostic mismatch")
    else:
        write_json(path, result)
    print("verified" if args.verify else "wrote", path)


if __name__ == "__main__":
    main()
