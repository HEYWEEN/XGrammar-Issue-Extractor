"""Cache real train/dev features without loading labels or confirmation inputs."""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np
from rank_data import digest

from xgrammar_issue.ranking.candidates import candidates
from xgrammar_issue.ranking.encoder import LAYERS, Encoder


def encode(encoder: Encoder, source: Path, output: Path, limit: int | None = None) -> None:
    inputs = [json.loads(line) for line in source.read_text().splitlines()][:limit]
    rows = {layer: [] for layer in LAYERS}
    times = []
    counts = []
    for index, item in enumerate(inputs, 1):
        start = time.perf_counter()
        parts = candidates(item["body"])
        if not parts or any(item["body"][p.start : p.end] != p.text for p in parts):
            raise ValueError(f"invalid candidates in {item['id']}")
        features = encoder.features(parts)
        times.append(time.perf_counter() - start)
        counts.append(len(parts))
        for layer in LAYERS:
            if len(features[layer]) != len(parts) or not np.isfinite(features[layer]).all():
                raise ValueError(f"invalid representation in {item['id']}")
            rows[layer].append(features[layer])
        if index % 50 == 0 or index == len(inputs):
            print(source.name, index, sum(counts), round(sum(times), 2), flush=True)
    np.savez(
        output,
        model=encoder.fingerprint,
        inputs=digest(source),
        counts=counts,
        seconds=times,
        **{f"layer{layer}": np.vstack(values) for layer, values in rows.items()},
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", type=Path)
    parser.add_argument("split", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    start = time.perf_counter()
    encoder = Encoder(args.model)
    print("encoder", encoder.fingerprint, "loaded in", time.perf_counter() - start, flush=True)
    for name in ("train",) if args.smoke else ("train", "dev"):
        encode(
            encoder,
            args.split / f"{name}-issues.jsonl",
            args.output / f"{name}.npz",
            3 if args.smoke else None,
        )


if __name__ == "__main__":
    main()
