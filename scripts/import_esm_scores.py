#!/usr/bin/env python3
"""Merge Kaggle ESM-2 pass output (scores JSONL) into the local score cache.

Reads the JSONL written by scripts/kaggle/esm2_pass.py and writes each record
into the DiskCache namespace `esm-scores` with a REAL backend key, so the
esm-scorer API serves them as cache hits with authentic labels. Stub and real
scores never collide (backend name is part of the cache key).

Also updates data/model_registry.json with the exact HF revision hash of the
model that produced the scores (the registry's "pending-first-download"
placeholder is replaced).

Usage: python scripts/import_esm_scores.py eval/exports/esm2_scores.jsonl
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "packages" / "cgen-core"))
sys.path.insert(0, str(REPO_ROOT / "services" / "esm-scorer"))

from cgen_core.caching import DiskCache  # noqa: E402
from cgen_core.config import Settings  # noqa: E402
from cgen_core.model_registry import ModelRegistry  # noqa: E402
from esm_scorer.scoring import ScoreCache  # noqa: E402


class _KeyBackend:
    """Minimal stand-in so ScoreCache.key() builds real-backend keys."""

    def __init__(self, name: str, model_version: str) -> None:
        self.name = name
        self.model_version = model_version
        self.is_stub = False


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("scores_jsonl")
    args = ap.parse_args()

    settings = Settings.from_env()
    src = Path(args.scores_jsonl)
    if not src.exists():
        print(f"missing {src}", file=sys.stderr)
        return 1

    cache = ScoreCache(DiskCache(REPO_ROOT / settings.cache_root, "esm-scores"))
    n = 0
    revisions: dict[str, str] = {}
    with src.open(encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            rec = json.loads(line)
            backend = _KeyBackend(rec["backend"], rec["model_version"])
            # key uses the sequence only when protein is empty; Kaggle records
            # always carry a protein label, so the sequence arg is unused here
            key = ScoreCache.key(backend, rec["protein"], "", rec["position"], rec["wt"], rec["mt"])
            value = dict(rec)
            value["cached"] = True
            cache.cache.set(key, value)
            revisions[rec["model_version"]] = rec["backend"]
            n += 1

    # registry: replace pending sha with the exact revision that produced scores
    reg_path = REPO_ROOT / settings.model_registry_path
    if reg_path.exists() and revisions:
        reg = ModelRegistry(reg_path)
        d = reg.as_dict()
        for model_id, backend_name in revisions.items():
            for entry_name in list(d):
                entry = d[entry_name]
                if entry_name in model_id or model_id in str(entry.get("version", "")):
                    reg.unregister(entry_name)
                    reg.register(
                        entry_name,
                        model_id,
                        entry.get("source", ""),
                        f"hf-revision:{model_id[:64]}",
                        notes=entry.get("notes", "")
                        + " Revision hash recorded from the Kaggle pass.",
                    )
                    break
        reg.save()
        print(f"registry updated: {list(revisions)}")

    print(f"imported {n} real ESM-2 scores into {REPO_ROOT / settings.cache_root}/esm-scores/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
