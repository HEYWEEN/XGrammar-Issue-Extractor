"""Freeze, capture and verify the step study without modifying the earlier ranking archive."""

from __future__ import annotations

import argparse
import gzip
import json
import os
import platform
import shutil
import time
from importlib.metadata import version
from pathlib import Path

from evaluate_issues import read_jsonl
from rank_data import digest
from rank_study import checked, load_study, write_json
from step_data import PROJECTS
from step_folds import BASE
from step_report import report


def sources() -> dict:
    paths = [Path("docs/STEP_PLAN.md"), BASE / "docker.json.gz", BASE / "freeze.json"]
    paths.extend(Path("src/xgrammar_issue/steps").glob("*.py"))
    paths.extend(Path("benchmarks").glob("step_*.py"))
    paths.extend([Path("tests/test_steps.py"), Path("benchmarks/test_step_metrics.py")])
    return {str(p): digest(p) for p in sorted(paths)}


def freeze(previous: Path, parameters: Path, folder: Path) -> None:
    checked(previous, BASE)
    fit = json.loads(parameters.read_text())
    if fit["base"] != digest(BASE / "development.json"):
        raise ValueError("step policy trained with a different base")
    record = {
        "sources": sources(),
        "parameters": digest(parameters),
        "projects": PROJECTS,
        "python": platform.python_version(),
        "system": platform.platform(),
        "threads": os.environ.get("OMP_NUM_THREADS"),
        "packages": {p: version(p) for p in ("numpy", "scikit-learn", "torch", "transformers")},
    }
    folder.mkdir(exist_ok=False, parents=True)
    shutil.copyfile(parameters, folder / "parameters.json")
    write_json(folder / "freeze.json", record)


def validate(previous: Path, folder: Path) -> dict:
    settings = checked(previous, BASE)
    locked = json.loads((folder / "freeze.json").read_text())
    if locked["sources"] != sources() or locked["parameters"] != digest(folder / "parameters.json"):
        raise ValueError("step sources or policy changed after freeze")
    return settings


def capture(previous: Path, folder: Path, split: Path, model: Path) -> None:
    settings = validate(previous, folder)
    manifest = split / "manifest.json"
    stored = folder / "manifest.json"
    if not stored.exists():
        shutil.copyfile(manifest, stored)
    if digest(manifest) != digest(stored):
        raise ValueError("held-out manifest mismatch")
    info = json.loads(manifest.read_text())["splits"]
    study = load_study(previous, BASE, model, settings)
    for project in PROJECTS:
        target = folder / f"{project}.json.gz"
        if target.exists():
            print("already captured", project, flush=True)
            continue
        path = split / f"{project}-issues.jsonl"
        if digest(path) != info[project]["issues_sha256"]:
            raise ValueError("changed input file")
        items = read_jsonl(path)
        start = time.perf_counter()
        traces = [study.predict(item) for item in items]
        temporary = target.with_suffix(".tmp")
        with gzip.open(temporary, "wt", encoding="utf-8") as out:
            json.dump(traces, out, separators=(",", ":"), allow_nan=False)
        temporary.replace(target)
        print(project, len(items), round(time.perf_counter() - start, 3), flush=True)


def score(previous: Path, folder: Path, split: Path, *, verify: bool) -> None:
    validate(previous, folder)
    if digest(split / "manifest.json") != digest(folder / "manifest.json"):
        raise ValueError("held-out manifest mismatch")
    result = report(previous, split, folder)
    result["archives"] = {k: digest(folder / f"{k}.json.gz") for k in PROJECTS}
    target = folder / "results.json"
    if verify:
        if json.loads(target.read_text()) != result:
            raise ValueError("archived scores disagree with replay")
    else:
        write_json(target, result)
    for name in ("docker", "fresh"):
        print(name, result[name]["gates"])
    print("accepted", result["accepted"])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("freeze", "capture", "score", "verify"))
    parser.add_argument("previous", type=Path, help="original ranking splits")
    parser.add_argument("folder", type=Path, help="third-stage results folder")
    parser.add_argument("--parameters", type=Path)
    parser.add_argument("--split", type=Path)
    parser.add_argument("--model", type=Path)
    args = parser.parse_args()
    if args.stage == "freeze":
        if not args.parameters:
            parser.error("freeze requires --parameters")
        freeze(args.previous, args.parameters, args.folder)
    elif not args.split:
        parser.error("provide --split")
    elif args.stage == "capture":
        if not args.model:
            parser.error("capture requires --model")
        capture(args.previous, args.folder, args.split, args.model)
    else:
        score(args.previous, args.folder, args.split, verify=args.stage == "verify")


if __name__ == "__main__":
    main()
