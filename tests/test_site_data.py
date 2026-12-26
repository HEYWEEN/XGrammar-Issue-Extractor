"""Keep the published lab reproducible without model weights or raw bug reports."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def site():
    data = (ROOT / "docs/site/demo-data.js").read_text(encoding="utf-8")
    return json.loads(data.split("const EXAMPLE = ", maxsplit=1)[1].removesuffix(";\n"))


def test_export_matches_archived_results():
    subprocess.run([sys.executable, "scripts/export_site_data.py", "--check"], cwd=ROOT, check=True)


def test_reading_orders_and_automatic_selection(site):
    report = site["report"]
    spans = report["spans"]
    gold = set(report["gold"])
    sizes = [end - start for start, end in spans]

    def covered(order, budget):
        hits = 0
        for index in order:
            used = min(budget, sizes[index])
            if index in gold:
                hits += used
            budget -= used
            if budget == 0:
                break
        return hits

    source = list(range(len(spans)))
    for order in report["orders"].values():
        assert sorted(order) == source
    assert covered(source, 300) == covered(report["orders"]["tfidf"], 300) == 0
    assert covered(report["orders"]["qwen24_structure"], 300) == sum(sizes[i] for i in gold) == 190
    assert covered(report["selected"], report["length"]) == 62
    assert "body" not in report


def test_demo_quotes_and_abstention(site):
    issue = json.loads((ROOT / "examples/issues.jsonl").read_text(encoding="utf-8").splitlines()[0])
    assert issue["id"] == "export-utf8"
    for text, start, end in site["lines"]:
        assert issue["body"][start:end] == text
    assert site["example"]["model"]["reproduction_steps"] == [2, 3]
    assert site["example"]["refined"]["reproduction_steps"] == [1, 2]
    samples = site["triage"]
    assert samples["export-blank"]["filtered"] == samples["export-blank"]["ranked"]
    for key in ("export-trace", "export-one"):
        assert samples[key]["ranked"]
        assert samples[key]["decision"] == "below_report_threshold"
        assert samples[key]["filtered"] == []
