"""Freeze, run once, or verify the evidence-ranking study. Run from the project root."""

from __future__ import annotations

import argparse
import gzip
import json
import os
import platform
import shutil
import time
from dataclasses import dataclass
from importlib.metadata import version
from pathlib import Path

import numpy as np
from evaluate_issues import read_jsonl
from rank_data import SEED, TEST, digest
from rank_metrics import LIGHT, action_scores, read_reports
from rank_report import summarize
from study_archive import compact_row

from xgrammar_issue.ranking.candidates import candidates
from xgrammar_issue.ranking.encoder import Encoder
from xgrammar_issue.ranking.model import Head, select
from xgrammar_issue.ranking.signals import structure


def write_json(path: Path, value: dict) -> None:
    with path.open("x", encoding="utf-8") as out:
        json.dump(value, out, indent=2, allow_nan=False)
        out.write("\n")


def sources() -> dict:
    root = Path(".")
    entries = [
        Path(line.split(maxsplit=1)[1])
        for line in Path("results/course/source.sha256").read_text().splitlines()
    ]
    entries.extend(root.glob("benchmarks/rank_*.py"))
    entries.extend(root.glob("src/xgrammar_issue/ranking/*.py"))
    entries.extend(
        [
            Path("docs/EVIDENCE_PLAN.md"),
            Path("requirements-rank.txt"),
            Path("tests/test_ranking.py"),
            Path("benchmarks/test_rank_evaluation.py"),
        ]
    )
    return {p.as_posix(): digest(p) for p in sorted(entries)}


def freeze(split: Path, fit: Path, folder: Path) -> None:
    settings = json.loads((fit / "development.json").read_text())
    if digest(split / "manifest.json") != settings["manifest"]:
        raise ValueError("manifest changed since development")
    folder.mkdir(parents=True, exist_ok=False)
    for name, expected in settings["heads"].items():
        head = fit / f"{name}.npz"
        if digest(head) != expected:
            raise ValueError("head changed since development")
        shutil.copyfile(head, folder / head.name)
    for file in (fit / "development.json", split / "manifest.json"):
        shutil.copyfile(file, folder / file.name)
    write_json(
        folder / "freeze.json",
        {
            "development": digest(fit / "development.json"),
            "sources": sources(),
            "environment": {
                key: version(key)
                for key in ("torch", "numpy", "transformers", "scipy", "scikit-learn")
            },
            "python": platform.python_version(),
            "system": platform.platform(),
            "device": "cpu",
            "threads": os.environ.get("OMP_NUM_THREADS"),
            "seed": SEED,
            "order": TEST,
            "timing": "One resident request, split through resolution. Both hidden layers read in the same forward. Other heads scored outside timer.",
            "original": {"mode": "adaptive", "cache": "eager", "input_limit": 8192, "limit": 192},
        },
    )


def checked(split: Path, folder: Path) -> dict:
    freeze = json.loads((folder / "freeze.json").read_text())
    if (
        sources() != freeze["sources"]
        or digest(folder / "development.json") != freeze["development"]
    ):
        raise ValueError("frozen inputs changed")
    fit = json.loads((folder / "development.json").read_text())
    if any(digest(path / "manifest.json") != fit["manifest"] for path in (split, folder)):
        raise ValueError("unexpected corpus")
    if any(digest(folder / f"{name}.npz") != value for name, value in fit["heads"].items()):
        raise ValueError("unexpected head")
    return fit


