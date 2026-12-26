"""Build the static lab from the installed decoder, checked examples and result archives."""

import argparse
import gzip
import hashlib
import json
from itertools import pairwise
from pathlib import Path
from xml.etree import ElementTree

from xgrammar_issue import CompiledDecoder
from xgrammar_issue.evidence import FIELDS, segment_body
from xgrammar_issue.step_policy import STEPS

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
RESULTS = ROOT / "results"
OUTPUT = DOCS / "site/demo-data.js"
STEP_INDEX = FIELDS.index(STEPS)


def load_result(name: str) -> dict:
    return json.loads((RESULTS / name).read_text(encoding="utf-8"))


def examples(name: str, hashes: dict[str, str]) -> dict[str, str]:
    path = ROOT / "examples" / name
    if hashlib.sha256(path.read_bytes()).hexdigest() != hashes[name]:
        raise ValueError(f"{name} changed. Run scripts/capture_site_examples.py again")
    with path.open(encoding="utf-8") as source:
        return {row["id"]: row["body"] for row in map(json.loads, source)}


def trace():
    # A single prefix token keeps the demo focused on the last array.
    prefix = '{"observed_behavior":[4],"expected_behavior":[3],"reproduction_steps":['
    tokens = [prefix, "1", ",", "2", "]}", "x", "}", "]"]
    stop = len(tokens)
    vocab = [token.encode() for token in tokens] + [None]
    decoder = CompiledDecoder("issue", vocab, [stop], "adaptive")
    session = decoder.new_session()
    session.accept(0)
    frames = []
    for selected in [1, 2, 3, 4, stop]:
        mask = session.mask().bits
        allowed = [bool(mask[i // 8] & (1 << (i % 8))) for i in range(1, stop + 1)]
        if not allowed[selected - 1]:
            raise ValueError("Demo token was rejected by the decoder")
        frames.append({"allowed": allowed, "pick": selected - 1})
        session.accept(selected)
    return {"tokens": tokens[1:] + ["EOS"], "frames": frames}


def system_metrics() -> dict:
    results = load_result("course/system.json")
    system = {"cold": {}}
    for policy in ("eager", "lazy"):
        timing = results["cold"][policy]
        system["cold"][policy] = {
            key: timing[key] for key in ("median_first_token_s", "median_first_s", "batch_size")
        }
        system["cold"][policy]["batch"] = timing["batch_seconds"][0]
    for grammar in ("json", "issue"):
        entry = results[grammar]
        system[grammar] = {"count": entry["prefixes"]}
        for mode in ("scan", "fixed", "adaptive"):
            row = entry["modes"][mode]
            system[grammar][mode] = [row["cache_payload_bytes"], row["mean_us"] / 1000]
    return system


def extraction_metrics() -> dict:
    data = load_result("course/test.json")
    summary = {}
    for name in ("prompt", "original", "refined", "section_only"):
        row = data["modes"][name]
        summary[name] = {
            "structured": row["valid_structure"],
            "valid": row["records"] - row["review_records"],
            "f1": row["field_metrics"][STEPS]["character_overlap"]["f1"],
        }
    return {"reports": data["records"], "methods": summary}


def ranking_metrics() -> dict:
    groups = load_result("ranking/results.json")["groups"]
    summary = {}
    for project in ("docker", "firefox", "wordpress-android"):
        methods = groups[project]["methods"]
        rows = {}
        for name in (
            "original",
            "first_block",
            "headings",
            "section_only",
            "section_else_first",
            "actions",
            "structure",
            "tfidf",
            "qwen24_structure",
        ):
            if name == "original" and project != "docker":
                continue  # Only Docker has a new constrained generation run.
            row = methods[name]
            rows[name] = {
                "f1": row["fields"][STEPS]["f1"],
                "coverage": row["coverage"],
            }
        summary[project] = {"reports": methods["actions"]["reports"], "methods": rows}
    return summary


def decision_metrics() -> dict:
    results = load_result("steps/results.json")
    summary = {}
    for group in ("docker", "fresh"):
        methods = results[group]["methods"]
        rows = {}
        for name in ("qwen24_structure", "context"):
            row = methods[name]
            steps = row["fields"][STEPS]
            rows[name] = {
                "precision": steps["precision"],
                "recall": steps["recall"],
                "f1": steps["f1"],
                "fp": row["fp"],
                "complete": row["multiple"]["complete"],
            }
        row = methods["context"]
        summary[group] = {
            "reports": row["reports"],
            "negative": row["negative"],
            "multiple": row["multiple"]["documents"],
            "methods": rows,
        }
    return summary


def report_map(annotation: dict) -> dict:
    """Store positions and ranks only. Ties follow source order, as in rank_metrics.reading."""
    with gzip.open(RESULTS / "ranking/docker.json.gz", "rt", encoding="utf-8") as source:
        row = next(item for item in json.load(source) if item["id"] == annotation["id"])
    spans = row["offsets"]
    if any(not 0 <= start < end <= annotation["length"] for start, end in spans):
        raise ValueError("Report offsets fall outside the annotated document")
    if any(left[1] > right[0] for left, right in pairwise(spans)):
        raise ValueError("Reading budgets require disjoint spans in source order")
    if len(annotation["gold"]) != 3 or any(span not in spans for span in annotation["gold"]):
        raise ValueError("The three annotated actions must correspond to whole candidates")
    orders = {}
    for method in ("tfidf", "qwen24_structure"):
        scores = [values[STEP_INDEX] for values in row["scores"][method]]
        if len(scores) != len(spans):
            raise ValueError(f"Missing span scores for {method}")
        orders[method] = sorted(range(len(scores)), key=lambda i: -scores[i])
    qwen = row["scores"]["qwen24_structure"]
    selected = [i for i, score in enumerate(qwen) if score[STEP_INDEX] >= annotation["threshold"]]
    return {
        "length": annotation["length"],
        "spans": spans,
        "gold": [spans.index(span) for span in annotation["gold"]],
        "orders": orders,
        "selected": selected,
    }


def build_data() -> dict:
    capture = load_result("site/examples.json")
    body = examples("issues.jsonl", capture["source_sha256"])["export-utf8"]
    lines = [[s.text, s.start, s.end] for s in segment_body(body)]
    triage = examples("triage.jsonl", capture["source_sha256"])
    figure = ElementTree.parse(DOCS / "figures/cache-mechanism.svg")
    return {
        "cache": json.loads(figure.findtext("{*}metadata")),
        "trace": trace(),
        "lines": lines,
        "example": capture["export-utf8"],
        "report": report_map(capture["report"]),
        "triage": {key: {"body": triage[key], **row} for key, row in capture["triage"].items()},
        "system": system_metrics(),
        "extraction": extraction_metrics(),
        "ranking": ranking_metrics(),
        "decisions": decision_metrics(),
    }


def render() -> str:
    header = "// Generated by scripts/export_site_data.py\nconst EXAMPLE = "
    return header + json.dumps(build_data(), ensure_ascii=False, indent=2, allow_nan=False) + ";\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Fail if the site data is stale")
    args = parser.parse_args()
    output = render()
    if args.check:
        if OUTPUT.read_text(encoding="utf-8") != output:
            raise SystemExit("Stale site data. Run python scripts/export_site_data.py")
    else:
        OUTPUT.write_text(output, encoding="utf-8")


if __name__ == "__main__":
    main()
