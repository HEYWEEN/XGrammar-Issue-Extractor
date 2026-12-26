"""Build out-of-project base scores for training the second-stage step selector."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
from rank_data import digest
from rank_fit import Lightweight, fit_linear, signals, targets
from rank_metrics import LIGHT, Report, read_reports
from sklearn.model_selection import GroupKFold

from xgrammar_issue.ranking.model import Head, normalize

BASE = Path("results/ranking")
HEADS = ("qwen16", "qwen24_structure")


def project_folds(reports: list[Report]) -> np.ndarray:
    projects = [report.item["id"].split(":")[1] for report in reports]
    assignments = np.full(len(projects), -1)
    for index, (_, test) in enumerate(GroupKFold(n_splits=5).split(projects, groups=projects)):
        assignments[test] = index
    if (assignments < 0).any():
        raise ValueError("unassigned training report")
    return assignments


def read_cache(
    split: Path, features: Path, name: str, reports: list[Report]
) -> dict[int, np.ndarray]:
    expected = json.loads((BASE / "development.json").read_text())
    if digest(split / "manifest.json") != expected["manifest"]:
        raise ValueError("use the original ranking split")
    with np.load(features / f"{name}.npz", allow_pickle=False) as data:
        if (
            str(data["inputs"]) != digest(split / f"{name}-issues.jsonl")
            or str(data["model"]) != expected["model"]
        ):
            raise ValueError("unexpected inputs or encoder")
        if not np.array_equal(data["counts"], [len(r.parts) for r in reports]):
            raise ValueError("stale candidate boundaries")
        return {layer: data[f"layer{layer}"] for layer in (16, 24)}


def predict_fold(
    hidden: np.ndarray, base: np.ndarray, labels: np.ndarray, held: np.ndarray, with_structure: bool
) -> np.ndarray:
    # Both the normalizer and the coefficients must be blind to the held projects.
    fit = hidden[~held]
    mean = fit.mean(axis=0, dtype=float)
    scale = np.maximum(fit.std(axis=0, dtype=float), 1e-6)
    matrix = normalize(hidden, mean, scale)
    if with_structure:
        matrix = np.column_stack((matrix, base))
    weights, intercept = fit_linear(matrix[~held], labels[~held])
    return matrix[held] @ weights.T + intercept


def out_of_fold(reports: list[Report], hidden: dict[int, np.ndarray]) -> dict[str, np.ndarray]:
    folds = project_folds(reports)
    assignment = np.repeat(folds, [len(r.parts) for r in reports])
    labels = targets(reports)
    base = signals(reports)
    output = {name: np.full(labels.shape, np.nan) for name in (*HEADS, *LIGHT)}
    for fold in np.unique(folds):
        held = assignment == fold
        fit = [r for i, r in enumerate(reports) if folds[i] != fold]
        test = [r for i, r in enumerate(reports) if folds[i] == fold]
        for key in LIGHT:
            output[key][held] = Lightweight.fit(fit, key).score(test)
        for key in HEADS:
            spec = Head.load(BASE / f"{key}.npz")
            output[key][held] = predict_fold(
                hidden[spec.layer], base, labels, held, spec.with_structure
            )
        print(f"fold {fold}: {len(test)} reports, {held.sum()} spans", flush=True)
    if not all(np.isfinite(values).all() for values in output.values()):
        raise ValueError("incomplete fold predictions")
    return {**output, "folds": folds}


def development_scores(
    train: list[Report], dev: list[Report], hidden: dict[int, np.ndarray]
) -> dict[str, np.ndarray]:
    output = {}
    settings = json.loads((BASE / "development.json").read_text())
    for name in LIGHT:
        model = Lightweight.fit(train, name)
        if model.checksum() != settings["light"][name]["checksum"]:
            raise ValueError(f"{name} differs from prior fit")
        output[name] = model.score(dev)
    for name in HEADS:
        head = Head.load(BASE / f"{name}.npz")
        output[name] = head.scores(hidden[head.layer], signals(dev))
    return output


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("split", type=Path)
    parser.add_argument("features", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(exist_ok=False, parents=True)
    train, dev = (read_reports(args.split, name) for name in ("train", "dev"))
    training = read_cache(args.split, args.features, "train", train)
    validation = read_cache(args.split, args.features, "dev", dev)
    np.savez(args.output / "train.npz", **out_of_fold(train, training))
    np.savez(args.output / "dev.npz", **development_scores(train, dev, validation))


if __name__ == "__main__":
    main()
