#!/usr/bin/env python3
"""Rebuild data/manifest.json — sha256 of every tracked data/eval file.

Provenance rule (docs/architecture.md): every file under data/ is curated
(git-tracked) or downloaded (script-regenerated + hashed here). This manifest
is the machine-readable side of that rule; CI can verify it.

Usage: python scripts/build_manifest.py [--root .]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SKIP_DIRS = {"cache", "__pycache__"}
# Sources (not artifacts): the 5.8GB VCV XML release is fetched, parsed to
# data/clinvar/vcv_dates.tsv, then deleted for disk. It is NOT a manifest
# entry — its pin (official md5) lives in scripts/restore_manifest_data.py.
SKIP_FILES = {"ClinVarVCVRelease_2026-09.xml.gz"}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", default="data")
    ap.add_argument("--eval-glob", default="eval/golden_sets/*.json")
    ap.add_argument("--out", default="data/manifest.json")
    args = ap.parse_args()

    data_root = REPO_ROOT / args.data_dir
    manifest: dict[str, dict] = {}

    for path in sorted(data_root.rglob("*")):
        if not path.is_file() or path.name == "manifest.json":
            continue
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        if path.name in SKIP_FILES:
            continue
        rel = str(path.relative_to(REPO_ROOT))
        manifest[rel] = {"sha256": sha256_file(path), "bytes": path.stat().st_size}

    for path in sorted((REPO_ROOT / ".").glob(args.eval_glob)):
        if path.is_file():
            rel = str(path.relative_to(REPO_ROOT))
            manifest[rel] = {"sha256": sha256_file(path), "bytes": path.stat().st_size}

    doc = {
        "generated": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "file_count": len(manifest),
        "files": manifest,
    }
    out_path = REPO_ROOT / args.out
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(doc, indent=2, sort_keys=True), encoding="utf-8")
    print(f"manifest written: {out_path} ({len(manifest)} files)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
