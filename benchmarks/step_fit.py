"""Train report and span decisions. This command only reads training and development data."""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from rank_data import SEED, digest
from rank_fit import lengths, targets
from rank_metrics import LIGHT, Report, read_reports
from sklearn.linear_model import LogisticRegression
from sklearn.neural_network import MLPClassifier
from sklearn.preprocessing import StandardScaler
from step_folds import BASE, HEADS, project_folds

from xgrammar_issue.step_policy import STEPS
from xgrammar_issue.steps.context import Context, make_context
from xgrammar_issue.steps.decision import STEP, Classifier, Decision, Policy

METHODS = ("qwen", *LIGHT)


def train_binary(
    features: np.ndarray, labels: np.ndarray, weights: np.ndarray, *, nonlinear: bool
) -> Classifier:
    standardizer = StandardScaler()
    x = standardizer.fit_transform(features)
    if nonlinear:
        model = MLPClassifier(
            hidden_layer_sizes=(16,),
            activation="tanh",
            alpha=0.6,
            batch_size=256,
            max_iter=300,
            random_state=SEED,
        )
        model.fit(x, labels, sample_weight=weights)
        coefficients, intercepts = tuple(model.coefs_), tuple(model.intercepts_)
    else:
        model = LogisticRegression(alpha=12.0, max_iter=400, solver="lbfgs")
        model.fit(x, labels, sample_weight=weights)
        coefficients, intercepts = (model.coef_.T,), (model.intercept_,)
    classifier = Classifier(standardizer.mean_, standardizer.scale_, coefficients, intercepts)
    probabilities = 1 / (1 + np.exp(-np.clip(classifier.logits(features), -50, 50)))
    np.testing.assert_allclose(probabilities, model.predict_proba(x)[:, 1], atol=1e-10)
    return classifier


def contexts(data: dict, reports: list[Report], method: str, neighbors: bool) -> list[Context]:
    scores = np.column_stack([data[key] for key in HEADS]) if method == "qwen" else data[method]
    ends = np.cumsum([len(r.parts) for r in reports])
    pieces = np.split(scores, ends[:-1])
    return [
        make_context(s, r.signals, neighbors=neighbors)
        for s, r in zip(pieces, reports, strict=True)
    ]


@dataclass(frozen=True)
class Choice:
    precision: float
    recall: float
    f1: float
    fp: int
    negatives: int
    report_cut: float
    span_cut: float

    def priority(self, floor: float) -> tuple[int, float]:
        safe = self.precision >= floor and self.fp * 5 <= self.negatives
        if safe and self.recall >= 0.6:
            return (3 if 20 * self.fp <= 3 * self.negatives else 2, self.f1)
        return (int(safe), self.f1)


def best_span_cut(
    scores: np.ndarray,
    matched: np.ndarray,
    widths: np.ndarray,
    owners: np.ndarray,
    gold: np.ndarray,
    report_cut: float,
    floor: float,
) -> Choice:
    # Inputs are sorted by descending span score. Only the first hit in each
    # negative report is a false alarm. A tied score must be accepted as a unit.
    _, first = np.unique(owners, return_index=True)
    alarm = np.zeros(len(scores), dtype=int)
    alarm[first] = gold[owners[first]] == 0
    fp = alarm.cumsum()
    negatives = int((gold == 0).sum())
    tp = matched.cumsum()
    size = widths.cumsum()
    precision = tp / size
    recall = tp / gold.sum()
    f1 = 2 * tp / (size + gold.sum())
    safe = (precision >= floor) & (5 * fp <= negatives)
    feasible = safe & (recall >= 0.6)
    tier = safe.astype(int) + feasible + (feasible & (20 * fp <= 3 * negatives))
    allowed = np.r_[np.diff(scores) != 0, True]
    index = int(np.argmax(np.where(allowed, 2 * tier + f1, -1)))
    low = scores[index]
    below = scores[index + 1] if index + 1 < len(scores) else low - 1
    return Choice(
        float(precision[index]),
        float(recall[index]),
        float(f1[index]),
        int(fp[index]),
        negatives,
        report_cut,
        float((low + below) / 2),
    )


