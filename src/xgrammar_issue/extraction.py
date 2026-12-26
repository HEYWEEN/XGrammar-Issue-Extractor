"""Extract one Issue without coupling inference to a file format or a device."""

from __future__ import annotations

import json
from typing import Protocol

from .evidence import ErrorDetail, ResolutionResult, Segment, resolve_references, segment_body


class IssueGenerator(Protocol):
    def generate(self, segments: list[Segment]) -> str:
        """Return the model's JSON text or raise RecordError for a recoverable failure."""
        ...


class RecordError(Exception):
    """A recoverable failure specific to the current report."""

    def __init__(self, code: str, detail: str) -> None:
        super().__init__(detail)
        self.code = code


def parse_json(text: str, error_code: str) -> object:
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise RecordError(error_code, exc.msg) from exc
    except (ValueError, RecursionError) as exc:
        # json.loads may reject excessively long numbers or deeply nested input.
        raise RecordError(error_code, str(exc)) from exc


def result_record(
    issue_id: int | str | None,
    result: ResolutionResult,
    *,
    line_number: int | None = None,
    url: str | None = None,
) -> dict[str, object]:
    """Use one wire format for the CLI, model benchmarks and the heading baseline."""
    record: dict[str, object] = {}
    if line_number is not None:
        record["line_number"] = line_number
    record["id"] = issue_id
    for name, segments in result.evidence.items():
        # The section heading is model context, never part of the quoted evidence.
        record[name] = [
            {"id": part.id, "start": part.start, "end": part.end, "text": part.text}
            for part in segments
        ]
    record["status"] = "needs_review" if result.errors else "ok"
    record["errors"] = result.errors
    if url is not None:
        record["url"] = url
    return record


def review_record(
    line_number: int,
    error: ErrorDetail,
    *,
    issue_id: int | str | None = None,
    url: str | None = None,
) -> dict[str, object]:
    return result_record(
        issue_id, ResolutionResult(errors=[error]), line_number=line_number, url=url
    )


def _valid_text(value: str) -> bool:
    # Escaped lone surrogate code points survive JSON decoding but cannot be
    # passed to a UTF-8 tokenizer or written back to a UTF-8 output file.
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def _extract_body(body: str, model: IssueGenerator, *, include_headings: bool) -> ResolutionResult:
    segments = segment_body(body, include_headings=include_headings)
    if not segments:
        return ResolutionResult(errors=[{"code": "empty_issue_body"}])
    try:
        answer = parse_json(model.generate(segments), "invalid_generated_json")
    except RecordError as error:
        return ResolutionResult(errors=[{"code": error.code, "detail": str(error)}])
    return resolve_references(answer, segments, body)


def extract_record(
    item: object, model: IssueGenerator, *, line_number: int, include_headings: bool = False
) -> dict[str, object]:
    """Validate and extract a single record. Unexpected model and I/O failures propagate."""
    if not isinstance(item, dict):
        return review_record(line_number, {"code": "invalid_record"})

    issue_id = item.get("id")
    if isinstance(issue_id, str) and not _valid_text(issue_id):
        return review_record(line_number, {"code": "invalid_unicode", "field": "id"})
    if type(issue_id) is not int and not (isinstance(issue_id, str) and issue_id):
        issue_id = None
    body = item.get("body")
    if issue_id is None or not isinstance(body, str):
        return review_record(
            line_number, {"code": "missing_or_invalid_id_or_body"}, issue_id=issue_id
        )

    url = item.get("url") if isinstance(item.get("url"), str) else None
    for name, value in (("url", url), ("body", body)):
        if value is not None and not _valid_text(value):
            return review_record(
                line_number, {"code": "invalid_unicode", "field": name}, issue_id=issue_id
            )

    resolved = _extract_body(body, model, include_headings=include_headings)
    return result_record(issue_id, resolved, line_number=line_number, url=url)
