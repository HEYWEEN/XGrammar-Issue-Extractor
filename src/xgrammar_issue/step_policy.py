"""Use explicit sections as an optional alternative source of step references."""

from __future__ import annotations

import re

from .evidence import ResolutionResult, Segment, segment_body
from .extraction import result_record

STEPS = "reproduction_steps"
_STEP_TITLE = re.compile(
    r"(?:steps to reproduce(?: (?:the )?(?:issue|bug|problem))?|reproduction steps|"
    r"how to reproduce|steps to replicate|复现步骤|重现步骤|如何复现)",
    re.IGNORECASE,
)
_SECTION = re.compile(
    r"^(?:#{1,6}\s+.+|\*\*[^*]+\*\*:?|[^:：]{1,90}[:：]|"
    r"(?:actual|expected|observed) (?:behaviou?r|results?)|environment|logs?)$",
    re.IGNORECASE,
)


def _heading(line: str) -> str | None:
    title = line.strip().lstrip("#").strip(" \t*#：:")
    if _STEP_TITLE.fullmatch(title):
        return "steps"
    if _SECTION.fullmatch(line.strip()):
        return "other"
    return None


def section_steps(body: str) -> list[Segment]:
    """Keep whole source blocks. Ignore pseudo-headings inside fenced code."""
    selected = []
    in_steps = False
    cursor = 0
    for block in segment_body(body):
        # The default segmenter omits ATX titles but preserves offsets around them.
        for line in body[cursor : block.start].splitlines():
            if line.lstrip().startswith("#"):
                in_steps = _heading(line) == "steps"
        cursor = block.end
        lines = block.text.splitlines()
        heading = _heading(lines[0])
        if heading:
            in_steps = heading == "steps"
            if len(lines) == 1:
                continue
        if in_steps:
            selected.append(block)
    return selected


def section_prediction(item: dict) -> dict:
    evidence = ResolutionResult()
    evidence.evidence[STEPS] = section_steps(item["body"])
    return result_record(item["id"], evidence)


_DIAGNOSTIC_ROW = re.compile(
    r"(?:"
    r'["\']?[\w./-][\w ./()-]{0,60}["\']?:(?!//)(?:\s|$)'
    r"|\|?\s*[0-9a-fA-F]{4,16}:?(?:\s+[0-9a-fA-F]{2}){4}"
    r"|at\s+[\w.$<>]+\(.+\)"
    r'|File "[^"]+", line \d+'
    r")"
)


def diagnostic_block(text: str) -> bool:
    """Require a repeated output format, not merely a long or fenced excerpt."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    structured = sum(bool(_DIAGNOSTIC_ROW.match(line)) for line in lines)
    return structured >= 3 and 2 * structured >= len(lines)


def refine_steps(item: dict, prediction: dict, *, exclude_diagnostics: bool = True) -> dict:
    """Prefer an explicit section and record the source of the step decision.

    Apply this only to predictions made with default segmentation. Never fill a
    failed request with rule output or change the other two fields.
    """
    if item["id"] != prediction["id"]:
        raise ValueError("source and prediction IDs differ")
    if prediction["status"] != "ok":
        return prediction

    steps = section_prediction(item)[STEPS]
    if steps:
        source = "section"
    else:
        steps = prediction[STEPS]
        source = "model"
        if exclude_diagnostics:
            retained = [span for span in steps if not diagnostic_block(span["text"])]
            if len(retained) != len(steps):
                steps = retained
                source = "filtered_model"
    return {**prediction, STEPS: steps, "step_source": source}
