"""Reconstruct labeled Issue text from the public BEE evaluation archive."""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import unicodedata
from pathlib import Path, PurePosixPath
from xml.etree import ElementTree
from zipfile import ZipFile

from xgrammar_issue.evidence import FIELDS

_BEE_DIR = "1_labeled_data_selected_with_desc"
_LABELS = dict(zip(FIELDS, ("ob", "eb", "sr"), strict=True))


def labeled_sentences(paragraph: ElementTree.Element) -> list[tuple[ElementTree.Element, str]]:
    sentences = []
    for sentence in paragraph.findall("./st"):
        text = "".join(sentence.itertext()).strip()
        if text:
            sentences.append((sentence, text))
    return sentences


def add_labels(
    labels: dict[str, list[list[int]]],
    element: ElementTree.Element,
    start: int,
    end: int,
) -> None:
    for name, attr in _LABELS.items():
        if element.get(attr, "").strip().lower() == "x" and end > start:
            labels[name].append([start, end])


def prepare_record(root: ElementTree.Element, project: str) -> tuple[dict, dict] | None:
    issue_number = root.findtext("id", "").strip()
    paragraphs = root.findall("./desc/parg")
    if not issue_number or not paragraphs or root.get("no-bug", "").strip():
        return None

    parts = []
    offset = 0
    labels: dict[str, list[list[int]]] = {field: [] for field in FIELDS}

    def append(text: str) -> None:
        nonlocal offset
        parts.append(text)
        offset += len(text)

    for paragraph in paragraphs:
        sentences = labeled_sentences(paragraph)
        if not sentences:
            continue
        if parts:
            append("\n\n")
        paragraph_start = offset
        for index, (sentence, text) in enumerate(sentences):
            if index:
                append("\n")
            start = offset
            append(text)
            add_labels(labels, sentence, start, offset)
        add_labels(labels, paragraph, paragraph_start, offset)

    text = "".join(parts)
    if not text:
        return None
    issue_id = f"bee:{project}:{issue_number}"
    return {"id": issue_id, "body": text}, {"id": issue_id, **labels}


Record = tuple[dict, dict]


def read_archive(path: Path, project: str) -> list[Record]:
    records = []
    with ZipFile(path) as archive:
        for name in sorted(archive.namelist()):
            member = PurePosixPath(name)
            if member.parent.name != project or not name.endswith(".parse.xml"):
                continue
            if _BEE_DIR not in member.parts or member.parts[0] == "__MACOSX":
                continue
            prepared = prepare_record(ElementTree.fromstring(archive.read(name)), project)
            if prepared is not None:
                records.append(prepared)
    return records


def word_shingles(body: str) -> set[tuple[str, ...]]:
    """Compare normalized descriptions without changing their scoring offsets."""
    words = unicodedata.normalize("NFKC", body).casefold().split()
    return {tuple(words[i : i + 5]) for i in range(max(1, len(words) - 4))}


def near_duplicate(left: set[tuple], right: set[tuple]) -> bool:
    # Jaccard similarity >= 0.85. Skip pairs whose sizes rule out a match.
    if min(len(left), len(right)) < 0.85 * max(len(left), len(right)):
        return False
    common = len(left & right)
    return common >= 0.85 * (len(left) + len(right) - common)


def unseen_records(records: list[Record], previous: list[dict]) -> list[Record]:
    """Select one deterministic representative, always favoring prior splits."""
    by_id = {issue["id"]: issue["body"] for issue, _ in records}
    if len(by_id) != len(records):
        raise ValueError("duplicate issue ID in source archive")
    excluded = set()
    seen = []
    for item in previous:
        key = item["id"]
        if key in excluded or by_id.get(key) != item["body"]:
            raise ValueError(f"duplicate or mismatched previous record: {key}")
        excluded.add(key)
        seen.append(word_shingles(item["body"]))

    kept = []
    for issue, gold in records:
        if issue["id"] in excluded:
            continue
        shingles = word_shingles(issue["body"])
        if not any(near_duplicate(shingles, old) for old in seen):
            kept.append((issue, gold))
            seen.append(shingles)
    return kept


def read_previous(directory: Path) -> list[dict]:
    previous = []
    for name in ("development", "test"):
        with (directory / f"{name}-issues.jsonl").open(encoding="utf-8") as source:
            rows = [json.loads(line) for line in source if line.strip()]
        if not rows:
            raise ValueError(f"empty previous {name} split")
        previous.extend(rows)
    return previous


def write_splits(directory: Path, splits: dict[str, list[Record]]) -> dict:
    directory.mkdir(parents=True, exist_ok=True)
    manifest = {}
    for name, chosen in splits.items():
        info = {"ids": [item["id"] for item, _ in chosen]}
        for column, kind in enumerate(("issues", "gold")):
            path = directory / f"{name}-{kind}.jsonl"
            with path.open("w", encoding="utf-8", newline="\n") as target:
                for row in chosen:
                    target.write(json.dumps(row[column], ensure_ascii=False) + "\n")
            info[f"{kind}_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        manifest[name] = info
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--project", default="docker")
    parser.add_argument("--development", type=int, default=15)
    parser.add_argument("--test", type=int, default=60)
    parser.add_argument("--seed", type=int, default=20261201)
    parser.add_argument(
        "--exclude-dir",
        type=Path,
        help="exclude previous development/test IDs and near-duplicate text, drawing test first",
    )
    args = parser.parse_args()
    if args.development < 1 or args.test < 1:
        parser.error("development and test sizes must be positive")

    records = read_archive(args.archive, args.project)
    eligible = len(records)
    if args.exclude_dir:
        if args.exclude_dir.resolve() == args.output_dir.resolve():
            parser.error("choose a new output directory to preserve the previous split")
        previous = read_previous(args.exclude_dir)
        records = unseen_records(records, previous)
    total = args.development + args.test
    if len(records) < total:
        parser.error(f"only {len(records)} eligible issue bodies found for {args.project}")
    random.Random(args.seed).shuffle(records)
    if args.exclude_dir:
        splits = {"test": records[: args.test], "development": records[args.test : total]}
    else:
        # Preserve the exact 0.1.0 split used by verify_reference.py.
        splits = {
            "development": records[: args.development],
            "test": records[args.development : total],
        }
    summary = write_splits(args.output_dir, splits)
    manifest = {
        "source": "https://github.com/sea-lab-wm/bee-tool/tree/master/fse20-evaluation/data",
        "archive_sha256": hashlib.sha256(args.archive.read_bytes()).hexdigest(),
        "project": args.project,
        "eligible": eligible,
        "development": args.development,
        "test": args.test,
        "seed": args.seed,
        "text_scope": "BEE annotated descriptions, reconstructed from sentence and paragraph tags; titles excluded",
    }
    if args.exclude_dir:
        manifest.update(
            excluded=len(previous),
            removed_duplicates=eligible - len(previous) - len(records),
            deduplication="NFKC, casefold, whitespace tokens, 5-word shingles, Jaccard >= 0.85",
            previous_ids=[item["id"] for item in previous],
            splits=summary,
        )
    (args.output_dir / "source.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(manifest))


if __name__ == "__main__":
    main()
