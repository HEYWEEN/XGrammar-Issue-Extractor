"""Lock a single, development-selected rescue and collect base margins for replay."""

from __future__ import annotations

import argparse
import gzip
import json
import time
from pathlib import Path

import numpy as np
from evaluate_issues import read_jsonl
from prepare_bee import read_archive, read_previous, word_shingles, write_splits
from rank_data import ARCHIVE, Corpus, digest
from rank_study import write_json
from step_folds import BASE, HEADS
from step_study import validate

from xgrammar_issue.ranking.candidates import candidates
from xgrammar_issue.ranking.encoder import Encoder
from xgrammar_issue.ranking.signals import structure
from xgrammar_issue.steps.decision import STEP, Decision, Policy
from xgrammar_issue.steps.extractor import load_heads

STEPS_DIR = Path("results/steps")
EXTRA = ("firefox", "wordpress-android")


def selections(
    scores: np.ndarray, decision: Decision, policy: Policy, cuts: np.ndarray, *, development: bool
) -> dict[str, np.ndarray]:
    """Keep the exact policy. Rescue only a single jointly supported rejected span."""
    passed = decision.scores >= policy.span_cut
    blocked = decision.document < policy.report_cut
    accepted = np.zeros_like(passed) if blocked else passed
    earlier, primary = (scores[:, STEP::3] >= cuts).T
    result = {"prior": primary, "ungated": passed, "current": accepted}
    options = {"rescue": primary & earlier}
    if development:
        options["two_votes"] = primary
    for name, agreement in options.items():
        recovered = accepted.copy()
        eligible = passed & agreement
        if blocked and eligible.any():
            best = int(np.argmax(np.where(eligible, decision.scores, -np.inf)))
            recovered[best] = True
        result[name] = recovered
    return result


def prepare(data: Path, previous: Path, fresh: Path, output: Path) -> None:
    corpus = Corpus(data / "bee-labels.zip")
    if digest(corpus.archive) != ARCHIVE:
        raise ValueError("BEE archive mismatch")
    prior = read_previous(data / "original") + read_previous(data / "frozen")
    for root, archive in ((previous, BASE), (fresh, STEPS_DIR)):
        info = json.loads((archive / "manifest.json").read_text())
        for name, entry in info["splits"].items():
            path = root / f"{name}-issues.jsonl"
            if digest(path) != entry["issues_sha256"]:
                raise ValueError(f"unexpected prior input: {name}")
            prior.extend(read_jsonl(path))
    for row in prior:
        if row["id"] not in corpus.seen:
            corpus.seen.add(row["id"])
            corpus.texts.append(word_shingles(row["body"]))
    excluded = len(corpus.seen)
    splits = {name: corpus.take(read_archive(corpus.archive, name)) for name in EXTRA}
    if not all(splits.values()):
        raise ValueError("empty reserve project")
    output.mkdir(exist_ok=False, parents=True)
    write_json(
        output / "manifest.json",
        {
            "excluded": excluded,
            "near_duplicates": dict(corpus.removed),
            "archive": ARCHIVE,
            "splits": write_splits(output, splits),
        },
    )
    print(excluded, {k: len(v) for k, v in splits.items()})


def evidence_files() -> dict:
    paths = [
        Path(__file__),
        Path("docs/RECALL_CHECK.md"),
        BASE / "development.json",
        STEPS_DIR / "freeze.json",
        STEPS_DIR / "parameters.json",
        STEPS_DIR / "results.json",
    ]
    return {p.name: digest(p) for p in paths}


class Recorder:
    def __init__(self, model: Path):
        self.encoder = Encoder(model)
        self.heads = load_heads(BASE, json.loads((STEPS_DIR / "parameters.json").read_text()))
        if any(head.fingerprint != self.encoder.fingerprint for head in self.heads):
            raise ValueError("unexpected local model")

    def record(self, item: dict) -> dict:
        parts = candidates(item["body"])
        signals = structure(item["body"], parts)
        hidden = self.encoder.features(parts)
        scores = {
            name: head.scores(hidden[head.layer], signals).tolist()
            for name, head in zip(HEADS, self.heads, strict=True)
        }
        return {"id": item["id"], "scores": scores, "offsets": [[p.start, p.end] for p in parts]}


def capture(previous: Path, reserve: Path, folder: Path, model: Path) -> None:
    if json.loads((folder / "freeze.json").read_text()) != evidence_files():
        raise ValueError("probe changed since freeze")
    validate(previous, STEPS_DIR)
    recorder = Recorder(model)
    for name in ("dev", *EXTRA):
        root = previous if name == "dev" else reserve
        path = root / f"{name}-issues.jsonl"
        source = json.loads((root / "manifest.json").read_text())["splits"][name]
        if digest(path) != source["issues_sha256"]:
            raise ValueError(f"changed input: {name}")
        start = time.perf_counter()
        rows = [recorder.record(item) for item in read_jsonl(path)]
        with gzip.open(folder / f"{name}.json.gz", "xt", encoding="utf-8") as out:
            json.dump(rows, out, separators=(",", ":"), allow_nan=False)
        print(name, len(rows), round(time.perf_counter() - start, 2), flush=True)
    write_json(folder / "manifest.json", json.loads((reserve / "manifest.json").read_text()))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("freeze", "prepare", "capture"))
    parser.add_argument("folder", type=Path)
    parser.add_argument("--work", type=Path, help="directory containing data, split and fresh")
    parser.add_argument("--model", type=Path)
    args = parser.parse_args()
    if args.stage == "freeze":
        args.folder.mkdir(exist_ok=False, parents=True)
        write_json(args.folder / "freeze.json", evidence_files())
        return
    if not args.work:
        parser.error("--work required")
    work = args.work
    if args.stage == "prepare":
        prepare(work / "data", work / "split", work / "fresh", args.folder)
    else:
        if not args.model:
            parser.error("--model required")
        capture(work / "split", work / "reserve", args.folder, args.model)


if __name__ == "__main__":
    main()
