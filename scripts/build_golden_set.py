#!/usr/bin/env python3
"""Build the golden variant set (target N=50) from seeds + ClinVar two-star records.

Usage: python scripts/build_golden_set.py [--n 50] [--out eval/golden_sets/golden50.json]
Requires data/clinvar/clinvar_panel_variants.tsv (make download-clinvar).
Selection is deterministic (sorted by VariationID) so the set is reproducible
from the hashed ClinVar snapshot.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=50)
    ap.add_argument("--seeds", default="eval/golden_sets/seed_variants.json")
    ap.add_argument("--clinvar", default="data/clinvar/clinvar_panel_variants.tsv")
    ap.add_argument("--meta", default="data/clinvar/clinvar_panel_meta.json")
    ap.add_argument("--out", default="eval/golden_sets/golden50.json")
    args = ap.parse_args()

    seeds = json.loads((REPO_ROOT / args.seeds).read_text(encoding="utf-8"))["variants"]
    tsv_path = REPO_ROOT / args.clinvar
    if not tsv_path.exists():
        print(
            "ClinVar panel file missing — run `make download-clinvar` first.\n"
            "Golden set not built (seeds remain the active set).",
            file=sys.stderr,
        )
        return 1

    clinvar_rows = []
    with tsv_path.open(encoding="utf-8") as fh:
        header = fh.readline().rstrip("\n").split("\t")
        idx = {name: i for i, name in enumerate(header)}
        for line in fh:
            f = line.rstrip("\n").split("\t")
            clinvar_rows.append({k: f[i] for k, i in idx.items() if i < len(f)})

    def is_gold_label(sig: str) -> bool:
        s = (sig or "").strip().lower()
        return s in ("pathogenic", "likely pathogenic", "benign", "likely benign")

    two_star = [
        r
        for r in clinvar_rows
        if str(r.get("cgx_two_star", "")) == "True"
        and is_gold_label(r.get("ClinicalSignificance", ""))
        and (r.get("hgvs_c") or "").startswith("NM_")
    ]
    two_star.sort(key=lambda r: (r.get("VariationID", ""), r.get("hgvs_c", "")))

    wanted_hgvs = {
        s["hgvs"].split(":")[0].split(".")[0] + ":" + s["hgvs"].split(":", 1)[1] for s in seeds
    }
    picks, seen = [], set()
    for r in two_star:
        if len(picks) >= args.n - len(seeds):
            break
        hgvs_c = r.get("hgvs_c", "")
        if not hgvs_c or hgvs_c in seen or hgvs_c in wanted_hgvs:
            continue
        seen.add(hgvs_c)
        picks.append(
            {
                "id": f"CV-{r['VariationID']}",
                "hgvs": hgvs_c,
                "protein": None,
                "expected_gene": r.get("GeneSymbol"),
                "condition": r.get("ClinicalSignificance", ""),
                "clinvar_accession": r.get("RCVaccession"),
                "review_status": r.get("ReviewStatus"),
                "last_evaluated": r.get("LastEvaluated"),
                "time_split": r.get("cgx_time_split"),
                "confidence": "clinvar_two_star",
            }
        )

    meta = json.loads((REPO_ROOT / args.meta).read_text(encoding="utf-8"))
    out = {
        "set_id": f"CGX-GOLDEN-v1-n{args.n}",
        "version": "1.0.0",
        "updated": meta.get("retrieved"),
        "description": "Golden ingest set: hand-curated seeds + ClinVar two-star "
        "panel variants, deterministic selection.",
        "provenance": {
            "seeds": "eval/golden_sets/seed_variants.json (hand curation)",
            "clinvar": {
                "retrieved": meta.get("retrieved"),
                "source_sha256": meta.get("source_sha256"),
                "time_split_rule": meta.get("time_split_rule"),
            },
        },
        "variants": [
            {
                "id": s["id"],
                "hgvs": s["hgvs"],
                "protein": s.get("protein"),
                "expected_gene": s["expected_gene"],
                "condition": s["condition"],
                "confidence": f"seed:{s['confidence']}",
            }
            for s in seeds
        ]
        + picks,
    }
    out_path = REPO_ROOT / args.out
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(
        f"golden set written: {out_path} "
        f"({len(out['variants'])} variants: {len(seeds)} seeds + {len(picks)} clinvar)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
