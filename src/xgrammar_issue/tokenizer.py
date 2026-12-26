"""Bridge between a Hugging Face ByteLevel BPE tokenizer and byte masks."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def _byte_decoder() -> dict[str, int]:
    # ByteLevel encodes visible Latin-1 bytes directly and maps the remainder
    # to code points above 255. Inverting it preserves incomplete UTF-8 tokens.
    visible = [*range(33, 127), *range(161, 173), *range(174, 256)]
    direct = set(visible)
    remaining = [value for value in range(256) if value not in direct]
    result = {chr(value): value for value in visible}
    result.update((chr(256 + index), value) for index, value in enumerate(remaining))
    return result


def byte_vocabulary(tokenizer: Any, logits_size: int) -> list[bytes | None]:
    backend = getattr(tokenizer, "backend_tokenizer", None)
    if backend is None:
        raise ValueError("a fast Hugging Face ByteLevel tokenizer is required")
    settings = json.loads(backend.to_str())
    decoder_type = (settings.get("decoder") or {}).get("type")
    model_type = (settings.get("model") or {}).get("type")
    if (decoder_type, model_type) != ("ByteLevel", "BPE"):
        raise ValueError(f"unsupported tokenizer: decoder={decoder_type}, model={model_type}")
    if logits_size < 1:
        raise ValueError("model logits size must be positive")
    vocab: list[bytes | None] = [None] * logits_size
    decoder = _byte_decoder()
    excluded_ids = {
        *(item["id"] for item in settings.get("added_tokens", ())),
        *getattr(tokenizer, "all_special_ids", ()),
    }
    for symbol, token_id in backend.get_vocab(with_added_tokens=False).items():
        if token_id in excluded_ids:
            continue
        if not 0 <= token_id < logits_size:
            raise ValueError(f"token ID {token_id} exceeds model logits size")
        try:
            encoded = bytes(decoder[character] for character in symbol)
        except KeyError as error:
            raise ValueError(f"token ID {token_id} is not valid ByteLevel BPE") from error
        if not encoded:
            raise ValueError(f"token ID {token_id} has an empty ByteLevel representation")
        vocab[token_id] = encoded
    return vocab


def model_vocabulary(tokenizer: Any, model_directory: Path) -> tuple[list[bytes | None], list[int]]:
    model_config = json.loads((model_directory / "config.json").read_text(encoding="utf-8"))
    generation_file = model_directory / "generation_config.json"
    generation = (
        json.loads(generation_file.read_text(encoding="utf-8")) if generation_file.is_file() else {}
    )
    stop_ids = generation.get("eos_token_id", model_config.get("eos_token_id"))
    if isinstance(stop_ids, int):
        stop_ids = [stop_ids]
    if not stop_ids:
        raise ValueError("the model must specify eos_token_id")
    return byte_vocabulary(tokenizer, int(model_config["vocab_size"])), stop_ids
