#!/usr/bin/env python3
"""Fetch AlphaFold DB predictions (metadata + PDB files) for panel proteins.

Requires the UniProt overlay (run scripts/download_uniprot.py first).
Writes an index of per-protein predictions with mean pLDDT (CA-atom B-factors),
optionally the PDB files themselves (--with-files).

Usage: python scripts/download_afdb.py [--af-dir data/afdb] [--min-plddt 50]
                                       [--with-files] [--panel PATH]
"""

from __future__ import annotations

import argparse
import json
import time
import urllib.request
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
AFDB_API = "https://alphafold.ebi.ac.uk/api/prediction/{acc}"


def http_json(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "cardio-genome-xr/0.1"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def http_bytes(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "cardio-genome-xr/0.1"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return resp.read()


def mean_plddt_from_pdb(pdb_text: str) -> float | None:
    """Mean pLDDT over CA atoms (AlphaFold stores pLDDT in the B-factor column)."""
    scores = []
    for line in pdb_text.splitlines():
        if line.startswith(("ATOM", "HETATM")) and line[12:16].strip() == "CA":
            try:
                scores.append(float(line[60:66]))
            except ValueError:
                continue
    return sum(scores) / len(scores) if scores else None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--af-dir", default="data/afdb")
    ap.add_argument("--enrichment", default="data/gene_panel/panel_enrichment.json")
    ap.add_argument("--panel", default="data/gene_panel/panel_v1.json")
    ap.add_argument(
        "--min-plddt", type=float, default=50.0, help="flag structures below this threshold"
    )
    ap.add_argument("--with-files", action="store_true", help="also store PDB files")
    ap.add_argument(
        "--genes",
        default="",
        help="comma-separated gene symbols to include (default: all panel genes)",
    )
    args = ap.parse_args()
    selected = {g.strip().upper() for g in args.genes.split(",") if g.strip()}

    enrich_path = REPO_ROOT / args.enrichment
    if not enrich_path.exists():
        raise SystemExit("enrichment overlay missing - run download_uniprot.py first")
    overlay = json.loads(enrich_path.read_text(encoding="utf-8"))
    panel = json.loads((REPO_ROOT / args.panel).read_text(encoding="utf-8"))

    af_dir = REPO_ROOT / args.af_dir if not Path(args.af_dir).is_absolute() else Path(args.af_dir)
    af_dir.mkdir(parents=True, exist_ok=True)

    index_path = af_dir / "afdb_index.json"
    index = {
        "updated": time.strftime("%Y-%m-%d"),
        "source": "AlphaFold DB (CC-BY 4.0)",
        "proteins": {},
    }
    if index_path.exists() and selected:
        # filtered re-runs merge into the existing index (accumulate, never clobber)
        old = json.loads(index_path.read_text(encoding="utf-8"))
        index["proteins"].update(old.get("proteins", {}))
    ok, skipped, failed = 0, 0, []
    for gene in panel["genes"]:
        sym = gene["symbol"]
        if selected and sym not in selected:
            continue
        acc = overlay.get("genes", {}).get(sym, {}).get("uniprot")
        if not acc:
            skipped += 1
            continue
        try:
            preds = http_json(AFDB_API.format(acc=acc))
            if not preds:
                skipped += 1
                continue
            pred = preds[0]  # one prediction per accession
            entry = {
                "uniprot": acc,
                "alphafold_id": pred.get("entryId"),
                "pdb_url": pred.get("pdbUrl"),
                "cif_url": pred.get("cifUrl"),
                "latest_version": pred.get("latestVersion"),
                "sequence_version_date": pred.get("sequenceVersionDate"),
                "mean_plddt": None,
                "meets_quality": None,
            }
            if args.with_files:
                pdb_text = http_bytes(pred["pdbUrl"]).decode("utf-8")
                (af_dir / f"{sym}_{acc}.pdb").write_text(pdb_text, encoding="utf-8")
                entry["mean_plddt"] = round(mean_plddt_from_pdb(pdb_text), 2)
                entry["meets_quality_threshold"] = (
                    entry["mean_plddt"] is not None and entry["mean_plddt"] >= args.min_plddt
                )
            index["proteins"][sym] = entry
            ok += 1
            time.sleep(0.3)
        except Exception as exc:
            failed.append({"symbol": sym, "error": type(exc).__name__})

    index["report"] = {"ok": ok, "skipped_no_uniprot": skipped, "failed": failed}
    index_path.write_text(json.dumps(index, indent=2, sort_keys=True), encoding="utf-8")
    print(f"AlphaFold index: {ok} proteins, {skipped} skipped (no UniProt), {len(failed)} failed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
