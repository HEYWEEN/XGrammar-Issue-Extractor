"""Fine-grained source spans with stable IDs and Python character offsets."""

from __future__ import annotations

import re
from collections.abc import Iterator

from ..evidence import Segment

MAX_CHARS = 240
_BOUNDARY = re.compile(r"(?<=[.!?])\s+(?=[A-Z])|(?<=[。！？])\s*")
_FENCE = re.compile(r"^[ \t]{0,3}(\x60{3,}|~{3,})")
_SHELL = re.compile(r"^\s*(?:[$#>] |[a-z][\w.-]* (?:--?[\w-]|/))")


def _sentences(line: str, literal: bool) -> Iterator[tuple[int, int]]:
    start = 0
    if not literal:
        for boundary in _BOUNDARY.finditer(line):
            yield start, boundary.start()
            start = boundary.end()
    yield start, len(line)


def _chunks(line: str, start: int, end: int) -> Iterator[tuple[int, int]]:
    while start < end:
        stop = min(end, start + MAX_CHARS)
        if stop < end:
            space = line.rfind(" ", start + MAX_CHARS // 2, stop + 1)
            if space > start:
                stop = space
        fragment = line[start:stop]
        left = start + len(fragment) - len(fragment.lstrip())
        right = start + len(fragment.rstrip())
        if left < right:
            yield left, right
        start = stop


def candidates(body: str) -> list[Segment]:
    """Cover every non-space character once, including headers and fenced code."""
    spans = []
    offset = 0
    fence = None
    for line in body.splitlines(keepends=True):
        opening = _FENCE.match(line)
        literal = bool(fence or opening or _SHELL.match(line))
        if fence:
            stripped = line.strip()
            if len(stripped) >= len(fence) and set(stripped) == {fence[0]}:
                fence = None
        elif opening:
            fence = opening[1]
        for first, last in _sentences(line, literal):
            for start, stop in _chunks(line, first, last):
                spans.append(
                    Segment(len(spans) + 1, offset + start, offset + stop, line[start:stop])
                )
        offset += len(line)
    return spans
