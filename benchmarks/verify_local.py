"""Audit the published CPU mask samples and rescore development offsets without an LLM."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
import statistics
from pathlib import Path

from evaluate_issues import read_jsonl
from issue_metrics import measure

from xgrammar_issue.evidence import FIELDS, segment_body

LOCAL = Path(__file__).resolve().parents[1] / "results" / "local"


def load_samples(filename: str) -> dict:
    with gzip.open(LOCAL / filename, "rt", encoding="utf-8") as source:
        return json.load(source)


def mask_summary(values: dict) -> dict:
    samples = sorted(values["times"])
    return {
        "mean_ms": round(statistics.mean(samples) / 1e6, 6),
        "median_ms": round(statistics.median(samples) / 1e6, 6),
        "p95_ms": round(samples[math.ceil(0.95 * len(samples)) - 1] / 1e6, 6),
        "p99_ms": round(samples[math.ceil(0.99 * len(samples)) - 1] / 1e6, 6),
        "max_ms": round(max(samples) / 1e6, 6),
        "mean_checks": round(statistics.mean(values["checks"]), 3),
        "payload_bytes": values["payload"],
    }


def verify_masks() -> None:
    summary = json.loads((LOCAL / "mask-summary.json").read_text(encoding="utf-8"))
    for grammar, info in summary.items():
        raw = load_samples(f"{grammar}-mask-samples.json.gz")
        for name, expected in info["modes"].items():
            stage, mode = name.split("_", 1)
            values = raw[stage][mode]
            if len(values["times"]) != info["prefixes"] * info["timed_repeats"]:
                raise ValueError(f"wrong sample count: {grammar}, {name}")
            if len(values["checks"]) != info["prefixes"] or mask_summary(values) != expected:
                raise ValueError(f"incorrect mask metrics: {grammar}, {name}")
        print(f"{grammar}: {len(info['modes'])} configurations, {info['prefixes']} prefixes")


def restore(rows: list[dict], records: list[dict], *, headings: bool) -> None:
    for row, item in zip(rows, records, strict=True):
        segments = segment_body(item["body"], include_headings=headings)
        by_id = {s.id: s for s in segments}
        for field in FIELDS:
            for span in row[field]:
                block = by_id.get(span["id"])
                if block is None or (block.start, block.end) != (span["start"], span["end"]):
                    raise ValueError(f"invalid {field} interval: {row['id']}")
                span["text"] = block.text


def verify_development(data_dir: Path, report: dict, offsets: dict) -> None:
    for suffix, key in (("issues", "input_sha256"), ("gold", "gold_sha256")):
        path = data_dir / f"development-{suffix}.jsonl"
        if hashlib.sha256(path.read_bytes()).hexdigest() != report[key]:
            raise ValueError(f"incorrect split: {path}")
    records = read_jsonl(data_dir / "development-issues.jsonl")
    gold = read_jsonl(data_dir / "development-gold.jsonl")
    for mode, config in report["settings"].items():
        rows = offsets[mode]
        restore(rows, records, headings=config["headings"])
        actual = measure(rows, gold, records)
        expected = report["modes"][mode]
        if any(value != expected[key] for key, value in actual.items()):
            raise ValueError(f"incorrect development metrics: {mode}")
        print(f"{mode}: verified {len(rows)} predictions")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--previous", type=Path, required=True)
    parser.add_argument("--frozen", type=Path, required=True)
    args = parser.parse_args()
    verify_masks()
    reports = json.loads((LOCAL / "development.json").read_text(encoding="utf-8"))
    offsets = load_samples("development-offsets.json.gz")
    for name in ("single", "draft", "extra"):
        folder = args.frozen if name == "extra" else args.previous
        verify_development(folder, reports[name], offsets[name])


if __name__ == "__main__":
    main()
