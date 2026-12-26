"""Show prioritized verbatim excerpts from a local Markdown issue under a reading budget."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

from .evidence import FIELDS, Segment
from .ranking.candidates import candidates
from .ranking.encoder import Encoder
from .ranking.model import Head, Ranker
from .step_policy import STEPS


def excerpts(parts: list[Segment], scores: np.ndarray, threshold: float, budget: int) -> list[dict]:
    """Apply the study's pre-threshold ordering. Only the last quote can be partial."""
    if budget <= 0 or scores.shape != (len(parts),) or not np.isfinite(scores).all():
        raise ValueError("expected a positive budget and a finite score per candidate")
    output = []
    for index in np.argsort(-scores, kind="stable"):
        part = parts[index]
        quote = part.text[:budget]
        output.append(
            {
                "id": part.id,
                "start": part.start,
                "end": part.start + len(quote),
                "text": quote,
                "partial": len(quote) < len(part.text),
                "above_threshold": bool(scores[index] >= threshold),
            }
        )
        budget -= len(quote)
        if budget == 0:
            break
    return output


def reading_guide(body: str, ranker: Ranker, budget: int) -> dict:
    parts = candidates(body)
    if not parts:
        raise ValueError("empty issue body")
    field = FIELDS.index(STEPS)
    scores = ranker.score(body, parts)[:, field]
    threshold = ranker.head.thresholds[field]
    quotes = excerpts(parts, scores, threshold, budget)
    return {
        "budget": budget,
        "characters": sum(len(row["text"]) for row in quotes),
        "abstained": bool(scores.max() < threshold),
        "reading_order": quotes,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir", type=Path, required=True)
    parser.add_argument("--head", type=Path, required=True)
    parser.add_argument(
        "--input", type=Path, required=True, help="one UTF-8 Issue body, without JSON wrapping"
    )
    parser.add_argument("--budget", type=int, default=300, help="maximum excerpt characters")
    args = parser.parse_args()
    if args.budget < 1:
        parser.error("--budget must be positive")
    try:
        # Universal-newline conversion would silently move CRLF source offsets.
        body = args.input.read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError) as error:
        parser.error(str(error))
    if not body.strip():
        parser.error("input must contain an Issue body")
    head = Head.load(args.head)
    result = reading_guide(body, Ranker(Encoder(args.model_dir), head), args.budget)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
