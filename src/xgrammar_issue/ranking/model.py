"""Portable linear ranker and source-grounded selection. No pickled estimators."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np

from ..evidence import FIELDS, Segment, resolve_references
from ..extraction import result_record
from .candidates import candidates
from .encoder import LAYERS, WIDTH, Encoder
from .signals import Signal, structure


def normalize(features: np.ndarray, mean: np.ndarray, scale: np.ndarray) -> np.ndarray:
    centered = np.clip((features - mean) / scale, -8, 8)
    norm = np.linalg.norm(centered, axis=1, keepdims=True)
    return 3 * centered / np.maximum(norm, 1e-8)


def select(item: dict, parts: list[Segment], scores: np.ndarray, thresholds: np.ndarray) -> dict:
    """Quote in source order. The separate ranking contains only accepted IDs."""
    if scores.shape != (len(parts), len(FIELDS)) or not np.isfinite(scores).all():
        raise ValueError("invalid ranker scores")
    refs = {}
    for field, column, threshold in zip(FIELDS, scores.T, thresholds, strict=True):
        order = np.argsort(-column, kind="stable")
        refs[field] = [parts[i].id for i in order if column[i] >= threshold]
    result = resolve_references(refs, parts, item["body"])
    row = result_record(
        item["id"], result, url=item.get("url") if isinstance(item.get("url"), str) else None
    )
    return {**row, "ranking": refs}


@dataclass(frozen=True)
class Head:
    fingerprint: str
    layer: int
    with_structure: bool
    mean: np.ndarray
    scale: np.ndarray
    weights: np.ndarray
    intercept: np.ndarray
    thresholds: np.ndarray

    def save(self, path: Path) -> None:
        np.savez_compressed(path, version=1, fields=FIELDS, **vars(self))

    @classmethod
    def load(cls, path: Path) -> Head:
        with np.load(path, allow_pickle=False) as data:
            if int(data["version"]) != 1 or tuple(data["fields"]) != FIELDS:
                raise ValueError("unexpected head format or field order")
            head = cls(
                str(data["fingerprint"]),
                int(data["layer"]),
                bool(data["with_structure"]),
                data["mean"],
                data["scale"],
                data["weights"],
                data["intercept"],
                data["thresholds"],
            )
        width = 2 * WIDTH
        expected = width + len(Signal) * head.with_structure
        if head.layer not in LAYERS or head.weights.shape != (len(FIELDS), expected):
            raise ValueError("unexpected head dimensions")
        for array, size in (
            (head.mean, width),
            (head.scale, width),
            (head.intercept, len(FIELDS)),
            (head.thresholds, len(FIELDS)),
        ):
            if array.shape != (size,) or not np.isfinite(array).all():
                raise ValueError("invalid ranker parameters")
        if not np.isfinite(head.weights).all() or (head.scale <= 0).any():
            raise ValueError("invalid ranker weights or scale")
        return head

    def scores(self, hidden: np.ndarray, signals: np.ndarray) -> np.ndarray:
        matrix = normalize(hidden, self.mean, self.scale)
        if self.with_structure:
            matrix = np.column_stack((matrix, signals))
        return matrix @ self.weights.T + self.intercept


class Ranker:
    def __init__(self, encoder: Encoder, head: Head):
        if encoder.fingerprint != head.fingerprint:
            raise ValueError("head and local Qwen checkpoint do not match")
        self.encoder = encoder
        self.head = head

    def score(self, body: str, parts: list[Segment]) -> np.ndarray:
        layer = self.head.layer
        hidden = self.encoder.features(parts, (layer,))[layer]
        return self.head.scores(hidden, structure(body, parts))

    def predict(self, item: dict) -> dict:
        parts = candidates(item["body"])
        return select(item, parts, self.score(item["body"], parts), self.head.thresholds)
