#!/usr/bin/env python3
"""Build the A3 evidence table: ACMG codes + suggestions for the golden set.

Reads the golden FEATURE table (A2 gate artifact) and runs the
acmg-aggregator rules + combination matrix over every variant, producing
eval/reports/golden_evidence.json — the Phase A3 partial-gate artifact.

Honesty rules:
- Rows without real data (stub ESM / no structure / no frequency) simply
  yield fewer codes — never fabricated ones.
- The "vs ClinVar" column is a SANITY OVERVIEW, not a benchmark: the real
  benchmark (AUROC, calibration, time-split) happens after the whole-panel
  ESM pass + calibration fit. This script never computes headline metrics.

Usage: python scripts/build_evidence_table.py [--features eval/reports/golden_features.json]
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "services" / "acmg-aggregator"))

from acmg_aggregator.calibration import features_from_bundle  # noqa: E402
from acmg_aggregator.codes import classify  # noqa: E402
from acmg_aggregator.rules import evaluate  # noqa: E402

CLINVAR_LABEL_MAP = {
    "pathogenic": "pathogenic",
    "likely pathogenic": "likely_pathogenic",
    "pathogenic/likely pathogenic": "pathogenic_or_likely",
    "conflicting classifications of pathogenicity": "conflicting",
    "uncertain significance": "vus",
    "benign/likely benign": "benign_or_likely",
    "likely benign": "likely_benign",
    "benign": "benign",
}


def clinvar_label(row: dict) -> str | None:
    raw = (row.get("condition") or row.get("clinvar_significance") or "").strip().lower()
    return CLINVAR_LABEL_MAP.get(raw, raw or None)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--features", default="eval/reports/golden_features.json")
    ap.add_argument("--out", default="eval/reports/golden_evidence.json")
    args = ap.parse_args()

    doc = json.loads((REPO_ROOT / args.features).read_text(encoding="utf-8"))
    panel = json.loads((REPO_ROOT / "data/gene_panel/panel_v1.json").read_text(encoding="utf-8"))
    inheritance_by_gene = {
        g["symbol"]: (g.get("inheritance") or [None])[0]
        if isinstance(g.get("inheritance"), list)
        else g.get("inheritance")
        for g in panel["genes"]
    }
    rows_out, code_counts = [], {}
    for row in doc.get("rows", []):
        splice_row = row.get("splice") or {}
        structure_row = row.get("structure") or {}
        hotspot = structure_row.get("hotspot") or {}
        bundle = {
            "gene": row.get("gene"),
            "hgvs_c": row.get("hgvs"),
            "inheritance": inheritance_by_gene.get(row.get("gene") or ""),
            "frequency": row.get("frequency") or {},
            # rules.evaluate() contract keys (feature-table shape translated):
            "splice": {
                "class": splice_row.get("splice_class"),
                "rule_evidence": splice_row.get("rule_evidence"),
            },
            "esm": row.get("esm") if isinstance(row.get("esm"), dict) else {},
            "structure": {
                "position_uniprot": structure_row.get("position_uniprot"),
                "aa": structure_row.get("aa"),
                "plddt_at_position": structure_row.get("plddt"),
                # hotspot.score is a log-density RATIO (pathogenic vs benign
                # KDE contrast), not a z-score — key kept for calibration
                # compatibility, semantics documented in rules.py
                "hotspot_z": hotspot.get("score"),
                "hotspot_leave_one_out": (hotspot.get("corpus") or {}).get(
                    "leave_one_out"
                ),
                "relative_sasa": structure_row.get("relative_sasa"),
                "experimental": structure_row.get("experimental"),
            },
        }
        evidence = evaluate(bundle)
        verdict = classify(evidence)
        for e in evidence:
            code_counts[e.code] = code_counts.get(e.code, 0) + 1
        rows_out.append(
            {
                "id": row["id"],
                "gene": row.get("gene"),
                "hgvs": row.get("hgvs"),
                "codes": [e.code for e in evidence],
                "evidence": [
                    {
                        "code": e.code,
                        "strength": e.strength.value,
                        "rationale": e.rationale,
                        "source": e.source,
                    }
                    for e in evidence
                ],
                "suggestion": verdict["suggestion"],
                "conflicts": verdict["conflicts"],
                "features_used": {
                    k: v for k, v in features_from_bundle(bundle).items() if v is not None
                },
                "clinvar_reference": clinvar_label(row),
            }
        )

    n = len(rows_out)
    with_codes = sum(1 for r in rows_out if r["codes"])
    report = {
        "suite": "golden_evidence",
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "n_variants": n,
        "n_with_evidence": with_codes,
        "n_without_evidence": n - with_codes,
        "code_counts": dict(sorted(code_counts.items(), key=lambda kv: -kv[1])),
        "suggestion_counts": {},
        "advisory_note": (
            "suggestions are rule-based, calibration pending the whole-panel "
            "ESM pass; counts are a sanity overview, NOT benchmark metrics"
        ),
        "rows": rows_out,
    }
    for r in rows_out:
        report["suggestion_counts"][r["suggestion"]] = (
            report["suggestion_counts"].get(r["suggestion"], 0) + 1
        )

    out_path = REPO_ROOT / args.out
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"evidence table: {n} variants ({with_codes} with >=1 code) -> {out_path}")
    print(f"  code counts: {json.dumps(report['code_counts'])}")
    print(f"  suggestions: {json.dumps(report['suggestion_counts'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
