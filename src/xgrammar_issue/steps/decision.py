"""Inference-only step decisions. Parameters are plain numbers, never pickled estimators."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from ..evidence import FIELDS, Segment
from ..ranking.model import select
from ..step_policy import STEPS
from .context import Context

STEP = FIELDS.index(STEPS)


@dataclass(frozen=True)
class Classifier:
    center: np.ndarray
    scale: np.ndarray
    coefficients: tuple[np.ndarray, ...]
    intercepts: tuple[np.ndarray, ...]

    def __post_init__(self) -> None:
        if len(self.coefficients) not in (1, 2):
            raise ValueError("unsupported network depth")
        if (
            self.center.ndim != 1
            or self.scale.shape != self.center.shape
            or (self.scale <= 0).any()
        ):
            raise ValueError("invalid feature normalization")
        arrays = (self.center, self.scale, *self.coefficients, *self.intercepts)
        if not all(np.isfinite(value).all() for value in arrays):
            raise ValueError("nonfinite classifier parameter")
        width = len(self.center)
        for matrix, bias in zip(self.coefficients, self.intercepts, strict=True):
            if bias.ndim != 1 or matrix.shape != (width, len(bias)):
                raise ValueError("invalid classifier dimensions")
            width = len(bias)
        if width != 1:
            raise ValueError("expected a binary classifier")

    def logits(self, features: np.ndarray) -> np.ndarray:
        values = (features - self.center) / self.scale
        for i, (weight, bias) in enumerate(zip(self.coefficients, self.intercepts, strict=True)):
            if i:
                values = np.tanh(values)
            values = values @ weight + bias
        return values[..., 0]

    def record(self) -> dict:
        return {
            "center": self.center.tolist(),
            "scale": self.scale.tolist(),
            "coefficients": [w.tolist() for w in self.coefficients],
            "intercepts": [b.tolist() for b in self.intercepts],
        }

    @classmethod
    def from_record(cls, data: dict) -> Classifier:
        return cls(
            np.asarray(data["center"], dtype=float),
            np.asarray(data["scale"], dtype=float),
            tuple(np.asarray(w, dtype=float) for w in data["coefficients"]),
            tuple(np.asarray(b, dtype=float) for b in data["intercepts"]),
        )


@dataclass(frozen=True)
class Decision:
    document: float
    scores: np.ndarray


@dataclass(frozen=True)
class Policy:
    gate: Classifier
    selector: Classifier
    report_cut: float
    span_cut: float

    def score(self, context: Context) -> Decision:
        return Decision(
            float(self.gate.logits(context.report)), self.selector.logits(context.spans)
        )

    def record(self) -> dict:
        return {
            "gate": self.gate.record(),
            "selector": self.selector.record(),
            "report_cut": self.report_cut,
            "span_cut": self.span_cut,
        }

    @classmethod
    def from_record(cls, data: dict) -> Policy:
        cuts = np.array([data["report_cut"], data["span_cut"]], dtype=float)
        if not np.isfinite(cuts).all():
            raise ValueError("invalid decision threshold")
        return cls(
            Classifier.from_record(data["gate"]),
            Classifier.from_record(data["selector"]),
            float(cuts[0]),
            float(cuts[1]),
        )

    @classmethod
    def load(cls, path: Path) -> Policy:
        return cls.from_record(json.loads(path.read_text(encoding="utf-8")))


def resolve(
    item: dict,
    parts: list[Segment],
    base: np.ndarray,
    thresholds: np.ndarray,
    policy: Policy,
    decision: Decision,
    *,
    use_gate: bool = True,
) -> dict:
    """Only the step column can change. Return a reason even for an empty step list."""
    if not np.isfinite(decision.document) or not np.isfinite(decision.scores).all():
        raise ValueError("nonfinite step decision")
    blocked = use_gate and decision.document < policy.report_cut
    scores = base.copy()
    scores[:, STEP] = decision.scores
    cuts = thresholds.copy()
    cuts[STEP] = np.inf if blocked else policy.span_cut
    row = select(item, parts, scores, cuts)
    reason = "below_report_threshold" if blocked else "below_span_threshold"
    row["step_decision"] = "selected" if row[STEPS] else reason
    return row
