"""Reserve all remaining BEE projects. Rebuild only after locking model selection."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from evaluate_issues import read_jsonl
from prepare_bee import read_archive, read_previous, word_shingles, write_splits
from rank_data import ARCHIVE, Corpus, digest
from step_folds import BASE

PROJECTS = (
    "accumulo",
    "amq",
    "argouml",
    "cassandra",
    "cb",
    "continuum",
    "drill",
    "groovy",
    "hadoop",
    "hbase",
    "hive",
    "jedit",
    "mahout",
    "mng",
    "myfaces",
    "openjpa",
    "pdfbox",
    "spark",
    "wicket",
    "ww",
)


def prepare(data: Path, previous: Path, output: Path) -> None:
    corpus = Corpus(data / "bee-labels.zip")
    if digest(corpus.archive) != ARCHIVE:
        raise ValueError("BEE archive mismatch")
    manifest = json.loads((BASE / "manifest.json").read_text())
    historical = read_previous(data / "original") + read_previous(data / "frozen")
    for name, info in manifest["splits"].items():
        source = previous / f"{name}-issues.jsonl"
        if digest(source) != info["issues_sha256"]:
            raise ValueError("prior split mismatch")
        historical.extend(read_jsonl(source))
    for row in historical:
        if row["id"] not in corpus.seen:
            corpus.seen.add(row["id"])
            corpus.texts.append(word_shingles(row["body"]))
    if set(PROJECTS) & {key.split(":")[1] for key in corpus.seen}:
        raise ValueError("previously used project")
    count = len(corpus.seen)
    records = {}
    for project in PROJECTS:
        records[project] = corpus.take(read_archive(corpus.archive, project))
        if not records[project]:
            raise ValueError(f"missing held-out project {project}")
    output.mkdir(parents=True, exist_ok=False)
    report = {
        "prior_ids": count,
        "near_duplicates": dict(corpus.removed),
        "archive": ARCHIVE,
        "splits": write_splits(output, records),
    }
    (output / "manifest.json").write_text(json.dumps(report, indent=2) + "\n")
    print("reports", sum(map(len, records.values())), "removed", report["near_duplicates"])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path)
    parser.add_argument("previous", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    prepare(args.data, args.previous, args.output)


if __name__ == "__main__":
    main()
