#!/usr/bin/env python3
"""Verify MANE-protein vs UniProt numbering for every panel gene (seqmap).

Why: variant p. positions come from ClinVar/MANE transcript numbering, but
structure + ESM sequences are UniProt entries. A constant offset (isoform
difference, e.g. SCN5A MANE 2,017 aa vs Q14524 2,016 aa) silently shifts
positions. This script PROVES, per gene, whether positions coincide:

  identical  — sequences match exactly (positions coincide by definition)
  offset:+N  — constant offset with >= 0.98 overlap identity; a MANE position
               p maps to UniProt position p+N (verified locally per variant
               at feature-build time via seqmap.map_position)
  needs_review — no single-offset consensus (multi-indel); per-variant local
               mapping only, never a blanket offset

Also cross-checks every cached REAL ESM score: the recorded (position, wt)
must match the UniProt sequence at that position (scores are keyed in the
numbering of the sequence they were computed on — any wt mismatch invalidates
the score row honestly).

Outputs:
  data/gene_panel/numbering_map.json   — per-gene verdict + stats (tracked)
  data/gene_panel/uniprot_sequences.json — cached authoritative sequences

Usage: python scripts/verify_numbering.py [--sleep 0.15]
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.request
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "packages" / "cgen-core"))

from cgen_core.seqmap import consensus_offset, span_identity  # noqa: E402

ENSEMBL_SEQ = "https://rest.ensembl.org/sequence/id/{id}?type=protein"
ENSEMBL_BATCH = "https://rest.ensembl.org/sequence/id"
UNIPROT_FASTA = "https://rest.uniprot.org/uniprotkb/{acc}.fasta"
UA = {"User-Agent": "cardio-genome-xr/0.2 (+numbering-verify)"}
HDR = {"Content-Type": "text/plain", "Accept": "text/plain"}
BATCH_HDR = {"Content-Type": "application/json", "Accept": "application/json"}


def get(url: str, headers: dict | None = None, retries: int = 3) -> str:
    last: Exception | None = None
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers=headers or UA)
            with urllib.request.urlopen(req, timeout=30) as resp:
                return resp.read().decode("utf-8")
        except Exception as exc:  # noqa: BLE001
            last = exc
            time.sleep(0.7 * (i + 1))
    raise OSError(f"request failed: {url} ({last})")


def fasta_seq(text: str) -> str:
    return "".join(line.strip() for line in text.splitlines()[1:])


def mane_protein(transcript_id: str) -> str:
    text = get(ENSEMBL_SEQ.format(id=transcript_id), headers={**UA, **HDR})
    # Ensembl returns plain sequence text (no FASTA header) for type=protein
    return "".join(text.split()).upper()


def mane_proteins_batch(transcript_ids: list[str]) -> dict[str, str]:
    """Fetch up to 50 protein sequences per POST (Ensembl batch endpoint).

    Ensembl rejects versioned IDs (ENST00000224784.10 -> 404 "No results
    found"), so versions are stripped and results are keyed by the bare ID.
    """
    bare = []
    for tid in transcript_ids:
        b = tid.split(".")[0]
        if b not in bare:
            bare.append(b)
    out: dict[str, str] = {}
    for i in range(0, len(bare), 50):
        batch = bare[i : i + 50]
        body = json.dumps({"ids": batch}).encode("utf-8")
        req = urllib.request.Request(
            f"{ENSEMBL_BATCH}?type=protein",
            data=body,
            headers={**UA, **BATCH_HDR},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=120) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        for rec in data:
            out[rec["query"]] = "".join(rec.get("seq", "").split()).upper()
    return out


def uniprot_seq(acc: str, cache: dict) -> str:
    if acc not in cache:
        cache[acc] = fasta_seq(get(UNIPROT_FASTA.format(acc=acc)))
    return cache[acc]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--enrichment", default="data/gene_panel/panel_enrichment.json")
    ap.add_argument("--out", default="data/gene_panel/numbering_map.json")
    ap.add_argument("--seq-cache", default="data/gene_panel/uniprot_sequences.json")
    ap.add_argument("--mane-cache", default="data/gene_panel/mane_sequences.json")
    ap.add_argument("--sleep", type=float, default=0.15)
    args = ap.parse_args()

    enrich = json.loads((REPO_ROOT / args.enrichment).read_text(encoding="utf-8"))
    seq_cache_path = REPO_ROOT / args.seq_cache
    seq_cache = (
        json.loads(seq_cache_path.read_text(encoding="utf-8"))
        if seq_cache_path.exists()
        else {}
    )
    mane_cache_path = REPO_ROOT / args.mane_cache
    mane_cache = (
        json.loads(mane_cache_path.read_text(encoding="utf-8"))
        if mane_cache_path.exists()
        else {}
    )

    rows, n_identical, n_offset, n_review, n_missing = {}, 0, 0, 0, 0
    targets = {
        sym: rec
        for sym, rec in enrich.get("genes", {}).items()
        if rec.get("uniprot") and rec.get("mane_ensembl_transcript")
    }
    print(f"fetching {len(targets)} MANE proteins (batched POST) ...")
    try:
        mane_seqs = mane_proteins_batch(
            [r["mane_ensembl_transcript"] for r in targets.values()]
        )
    except Exception as exc:  # noqa: BLE001
        print(f"Ensembl batch fetch failed ({exc}); falling back to per-gene")
        mane_seqs = {}
    for i, (sym, rec) in enumerate(sorted(targets.items()), 1):
        acc = rec.get("uniprot")
        enst = rec.get("mane_ensembl_transcript") or ""
        row = {"gene": sym, "uniprot": acc, "mane_transcript": enst or None}
        try:
            unip = uniprot_seq(acc, seq_cache)
            mane = mane_seqs.get(enst) or mane_seqs.get(enst.split(".")[0]) or mane_protein(enst)
        except OSError as exc:
            row["verdict"] = f"fetch_failed:{type(exc).__name__}"
            n_missing += 1
            rows[sym] = row
            continue
        offset, anchors, support = consensus_offset(unip, mane)
        row.update(
            {
                "uniprot_len": len(unip),
                "mane_len": len(mane),
                "anchors": anchors,
                "consensus_support": support,
            }
        )
        if unip == mane:
            row["verdict"] = "identical"
            row["offset"] = 0
            n_identical += 1
        elif offset is not None and abs(offset) <= 30:
            start = max(0, -offset)
            ident = span_identity(
                unip, start + offset, mane, start, min(len(unip) - offset, len(mane))
            )
            row["offset"] = offset
            row["overlap_identity"] = round(ident, 4) if ident is not None else None
            if ident is not None and ident >= 0.98:
                row["verdict"] = f"offset_signed_{offset:+d}"
                n_offset += 1
            else:
                row["verdict"] = "needs_review"
                n_review += 1
        else:
            row["verdict"] = "needs_review"
            n_review += 1
        rows[sym] = row
        if i % 20 == 0:
            print(f"  [{i}/82] identical={n_identical} offset={n_offset} review={n_review}")
        mane_cache[sym] = mane
        time.sleep(args.sleep)

    # ---- cross-check real ESM scores (JSONL exports) against UniProt seqs ----
    score_rows = []
    for jsonl in sorted((REPO_ROOT / "eval/exports").glob("esm2_scores*.jsonl")):
        for line in jsonl.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                val = json.loads(line)
                if val.get("is_stub") is False and val.get("llr") is not None:
                    val = dict(val)
                    val["_source"] = jsonl.name
                    score_rows.append(val)
            except json.JSONDecodeError:
                continue
    invalid, checked = [], 0
    seen_keys: set = set()
    for val in score_rows:
        protein = val.get("protein", "")
        gene = protein.split("|")[0] if "|" in protein else protein
        key = (gene, val.get("position"), val.get("wt"), val.get("mt"))
        if key in seen_keys:
            continue  # same variant scored once (SEED/CV duplicates)
        seen_keys.add(key)
        checked += 1
        pos, wt = val.get("position"), val.get("wt")
        acc = (enrich.get("genes", {}).get(gene) or {}).get("uniprot")
        seq = seq_cache.get(acc or "")
        if not seq:
            invalid.append({**val, "reason": "no uniprot sequence for gene"})
        elif not (1 <= int(pos) <= len(seq)) or seq[int(pos) - 1] != wt:
            invalid.append(
                {
                    "gene": gene,
                    "position": pos,
                    "wt": wt,
                    "reason": f"uniprot[{acc}] at {pos} is "
                    f"{seq[int(pos) - 1] if 1 <= int(pos) <= len(seq) else 'out of range'}",
                }
            )

    report = {
        "generated": time.strftime("%Y-%m-%d"),
        "n_genes": len(rows),
        "n_identical": n_identical,
        "n_constant_offset": n_offset,
        "n_needs_review": n_review,
        "n_missing": n_missing,
        "offset_genes": {
            s: r.get("offset")
            for s, r in rows.items()
            if r.get("verdict", "").startswith("offset_signed")
        },
        "review_genes": [s for s, r in rows.items() if r.get("verdict") == "needs_review"],
        "esm_score_crosscheck": {
            "n_real_scores": len(seen_keys),
            "n_checked": checked,
            "n_invalid": len(invalid),
            "invalid": invalid,
            "note": "score positions are in the numbering of the sequence they "
            "were computed on (structure/UniProt); wt mismatches invalidate rows",
        },
        "rows": rows,
    }
    out_path = REPO_ROOT / args.out
    out_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    seq_cache_path.write_text(json.dumps(seq_cache, sort_keys=True) + "\n", encoding="utf-8")
    mane_cache_path.write_text(json.dumps(mane_cache, sort_keys=True) + "\n", encoding="utf-8")
    print(
        f"numbering: identical={n_identical} offset={n_offset} "
        f"review={n_review} missing={n_missing} -> {out_path}"
    )
    print(f"  offset genes: {report['offset_genes']}")
    print(f"  needs review: {report['review_genes']}")
    print(f"  ESM cross-check: {len(score_rows)} real scores, {len(invalid)} INVALID")
    for inv in invalid[:10]:
        print(f"    invalid: {inv}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
