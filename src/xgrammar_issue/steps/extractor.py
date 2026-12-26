"""Two stage step extraction using the frozen encoder and two existing heads."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np

from ..ranking.candidates import candidates
from ..ranking.encoder import Encoder
from ..ranking.model import Head, Ranker
from ..ranking.signals import structure
from .context import make_context
from .decision import Policy, resolve


def load_heads(base: Path, config: dict) -> tuple[Head, Head]:
    development = (base / "development.json").read_bytes()
    if hashlib.sha256(development).hexdigest() != config["base"]:
        raise ValueError("unexpected ranking model metadata")
    expected = json.loads(development)["heads"]

    def read(name: str) -> Head:
        path = base / f"{name}.npz"
        if hashlib.sha256(path.read_bytes()).hexdigest() != expected[name]:
            raise ValueError(f"changed base head: {name}")
        return Head.load(path)

    return read("qwen16"), read("qwen24_structure")


class StepExtractor(Ranker):
    """Preserve the original fields and make one report-level decision for steps."""

    def __init__(self, encoder: Encoder, base: Path, parameters: Path):
        config = json.loads(parameters.read_text(encoding="utf-8"))
        auxiliary, primary = load_heads(base, config)
        super().__init__(encoder, primary)
        if auxiliary.fingerprint != encoder.fingerprint:
            raise ValueError("auxiliary head does not match encoder")
        self.auxiliary = auxiliary
        self.policy = Policy.from_record(config["methods"]["qwen"]["policy"])

    def predict(self, item: dict) -> dict:
        body = item["body"]
        parts = candidates(body)
        signals = structure(body, parts)
        hidden = self.encoder.features(parts)
        earlier = self.auxiliary.scores(hidden[self.auxiliary.layer], signals)
        original = self.head.scores(hidden[self.head.layer], signals)
        context = make_context(np.column_stack((earlier, original)), signals, neighbors=True)
        decision = self.policy.score(context)
        return resolve(item, parts, original, self.head.thresholds, self.policy, decision)
