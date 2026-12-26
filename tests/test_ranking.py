"""Runtime invariants for the optional ranker, independent of the BEE corpus."""

import io
import json
import os
from pathlib import Path

import pytest

# Optional dependencies must be checked before importing the ranking modules.
# ruff: noqa: E402
np = pytest.importorskip("numpy")

from xgrammar_issue.evidence import FIELDS
from xgrammar_issue.ranking.__main__ import rank_stream
from xgrammar_issue.ranking.candidates import MAX_CHARS, candidates
from xgrammar_issue.ranking.encoder import WIDTH, WINDOW, Encoder, windows
from xgrammar_issue.ranking.model import Head, Ranker, select


def test_offsets_preserve_code_unicode_and_long_lines():
    body = "🚀。\r\n~~~\nRun. Next\n~~~\n" + "abc " * 200 + "🙂" * 500
    parts = candidates(body)
    assert parts[2].text == "Run. Next"
    assert all(body[p.start : p.end] == p.text and len(p.text) <= MAX_CHARS for p in parts)
    assert "".join(body.split()) == "".join("".join(p.text.split()) for p in parts)
    assert all(left.end <= right.start for left, right in zip(parts, parts[1:], strict=False))


def test_windowing_does_not_split_or_omit_candidates():
    data = [[4] * (WINDOW - 2), [8], [3, 1]]
    groups = list(windows(data, 0))
    assert len(groups) == 2
    assert [ids[i:j] for ids, spans in groups for i, j in spans] == data
    with pytest.raises(ValueError):
        list(windows([[1] * WINDOW], 0))


def test_multi_label_selection_orders_reading_separately():
    item = {"id": 2, "body": "alpha\nbeta\nextra"}
    scores = np.array([[1, 2, 3], [1, 1, 4], [0, 0, 0]])
    row = select(item, candidates(item["body"]), scores, np.array([1, 3, 2]))
    assert row["ranking"] == dict(zip(FIELDS, [[1, 2], [], [2, 1]], strict=True))
    assert [p["text"] for p in row[FIELDS[2]]] == ["alpha", "beta"]


def test_bad_rows_are_isolated():
    class EmptyResult:
        def predict(self, item):
            return select(item, candidates(item["body"]), np.zeros((1, 3)), np.ones(3))

    stream = io.BytesIO(b'\xff\n{\n{"id":1,"body":"\\udfff"}\n{"id":"good","body":"OK"}\n')
    output = io.StringIO()
    assert rank_stream(stream, output, EmptyResult()) == {"ok": 1, "needs_review": 3}
    rows = list(map(json.loads, output.getvalue().splitlines()))
    assert [row["errors"][0]["code"] for row in rows[:-1]] == [
        "invalid_utf8",
        "invalid_json_line",
        "invalid_unicode",
    ]
    assert rows[-1]["line_number"] == 4


def test_head_rejects_nonfinite_values_and_invalid_checkpoints(tmp_path):
    width = 2 * WIDTH
    valid = Head(
        "abc",
        16,
        False,
        np.zeros(width),
        np.ones(width),
        np.zeros((3, width)),
        np.zeros(3),
        np.zeros(3),
    )
    path = tmp_path / "head.npz"
    valid.save(path)
    with pytest.raises(ValueError, match="checkpoint"):
        Ranker(type("Other", (), {"fingerprint": "other"})(), Head.load(path))
    valid.scale[0] = np.nan
    valid.save(path)
    with pytest.raises(ValueError, match="invalid"):
        Head.load(path)


@pytest.mark.skipif(not os.getenv("XGRAMMAR_MODEL_DIR"), reason="requires local Qwen")
def test_real_ranker_and_archived_head():
    folder = Path(__file__).resolve().parents[1] / "results/ranking"
    name = json.loads((folder / "development.json").read_text())["selected"]
    ranker = Ranker(
        Encoder(Path(os.environ["XGRAMMAR_MODEL_DIR"])), Head.load(folder / f"{name}.npz")
    )
    examples = folder.parents[1] / "examples/issues.jsonl"
    item = json.loads(examples.read_text().splitlines()[0])
    row = ranker.predict(item)
    assert row["status"] == "ok" and row[FIELDS[2]]
    for field in FIELDS:
        assert set(row["ranking"][field]) == {p["id"] for p in row[field]}
        assert all(p["text"] == item["body"][p["start"] : p["end"]] for p in row[field])
