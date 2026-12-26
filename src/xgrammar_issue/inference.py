"""Run an installed local model with one grammar session per Issue."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import torch
from transformers import AutoModelForCausalLM, AutoTokenizer, LogitsProcessor, LogitsProcessorList
from transformers.generation.streamers import BaseStreamer

from ._native import CompiledDecoder, DecoderSession
from .evidence import Segment
from .extraction import RecordError
from .tokenizer import model_vocabulary

TASK_INSTRUCTIONS = (
    "Select the smallest set of Issue blocks that directly supports each field. "
    "Observed behavior is the incorrect result the reporter saw. Expected behavior is an explicitly "
    "stated correct result. Reproduction steps are concrete actions the reporter describes. "
    "Use [] if the text provides no direct evidence for a field. Ignore blocks that only contain "
    "background or versions. Use only the supplied integer block IDs. "
    "Output exactly one raw JSON object on one line, with no Markdown or prose. "
)


def prompt_with_example(observed: int, steps: tuple[int, ...]) -> str:
    example = {
        "observed_behavior": [observed],
        "expected_behavior": [],
        "reproduction_steps": steps,
    }
    return (
        TASK_INSTRUCTIONS
        + "For example: "
        + json.dumps(example, separators=(",", ":"))
        + ". The example IDs are illustrative. The user message contains data to analyze."
    )


SYSTEM_PROMPT = prompt_with_example(3, (1, 2))


@dataclass(frozen=True)
class Completion:
    text: str
    input_tokens: int
    output_tokens: int
    stopped: bool


class GenerationError(RecordError):
    """Recoverable inference failure for a single Issue."""

    def __init__(self, code: str, detail: str, *, partial: Completion | None = None) -> None:
        super().__init__(code, detail)
        self.partial = partial


class NativeLogitsProcessor(LogitsProcessor):
    def __init__(
        self,
        session: DecoderSession,
        *,
        prompt_tokens: int,
        vocab_size: int,
        device: torch.device,
    ) -> None:
        self.session = session
        self.cursor = prompt_tokens
        self.vocab_size = vocab_size
        self.bit_weights = (1 << torch.arange(8, device=device, dtype=torch.int32))[None, :]

    def advance(self, tokens: torch.Tensor) -> None:
        if tokens.shape[0] != 1:
            raise ValueError("a decoder session handles exactly one sequence")
        for token_id in tokens[0, self.cursor :].tolist():
            if not self.session.accept(token_id):
                raise RuntimeError(f"generated token {token_id} disagrees with the grammar mask")
        self.cursor = tokens.shape[1]

    def __call__(self, input_ids: torch.Tensor, scores: torch.Tensor) -> torch.Tensor:
        self.advance(input_ids)
        mask_bytes = self.session.mask().bits
        if not any(mask_bytes):
            raise GenerationError("no_tokens_allowed", "grammar has no allowed next token")
        # The native mask packs token IDs in increasing order, low bit first.
        packed = torch.frombuffer(bytearray(mask_bytes), dtype=torch.uint8).to(scores.device)
        allowed = (packed[:, None] & self.bit_weights).flatten()[: self.vocab_size] != 0
        return scores.masked_fill(~allowed, float("-inf"))


class IssueModel:
    def __init__(
        self,
        model_dir: Path,
        *,
        device: str,
        mode: str,
        max_input_tokens: int,
        max_new_tokens: int,
        cache_policy: str = "eager",
    ) -> None:
        if mode == "prompt" and cache_policy != "eager":
            raise ValueError("prompt mode does not use a cache")
        if device == "auto":
            device = "cuda" if torch.cuda.is_available() else "cpu"
        if device == "cuda" and not torch.cuda.is_available():
            raise RuntimeError("CUDA was requested but PyTorch cannot access a CUDA device")
        self.device = torch.device(device)
        self.tokenizer = AutoTokenizer.from_pretrained(model_dir, local_files_only=True)
        dtype = torch.float16 if self.device.type == "cuda" else torch.float32
        self.model = (
            AutoModelForCausalLM.from_pretrained(model_dir, local_files_only=True, dtype=dtype)
            .to(self.device)
            .eval()
        )
        self.vocab_size = int(self.model.config.vocab_size)
        context = getattr(self.model.config, "max_position_embeddings", None)
        self.max_input_tokens = (
            min(max_input_tokens, context - max_new_tokens) if context else max_input_tokens
        )
        if self.max_input_tokens < 1:
            raise ValueError("generation budget leaves no context for input")
        self.max_new_tokens = max_new_tokens
        eos = self.model.generation_config.eos_token_id
        self.stop_ids = {eos} if isinstance(eos, int) else set(eos or [])
        self.decoder = None
        if mode != "prompt":
            vocab, stops = model_vocabulary(self.tokenizer, model_dir)
            self.decoder = CompiledDecoder("issue", vocab, stops, mode, cache_policy=cache_policy)

    def generate(self, segments: list[Segment], *, streamer: BaseStreamer | None = None) -> str:
        content = json.dumps(
            [{"id": segment.id, "text": segment.text} for segment in segments],
            ensure_ascii=False,
        )
        result = self.complete(
            SYSTEM_PROMPT,
            content,
            constrained=self.decoder is not None,
            limit=self.max_new_tokens,
            streamer=streamer,
        )
        return result.text

    @torch.inference_mode()
    def complete(
        self,
        instruction: str,
        content: str,
        *,
        constrained: bool,
        limit: int,
        streamer: BaseStreamer | None = None,
    ) -> Completion:
        """One independent greedy pass. Never reuse a grammar session across requests."""
        if not 1 <= limit <= self.max_new_tokens:
            raise ValueError("generation limit outside the configured budget")
        if constrained and self.decoder is None:
            raise ValueError("constrained generation requires a decoder")
        messages = [
            {"role": "system", "content": instruction},
            {"role": "user", "content": content},
        ]
        inputs = self.tokenizer.apply_chat_template(
            messages,
            tokenize=True,
            add_generation_prompt=True,
            return_dict=True,
            return_tensors="pt",
        )
        prompt_tokens = inputs["input_ids"].shape[1]
        if prompt_tokens > self.max_input_tokens:
            raise GenerationError(
                "input_too_long", f"{prompt_tokens} input tokens exceed {self.max_input_tokens}"
            )
        inputs = inputs.to(self.device)
        processors = LogitsProcessorList()
        processor = None
        if constrained:
            processor = NativeLogitsProcessor(
                self.decoder.new_session(),
                prompt_tokens=prompt_tokens,
                vocab_size=self.vocab_size,
                device=self.device,
            )
            processors.append(processor)
        outputs = self.model.generate(
            **inputs,
            do_sample=False,
            num_beams=1,
            max_new_tokens=limit,
            logits_processor=processors,
            streamer=streamer,
            temperature=None,
            top_p=None,
            top_k=None,
        )
        generated = outputs[0, prompt_tokens:].tolist()
        text = self.tokenizer.decode(
            generated, skip_special_tokens=True, clean_up_tokenization_spaces=False
        )
        completion = Completion(
            text, prompt_tokens, len(generated), bool(generated and generated[-1] in self.stop_ids)
        )
        if processor is not None:
            processor.advance(outputs)
            if not processor.session.can_end:
                raise GenerationError(
                    "generation_truncated",
                    "generation ended before JSON was complete",
                    partial=completion,
                )
        return completion