@dataclass
class Study:
    fit: dict
    heads: dict[str, Head]
    light: dict
    encoder: Encoder

    def predict(self, item: dict) -> dict:
        body = item["body"]
        name = self.fit["selected"]
        scores = {}
        times = {}
        start = time.perf_counter_ns()
        parts = candidates(body)
        signals = structure(body, parts)
        hidden = self.encoder.features(parts)
        head = self.heads[name]
        scores[name] = head.scores(hidden[head.layer], signals)
        select(item, parts, scores[name], head.thresholds)
        times[name] = time.perf_counter_ns() - start
        for other, head in self.heads.items():
            if other != name:
                scores[other] = head.scores(hidden[head.layer], signals)
        for method, model in self.light.items():
            start = time.perf_counter_ns()
            units = candidates(body)
            values = structure(body, units)
            scores[method] = model.predict_parts(units, values)
            select(item, units, scores[method], np.array(self.fit["light"][method]["thresholds"]))
            times[method] = time.perf_counter_ns() - start
        start = time.perf_counter_ns()
        units = candidates(body)
        actions = action_scores(structure(body, units))
        select(item, units, actions, np.array([1, 1, 2]))
        times["actions"] = time.perf_counter_ns() - start
        return {
            "id": item["id"],
            "offsets": [[p.start, p.end] for p in parts],
            "scores": {key: values.tolist() for key, values in scores.items()},
            "elapsed_ns": times,
        }


def load_study(split: Path, folder: Path, model: Path, fit: dict) -> Study:
    from rank_fit import Lightweight

    train = read_reports(split, "train")
    light = {}
    for method in LIGHT:
        light[method] = Lightweight.fit(train, method)
        if light[method].checksum() != fit["light"][method]["checksum"]:
            raise ValueError("refitted baseline differs from development")
    heads = {key: Head.load(folder / f"{key}.npz") for key in fit["heads"]}
    started = time.perf_counter()
    encoder = Encoder(model)
    print("encoder_load_s", time.perf_counter() - started, flush=True)
    if encoder.fingerprint != fit["model"]:
        raise ValueError("unexpected model")
    return Study(fit, heads, light, encoder)


def run(split: Path, folder: Path, model: Path, smoke: bool) -> None:
    from selection import SINGLE_PASS
    from study_issues import run_variant

    from xgrammar_issue.inference import IssueModel

    fit = checked(split, folder)
    study = load_study(split, folder, model, fit)
    start = time.perf_counter()
    generator = IssueModel(
        model, device="cpu", mode="adaptive", max_input_tokens=8192, max_new_tokens=192
    )
    print("generator_load_s", time.perf_counter() - start, flush=True)
    for name in ("dev",) if smoke else TEST:
        output = folder / f"{name}.json.gz"
        if output.exists():
            raise FileExistsError(output)
        path = split / f"{name}-issues.jsonl"
        info = json.loads((split / "manifest.json").read_text())["splits"][name]
        if digest(path) != info["issues_sha256"]:
            raise ValueError("source changed before inference")
        items = read_jsonl(path)
        traces = []
        for i, item in enumerate(items[:2] if smoke else items, 1):
            trace = study.predict(item)
            if name == "docker" or smoke:
                rows, times = run_variant(generator, SINGLE_PASS["original"], [item])
                trace["original"] = compact_row(rows[0], times[0])
                trace["elapsed_ns"]["original"] = times[0]["elapsed_ns"]
            traces.append(trace)
            if i % 20 == 0 or i == len(items) or smoke:
                print(name, i, len(trace["offsets"]), flush=True)
        if not smoke:
            with gzip.open(output, "xt", encoding="utf-8") as target:
                json.dump(traces, target, separators=(",", ":"), allow_nan=False)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("freeze", "smoke", "run", "score", "verify"))
    parser.add_argument("split", type=Path)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--model", type=Path)
    parser.add_argument("--fit", type=Path)
    args = parser.parse_args()
    if args.stage == "freeze":
        if not args.fit:
            parser.error("freeze requires --fit")
        freeze(args.split, args.fit, args.folder)
        return
    if args.stage in ("smoke", "run"):
        if not args.model:
            parser.error("inference requires --model")
        run(args.split, args.folder, args.model, args.stage == "smoke")
        return
    checked(args.split, args.folder)
    result = summarize(args.split, args.folder)
    path = args.folder / "results.json"
    if args.stage == "score":
        write_json(path, result)
    elif json.loads(path.read_text()) != result:
        raise ValueError("metrics differ from archive")
    print(result["winner"], result["gates"])


if __name__ == "__main__":
    main()
