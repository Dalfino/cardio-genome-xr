#!/usr/bin/env python3
"""Download ClinVar variant_summary and filter to panel genes (hashed manifest).

Writes:
  data/clinvar/clinvar_variant_summary.panel.tsv   (filtered rows, key columns)
  data/clinvar/clinvar_panel_meta.json             (source, sha256, counts, time-split)

Time-split discipline (paper A): rows are labeled train (LastEvaluated year
<= 2023) / test (>= 2024) at download time, so leakage discipline is recorded
in the manifest, not improvised later.

Usage: python scripts/download_clinvar.py [--out data/clinvar] [--url URL]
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
DEFAULT_URLS = [
    "https://ftp.ncbi.nlm.nih.gov/pub/clinvar/tab_delimited/variant_summary.txt.gz",
    "https://ftp.ncbi.nlm.nih.gov/pub/clinvar/tab_delimited_vars/variant_summary.txt.gz",
]

COLUMNS = [
    "#AlleleID",
    "Type",
    "Name",
    "GeneSymbol",
    "HGNC_ID",
    "ClinicalSignificance",
    "ClinSigSimple",
    "LastEvaluated",
    "RS# (dbSNP)",
    "VariationID",
    "RCVaccession",
    "ReviewStatus",
    "OriginSimple",
    # GRCh38 coordinates (primary for CV-* golden variants; the gnomAD
    # slicer and any VCF-style consumer needs them, ClinVar-native)
    "Chromosome",
    "PositionVCF",
    "ReferenceAlleleVCF",
    "AlternateAlleleVCF",
    "ChromosomeAccession",
]

_HGVS_IN_NAME = re.compile(r"^(N[MR]_\d+\.\d+)(?:\([^)]+\))?:(c\.\S+?)(?:\s*\(.*\))?$")


def extract_year(value: str) -> str:
    m = re.search(r"\d{4}", value or "")
    return m.group(0) if m else ""


def extract_hgvs_c(name: str) -> str:
    """ClinVar Name like 'NM_000218.3(KCNQ1):c.565G>A (p.Gly189Arg)' -> NM_000218.3:c.565G>A"""
    m = _HGVS_IN_NAME.match((name or "").strip())
    return f"{m.group(1)}:{m.group(2)}" if m else ""


KEEP_COLS_IDX: dict[str, int] | None = None


def snapshot_date(gz_path: Path) -> str:
    """Deterministic snapshot date from the gzip header's embedded mtime.

    ClinVar's build pipeline stamps variant_summary.txt.gz with its release
    time, so a byte-identical snapshot always yields the same date regardless
    of when the rebuild happens. This makes clinvar_panel_meta.json
    byte-stable across restores (a wall-clock date here made every rebuild
    diverge from the manifest pin). Falls back to today only if the header
    mtime is unset (0), which NCBI does not do in practice.
    """
    import struct

    with gz_path.open("rb") as fh:
        head = fh.read(8)
    if head[:2] == b"\x1f\x8b" and len(head) == 8:
        mtime = struct.unpack("<I", head[4:8])[0]
        if mtime:
            import datetime as _dt

            return _dt.datetime.fromtimestamp(mtime, _dt.UTC).date().isoformat()
    return time.strftime("%Y-%m-%d")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data/clinvar")
    ap.add_argument("--panel", default="data/gene_panel/panel_v1.json")
    ap.add_argument("--force", action="store_true", help="re-download even if snapshot exists")
    args = ap.parse_args()

    out_dir = REPO_ROOT / args.out if not Path(args.out).is_absolute() else Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    panel = json.loads((REPO_ROOT / args.panel).read_text(encoding="utf-8"))
    symbols = {g["symbol"] for g in panel["genes"]}

    gz_path = out_dir / "variant_summary.txt.gz"
    reuse = gz_path.exists() and not args.force
    last_exc: Exception | None = None
    for url in [] if reuse else DEFAULT_URLS:
        if reuse:
            print(f"reusing existing snapshot: {gz_path}")
            break
        try:
            print(f"downloading {url} ...")
            req = urllib.request.Request(url, headers={"User-Agent": "cardio-genome-xr/0.1"})
            with urllib.request.urlopen(req, timeout=120) as resp, gz_path.open("wb") as fh:
                total = 0
                while True:
                    chunk = resp.read(1 << 20)
                    if not chunk:
                        break
                    fh.write(chunk)
                    total += chunk.__len__()
            print(f"downloaded {total / 1e6:.1f} MB")
            last_exc = None
            break
        except Exception as exc:  # try next mirror
            last_exc = exc
            print(f"  failed: {exc}", flush=True)
    if last_exc is not None:
        raise SystemExit(f"all ClinVar mirrors failed: {last_exc}")
    if reuse:
        last_exc = None

    digest = sha256_file(gz_path)
    counts = {
        "total": 0,
        "panel": 0,
        "train_le_2023": 0,
        "test_ge_2024": 0,
        "two_star": 0,
        "by_significance": {},
    }
    rows_out = []
    with gzip.open(gz_path, "rt", encoding="utf-8") as fh:
        header = fh.readline().rstrip("\n").split("\t")
        idx = {name: i for i, name in enumerate(header)}
        wanted = [c for c in COLUMNS if c in idx]
        for line in fh:
            counts["total"] += 1
            fields = line.rstrip("\n").split("\t")
            gene = fields[idx["GeneSymbol"]] if len(fields) > idx["GeneSymbol"] else ""
            if gene not in symbols:
                continue
            counts["panel"] += 1
            row = {c: fields[idx[c]] for c in wanted}
            row["hgvs_c"] = extract_hgvs_c(row.get("Name", ""))
            year = extract_year(row.get("LastEvaluated", ""))
            row["cgx_time_split"] = "test" if year >= "2024" else "train"
            if row["cgx_time_split"] == "train":
                counts["train_le_2023"] += 1
            else:
                counts["test_ge_2024"] += 1
            review = row.get("ReviewStatus", "")
            if review in ("reviewed by expert panel", "practice guideline"):
                row["cgx_two_star"] = True
                counts["two_star"] += 1
            else:
                row["cgx_two_star"] = False
            sig = row.get("ClinicalSignificance", "?")
            counts["by_significance"][sig] = counts["by_significance"].get(sig, 0) + 1
            rows_out.append(row)

    tsv = out_dir / "clinvar_panel_variants.tsv"
    with tsv.open("w", encoding="utf-8") as fh:
        if rows_out:
            keys = list(rows_out[0].keys())
            fh.write("\t".join(keys) + "\n")
            for row in rows_out:
                fh.write("\t".join(str(row[k]) for k in keys) + "\n")

    meta = {
        "retrieved": snapshot_date(gz_path),
        "source_url": DEFAULT_URLS[0],
        "source_sha256": digest,
        "panel": "CGX-ICC-v1",
        "panel_gene_count": len(symbols),
        "counts": counts,
        "time_split_rule": "train: LastEvaluated year <= 2023; test: >= 2024 (paper A discipline)",
        "attribution": "Data retrieved from ClinVar, NCBI; record this + "
        "sha256 in any derived artifact.",
    }
    (out_dir / "clinvar_panel_meta.json").write_text(
        json.dumps(meta, indent=2, sort_keys=True), encoding="utf-8"
    )
    print(
        f"panel variants: {counts['panel']} (two-star: {counts['two_star']}, "
        f"train: {counts['train_le_2023']}, test: {counts['test_ge_2024']})"
    )
    print(f"source sha256: {digest}")
    print(f"written: {tsv}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
