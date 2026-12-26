"""Package model runs as verifiable offsets and timings, without Issue or draft text."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import time
from collections.abc import Iterator
from copy import deepcopy
from pathlib import Path

from evaluate_issues import extract_headings, first_block, read_jsonl
from issue_metrics import summarize, validate_inputs
from verify_local import restore

from xgrammar_issue.evidence import FIELDS
from xgrammar_issue.step_policy import refine_steps, section_prediction

RULES = {"first_block": first_block, "section_only": section_prediction}
CALL_FIELDS = ("input_tokens", "output_tokens", "stopped")


def data_hashes(inputs: Path, gold: Path) -> dict:
    return {
        "input_sha256": hashlib.sha256(inputs.read_bytes()).hexdigest(),
        "gold_sha256": hashlib.sha256(gold.read_bytes()).hexdigest(),
    }


def compact_row(prediction: dict, detail: dict) -> dict:
    if prediction["id"] != detail["id"]:
        raise ValueError("prediction and diagnostics IDs differ")
    row = {
        "id": prediction["id"],
        "status": prediction["status"],
        "errors": [{"code": error["code"]} for error in prediction["errors"]],
        "elapsed_ns": detail["elapsed_ns"],
        "fallback": detail["fallback"],
        "calls": [{k: call[k] for k in CALL_FIELDS} for call in detail["calls"]],
    }
    for name in FIELDS:
        row[name] = [{k: span[k] for k in ("id", "start", "end")} for span in prediction[name]]
    return row


def variants(name: str) -> tuple[str, ...]:
    if name == "original":
        return ("original", "section_first", "refined")
    return (name,)


def transform(method: str, item: dict, row: dict) -> dict:
    if method in ("original", "prompt"):
        return row
    return refine_steps(item, row, exclude_diagnostics=method != "section_first")


def verify_metrics(computed: dict, saved: dict) -> None:
    # The first development snapshot saved per-call token counts but no totals.
    missing = computed.keys() - saved.keys()
    if missing - {"total_input_tokens", "total_output_tokens"}:
        raise ValueError(f"missing archived metrics: {sorted(missing)}")
    for key, value in saved.items():
        if key not in computed or computed[key] != value:
            raise ValueError(f"archived metric mismatch: {key}")


def package_run(
    directory: Path, name: str, records: list[dict], gold: list[dict], report: dict
) -> list[dict]:
    config = report["settings"][name]
    if config["headings"] or config["relabel"]:
        raise ValueError("refinement requires the default source segmentation and numbering")
    predictions = read_jsonl(directory / f"{name}-predictions.jsonl")
    details = read_jsonl(directory / f"{name}-details.jsonl")
    metrics = summarize(predictions, gold, records, details)
    verify_metrics(metrics, report["modes"][name])
    if metrics["source_match_spans"] != metrics["emitted_spans"]:
        raise ValueError(f"invalid source quote: {name}")

    rows = []
    for item, prediction, detail in zip(records, predictions, details, strict=True):
        row = compact_row(prediction, detail)
        row["refinement_ns"] = {}
        for method in variants(name):
            if method not in ("original", "prompt"):
                start = time.perf_counter_ns()
                transform(method, item, prediction)
                row["refinement_ns"][method] = time.perf_counter_ns() - start
        rows.append(row)
    return rows


def validate_settings(settings: dict) -> None:
    """Only compare variants sharing the frozen prompt, numbering and decoder."""
    original = settings["original"]
    for name, config in settings.items():
        draft = name if name in ("free", "presence", "evidence") else None
        expected = {
            **original,
            "limit": 288 if name == "budget" else 192,
            "draft": draft,
            "constrained": name != "prompt",
            "headings": False,
            "relabel": False,
        }
        if expected != config:
            raise ValueError(f"unexpected generation settings for {name}")


def make_archive(inputs: Path, targets: Path, runs: list[Path], names: list[str]) -> dict:
    hashes = data_hashes(inputs, targets)
    records, gold = read_jsonl(inputs), read_jsonl(targets)
    validate_inputs(records, gold)
    reports = [(p, json.loads((p / "metrics.json").read_text(encoding="utf-8"))) for p in runs]
    device = reports[0][1]["device"]
    for directory, report in reports:
        if report["device"] != device or any(report[k] != v for k, v in hashes.items()):
            raise ValueError(f"device or input mismatch in {directory}")

    settings, offsets = {}, {}
    for name in names:
        sources = [(path, r) for path, r in reports if name in r["settings"]]
        if len(sources) != 1:
            raise ValueError(f"expected exactly one source for {name}")
        directory, report = sources[0]
        settings[name] = report["settings"][name]
        offsets[name] = package_run(directory, name, records, gold, report)
    validate_settings(settings)
    return {**hashes, "device": device, "settings": settings, "offsets": offsets}


def study_rows(archive: dict, records: list[dict]) -> Iterator[tuple[str, list, list]]:
    """Recompute rules from raw input and charge refinements to the same generation."""
    for name, rule in RULES.items():
        yield name, [rule(item) for item in records], []
    yield "headings", extract_headings(records), []
    for name, offsets in archive["offsets"].items():
        rows = deepcopy(offsets)
        restore(rows, records, headings=False)
        for method in variants(name):
            predictions, details = [], []
            for item, row in zip(records, rows, strict=True):
                predictions.append(transform(method, item, row))
                extra = 0 if method in ("original", "prompt") else row["refinement_ns"][method]
                details.append({**row, "elapsed_ns": row["elapsed_ns"] + extra})
            yield method, predictions, details


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--gold", type=Path, required=True)
    parser.add_argument("--runs", type=Path, nargs="+", required=True)
    parser.add_argument(
        "--variants",
        nargs="+",
        required=True,
        choices=("prompt", "original", "budget", "free", "presence", "evidence"),
    )
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if "original" not in args.variants or len(set(args.variants)) != len(args.variants):
        parser.error("include original and use distinct variants")
    archive = make_archive(args.input, args.gold, args.runs, args.variants)
    data = json.dumps(archive, separators=(",", ":")).encode()
    with args.output.open("xb") as output:
        output.write(gzip.compress(data, mtime=0))


if __name__ == "__main__":
    main()
