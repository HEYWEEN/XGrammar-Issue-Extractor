"""Report-level paired uncertainty and coverage of separate step annotations."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from rank_metrics import LIGHT, RULES, Evaluation, Report, ratios, resample

from xgrammar_issue.step_policy import STEPS

OLD = "qwen24_structure"
NEW = "context"
LEARNED = (*LIGHT, "context_structure", "context_tfidf")
METHODS = (*RULES, *LEARNED, OLD, NEW, "no_gate", "local")


def disjoint(ranges: list[list[int]]) -> list[tuple[int, int]]:
    """A paragraph label and nested sentence labels must not count as separate steps."""
    merged = []
    for start, end in sorted(ranges):
        if merged and start < merged[-1][1]:
            left, right = merged.pop()
            merged.append((left, max(end, right)))
        else:
            merged.append((start, end))
    return merged


def multiple(reports: list[Report], predictions: list[dict]) -> dict:
    documents = total = hits = complete = 0
    for report, row in zip(reports, predictions, strict=True):
        spans = disjoint(report.gold[STEPS])
        if len(spans) < 2:
            continue
        mask = np.zeros(len(report.mask), dtype=bool)
        for part in row[STEPS]:
            mask[part["start"] : part["end"]] = True
        recovered = sum(2 * int(mask[start:end].sum()) >= end - start for start, end in spans)
        documents += 1
        total += len(spans)
        hits += recovered
        complete += int(recovered == len(spans))
    return {
        "documents": documents,
        "complete": complete,
        "intervals": total,
        "hits": hits,
        "rate": hits / total if total else None,
    }


def interval(values: np.ndarray) -> dict:
    valid = values[1:][np.isfinite(values[1:])]
    return {
        "delta": float(values[0]) if np.isfinite(values[0]) else None,
        "ci": np.quantile(valid, [0.025, 0.975]).tolist() if len(valid) else None,
        "valid": len(valid),
    }


def paired(evaluations: dict[str, Evaluation], groups: list[int]) -> dict:
    """Resample reports within projects. Maximize over controls inside each draw."""
    weights = resample(groups)
    scores = {}
    for name, row in evaluations.items():
        if name not in (*RULES, *LEARNED, OLD, NEW):
            continue
        counts = row.counts.astype(float)
        total = np.vstack((counts.sum(axis=0), weights @ counts))
        with np.errstate(invalid="ignore", divide="ignore"):
            scores[name] = np.column_stack(
                (ratios(total), total[:, 0] / total[:, 1], total[:, 0] / total[:, 2])
            )
    result = {}
    for group, others in (("rules", RULES), ("light", LEARNED), ("prior", (OLD,))):
        controls = np.stack([scores[k] for k in others])
        delta = scores[NEW] - controls.max(axis=0)
        metrics = (
            ("f1", "coverage300", "precision", "recall")
            if group == "prior"
            else ("f1", "coverage300")
        )
        result[group] = {}
        for j, key in enumerate(metrics):
            block = interval(delta[:, j])
            if block["delta"] is not None:
                block["vs"] = others[int(np.argmax(controls[:, 0, j]))]
            result[group][key] = block
    return result


def at_least(value: float | None, limit: float) -> bool:
    return value is not None and value >= limit


def supported(metric: dict, margin: float) -> bool:
    return bool(at_least(metric["delta"], margin) and metric["ci"] and metric["ci"][0] > 0)


def gates(group: dict) -> dict:
    system = group["methods"][NEW]
    prior = group["methods"][OLD]
    step = system["fields"][STEPS]
    base = prior["fields"][STEPS]
    old = prior["multiple"]
    new = system["multiple"]
    quality = (
        at_least(step["f1"], 0.4)
        and at_least(step["precision"], 0.35)
        and at_least(step["recall"], 0.6)
        and system["negative"] > 0
        and 5 * system["fp"] <= system["negative"]
        and not system["review"]
    )
    paired_scores = group["paired"]
    learned = paired_scores["light"].values()
    return {
        "quality": quality,
        "preserves_precision": base["precision"] is not None
        and at_least(step["precision"], base["precision"]),
        "multiple": bool(
            old["intervals"] and new["hits"] > old["hits"] and new["complete"] >= old["complete"]
        ),
        "rule_margins": all(supported(check, 0.05) for check in paired_scores["rules"].values()),
        "light_margins": all(row["delta"] is not None and row["delta"] > 0 for row in learned)
        and any(supported(row, 0.03) for row in learned),
    }


@dataclass
class Sample:
    reports: list[Report]
    outputs: list[dict]

    def without_section(self) -> Sample:
        indices = [i for i, row in enumerate(self.outputs) if not row["section_only"][0][STEPS]]
        return Sample([self.reports[i] for i in indices], [self.outputs[i] for i in indices])

    def gate_effect(self) -> dict:
        blocked = positives = prevented = lost = 0
        for report, row in zip(self.reports, self.outputs, strict=True):
            if row[NEW][0]["step_decision"] != "below_report_threshold":
                continue
            blocked += 1
            positive = bool(report.gold[STEPS])
            positives += int(positive)
            proposed = row["no_gate"][0][STEPS]
            prevented += int(not positive and bool(proposed))
            lost += int(any(report.mask[p["start"] : p["end"], 2].any() for p in proposed))
        return {
            "blocked": blocked,
            "blocked_positives": positives,
            "prevented_false_alarms": prevented,
            "lost_positive_hits": lost,
        }
