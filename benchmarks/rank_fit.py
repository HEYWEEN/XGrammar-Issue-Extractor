"""Fit report-disjoint linear baselines and frozen-Qwen heads on training data."""

from __future__ import annotations

import argparse
import hashlib
import json
import warnings
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from rank_data import SEED, digest
from rank_metrics import LIGHT, RULES, Report, evaluate, read_reports, rules
from scipy import sparse
from sklearn.exceptions import ConvergenceWarning
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression

from xgrammar_issue.evidence import FIELDS, Segment
from xgrammar_issue.ranking.encoder import LAYERS
from xgrammar_issue.ranking.model import Head, normalize, select
from xgrammar_issue.step_policy import STEPS


def lengths(reports: list[Report]) -> np.ndarray:
    return np.array([len(p.text) for r in reports for p in r.parts])


def targets(reports: list[Report]) -> np.ndarray:
    return 2 * np.vstack([r.matched for r in reports]) >= lengths(reports)[:, None]


def fit_linear(matrix, labels: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    weights = []
    intercept = []
    with warnings.catch_warnings():
        warnings.simplefilter("error", ConvergenceWarning)
        for column in labels.T:
            model = LogisticRegression(
                alpha=1.0, class_weight="balanced", max_iter=600, random_state=SEED, solver="lbfgs"
            )
            model.fit(matrix, column)
            weights.append(model.coef_[0])
            intercept.append(model.intercept_[0])
    return np.stack(weights), np.array(intercept)


def threshold(reports: list[Report], scores: np.ndarray, column: int) -> float:
    """Sweep distinct cut points, adding each false-positive report only once."""
    lengths_all = lengths(reports)
    gold = np.array([report.mask[:, column].sum() for report in reports])
    owners = np.repeat(np.arange(len(reports)), [len(r.parts) for r in reports])
    matched = np.vstack([r.matched for r in reports])[:, column]
    order = np.argsort(-scores, kind="stable")
    _, first = np.unique(owners[order], return_index=True)
    fp = np.zeros(len(scores), dtype=int)
    fp[first] = gold[owners[order[first]]] == 0
    tp = matched[order].cumsum()
    predicted = lengths_all[order].cumsum()
    eligible = np.r_[np.diff(scores[order]) != 0, True]
    total = int(gold.sum())
    if not total:
        raise ValueError("development lacks positive labels")
    if FIELDS[column] == STEPS:
        negatives = int((gold == 0).sum())
        if not negatives:
            raise ValueError("development lacks negative examples")
        eligible &= 5 * fp.cumsum() <= negatives
        feasible = eligible & (5 * tp >= 3 * total)
        if feasible.any():
            eligible = feasible
    if not eligible.any():
        return float(scores.max() + 1)
    idx = np.argmax(np.where(eligible, 2 * tp / (predicted + total), -1))
    low = scores[order[idx]]
    high = scores[order[idx + 1]] if idx + 1 < len(order) else low - 1
    return float((low + high) / 2)


def calibrate(reports: list[Report], scores: np.ndarray) -> tuple[np.ndarray, dict]:
    cuts = np.array([threshold(reports, column, i) for i, column in enumerate(scores.T)])
    boundaries = np.cumsum([len(r.parts) for r in reports])[:-1]
    rows = [
        (select(r.item, r.parts, values, cuts), values[:, 2])
        for r, values in zip(reports, np.split(scores, boundaries), strict=True)
    ]
    return cuts, evaluate(reports, rows).summary


def signals(reports: list[Report]) -> np.ndarray:
    return np.vstack([r.signals for r in reports])


def texts(reports: list[Report]) -> list[str]:
    return [p.text for r in reports for p in r.parts]


@dataclass
class Lightweight:
    vectorizers: list[TfidfVectorizer]
    weights: np.ndarray
    intercept: np.ndarray

    @classmethod
    def fit(cls, reports: list[Report], name: str) -> Lightweight:
        vectorizers = []
        if name == "tfidf":
            for analyzer, ngram in (("word", (1, 2)), ("char_wb", (3, 5))):
                vectorizer = TfidfVectorizer(
                    analyzer=analyzer,
                    ngram_range=ngram,
                    min_df=2,
                    max_features=30000,
                    sublinear_tf=True,
                )
                vectorizers.append(vectorizer.fit(texts(reports)))
        matrix = cls.design(vectorizers, texts(reports), signals(reports))
        return cls(vectorizers, *fit_linear(matrix, targets(reports)))

    @staticmethod
    def design(vectorizers: list[TfidfVectorizer], documents: list[str], features: np.ndarray):
        if not vectorizers:
            return features
        blocks = [2 * vectorizer.transform(documents) for vectorizer in vectorizers]
        return sparse.hstack([features, *blocks], format="csr")

    def score(self, reports: list[Report]) -> np.ndarray:
        matrix = self.design(self.vectorizers, texts(reports), signals(reports))
        return matrix @ self.weights.T + self.intercept

    def predict_parts(self, parts: list[Segment], features: np.ndarray) -> np.ndarray:
        matrix = self.design(self.vectorizers, [part.text for part in parts], features)
        return matrix @ self.weights.T + self.intercept

    def checksum(self) -> str:
        hasher = hashlib.sha256()
        for array in (self.weights, self.intercept):
            hasher.update(array.round(8).tobytes())
        for vectorizer in self.vectorizers:
            hasher.update(json.dumps(vectorizer.get_feature_names_out().tolist()).encode())
            hasher.update(vectorizer.idf_.round(8).tobytes())
        return hasher.hexdigest()


def priority(summary: dict) -> tuple[bool, float, float]:
    scores = summary["fields"][STEPS]
    feasible = scores["recall"] >= 0.60 and 5 * summary["fp"] <= summary["negative"]
    return feasible, scores["f1"], summary["coverage"]["300"]


def fit_heads(train: list[Report], dev: list[Report], training, validation, output: Path) -> dict:
    summaries = {}
    for layer in LAYERS:
        train_hidden = training[f"layer{layer}"]
        dev_hidden = validation[f"layer{layer}"]
        mean = train_hidden.mean(axis=0, dtype=float)
        scale = np.maximum(train_hidden.std(axis=0, dtype=float), 1e-6)
        train_features = normalize(train_hidden, mean, scale)
        for combined in (False, True):
            name = f"qwen{layer}" + ("_structure" if combined else "")
            matrix = (
                np.column_stack((train_features, signals(train))) if combined else train_features
            )
            weights, intercept = fit_linear(matrix, targets(train))
            head = Head(
                str(training["model"]),
                layer,
                combined,
                mean,
                scale,
                weights,
                intercept,
                np.zeros(3),
            )
            scores = head.scores(dev_hidden, signals(dev))
            cuts, summary = calibrate(dev, scores)
            head.thresholds[:] = cuts
            head.save(output / f"{name}.npz")
            summaries[name] = summary
            print(name, priority(summary), flush=True)
    return summaries


def develop(split: Path, features: Path, output: Path) -> None:
    train, dev = (read_reports(split, name) for name in ("train", "dev"))
    baseline = [rules(r) for r in dev]
    evaluations = {name: evaluate(dev, [row[name] for row in baseline]).summary for name in RULES}
    light = {}
    for name in LIGHT:
        method = Lightweight.fit(train, name)
        cuts, summary = calibrate(dev, method.score(dev))
        evaluations[name] = summary
        light[name] = {"thresholds": cuts.tolist(), "checksum": method.checksum()}
        print(name, priority(summary), flush=True)
    with np.load(features / "train.npz") as training, np.load(features / "dev.npz") as validation:
        for key, cache, group in (("train", training, train), ("dev", validation, dev)):
            if str(cache["inputs"]) != digest(split / f"{key}-issues.jsonl") or not np.array_equal(
                cache["counts"], [len(r.parts) for r in group]
            ):
                raise ValueError(f"cache mismatch for {key}")
        if str(training["model"]) != str(validation["model"]):
            raise ValueError("model changed during feature caching")
        heads = fit_heads(train, dev, training, validation, output)
        fingerprint = str(training["model"])
    selected = max(heads, key=lambda k: priority(heads[k]))
    report = {
        "selected": selected,
        "feasible": bool(priority(heads[selected])[0]),
        "model": fingerprint,
        "light": light,
        "methods": {**evaluations, **heads},
        "heads": {name: digest(output / f"{name}.npz") for name in heads},
        "manifest": digest(split / "manifest.json"),
    }
    (output / "development.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("split", type=Path)
    parser.add_argument("features", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    develop(args.split, args.features, args.output)


if __name__ == "__main__":
    main()
