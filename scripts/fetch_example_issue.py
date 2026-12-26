"""Fetch the public Astropy Issue used by the end-to-end integration check."""

import argparse
import json
from pathlib import Path
from urllib.request import Request, urlopen


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    request = Request(
        "https://api.github.com/repos/astropy/astropy/issues/12906",
        headers={"Accept": "application/vnd.github+json", "User-Agent": "xgrammar-issue-extractor"},
    )
    with urlopen(request, timeout=30) as response:
        issue = json.load(response)
    if issue.get("number") != 12906 or not isinstance(issue.get("body"), str) or not issue["body"]:
        raise RuntimeError("GitHub did not return the expected public Issue body")
    record = {"id": "astropy-12906", "body": issue["body"], "url": issue["html_url"]}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(record, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
