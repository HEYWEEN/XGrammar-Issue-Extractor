"""Split raw Issue bodies into stable spans and resolve generated references."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

FIELDS = ("observed_behavior", "expected_behavior", "reproduction_steps")
_FENCE = re.compile(r"^[ \t]{0,3}([\x60~])\1{2,}")
_HEADING = re.compile(r"^[ \t]{0,3}#{1,6}[ \t]+")
_LIST_ITEM = re.compile(r"^[ \t]*(?:[-+*]|\d+[.)])[ \t]+")


@dataclass(frozen=True)
class Segment:
    id: int
    start: int
    end: int
    text: str
    heading: str | None = None


def _closes_fence(line: str, fence: tuple[str, int]) -> bool:
    marker, length = fence
    stripped = line.strip()
    return len(stripped) >= length and set(stripped) == {marker}


def _trimmed_segment(
    body: str, start: int | None, end: int, segment_id: int, heading: str | None
) -> Segment | None:
    if start is None:
        return None
    raw = body[start:end]
    left = start + len(raw) - len(raw.lstrip())
    right = start + len(raw.rstrip())
    if right <= left:
        return None
    return Segment(segment_id, left, right, body[left:right], heading)


def _heading_parts(line: str, line_start: int, offset: int) -> tuple[str, int | None]:
    """Keep an ATX title as context. Quote only content after an explicit label."""
    title = line[offset:]
    match = re.match(r"([^:：]+)(?::[ \t]+|：[ \t]*)(\S.*)", title)
    if not match:
        return title.strip(), None
    return match[1].strip(), line_start + offset + match.start(2)


def segment_body(body: str, *, include_headings: bool = False) -> list[Segment]:
    segments: list[Segment] = []
    start: int | None = None
    heading = None
    cursor = 0
    fence: tuple[str, int] | None = None

    def flush(end: int) -> None:
        nonlocal start
        segment = _trimmed_segment(body, start, end, len(segments) + 1, heading)
        if segment is not None:
            segments.append(segment)
        start = None

    for line in body.splitlines(keepends=True):
        line_start, cursor = cursor, cursor + len(line)
        if fence is not None:
            if _closes_fence(line, fence):
                flush(cursor)
                fence = None
            continue

        opening = _FENCE.match(line)
        match = _HEADING.match(line)
        if opening is not None:
            flush(line_start)
            start = line_start
            marker = opening[1]
            fence = marker, len(opening.group().lstrip())
        elif match or not line.strip():
            flush(line_start)
            if include_headings and match:
                heading, start = _heading_parts(line, line_start, match.end())
                flush(cursor)
        elif _LIST_ITEM.match(line) or start is None:
            flush(line_start)
            start = line_start

    flush(cursor)
    return segments


ErrorDetail = dict[str, str | int]


@dataclass
class ResolutionResult:
    evidence: dict[str, list[Segment]] = field(
        default_factory=lambda: {name: [] for name in FIELDS}
    )
    errors: list[ErrorDetail] = field(default_factory=list)


def resolve_references(answer: object, segments: list[Segment], body: str) -> ResolutionResult:
    """Resolve valid IDs even when another field requires manual review."""
    result = ResolutionResult()
    if not isinstance(answer, dict) or set(answer) != set(FIELDS):
        result.errors.append({"code": "invalid_fields"})
        return result

    by_id = {segment.id: segment for segment in segments}
    for name in FIELDS:
        ids = answer[name]
        # JSON booleans become Python bool, a subclass of int but never a valid ID.
        if not isinstance(ids, list) or any(type(value) is not int for value in ids):
            result.errors.append({"code": "invalid_reference_list", "field": name})
            continue
        for segment_id in sorted(set(ids)):
            segment = by_id.get(segment_id)
            if segment is None:
                result.errors.append(
                    {"code": "unknown_segment_id", "field": name, "value": segment_id}
                )
                continue
            if body[segment.start : segment.end] != segment.text:
                raise RuntimeError("a segment does not match its source range")
            result.evidence[name].append(segment)
    return result
