"""Download and verify the Qwen release used by the reference experiments."""

from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urlencode
from urllib.request import urlopen

_REPOSITORY = "https://www.modelscope.cn/api/v1/models/Qwen/Qwen2.5-0.5B-Instruct/repo"
_FILES = (
    (
        "LICENSE",
        "3ae42d1e990eb061f1d5f1be961bd5a1b9f6137b",
        "832dd9e00a68dd83b3c3fb9f5588dad7dcf337a0db50f7d9483f310cd292e92e",
    ),
    (
        "config.json",
        "13448952dbdab7a1627d0680ecd207535d889a23",
        "18e18afcaccafade98daf13a54092927904649e1dd4eba8299ab717d5d94ff45",
    ),
    (
        "generation_config.json",
        "13448952dbdab7a1627d0680ecd207535d889a23",
        "e558847a8b4402616f1273797b015104dc266fe4b520056fca88823ba8f8ebe6",
    ),
    (
        "merges.txt",
        "13448952dbdab7a1627d0680ecd207535d889a23",
        "599bab54075088774b1733fde865d5bd747cbcc7a547c5bc12610e874e26f5e3",
    ),
    (
        "model.safetensors",
        "13448952dbdab7a1627d0680ecd207535d889a23",
        "fdf756fa7fcbe7404d5c60e26bff1a0c8b8aa1f72ced49e7dd0210fe288fb7fe",
    ),
    (
        "tokenizer.json",
        "13448952dbdab7a1627d0680ecd207535d889a23",
        "c0382117ea329cdf097041132f6d735924b697924d6f6fc3945713e96ce87539",
    ),
    (
        "tokenizer_config.json",
        "42b20c455bebea0819581177313a91e263bd2e04",
        "5b5d4f65d0acd3b2d56a35b56d374a36cbc1c8fa5cf3b3febbbfabf22f359583",
    ),
    (
        "vocab.json",
        "13448952dbdab7a1627d0680ecd207535d889a23",
        "ca10d7e9fb3ed18575dd1e277a2579c16d108e32f27439684afa0e10b1440910",
    ),
)


def fetch(directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    for name, revision, sha256 in _FILES:
        target = directory / name
        if target.exists():
            with target.open("rb") as existing:
                digest = hashlib.sha256()
                while chunk := existing.read(1024 * 1024):
                    digest.update(chunk)
                matches = digest.hexdigest() == sha256
            if not matches:
                raise ValueError(f"existing asset does not match the pinned release: {target}")
            print(f"verified {name}", flush=True)
            continue

        url = f"{_REPOSITORY}?{urlencode({'Revision': revision, 'FilePath': name})}"
        temp = None
        try:
            with (
                urlopen(url, timeout=120) as source,
                NamedTemporaryFile(dir=directory, prefix=f".{name}.", delete=False) as output,
            ):
                temp = Path(output.name)
                digest = hashlib.sha256()
                while chunk := source.read(1024 * 1024):
                    digest.update(chunk)
                    output.write(chunk)
            if digest.hexdigest() != sha256:
                raise ValueError(f"SHA-256 mismatch for {name}")
            temp.replace(target)
            print(f"downloaded and verified {name}", flush=True)
        finally:
            if temp is not None:
                temp.unlink(missing_ok=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    fetch(args.output)


if __name__ == "__main__":
    main()
