"""Build the report-level split in docs/EVIDENCE_PLAN.md. No model or tuning here."""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from prepare_bee import (
    Record,
    near_duplicate,
    read_archive,
    read_previous,
    word_shingles,
    write_splits,
)

from xgrammar_issue.evidence import FIELDS

SEED = 20261226
ARCHIVE = "3c318f2347634200d3d27b8f562a5305a7417c744d9c2ca109d3f55ac8330123"
TRAIN = (
    "eclipse",
    "httpd",
    "hibernate",
    "libreoffice",
    "openmrs",
    "wfcore",
    "openoffice",
    "derby",
    "math",
    "pig",
)
TEST = ("docker", "firefox", "wordpress-android")


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def order(record: Record) -> bytes:
    return hashlib.sha256(f"{SEED}:{record[0]['id']}".encode()).digest()


@dataclass
class Corpus:
    archive: Path
    seen: set[str] = field(default_factory=set)
    texts: list[set[tuple]] = field(default_factory=list)
    removed: Counter = field(default_factory=Counter)

    def take(self, records: list[Record], limit: int | None = None) -> list[Record]:
        kept = []
        for item, target in sorted(records, key=order):
            key = item["id"]
            if key in self.seen:
                continue
            self.seen.add(key)
            text = word_shingles(item["body"])
            if any(near_duplicate(text, previous) for previous in self.texts):
                self.removed[key.split(":")[1]] += 1
                continue
            self.texts.append(text)
            kept.append((item, target))
            if len(kept) == limit:
                break
        return kept

    def sample(self, projects: tuple[str, ...], limit: int) -> list[Record]:
        chosen = []
        for project in projects:
            subset = self.take(read_archive(self.archive, project), limit)
            if not subset:
                raise ValueError(f"No eligible reports in {project}")
            chosen.extend(subset)
        return chosen


def split(data: Path, output: Path) -> dict:
    corpus = Corpus(data / "bee-labels.zip")
    if digest(corpus.archive) != ARCHIVE:
        raise ValueError("BEE archive mismatch")
    docker = read_archive(corpus.archive, "docker")
    index = {row["id"]: (row, gold) for row, gold in docker}
    historical = []
    development = []
    for folder, size in (("original", 15), ("frozen", 40)):
        rows = read_previous(data / folder)
        if any(index[row["id"]][0] != row for row in rows):
            raise ValueError("historical text mismatch")
        development.append([index[row["id"]] for row in rows[:size]])
        historical.extend(rows[size:])
    if len(historical) != 180 or len({row["id"] for row in historical}) != 180:
        raise ValueError("expected 180 distinct historical test reports")
    for item in historical:
        corpus.seen.add(item["id"])
        corpus.texts.append(word_shingles(item["body"]))
    train = corpus.take(development[0]) + corpus.sample(TRAIN, 90)
    dev = corpus.take(development[1]) + corpus.sample(("facebook", "datamongo"), 40)
    if not all(row["id"] in corpus.seen for group in development for row, _ in group):
        raise ValueError("prior development report left in confirmation pool")
    splits = {"train": train, "dev": dev, "docker": corpus.take(docker)}
    for name in TEST[1:]:
        splits[name] = corpus.sample((name,), 100)
    manifest = write_splits(output, splits)
    return {
        "seed": SEED,
        "archive": ARCHIVE,
        "excluded_test": len(historical),
        "near_duplicates": dict(corpus.removed),
        "splits": manifest,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "data", type=Path, help="directory with bee-labels.zip, original/ and frozen/"
    )
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    manifest = split(args.data, args.output)
    (args.output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print({name: len(info["ids"]) for name, info in manifest["splits"].items()})
    print("Removed near duplicates", manifest["near_duplicates"])
    train = [
        json.loads(line) for line in (args.output / "train-gold.jsonl").read_text().splitlines()
    ]
    for name in ("docker", *TRAIN):
        subset = [row for row in train if row["id"].split(":")[1] == name]
        print(name, len(subset), {f: sum(bool(row[f]) for row in subset) for f in FIELDS})


if __name__ == "__main__":
    main()