def tune(dev: list[Report], decisions: list[Decision], floor: float) -> Choice:
    doc = np.array([d.document for d in decisions])
    scores = np.concatenate([d.scores for d in decisions])
    gold = np.array([r.mask[:, STEP].sum() for r in dev])
    if not gold.any() or not (gold == 0).any():
        raise ValueError("development requires positive and negative reports")
    matched = np.vstack([r.matched for r in dev])[:, STEP]
    owners = np.repeat(np.arange(len(dev)), [len(r.parts) for r in dev])
    widths = lengths(dev)
    order = np.argsort(-scores, kind="stable")
    values = np.unique(doc)
    cuts = np.r_[values[0] - 1, (values[:-1] + values[1:]) / 2]
    options = []
    for cut in cuts:
        kept = order[doc[owners[order]] >= cut]
        options.append(
            best_span_cut(
                scores[kept], matched[kept], widths[kept], owners[kept], gold, float(cut), floor
            )
        )
    return max(options, key=lambda choice: choice.priority(floor))


def fit_selector(
    train: list[Report],
    records: list[Context],
    dev: list[Report],
    validation: list[Context],
    gate: Classifier,
    floor: float,
    *,
    nonlinear: bool,
) -> tuple[Policy, Choice]:
    x = np.vstack([c.spans for c in records])
    weights = np.sqrt(lengths(train))
    selector = train_binary(
        x, targets(train)[:, STEP], weights / weights.mean(), nonlinear=nonlinear
    )
    decisions = [
        Decision(float(gate.logits(c.report)), selector.logits(c.spans)) for c in validation
    ]
    best = tune(dev, decisions, floor)
    return Policy(gate, selector, best.report_cut, best.span_cut), best


def develop(
    train: list[Report], dev: list[Report], data: dict, validation: dict, method: str, floor: float
) -> dict:
    records = contexts(data, train, method, True)
    held = contexts(validation, dev, method, True)
    gate = train_binary(
        np.vstack([c.report for c in records]),
        np.array([bool(r.gold[STEPS]) for r in train]),
        np.ones(len(train)),
        nonlinear=False,
    )
    trials = {}
    for name in ("linear", "hidden"):
        trials[name] = fit_selector(
            train, records, dev, held, gate, floor, nonlinear=name == "hidden"
        )
        if trials[name][1].priority(floor)[0] >= 2:
            break
    winner = max(trials, key=lambda name: trials[name][1].priority(floor))
    local, _ = fit_selector(
        train,
        contexts(data, train, method, False),
        dev,
        contexts(validation, dev, method, False),
        gate,
        floor,
        nonlinear=winner == "hidden",
    )
    return {
        "floor": floor,
        "selected": winner,
        "trials": {k: vars(v[1]) for k, v in trials.items()},
        "policy": trials[winner][0].record(),
        "local": local.record(),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("split", type=Path)
    parser.add_argument("oof", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    train, dev = (read_reports(args.split, name) for name in ("train", "dev"))
    source = json.loads((BASE / "development.json").read_text())
    results = {"base": digest(BASE / "development.json"), "methods": {}}
    with np.load(args.oof / "train.npz") as data, np.load(args.oof / "dev.npz") as validation:
        np.testing.assert_array_equal(data["folds"], project_folds(train))
        for method in METHODS:
            base = HEADS[-1] if method == "qwen" else method
            floor = source["methods"][base]["fields"][STEPS]["precision"]
            report = develop(train, dev, data, validation, method, floor)
            results["methods"][method] = report
            print(method, report["selected"], report["trials"], flush=True)
    with args.output.open("x", encoding="utf-8") as out:
        json.dump(results, out, allow_nan=False, indent=2)
        out.write("\n")


if __name__ == "__main__":
    main()
