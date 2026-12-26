"""Recompute measured mask statistics and cold latency from a saved replay."""

from __future__ import annotations

import argparse
import gzip
import json
import math
import statistics
from pathlib import Path

REFERENCE = Path(__file__).resolve().parents[1] / "results/local/mask-summary.json"
MODES = {"scan", "adaptive", "fixed", "adaptive_lazy", "fixed_lazy"}


def load_report(path: Path) -> dict:
    if path.suffix == ".gz":
        with gzip.open(path, "rt", encoding="utf-8") as source:
            return json.load(source)
    return json.loads(path.read_text(encoding="utf-8"))


def replay_summary(report: dict, reference: dict) -> dict:
    for key in ("scan_mask_and_state_sha256", "prefixes"):
        actual = report["prefixes_per_repeat"] if key == "prefixes" else report[key]
        if actual != reference[key]:
            raise ValueError(f"unexpected replay {key}")
    if set(report["modes"]) != MODES:
        raise ValueError("expected scan and four cache configurations")
    count = report["prefixes_per_repeat"] * report["timed_repeats"]
    summary = {}
    for mode, data in report["modes"].items():
        times = sorted(data["measurements_ns"])
        if len(times) != count or not times or times[0] <= 0:
            raise ValueError(f"invalid mask sample count or timing: {mode}")
        metrics = {
            "mean_us": statistics.fmean(times) / 1000,
            "median_us": statistics.median(times) / 1000,
            "p95_us": times[math.ceil(0.95 * count) - 1] / 1000,
            "p99_us": times[math.ceil(0.99 * count) - 1] / 1000,
            "max_us": times[-1] / 1000,
            "mean_runtime_checks": data["runtime_checks"] / count,
        }
        if any(value != data[key] for key, value in metrics.items()):
            raise ValueError(f"summary mismatch: {mode}")
        summary[mode] = {
            **metrics,
            "compile_ms": data["compile_ms"],
            "cache_payload_bytes": data["cache_payload_bytes"],
            "nodes_built": sum(duration is not None for duration in data["node_build_ns"]),
            "eligible_nodes": data["eligible_nodes"],
        }
    return {
        "records": report["records"],
        "timed_samples_per_mode": count,
        "prefixes": report["prefixes_per_repeat"],
        "visited_nodes": len(report["first_visits"]),
        "modes": summary,
    }


def cold_summary(capture: dict) -> dict:
    results = {}
    for policy in ("eager", "lazy"):
        runs = [r for r in capture["runs"] if r["policy"] == policy]
        if not runs or any(len(r["elapsed_ns"]) != r["records"] for r in runs):
            raise ValueError(f"invalid timing series for {policy}")
        batches = [r["elapsed_ns"] for r in runs if r["records"] == len(capture["traces"])]
        if not batches:
            raise ValueError(f"missing full batch for {policy}")
        results[policy] = {
            "cold_runs": len(runs),
            "median_first_s": statistics.median(r["elapsed_ns"][0] for r in runs) / 1e9,
            "median_first_token_s": statistics.median(r["first_token_ns"] for r in runs) / 1e9,
            "batch_size": len(batches[0]),
            "batch_seconds": [b[-1] / 1e9 for b in batches],
            "first_ten_seconds": [b[9] / 1e9 for b in batches if len(b) >= 10],
        }
    if results["eager"]["cold_runs"] != results["lazy"]["cold_runs"]:
        raise ValueError("unpaired cold runs")
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", type=Path, required=True)
    parser.add_argument("--issue", type=Path, required=True)
    parser.add_argument("--capture", type=Path, required=True)
    args = parser.parse_args()
    reference = load_report(REFERENCE)
    capture = load_report(args.capture)
    result = {"cold": cold_summary(capture)}
    for name, path in (("json", args.json), ("issue", args.issue)):
        report = load_report(path)
        if report["grammar"] != name or report["tokenizer_sha256"] != capture["tokenizer_sha256"]:
            raise ValueError(f"incorrect grammar or tokenizer for {name}")
        result[name] = replay_summary(report, reference[name])
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
