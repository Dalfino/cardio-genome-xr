#!/usr/bin/env python3
"""Apply merged exomes+genomes frequencies to the golden feature table.

Companion to `fetch_gnomad_genomes_frequencies.py` (which writes
`eval/reports/golden_frequencies_v2.json` + the v2-schema runtime TSV).

This script surgically upgrades ONLY the `frequency` blocks of
`eval/reports/golden_features.json` (the frozen A2 feature table) with the
merged values, leaving ESM scores, structure features, splice classes and
coordinate provenance byte-untouched. Why surgical: the feature table was
built with the full data spine present; regenerating it in a data-light
environment would destroy real ESM/structure data. The frequency source is
the one thing that legitimately improved (exomes-only -> merged), so only
that is replaced, and provenance is kept inside every block.

After this patch, all three frequency consumers agree on merged data:
  1. feature table (this patch)  -> evidence eval path
  2. runtime TSV (v2 schema)     -> frequency-annotator service
  3. orchestrator cache loader (reads the v2 report; see pipeline.py)

Output schema per frequency block (superset of v1 — `genomes` and
`joint_af` were already null-valued keys in v1, now filled):
  found / ac / an / af_total / af_pop / grpmax   = merged values
  exomes = {found, af, an}                        (provenance)
  genomes = {found, af, an}                       (provenance)
  joint_af = merged af                            (alias, served)
  source = "gnomad v4.1 merged exomes+genomes (site-level AC/AN union)"

Usage:
  python scripts/apply_merged_frequencies.py [--dry-run]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
V2_REPORT = REPO_ROOT / "eval/reports/golden_frequencies_v2.json"
FEATURES = REPO_ROOT / "eval/reports/golden_features.json"

SOURCE_LABEL = "gnomad v4.1 merged exomes+genomes (site-level AC/AN union)"


def merged_frequency_block(merged: dict, genomes: dict, exomes: dict) -> dict:
    return {
        "af_total": merged.get("af"),
        "ac": merged.get("ac"),
        "an": merged.get("an"),
        "grpmax": None,  # grpmax is exomes-site INFO; not re-derivable from the union
        "af_pop": merged.get("af_pop") or {},
        "found": merged.get("found"),
        "genomes": {
            "found": genomes.get("found"),
            "af": genomes.get("af"),
            "an": genomes.get("an"),
        },
        "exomes": {
            "found": exomes.get("found"),
            "af": exomes.get("af"),
            "an": exomes.get("an"),
        },
        "joint_af": merged.get("af"),
        "source": SOURCE_LABEL,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    v2 = json.loads(V2_REPORT.read_text(encoding="utf-8"))
    feat = json.loads(FEATURES.read_text(encoding="utf-8"))

    by_id = {r["id"]: r for r in v2["rows"]}
    patched = unchanged = missing = 0
    af_shifts: list[tuple[str, float | None, float | None]] = []

    for row in feat["rows"]:
        vid = row.get("id")
        src = by_id.get(vid)
        if src is None:
            missing += 1
            continue
        merged = src.get("merged") or {}
        if not merged.get("found"):
            new_block = {
                "af_total": None,
                "ac": None,
                "an": None,
                "grpmax": None,
                "af_pop": {},
                "found": False,
                "genomes": {"found": False, "af": None, "an": None},
                "exomes": {"found": src.get("exomes", {}).get("found"), "af": None, "an": None},
                "joint_af": None,
                "source": SOURCE_LABEL,
            }
        else:
            new_block = merged_frequency_block(
                merged, src.get("genomes") or {}, src.get("exomes") or {}
            )
        old = row.get("frequency") or {}
        if new_block == old:
            unchanged += 1
            continue
        af_shifts.append((str(vid), old.get("af_total"), new_block["af_total"]))
        row["frequency"] = new_block
        patched += 1

    print(
        f"feature rows: {len(feat['rows'])} "
        f"(patched {patched}, identical {unchanged}, no-v2 {missing})"
    )
    for vid, old_af, new_af in af_shifts:
        print(f"  {vid}: af_total {old_af} -> {new_af}")

    if args.dry_run:
        print("[dry-run] no files written")
        return 0

    if missing:
        print("ERROR: some feature rows have no v2 counterpart — aborting write")
        return 1

    # provenance: record the upgrade inside the doc (top level)
    feat["frequency_source"] = {
        "upgraded": "2026-10-07",
        "from": "gnomad v4.1 exomes (GCS slice)",
        "to": SOURCE_LABEL,
        "report": "eval/reports/golden_frequencies_v2.json",
        "note": "site-level AC/AN union — approximation of the official joint AF",
    }
    FEATURES.write_text(json.dumps(feat, indent=2) + "\n", encoding="utf-8")
    print(f"patched -> {FEATURES}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
