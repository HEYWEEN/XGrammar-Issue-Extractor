"""Build label-free context from a single report. No context crosses an Issue boundary."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from ..ranking.signals import Signal


@dataclass(frozen=True)
class Context:
    report: np.ndarray
    spans: np.ndarray


def support(scores: np.ndarray) -> np.ndarray:
    """Summarize strong evidence without letting a long log dominate by summation."""
    ordered = np.sort(scores, axis=0)[::-1]
    pair = np.minimum(scores[1:], scores[:-1])
    best_pair = pair.max(axis=0) if len(pair) else np.minimum(scores[0], 0)
    return np.concatenate(
        (
            ordered[0],
            ordered[:3].mean(axis=0),
            best_pair,
            scores.mean(axis=0),
            (scores > 0).mean(axis=0),
        )
    )


def neighborhood(scores: np.ndarray, signals: np.ndarray) -> np.ndarray:
    # A missing neighbor gets zero evidence and a separate boundary indicator.
    n = len(scores)
    padded = np.pad(scores, ((2, 2), (0, 0)))
    previous = padded[1 : n + 1]
    following = padded[3 : n + 3]
    nearby = np.maximum.reduce([padded[:n], previous, following, padded[4:]])
    edges = np.arange(n)
    new_paragraph = signals[:, Signal.PARAGRAPH]
    return np.column_stack(
        (
            previous,
            following,
            nearby[:, 2::3],
            np.minimum(previous[:, 2::3], following[:, 2::3]),
            edges == 0,
            edges == n - 1,
            np.r_[new_paragraph[1:], 1],
        )
    )


def make_context(scores: np.ndarray, signals: np.ndarray, *, neighbors: bool) -> Context:
    if scores.ndim != 2 or scores.shape[1] not in (3, 6) or not len(scores):
        raise ValueError("expected three scores per head and at least one candidate")
    if signals.shape != (len(scores), len(Signal)) or not np.isfinite(scores).all():
        raise ValueError("invalid scores or structural features")
    # One step column per base head. The other two fields help separate actions from outcomes.
    step = scores[:, 2::3]
    cues = signals[
        :,
        [
            Signal.SECTION,
            Signal.ACTION,
            Signal.LIST,
            Signal.COMMAND,
            Signal.LOG,
            Signal.TRIGGER,
            Signal.EXPECT,
            Signal.OBSERVE,
        ],
    ]
    best = np.argmax(step.mean(axis=1))
    report = np.concatenate(
        ([np.log1p(len(step))], support(step), scores[best], cues.max(axis=0), cues.mean(axis=0))
    )
    spans = np.column_stack((scores, signals))
    if neighbors:
        spans = np.column_stack((spans, neighborhood(scores, signals)))
    return Context(report, spans)
