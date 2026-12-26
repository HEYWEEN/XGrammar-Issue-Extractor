"""Deterministic signals shared by the action rule and supervised rankers."""

from __future__ import annotations

import re
from enum import IntEnum

import numpy as np

from ..evidence import Segment
from ..step_policy import section_steps

_LIST = re.compile(r"^(?:[-+*]|\d+[.)]|step\s*\d+[:.)]?)\s+", re.I)
_ACTION = re.compile(
    r"^(?:(?:first|then|next|finally|now)[,:]?\s+)?(?:open|start|launch|click|run|type|"
    r"select|try|add|go|set|change|install|create|save|load|enter|press|enable|disable|"
    r"build|configure|reproduce|remove|edit|copy|paste|use|connect|import|download|"
    r"upload|restart|stop|execute|call|send|update|delete|navigate|switch|close)\b",
    re.I,
)
_COMMAND = re.compile(
    r"^(?:\$\s+|>\s+|[\w./-]+(?:\s+[\w./-]+){0,2}\s+--?[a-zA-Z]|"
    r"(?:sudo|git|npm|docker|pip|python|make|curl|cd|java|mvn|bash)\s+)"
)
_LOG = re.compile(
    r"^(?:at\s+\S+\(|File \x22|(?:warn|error|debug|trace|info)\b|"
    r"\[?\d{2,4}[-:/]\d\d[-:/]|[\w./-]+(?:\s+\w+){0,2}:\s+\S)",
    re.I,
)
_TRIGGER = re.compile(
    r"\b(?:when(?:ever)?|after|while|if I|I (?:ran|run|tried|used|did)|"
    r"to reproduce|follow(?:ing)? steps|reproducible)\b",
    re.I,
)
_EXPECT = re.compile(r"\b(?:should|expected?|ought|supposed|would like|instead of)\b", re.I)
_OBSERVE = re.compile(
    r"\b(?:actual|fail(?:ed|s|ure)?|crash(?:es|ed)?|error|exception|"
    r"broken|hangs|doesn.t|cannot|unexpected|got|returns?)\b",
    re.I,
)


class Signal(IntEnum):
    SECTION = 0
    LIST = 1
    ACTION = 2
    COMMAND = 3
    LOG = 4
    TRIGGER = 5
    EXPECT = 6
    OBSERVE = 7
    POSITION = 8
    LENGTH = 9
    DIGITS = 10
    WORDS = 11
    PARAGRAPH = 12
    PREVIOUS_ACTION = 13
    PREVIOUS_LOG = 14


def structure(body: str, parts: list[Segment]) -> np.ndarray:
    sections = iter(section_steps(body))
    current = next(sections, None)
    matrix = np.zeros((len(parts), len(Signal)), dtype=float)
    for i, part in enumerate(parts):
        while current and current.end <= part.start:
            current = next(sections, None)
        text = part.text
        content = _LIST.sub("", text)
        row = matrix[i]
        row[Signal.SECTION] = current is not None and current.start < part.end
        row[Signal.LIST] = text != content
        row[Signal.ACTION] = bool(_ACTION.search(content))
        row[Signal.COMMAND] = bool(_COMMAND.search(content))
        row[Signal.LOG] = bool(_LOG.search(text))
        row[Signal.TRIGGER] = bool(_TRIGGER.search(text))
        row[Signal.EXPECT] = bool(_EXPECT.search(text))
        row[Signal.OBSERVE] = bool(_OBSERVE.search(text))
        row[Signal.POSITION] = part.start / len(body)
        row[Signal.LENGTH] = np.log1p(len(text)) / 6
        row[Signal.DIGITS] = sum(c.isdigit() for c in text) / len(text)
        row[Signal.WORDS] = sum(c.isalpha() for c in text) / len(text)
        row[Signal.PARAGRAPH] = i == 0 or body[parts[i - 1].end : part.start].count("\n") >= 2
        if i:
            previous = matrix[i - 1]
            row[Signal.PREVIOUS_ACTION] = max(previous[Signal.ACTION], previous[Signal.COMMAND])
            row[Signal.PREVIOUS_LOG] = previous[Signal.LOG]
    return matrix
