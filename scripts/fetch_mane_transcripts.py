#!/usr/bin/env python3
"""Resolve MANE Select transcripts for the panel from the NCBI MANE summary file.

Strategy (deterministic + hashable, better than 82 API calls):
  1. Download the official MANE summary (one file, all human genes) from
     NCBI RefSeq FTP: MANE.GRCh38.v{X}.summary.txt.gz under .../MANE_human/current/
  2. sha256 the snapshot and record it in the overlay report (provenance rule).
  3. Map panel symbols -> MANE Select RefSeq accession (+version), Ensembl gene
     id, and MANE status (select vs plus_clinical).

The downloaded snapshot is kept at data/gene_panel/MANE_summary.txt.gz so the
overlay can be rebuilt offline; `scripts/build_manifest.py` hashes it.

Usage:  python scripts/fetch_mane_transcripts.py [--panel PATH] [--out PATH]
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import re
import time
import urllib.request
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
BASE = "https://ftp.ncbi.nlm.nih.gov/refseq/MANE/MANE_human/current/"


def discover_latest() -> str:
    req = urllib.request.Request(BASE, headers={"User-Agent": "cgx/0.1"})
    with urllib.request.urlopen(req, timeout=30) as r:
        listing = r.read().decode()
    m = re.search(r"MANE\.GRCh38\.v[\d.]+\.summary\.txt\.gz", listing)
    if not m:
        raise RuntimeError("no MANE summary file found in current/ listing")
    return m.group(0)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--panel", default="data/gene_panel/panel_v1.json")
    ap.add_argument("--out", default="data/gene_panel/panel_enrichment.json")
    ap.add_argument("--keep-snapshot", action="store_true", default=True)
    args = ap.parse_args()

    panel_path = REPO_ROOT / args.panel if not Path(args.panel).is_absolute() else Path(args.panel)
    panel = json.loads(panel_path.read_text(encoding="utf-8"))
    symbols = {g["symbol"] for g in panel["genes"]}

    filename = discover_latest()
    url = BASE + filename
    print(f"downloading {url} ...")
    req = urllib.request.Request(url, headers={"User-Agent": "cardio-genome-xr/0.1"})
    with urllib.request.urlopen(req, timeout=120) as resp:
        raw = resp.read()
    digest = hashlib.sha256(raw).hexdigest()
    print(f"downloaded {len(raw) / 1e6:.1f} MB, sha256={digest[:16]}...")

    snapshot_path = REPO_ROOT / "data" / "gene_panel" / "MANE_summary.txt.gz"
    snapshot_path.parent.mkdir(parents=True, exist_ok=True)
    snapshot_path.write_bytes(raw)

    text = gzip.decompress(raw).decode("utf-8")
    lines = text.strip().splitlines()
    header = lines[0].lstrip("#").split("\t")
    idx = {name.strip(): i for i, name in enumerate(header)}

    mane_rows = {}
    for line in lines[1:]:
        f = line.split("\t")
        row = {k: f[i] for k, i in idx.items() if i < len(f)}
        sym = row.get("symbol", "")
        status = (row.get("MANE_status") or "").strip().lower()
        existing = mane_rows.get(sym)
        # Genes can have BOTH a Select and a Plus Clinical row -> prefer Select.
        if existing is None or (
            status == "mane select" and existing.get("MANE_status", "").lower() != "mane select"
        ):
            mane_rows[sym] = row

    out_path = REPO_ROOT / args.out if not Path(args.out).is_absolute() else Path(args.out)
    overlay = {"updated": "", "genes": {}}
    if out_path.exists():  # merge with pre-existing enrichment (e.g. UniProt)
        overlay["genes"] = json.loads(out_path.read_text(encoding="utf-8")).get("genes", {})

    resolved, plus_clinical, missing = 0, [], []
    for sym in symbols:
        entry = overlay["genes"].setdefault(sym, {})
        row = mane_rows.get(sym)
        if row is None:
            missing.append(sym)
            continue
        status = (row.get("MANE_status") or "").strip().lower()
        entry["ensembl_gene_id"] = row.get("Ensembl_Gene") or None
        entry["mane_status"] = status or None
        entry["mane_transcript"] = row.get("RefSeq_nuc") or None
        entry["mane_protein"] = row.get("RefSeq_prot") or None
        entry["mane_ensembl_transcript"] = row.get("Ensembl_nuc") or None
        entry["ncbi_gene_id"] = (row.get("NCBI_GeneID") or "").replace("GeneID:", "") or None
        if status == "mane select":
            resolved += 1
        elif status == "mane plus clinical":
            plus_clinical.append(sym)

    overlay["updated"] = time.strftime("%Y-%m-%d")
    overlay["report"] = {
        "source": "NCBI RefSeq FTP MANE summary (current/)",
        "source_file": filename,
        "source_url": url,
        "source_sha256": digest,
        "mane_select_resolved": resolved,
        "mane_plus_clinical": sorted(plus_clinical),
        "not_in_mane": sorted(missing),
    }
    out_path.write_text(json.dumps(overlay, indent=2, sort_keys=True), encoding="utf-8")
    print(f"MANE Select resolved for {resolved}/{len(symbols)} panel genes")
    if plus_clinical:
        print(f"plus-clinical only (no select): {plus_clinical}")
    if missing:
        print(f"not in MANE (left null): {missing}")
    print(f"overlay written: {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
