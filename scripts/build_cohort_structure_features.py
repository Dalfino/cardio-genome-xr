#!/usr/bin/env python3
"""Cohort structure features (A3 benchmark, pre-registered plan).

For every cohort variant (eval/exports/esm_cohort/chunk_*.json) compute the
structure-aware features from the AFDB panel structures, with the LOCKED
leakage rules from docs/research/PAPER_A.md (A3 analysis plan):

  * hotspot corpora are built from TRAIN-bucket variants ONLY
  * the in-code leave-one-out excludes the query position itself
  * pLDDT / relative SASA are per-residue lookups on the accession-verified
    structure loader (the GLA poisoned-file guard)

Output: eval/exports/cohort_structure_features.jsonl — one row per variant:
{vcv, variation_id, gene, pos_uniprot, bucket, label, two_star,
 plddt, relative_sasa, hotspot_z, hotspot_pathogenic_density,
 hotspot_benign_density, structure_available, missing_reason}

Missing features are null + reason — never imputed. TTN/RYR2/FBN1 have no
AFDB structure (documented AFDB cutoff); genes without train corpora on
either side get hotspot=null (corpus rule), plddt/SASA still computed.

Usage: python scripts/build_cohort_structure_features.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "packages" / "cgen-core"))
sys.path.insert(0, str(REPO_ROOT / "services" / "structure-mapper"))
sys.path.insert(0, str(REPO_ROOT / "scripts"))

from build_feature_table import load_panel_structures  # noqa: E402
from cgen_core.config import Settings  # noqa: E402
from structure_mapper.features import hotspot_score, plddt_map, relative_sasa  # noqa: E402


def main() -> int:
    settings = Settings.from_env()
    cohort_dir = REPO_ROOT / "eval/exports/esm_cohort"
    out_path = REPO_ROOT / "eval/exports/cohort_structure_features.jsonl"

    # 1) cohort chunks
    variants: list[dict] = []
    for chunk_file in sorted(cohort_dir.glob("chunk_*.json")):
        doc = json.loads(chunk_file.read_text(encoding="utf-8"))
        for v in doc["variants"]:
            variants.append(
                {
                    "gene": doc["gene"],
                    "variation_id": str(v["variation_id"]),
                    "vcv": v["vcv"],
                    "bucket": v["bucket"],
                    "label": v["label"],
                    "pos_uniprot": v["pos_uniprot"],
                    "two_star": v.get("two_star", False),
                }
            )
    if not variants:
        print("no cohort chunks found", file=sys.stderr)
        return 1

    # 2) accession-verified structures
    enrichment = json.loads(
        (REPO_ROOT / "data/gene_panel/panel_enrichment.json").read_text(encoding="utf-8")
    )
    acc_by_gene = {}
    genes_meta = enrichment.get("genes", {})
    gene_items = (
        genes_meta.items() if isinstance(genes_meta, dict) else genes_meta
    )
    for gene, meta in gene_items:
        acc = (meta or {}).get("uniprot")
        if acc and gene:
            acc_by_gene[gene] = acc
    afdb_dir = (
        REPO_ROOT / settings.afdb_dir if hasattr(settings, "afdb_dir") else REPO_ROOT / "data/afdb"
    )
    structures = load_panel_structures(afdb_dir, acc_by_gene)
    print(f"structures loaded: {len(structures)} genes")

    # per-structure residue lookups (computed once)
    lookups: dict[str, tuple[dict, dict]] = {}
    for gene, st in structures.items():
        lookups[gene] = (plddt_map(st), relative_sasa(st))

    # 3) TRAIN-ONLY corpora (LOCKED leakage rule) — LOO is applied inside
    #    hotspot_score on top of this.
    corpora: dict[str, dict[str, list[int]]] = {}
    for v in variants:
        if v["bucket"] != "train":
            continue
        klass = "pathogenic" if v["label"] == "PLP" else "benign"
        corpora.setdefault(v["gene"], {"pathogenic": [], "benign": []})[klass].append(
            v["pos_uniprot"]
        )
    for gene in corpora:  # de-dup positions
        for k in corpora[gene]:
            corpora[gene][k] = sorted(set(corpora[gene][k]))
    corpora_ready = {g for g, c in corpora.items() if c["pathogenic"] and c["benign"]}
    print(f"train corpora ready (both sides): {len(corpora_ready)} genes")

    # 4) per-variant features
    n_written = 0
    coverage = {
        "n": len(variants),
        "structure_available": 0,
        "position_in_model": 0,
        "plddt": 0,
        "relative_sasa": 0,
        "hotspot": 0,
        "missing_no_structure": 0,
        "missing_position": 0,
        "missing_corpora": 0,
    }
    with out_path.open("w", encoding="utf-8") as fh:
        for v in variants:
            gene = v["gene"]
            row = {
                "vcv": v["vcv"],
                "variation_id": v["variation_id"],
                "gene": gene,
                "pos_uniprot": v["pos_uniprot"],
                "bucket": v["bucket"],
                "label": v["label"],
                "two_star": v["two_star"],
                "plddt": None,
                "relative_sasa": None,
                "hotspot_z": None,
                "hotspot_pathogenic_density": None,
                "hotspot_benign_density": None,
                "structure_available": False,
                "missing_reason": None,
            }
            st = structures.get(gene)
            if st is None:
                row["missing_reason"] = "no_afdb_structure"
                coverage["missing_no_structure"] += 1
            else:
                row["structure_available"] = True
                coverage["structure_available"] += 1
                plddt, rel = lookups[gene]
                pos = v["pos_uniprot"]
                if pos not in plddt:
                    row["missing_reason"] = "position_not_in_model"
                    coverage["missing_position"] += 1
                else:
                    coverage["position_in_model"] += 1
                    row["plddt"] = plddt[pos]
                    row["relative_sasa"] = rel.get(pos)
                    if row["plddt"] is not None:
                        coverage["plddt"] += 1
                    if row["relative_sasa"] is not None:
                        coverage["relative_sasa"] += 1
                    corpus = corpora.get(gene)
                    if not corpus or not (corpus["pathogenic"] and corpus["benign"]):
                        row["missing_reason"] = row["missing_reason"] or "no_train_corpora"
                        coverage["missing_corpora"] += 1
                    else:
                        hs = hotspot_score(st, pos, corpus["pathogenic"], corpus["benign"])
                        if hs:
                            row["hotspot_z"] = hs["score"]
                            row["hotspot_pathogenic_density"] = hs["pathogenic_density"]
                            row["hotspot_benign_density"] = hs["benign_density"]
                            coverage["hotspot"] += 1
                        elif row["missing_reason"] is None:
                            row["missing_reason"] = "hotspot_unscoreable"
            fh.write(json.dumps(row, sort_keys=True) + "\n")
            n_written += 1

    print(json.dumps(coverage, indent=2))
    print(f"wrote {n_written} rows -> {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
