#!/usr/bin/env python3
"""Eval runner — CI gates with numbers, not vibes.

Suite `golden_ingest` (Phase A1 gate, offline): every golden/seed variant must
parse + normalize deterministically through the ingest pipeline; seeds with
panel-resolvable transcripts must map to their expected gene.

Usage: CGX_OFFLINE=1 python scripts/run_eval.py --suite golden_ingest
Exit code 1 if any check fails (CI blocking).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "packages" / "cgen-core"))
sys.path.insert(0, str(REPO_ROOT / "services" / "variant-ingest"))
os.environ.setdefault("CGX_OFFLINE", "1")

from cgen_core.config import Settings  # noqa: E402
from variant_ingest.panel_index import build_transcript_index  # noqa: E402
from variant_ingest.parser import parse_hgvs  # noqa: E402

# Deterministic-run check: run the parse twice, records must match byte-for-byte.


def run_suite_golden_ingest(golden_path: Path) -> dict:
    settings = Settings.from_env()
    tx_index = build_transcript_index(settings)
    doc = json.loads(golden_path.read_text(encoding="utf-8"))
    variants = doc["variants"]

    results, failures = [], 0
    for v in variants:
        item = {"id": v["id"], "hgvs": v["hgvs"]}
        try:
            parsed_once = parse_hgvs(v["hgvs"])
            parsed_twice = parse_hgvs(v["hgvs"])
            item["parsed"] = True
            item["deterministic"] = parsed_once == parsed_twice
            base = v["hgvs"].split(":")[0].split(".")[0]
            item["resolved_gene"] = tx_index.get(base)
            expected = v.get("expected_gene")
            item["gene_check"] = (
                None
                if item["resolved_gene"] is None
                else ("pass" if item["resolved_gene"] == expected else "FAIL")
            )
        except ValueError as exc:
            item["parsed"] = False
            item["error"] = str(exc)
        if (
            not item.get("parsed")
            or not item.get("deterministic", False)
            or item.get("gene_check") == "FAIL"
        ):
            failures += 1
        results.append(item)

    n = len(results)
    report = {
        "suite": "golden_ingest",
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "source": str(golden_path.relative_to(REPO_ROOT)),
        "provenance": doc.get("provenance"),
        "n_variants": n,
        "parsed": sum(1 for r in results if r["parsed"]),
        "deterministic": sum(1 for r in results if r.get("deterministic")),
        "gene_checks_pass": sum(1 for r in results if r.get("gene_check") == "pass"),
        "gene_checks_unresolved": sum(1 for r in results if r.get("gene_check") is None),
        "gene_checks_fail": sum(1 for r in results if r.get("gene_check") == "FAIL"),
        "failures": failures,
        "beats_sota": None,  # not applicable for this suite — honesty field reserved
        "results": results,
    }
    return report


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--suite", choices=["golden_ingest"], default="golden_ingest")
    ap.add_argument(
        "--golden", default=None, help="path override (default: golden50 if present else seeds)"
    )
    args = ap.parse_args()

    golden50 = REPO_ROOT / "eval" / "golden_sets" / "golden50.json"
    seeds = REPO_ROOT / "eval" / "golden_sets" / "seed_variants.json"
    path = Path(args.golden) if args.golden else (golden50 if golden50.exists() else seeds)

    report = run_suite_golden_ingest(path)
    out_dir = REPO_ROOT / "eval" / "reports"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{args.suite}.json"
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    print(f"suite={args.suite} source={report['source']}")
    print(
        f"  variants={report['n_variants']} parsed={report['parsed']} "
        f"deterministic={report['deterministic']}"
    )
    print(
        f"  gene checks: pass={report['gene_checks_pass']} "
        f"unresolved={report['gene_checks_unresolved']} FAIL={report['gene_checks_fail']}"
    )
    print(f"  report: {out_path}")
    if report["failures"]:
        print(f"  GATE FAILED: {report['failures']} failure(s)", file=sys.stderr)
        return 1
    print("  gate: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
