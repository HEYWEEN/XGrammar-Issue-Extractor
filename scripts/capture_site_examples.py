"""Capture the website's local examples and annotation offsets. No report text is exported."""

import argparse
import hashlib
import json
from pathlib import Path

from xgrammar_issue.evidence import FIELDS
from xgrammar_issue.extraction import extract_record
from xgrammar_issue.inference import IssueModel
from xgrammar_issue.ranking.encoder import Encoder
from xgrammar_issue.ranking.model import Ranker
from xgrammar_issue.step_policy import STEPS, refine_steps
from xgrammar_issue.steps.extractor import StepExtractor

ROOT = Path(__file__).resolve().parents[1]
RANKING = ROOT / "results/ranking"
REPORT_ID = "bee:docker:18469"


def records(path: Path) -> dict[str, dict]:
    with path.open(encoding="utf-8") as stream:
        return {row["id"]: row for row in map(json.loads, stream)}


def read_annotation(split: Path) -> dict:
    manifest = json.loads((RANKING / "manifest.json").read_text(encoding="utf-8"))

    def checked_row(kind: str) -> dict:
        path = split / f"docker-{kind}.jsonl"
        expected = manifest["splits"]["docker"][f"{kind}_sha256"]
        if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise ValueError(f"Unexpected Docker {kind} split")
        return records(path)[REPORT_ID]

    return {
        "id": REPORT_ID,
        "length": len(checked_row("issues")["body"]),
        "gold": checked_row("gold")[STEPS],
    }


def example_ids(model_dir: Path) -> dict:
    item = records(ROOT / "examples/issues.jsonl")["export-utf8"]
    model = IssueModel(
        model_dir, device="cpu", mode="adaptive", max_input_tokens=8192, max_new_tokens=192
    )
    result = extract_record(item, model, line_number=1)
    if result["status"] != "ok":
        raise ValueError(result["errors"])
    corrected = refine_steps(item, result)
    return {
        name: {field: [part["id"] for part in row[field]] for field in FIELDS}
        for name, row in (("model", result), ("refined", corrected))
    }


def step_ranges(item: dict, output: dict) -> list[list[int]]:
    if output["status"] != "ok":
        raise ValueError(output["errors"])
    spans = []
    for part in output[STEPS]:
        start, end = part["start"], part["end"]
        if item["body"][start:end] != part["text"]:
            raise ValueError(f"Quote mismatch in {item['id']}")
        spans.append([start, end])
    return spans


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir", type=Path, required=True)
    parser.add_argument("--split", type=Path, required=True, help="Rebuilt ranking split")
    args = parser.parse_args()
    report = read_annotation(args.split)
    ids = example_ids(args.model_dir)
    encoder = Encoder(args.model_dir)
    extractor = StepExtractor(encoder, RANKING, ROOT / "results/steps/parameters.json")
    ranker = Ranker(encoder, extractor.head)
    report["threshold"] = float(ranker.head.thresholds[FIELDS.index(STEPS)])
    decisions = {}
    for key, item in records(ROOT / "examples/triage.jsonl").items():
        prediction = extractor.predict(item)
        decisions[key] = {
            "ranked": step_ranges(item, ranker.predict(item)),
            "filtered": step_ranges(item, prediction),
            "decision": prediction["step_decision"],
        }
    sources = {
        name: hashlib.sha256((ROOT / "examples" / name).read_bytes()).hexdigest()
        for name in ("issues.jsonl", "triage.jsonl")
    }
    data = {"source_sha256": sources, "export-utf8": ids, "report": report, "triage": decisions}
    output = ROOT / "results/site/examples.json"
    output.parent.mkdir(exist_ok=True)
    output.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
