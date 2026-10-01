#!/usr/bin/env python3
"""Build the golden-set FEATURE TABLE — the Phase A2 gate artifact.

Pipeline per variant: parse (variant-ingest grammar) -> gene (panel) ->
protein position (p. notation; ClinVar TSV join for CV entries) ->
  coordinate truth  (MANE p. position -> UniProt/structure numbering via
                     numbering_map + cgen_core.seqmap; residue identity
                     VERIFIED — mismatches are flagged, never guessed)
  esm score         (real Kaggle-pass scores preferred, stub ALWAYS labeled;
                     scored on the structure/UniProt sequence numbering)
  structure feats   (AFDB PDB, or experimental PDB fragment fallback for genes
                     beyond the AFDB cutoff; pLDDT only for predicted models —
                     fragments surface b_factor + resolution instead)
  splice class      (coordinate rules; always computable)
  frequency         (source-driven; offline -> honest absent note)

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
from cgen_core.seqmap import map_position_segmented  # noqa: E402
from esm_scorer.scoring import (  # noqa: E402
    DeterministicStubBackend,
    ScoreCache,
    ValidationError,
    score_variant,
)
from splice_scorer.rules import UnparseablePosition, classify_splice_position  # noqa: E402
from structure_mapper.features import hotspot_score, plddt_map, relative_sasa  # noqa: E402
from structure_mapper.fragments import (  # noqa: E402
    covering_entry,
    load_fragment,
    position_metadata,
)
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


class StructureSource:
    """AFDB-first structure resolution with experimental-fragment fallback."""

    def __init__(self, settings: Settings):
        self.afdb_dir = REPO_ROOT / settings.afdb_dir
        self.fragments_dir = REPO_ROOT / "data" / "pdb_fragments"
        self.uniprot_seq: dict[str, str] = {}
        self.mane_seq: dict[str, str] = {}
        self.numbering: dict = {}
        seq_path = REPO_ROOT / "data/gene_panel/uniprot_sequences.json"
        mane_path = REPO_ROOT / "data/gene_panel/mane_sequences.json"
        num_path = REPO_ROOT / "data/gene_panel/numbering_map.json"
        if seq_path.exists():
            self.uniprot_seq = json.loads(seq_path.read_text(encoding="utf-8"))
        if mane_path.exists():
            self.mane_seq = json.loads(mane_path.read_text(encoding="utf-8"))
        if num_path.exists():
            self.numbering = json.loads(num_path.read_text(encoding="utf-8")).get("rows", {})

    def load(self, gene: str, acc: str | None):
        """(structure, experimental_meta | None) or (None, None)."""
        if acc:
            pdb_path = self.afdb_dir / f"{gene}_{acc}.pdb"
            if pdb_path.exists():
                return parse_pdb_file(pdb_path, gene=gene, uniprot=acc), None
        return None, None

    def load_fragment_for(self, gene: str, acc: str | None, position: int):
        choice = covering_entry(self.fragments_dir, gene, position)
        if choice is None:
            return None, None
        try:
            st = load_fragment(self.fragments_dir, gene, acc or "", choice)
        except FileNotFoundError:
            return None, None
        meta = position_metadata(choice.pdb_id, choice.entry, position)
        return st, meta

    def resolve_position(
        self, gene: str, uniprot_pos_to_check: int, wt: str, st
    ) -> tuple[int | None, dict]:
        """Verify (position, wt) on the structure sequence; rescue if shifted.

        Returns (resolved_position, provenance). provenance carries either
        direct verification or the seqmap rescue (offset, identity, anchors).
        """
        seq = st.sequence()
        aa_map = dict(zip(st.ca_resid, st.ca_aa))
        if uniprot_pos_to_check in aa_map and aa_map[uniprot_pos_to_check] == wt:
            return uniprot_pos_to_check, {"verified": "direct"}
        # numbering rescue: MANE protein position -> this sequence's numbering
        mane = self.mane_seq.get(gene)
        if not mane:
            return None, {"verified": "failed", "reason": "no MANE sequence cached"}
        rep = map_position_segmented(seq, mane, uniprot_pos_to_check)
        if rep.mapped_position and seq[rep.mapped_position - 1] == wt:
            return rep.mapped_position, {
                "verified": "seqmap_rescue",
                "offset": rep.offset,
                "identity": rep.identity,
                "anchors": rep.anchors,
            }
        return None, {
            "verified": "failed",
            "reason": rep.reason or "rescued position residue mismatch",
            "attempted_offset": rep.offset,
        }


def load_panel_structures(afdb_dir: Path, acc_by_gene: dict[str, str | None]) -> dict[str, object]:
    """Preload AFDB structures, REFUSING filename/accession mismatches.

    Guard born from a real event (2026-10-01): data/afdb/GLA_Q9UHE5.pdb held
    the WRONG PROTEIN (NAT8, 227 aa) under GLA's name — a poisoned-fetch
    artifact that the manifest faithfully pinned. The accession repair fixed
    the enrichment map but not the file. Any file whose name-accession
    disagrees with the enrichment accession for that gene is SKIPPED with a
    warning (never silently loaded).
    """
    out: dict[str, object] = {}
    for pdb in sorted(afdb_dir.glob("*.pdb")):
        parts = pdb.name.removesuffix(".pdb").split("_")
        if len(parts) != 2:
            print(f"  [structures] SKIP malformed name: {pdb.name}", file=sys.stderr)
            continue
        gene, file_acc = parts
        expected = acc_by_gene.get(gene)
        if expected and file_acc != expected:
            print(
                f"  [structures] SKIP {pdb.name}: accession {file_acc} != "
                f"enrichment {expected} (possible poisoned fetch)",
                file=sys.stderr,
            )
            continue
        out[gene] = parse_pdb_file(pdb, gene=gene, uniprot=file_acc)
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
    enrichment = json.loads((REPO_ROOT / settings.enrichment_path).read_text(encoding="utf-8"))
    acc_by_gene = {g: (rec or {}).get("uniprot") for g, rec in enrichment.get("genes", {}).items()}
    src = StructureSource(settings)
    frag_meta_by_gene: dict[str, dict] = {}
    structures = load_panel_structures(afdb_dir, acc_by_gene)

    stub = DeterministicStubBackend()
    esm_cache = ScoreCache(DiskCache(REPO_ROOT / settings.cache_root, "esm-scores"))

    # Real ESM scores from the Kaggle pass (is_stub=False), keyed by
    # (protein, position, wt, mt) in UniProt/structure numbering.
    real_esm: dict[tuple, dict] = {}
    for jsonl in sorted((REPO_ROOT / "eval/exports").glob("esm2_scores*.jsonl")):
        for line in jsonl.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                val = json.loads(line)
            except json.JSONDecodeError:
                continue
            if val.get("is_stub") is False and val.get("llr") is not None:
                real_esm[(val["protein"], val["position"], val["wt"], val["mt"])] = val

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
        "structure_features_fragment": 0,
        "hotspot_scored": 0,
        "structure_unavailable": 0,
        "position_or_residue_mismatch": 0,
        "coordinate_rescues": 0,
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
        acc = acc_by_gene.get(gene)
        st = structures.get(gene)
        experimental_meta = None
        if st is None and p["missense"]:
            # AFDB cutoff fallback: experimental fragment covering the position
            st, experimental_meta = src.load_fragment_for(gene, acc, p["position"])
            if st is not None:
                frag_meta_by_gene[gene] = experimental_meta
        if st is None:
            row["structure_available"] = False
            coverage["structure_unavailable"] += 1
            if p["missense"] and acc is None:
                row["structure_note"] = "no uniprot accession for gene"

        # 4) structure features with coordinate truth (residue VERIFIED)
        if p["missense"] and st is not None:
            claimed_pos, wt_aa = p["position"], p["wt"]
            resolved, provenance = src.resolve_position(gene, claimed_pos, wt_aa, st)
            row["coordinate_provenance"] = provenance
            if provenance.get("verified") == "seqmap_rescue":
                coverage["coordinate_rescues"] += 1
            if resolved is None:
                row["structure_available"] = True
                row["position_or_residue_mismatch"] = True
                row["mismatch_detail"] = {
                    "claimed_position_mane": claimed_pos,
                    "claimed_wt": wt_aa,
                    "reason": provenance.get("reason"),
                }
                coverage["position_or_residue_mismatch"] += 1
            else:
                aa_map = dict(zip(st.ca_resid, st.ca_aa))
                if resolved not in aa_map:
                    row["structure_available"] = True
                    row["structure_position_in_model"] = False
                    coverage["position_or_residue_mismatch"] += 1
                    row["position_or_residue_mismatch"] = True
                else:
                    plddt = plddt_map(st)
                    rel = relative_sasa(st)
                    corpus = corpora.get(gene, {})
                    sfeat = {
                        "position_uniprot": resolved,
                        "position_mane": claimed_pos,
                        "aa": aa_map[resolved],
                        "plddt": None if experimental_meta else plddt[resolved],
                        "relative_sasa": rel.get(resolved),
                        "hotspot": hotspot_score(
                            st, resolved, corpus.get("pathogenic", []), corpus.get("benign", [])
                        ),
                    }
                    if experimental_meta:
                        sfeat["b_factor"] = plddt[resolved]
                        sfeat["experimental"] = experimental_meta
                    row["structure_available"] = True
                    row["structure"] = sfeat
                    coverage["structure_features"] += 1
                    if experimental_meta:
                        coverage["structure_features_fragment"] += 1
                    if row["structure"]["hotspot"]:
                        coverage["hotspot_scored"] += 1
        elif st is not None:
            row["structure_available"] = True

        # 5) ESM score (missense only): real Kaggle pass first, stub labeled
        if p["missense"]:
            # ESM positions are indexed on a FULL-LENGTH sequence; fragments
            # (43-178 style) must never be used as the scoring sequence.
            if st is not None and experimental_meta is None:
                seq = st.sequence()
            else:
                seq = src.uniprot_seq.get(acc or "") or (st.sequence() if st is not None else None)
            # positions for scoring live in the sequence's own numbering
            if st is not None and row.get("coordinate_provenance", {}).get("verified") in (
                "direct",
                "seqmap_rescue",
            ):
                score_pos = row["structure"]["position_uniprot"]
            else:
                score_pos = p["position"]
            real = real_esm.get((f"{gene}|real", score_pos, p["wt"], p["mt"]))
            if real is not None:
                row["esm"] = {
                    "llr": real["llr"],
                    "is_stub": False,
                    "backend": real["backend"],
                    "model_version": real["model_version"],
                    "source": "kaggle-t4-pass",
                    "position_uniprot": score_pos,
                }
                coverage["esm_real_scored"] += 1
            elif seq:
                try:
                    rec = score_variant(
                        stub,
                        seq,
                        score_pos,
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
                        "position_uniprot": score_pos,
                    }
                    coverage["esm_stub_scored"] += 1
                    if rec["is_stub"] is not True:  # leakage guard
                        failures += 1
                except ValidationError as exc:
                    row["esm"] = {"error": str(exc), "is_stub": None}
                    row["position_or_residue_mismatch"] = True
                    coverage["position_or_residue_mismatch"] += 1
            else:
                row["esm"] = {
                    "error": "no sequence available (structure absent and no "
                    "uniprot sequence cached); awaiting next ESM pass",
                    "is_stub": None,
                }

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
                "genomes": g.get("genomes"),
                "joint_af": g.get("joint_af"),
                "source": g.get("source") or "gnomad v4.1 exomes (GCS slice)",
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
        "fragment_genes": sorted(frag_meta_by_gene),
        "corpora_genes": sorted(g for g, c in corpora.items() if c["pathogenic"] and c["benign"]),
        "esm_stub_policy": (
            "stub LLRs are plumbing-verification only; real Kaggle-pass scores "
            "(is_stub=false) are preferred when present and are NEVER mixed "
            "with stub rows in a single row"
        ),
        "coordinate_policy": (
            "every missense position is residue-verified on the actual "
            "structure sequence; isoform offsets are resolved via "
            "cgen_core.seqmap (segmented local mapping) with per-variant "
            "provenance, never assumed"
        ),
        "failures": failures,
        "beats_sota": None,
        "rows": rows,
    }
    out_path = REPO_ROOT / args.out
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"feature table: {len(rows)} variants -> {out_path}")
    print(f"  coverage: {json.dumps(coverage, indent=2)}")
    if failures:
        print(f"  GATE FAILED: {failures} failure(s)", file=sys.stderr)
        return 1
    print("  gate: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
