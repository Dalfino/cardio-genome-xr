#!/usr/bin/env python3
"""Export the ESM-2 calibration/benchmark cohort (v2 split, A3 gate).

Bridges the locked time-split to the Kaggle ESM pass: selects the cohort,
verifies every position on the MANE protein AND maps it to the UniProt
sequence (ref-aa agreement at both ends — the GLA lesson), chunks per gene,
writes the FASTA + chunk JSONs the Kaggle notebook consumes.

Cohort criteria (cgen_core.cohort, recorded in PAPER_A.md):
  v2 bucket (train / test_reclassified / test_new) · SNV · true missense ·
  unambiguous PLP-vs-BLB label · position verified on MANE · mappable to
  UniProt with ref-aa agreement.

Usage:
  python scripts/export_calibration_cohort.py [--out eval/exports/esm_cohort]
Outputs:
  <out>/cohort_sequences.fasta      (UniProt sequences, scoring reference)
  <out>/chunk_<GENE>.json           (variants per gene for the ESM pass)
  <out>/manifest.json               (counts, estimates, unmapped honesty list)
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter
from datetime import date
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "packages" / "cgen-core"))

from cgen_core.cohort import aa1, parse_missense, resolve_label  # noqa: E402
from cgen_core.seqmap import map_position, map_position_segmented  # noqa: E402
from cgen_core.time_split import DEFAULT_CUTOFF, parse_clinvar_date, parse_iso_day  # noqa: E402

PANEL_TSV = Path("data/clinvar/clinvar_panel_variants.tsv")
DATES_TSV = Path("data/clinvar/vcv_dates.tsv")
MANE_SEQS = Path("data/gene_panel/mane_sequences.json")
UNIPROT_SEQS = Path("data/gene_panel/uniprot_sequences.json")
ACCESSIONS = Path("data/gene_panel/accession_audit.json")

SEC_PER_POS_T4 = 0.3  # measured order of magnitude, esm2_t36_3B fp16


def variant_bucket(rows: list[dict[str, str]], created: str | None, cutoff: date) -> str:
    """v2 rule, inline (max LastEvaluated over the variant's RCV rows)."""
    label_dates = [d for d in (parse_clinvar_date(r.get("LastEvaluated", "")) for r in rows) if d]
    if not label_dates:
        return "unresolved"
    if max(label_dates) <= cutoff:
        return "train"
    created_d = parse_iso_day(created or "")
    return "test_new" if (created_d and created_d > cutoff) else "test_reclassified"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="eval/exports/esm_cohort")
    ap.add_argument("--cutoff", default=DEFAULT_CUTOFF.isoformat())
    args = ap.parse_args()
    cutoff = date.fromisoformat(args.cutoff)

    out_dir = REPO_ROOT / args.out
    out_dir.mkdir(parents=True, exist_ok=True)

    dates = {
        r["variation_id"]: r
        for r in csv.DictReader((REPO_ROOT / DATES_TSV).open(encoding="utf-8"), delimiter="\t")
    }
    mane = json.loads((REPO_ROOT / MANE_SEQS).read_text(encoding="utf-8"))
    uniprot = json.loads((REPO_ROOT / UNIPROT_SEQS).read_text(encoding="utf-8"))
    audit = json.loads((REPO_ROOT / ACCESSIONS).read_text(encoding="utf-8"))
    gene_to_acc = {row["gene"]: row["correct_accession"] for row in audit["rows"]}

    rows_by_vid: dict[str, list[dict[str, str]]] = {}
    with (REPO_ROOT / PANEL_TSV).open(encoding="utf-8") as fh:
        for row in csv.DictReader(fh, delimiter="\t"):
            vid = (row.get("VariationID") or "").strip()
            if vid:
                rows_by_vid.setdefault(vid, []).append(row)

    kept: dict[str, list[dict]] = {}
    unmapped: list[dict] = []
    bucket_counts: Counter = Counter()
    label_counts: Counter = Counter()
    two_star_counts: Counter = Counter()
    mapper_used: Counter = Counter()
    n_selected = 0

    for vid, rcs in sorted(rows_by_vid.items(), key=lambda kv: int(kv[0])):
        vdates = dates.get(vid)
        bucket = variant_bucket(rcs, (vdates or {}).get("date_created"), cutoff)
        if bucket == "unresolved":
            continue
        label = resolve_label({r["ClinicalSignificance"] for r in rcs})
        if label is None:
            continue
        hit = None
        for r in rcs:
            if r["Type"] != "single nucleotide variant":
                continue
            parsed = parse_missense(r["Name"] or "")
            if parsed:
                hit = (r["GeneSymbol"], parsed, r)
                break
        if not hit:
            continue
        gene, (wt3, pos_mane, mt3), row = hit
        n_selected += 1

        mane_seq = mane.get(gene)
        acc = gene_to_acc.get(gene)
        up_seq = uniprot.get(acc) if acc else None
        reason = None
        if not mane_seq:
            reason = "no MANE protein sequence"
        elif not up_seq:
            reason = f"no UniProt sequence (acc={acc})"
        elif not (1 <= pos_mane <= len(mane_seq)):
            reason = "position outside MANE protein"
        elif mane_seq[pos_mane - 1] != aa1(wt3):
            reason = f"MANE ref-aa mismatch: {mane_seq[pos_mane - 1]} != {aa1(wt3)}"
        else:
            rep = map_position(up_seq, mane_seq, pos_mane)
            mapper = "global"
            if rep.mapped_position is None:
                # rescue: multi-indel isoform pairs need local re-anchoring
                rep = map_position_segmented(up_seq, mane_seq, pos_mane)
                mapper = "segmented"
            if rep.mapped_position is None:
                reason = f"unmappable MANE->UniProt: {rep.reason}"
            elif up_seq[rep.mapped_position - 1] != aa1(wt3):
                reason = (
                    f"UniProt ref-aa mismatch @{rep.mapped_position}: "
                    f"{up_seq[rep.mapped_position - 1]} != {aa1(wt3)}"
                )
            else:
                mapper_used[mapper] += 1
        if reason:
            unmapped.append({"variation_id": vid, "gene": gene, "reason": reason})
            continue

        pos_up = rep.mapped_position  # type: ignore[union-attr]
        kept.setdefault(gene, []).append(
            {
                "variation_id": vid,
                "vcv": (vdates or {}).get("accession", f"VCV{int(vid):010d}"),
                "bucket": bucket,
                "label": label,
                "pos_uniprot": pos_up,
                "wt": aa1(wt3),
                "mt": aa1(mt3),
                "pos_mane": pos_mane,
                "two_star": row.get("cgx_two_star") == "True",
            }
        )
        bucket_counts[bucket] += 1
        label_counts[label] += 1
        if row.get("cgx_two_star") == "True":
            two_star_counts[bucket] += 1

    # ---- write FASTA + per-gene chunks ---------------------------------
    n_positions = sum(len(v) for v in kept.values())
    with (out_dir / "cohort_sequences.fasta").open("w", encoding="utf-8") as fh:
        for gene in sorted(kept):
            acc = gene_to_acc[gene]
            fh.write(f">{gene}_{acc}\n{uniprot[acc]}\n")
    for gene, variants in sorted(kept.items()):
        (out_dir / f"chunk_{gene}.json").write_text(
            json.dumps({"gene": gene, "variants": variants}, indent=1) + "\n",
            encoding="utf-8",
        )

    manifest = {
        "cohort_criteria": (
            "v2 time-split bucket (train/test_reclassified/test_new); SNV; "
            "true missense p.Xxx#Yyy; unambiguous PLP-vs-BLB label across ALL "
            "RCV rows; MANE ref-aa verified; MANE->UniProt mapped with "
            "ref-aa agreement (cgen_core.cohort + cgen_core.seqmap)"
        ),
        "cutoff": cutoff.isoformat(),
        "n_selected_missense": n_selected,
        "n_mapped": n_positions,
        "n_unmapped": len(unmapped),
        "buckets": dict(bucket_counts),
        "labels": dict(label_counts),
        "two_star_by_bucket": dict(two_star_counts),
        "genes": {g: len(v) for g, v in sorted(kept.items())},
        "estimated_t4_hours": round(n_positions * SEC_PER_POS_T4 / 3600, 2),
        "position_mapping": dict(mapper_used),
        "unmapped_sample": unmapped[:50],
        "unmapped_reasons": dict(Counter(u["reason"].split(":")[0] for u in unmapped)),
    }
    (out_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(f"selected {n_selected} missense | mapped {n_positions} | unmapped {len(unmapped)}")
    print(f"position mapping: {dict(mapper_used)}")
    print(f"buckets {dict(bucket_counts)} | labels {dict(label_counts)}")
    print(f"genes {len(kept)} | est {manifest['estimated_t4_hours']} T4-h @ {SEC_PER_POS_T4}s/pos")
    print(f"unmapped reasons: {manifest['unmapped_reasons']}")
    print(f"written: {out_dir}/ (cohort_sequences.fasta, chunk_*.json, manifest.json)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
