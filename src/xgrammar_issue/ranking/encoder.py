"""Frozen causal features. One transformer pass per window, no vocabulary projection."""

from __future__ import annotations

import hashlib
from collections.abc import Iterator
from pathlib import Path

import numpy as np

from ..evidence import Segment

LAYERS = (16, 24)
WINDOW = 1024
WIDTH = 896


def fingerprint(directory: Path) -> str:
    """Bind a trained head to the actual tokenizer, config and base weights."""
    hasher = hashlib.sha256()
    for name in ("config.json", "tokenizer.json", "tokenizer_config.json", "model.safetensors"):
        with (directory / name).open("rb") as source:
            for chunk in iter(lambda: source.read(1 << 20), b""):
                hasher.update(chunk)
    return hasher.hexdigest()


def windows(
    encoded: list[list[int]], newline: int
) -> Iterator[tuple[list[int], list[tuple[int, int]]]]:
    ids = []
    spans = []
    for tokens in encoded:
        if not 0 < len(tokens) < WINDOW:
            raise ValueError("unexpected candidate length for the configured tokenizer")
        if len(ids) + len(tokens) + 1 > WINDOW:
            yield ids, spans
            ids, spans = [], []
        start = len(ids)
        ids.extend(tokens)
        spans.append((start, len(ids)))
        ids.append(newline)
    if ids:
        yield ids, spans


class Encoder:
    def __init__(self, directory: Path):
        import torch
        from transformers import AutoModel, AutoTokenizer

        self.fingerprint = fingerprint(directory)
        self.tokenizer = AutoTokenizer.from_pretrained(directory, local_files_only=True)
        self.model = AutoModel.from_pretrained(
            directory, dtype=torch.float32, local_files_only=True
        )
        self.model.eval()
        cfg = self.model.config
        if (cfg.model_type, cfg.num_hidden_layers, cfg.hidden_size) != ("qwen2", 24, WIDTH):
            raise ValueError("expected Qwen2.5-0.5B-Instruct")
        (self.newline,) = self.tokenizer.encode("\n", add_special_tokens=False)

    def features(
        self, parts: list[Segment], layers: tuple[int, ...] = LAYERS
    ) -> dict[int, np.ndarray]:
        import torch

        encoded = self.tokenizer([part.text for part in parts], add_special_tokens=False)[
            "input_ids"
        ]
        features = {layer: [] for layer in layers}
        with torch.inference_mode():
            for ids, spans in windows(encoded, self.newline):
                states = self.model(
                    torch.tensor([ids]), use_cache=False, output_hidden_states=True
                ).hidden_states
                for layer in layers:
                    values = states[layer][0]
                    for start, end in spans:
                        # The mean retains local words. The final token can also see the left context.
                        row = torch.cat((values[start:end].mean(dim=0), values[end - 1]))
                        features[layer].append(row.numpy())
                del states
        return {layer: np.stack(rows) for layer, rows in features.items()}
