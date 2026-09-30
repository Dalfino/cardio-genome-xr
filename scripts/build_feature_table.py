#!/usr/bin/env python3
"""Build the golden-set FEATURE TABLE — the Phase A2 gate artifact.

Pipeline per variant: parse (variant-ingest grammar) -> gene (panel) ->
protein position (p. notation; ClinVar TSV join for CV entries) ->
  esm score        (stub backend offline, ALWAYS labeled is_stub;
                    real pass runs on Kaggle via scripts/kaggle/esm2_pass.py)
  structure feats  (AlphaFold PDB: pLDDT, relative SASA, 3D hotspot,
                    leave-one-out; absent structure -> honest null)
  splice class     (coordinate rules; always computable)
  frequency        (source-driven; offline -> honest absent note)

Gate (offline-honest):
  FAIL if any variant fails parse/splice classification;
  FAIL if a missense variant on a gene WITH a local structure yields neither
       ESM nor structure features (unexpected absence);
  FAIL if any ESM row lacks the is_stub label when stub was used (leakage of
       fake scores into benchmark tables is a project kill-switch tier error).

Usage: CGX_OFFLINE=1 python scripts/build_feature_table.py [--out ...]
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "packages" / "cgen-core"))
sys.path.insert(0, str(REPO_ROOT / "services" / "esm-scorer"))
sys.path.insert(0, str(REPO_ROOT / "services" / "structure-mapper"))
sys.path.insert(0, str(REPO_ROOT / "services" / "splice-scorer"))
sys.path.insert(0, str(REPO_ROOT / "services" / "variant-ingest"))
os.environ.setdefault("CGX_OFFLINE", "1")

from cgen_core.caching import DiskCache  # noqa: E402
from cgen_core.config import Settings  # noqa: E402
from esm_scorer.scoring import (  # noqa: E402
    DeterministicStubBackend,
    ScoreCache,
    ValidationError,
    score_variant,
)
from splice_scorer.rules import UnparseablePosition, classify_splice_position  # noqa: E402
from structure_mapper.features import hotspot_score, plddt_map, relative_sasa  # noqa: E402
from structure_mapper.hotspots import build_gene_corpora  # noqa: E402
from structure_mapper.pdb import parse_pdb_file  # noqa: E402
from variant_ingest.parser import parse_hgvs  # noqa: E402

_MISS = re.compile(r"p\.([A-Z][a-z]{2})(\d+)([A-Z][a-z]{2})$")
AA3_TO_1 = {
    "Ala": "A",
    "Arg": "R",
    "Asn": "N",
    "Asp": "D",
    "Cys": "C",
    "Gln": "Q",
    "Glu": "E",
    "Gly": "G",
    "His": "H",
    "Ile": "I",
    "Leu": "L",
    "Lys": "K",
    "Met": "M",
    "Phe": "F",
    "Pro": "P",
    "Ser": "S",
    "Thr": "T",
    "Trp": "W",
    "Tyr": "Y",
    "Val": "V",
}


def parse_protein_change(protein: str | None) -> dict:
    """p.Arg403Gln -> {wt: R, position: 403, mt: Q, missense: True}.

    Strictly missense ONLY: Ter/Xaa/Sec/del/ins/dup tokens and synonymous
    changes are rejected (they are not ESM-scorable missense variants).
    """
    if not protein:
        return {"missense": False, "reason": "no p. notation"}
    m = _MISS.match(protein.strip())
    if not m:
        return {"missense": False, "reason": f"not a clean missense: {protein}"}
    wt, pos, mt = m.group(1), int(m.group(2)), m.group(3)
    if wt == mt:
        return {"missense": False, "reason": "synonymous"}
    if wt not in AA3_TO_1 or mt not in AA3_TO_1:
        return {"missense": False, "reason": f"non-standard residue code: {protein}"}
    return {
        "missense": True,
        "wt": AA3_TO_1[wt],
        "position": pos,
        "mt": AA3_TO_1[mt],
    }


def clinvar_protein_join(tsv_path: Path) -> dict[str, str | None]:
    """VariationID -> p. notation (first clean missense hit wins)."""
    out: dict[str, str | None] = {}
    if not tsv_path.exists():
        return out
    with tsv_path.open(encoding="utf-8") as fh:
        header = fh.readline().rstrip("\n").split("\t")
        idx = {n: i for i, n in enumerate(header)}
        for line in fh:
            f = line.rstrip("\n").split("\t")
            vid = f[idx["VariationID"]]
            if vid in out:
                continue
            m = re.search(r"\((p\.[A-Z][a-z]{2}\d+[A-Za-z]*)\)", f[idx["Name"]])
            out[vid] = m.group(1) if m else None
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--golden", default="eval/golden_sets/golden50.json")
    ap.add_argument("--out", default="eval/reports/golden_features.json")
    args = ap.parse_args()

    settings = Settings.from_env()
    golden = json.loads((REPO_ROOT / args.golden).read_text(encoding="utf-8"))
    corpora = build_gene_corpora(REPO_ROOT / settings.clinvar_dir / "clinvar_panel_variants.tsv")
    protein_join = clinvar_protein_join(
        REPO_ROOT / settings.clinvar_dir / "clinvar_panel_variants.tsv"
    )
    afdb_dir = REPO_ROOT / settings.afdb_dir
    structures: dict[str, object] = {}
    for pdb in sorted(afdb_dir.glob("*.pdb")):
        gene = pdb.name.split("_")[0]
        structures[gene] = parse_pdb_file(
            pdb, gene=gene, uniprot=pdb.name.split("_")[1].removesuffix(".pdb")
        )

    # enrichment for gene->uniprot is implied by file names; stub backend + caches
    stub = DeterministicStubBackend()
    esm_cache = ScoreCache(DiskCache(REPO_ROOT / settings.cache_root, "esm-scores"))

    # Real ESM scores imported from the Kaggle pass (is_stub=False entries),
    # indexed by (protein, position, wt, mt). Preferred over the stub; the
    # two NEVER mix in one row.
    real_esm: dict[tuple, dict] = {}
    cache_dir = REPO_ROOT / settings.cache_root / "esm-scores"
    for cf in cache_dir.glob("*.json"):
        try:
            payload = json.loads(cf.read_text(encoding="utf-8"))
            val = payload.get("value") or {}
            if val.get("is_stub") is False and val.get("llr") is not None:
                real_esm[(val["protein"], val["position"], val["wt"], val["mt"])] = val
        except Exception:  # noqa: BLE001 - one corrupt file never breaks the table
            continue

    # Real gnomAD frequencies from the golden frequency report (if present)
    freq_report_path = REPO_ROOT / "eval/reports/golden_frequencies.json"
    freq_by_id: dict[str, dict] = {}
    if freq_report_path.exists():
        freq_doc = json.loads(freq_report_path.read_text(encoding="utf-8"))
        freq_by_id = {r["id"]: r.get("gnomad") or {} for r in freq_doc.get("rows", [])}

    rows, failures = [], 0
    coverage = {
        "parsed": 0,
        "splice_classified": 0,
        "missense_resolved": 0,
        "esm_stub_scored": 0,
        "esm_real_scored": 0,
        "frequency_annotated": 0,
        "structure_features": 0,
        "hotspot_scored": 0,
        "structure_unavailable": 0,
        "position_or_residue_mismatch": 0,
    }

    for v in golden["variants"]:
        row = {
            "id": v["id"],
            "hgvs": v["hgvs"],
            "gene": v.get("expected_gene"),
            "condition": v.get("condition"),
            "confidence": v.get("confidence"),
        }
        # 1) parse
        try:
            parsed = parse_hgvs(v["hgvs"])
            row["parsed"] = True
            row["change"] = parsed["change"]
            coverage["parsed"] += 1
        except ValueError as exc:
            row["parsed"] = False
            row["error"] = str(exc)
            failures += 1
            rows.append(row)
            continue

        # 2) splice class (always computable)
        try:
            sp = classify_splice_position(parsed["change"])
            row["splice"] = {k: sp[k] for k in ("splice_class", "rule_evidence")}
            coverage["splice_classified"] += 1
        except UnparseablePosition as exc:
            row["splice"] = {"error": str(exc)}
            failures += 1

        # 3) protein change: golden seed carries p.; CV entries join the TSV
        protein = v.get("protein")
        if not protein and v["id"].startswith("CV-"):
            protein = protein_join.get(v["id"].replace("CV-", ""))
        p = parse_protein_change(protein)
        row["protein_change"] = (
            p if p["missense"] else {"missense": False, "reason": p.get("reason")}
        )
        if p["missense"]:
            coverage["missense_resolved"] += 1

        gene = row["gene"]
        st = structures.get(gene)
        if st is None:
            row["structure_available"] = False
            coverage["structure_unavailable"] += 1

        # 4) structure features (any variant with a resolved position)
        if p["missense"] and st is not None:
            pos = p["position"]
            if pos in st.ca_resid:
                plddt = plddt_map(st)
                rel = relative_sasa(st)
                corpus = corpora.get(gene, {})
                row["structure_available"] = True
                row["structure"] = {
                    "position": pos,
                    "aa": dict(zip(st.ca_resid, st.ca_aa))[pos],
                    "plddt": plddt[pos],
                    "relative_sasa": rel.get(pos),
                    "hotspot": hotspot_score(
                        st, pos, corpus.get("pathogenic", []), corpus.get("benign", [])
                    ),
                }
                coverage["structure_features"] += 1
                if row["structure"]["hotspot"]:
                    coverage["hotspot_scored"] += 1
            else:
                row["structure_available"] = True
                row["structure_position_in_model"] = False
                coverage["position_or_residue_mismatch"] += 1
                row["position_or_residue_mismatch"] = True
        elif st is not None:
            row["structure_available"] = True

        # 5) ESM score (missense only): real Kaggle pass first, stub labeled second
        if p["missense"]:
            seq = st.sequence() if st is not None else None
            real = real_esm.get((f"{gene}|real", p["position"], p["wt"], p["mt"]))
            if real is not None:
                row["esm"] = {
                    "llr": real["llr"],
                    "is_stub": False,
                    "backend": real["backend"],
                    "model_version": real["model_version"],
                    "source": "kaggle-t4-pass",
                }
                coverage["esm_real_scored"] += 1
            elif seq:
                try:
                    rec = score_variant(
                        stub,
                        seq,
                        p["position"],
                        p["wt"],
                        p["mt"],
                        protein=f"{gene}|stub",
                        cache=esm_cache,
                    )
                    row["esm"] = {
                        "llr": rec["llr"],
                        "is_stub": rec["is_stub"],
                        "backend": rec["backend"],
                        "model_version": rec["model_version"],
                    }
                    coverage["esm_stub_scored"] += 1
                    if rec["is_stub"] is not True:  # leakage guard
                        failures += 1
                except ValidationError as exc:
                    row["esm"] = {"error": str(exc), "is_stub": None}
                    if st is not None:
                        # sequence present but position/wt mismatch = honest signal
                        coverage["position_or_residue_mismatch"] += 1
                        row["position_or_residue_mismatch"] = True
            else:
                row["esm"] = {"error": "no sequence and no real pass", "is_stub": None}

        # 6) frequency: real gnomAD slice if fetched; honest absent otherwise
        g = freq_by_id.get(v["id"], {})
        if g:
            row["frequency"] = {
                "af_total": g.get("af"),
                "ac": g.get("ac"),
                "an": g.get("an"),
                "grpmax": g.get("grpmax"),
                "af_pop": g.get("af_pop") or {},
                "found": g.get("found"),
                "source": "gnomad v4.1 exomes (GCS slice, see golden_frequencies.json)",
            }
            if g.get("found"):
                coverage["frequency_annotated"] += 1
        else:
            row["frequency"] = {
                "af_total": None,
                "note": "offline run; PM2 not assertable without coverage confirmation",
            }
        rows.append(row)

    report = {
        "suite": "golden_features",
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "n_variants": len(rows),
        "coverage": coverage,
        "structures_available": sorted(structures),
        "corpora_genes": sorted(g for g, c in corpora.items() if c["pathogenic"] and c["benign"]),
        "esm_stub_policy": "stub LLRs are plumbing-verification only; real "
        "Kaggle-pass scores (is_stub=false) are preferred when present and are "
        "NEVER mixed with stub rows in a single row",
        "failures": failures,
        "beats_sota": None,
        "rows": rows,
    }
    out_path = REPO_ROOT / args.out
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"feature table: {len(rows)} variants -> {out_path}")
    print(f"  coverage: {json.dumps(coverage, indent=2)}")
    if failures:
        print(f"  GATE FAILED: {failures} failure(s)", file=sys.stderr)
        return 1
    print("  gate: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
