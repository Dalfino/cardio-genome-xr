#!/usr/bin/env python3
"""Fetch UniProt (reviewed, human) accessions for panel genes -> enrichment overlay.

Usage:  python scripts/download_uniprot.py [--panel PATH] [--out PATH]
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
UNIPROT = (
    "https://rest.uniprot.org/uniprotkb/search"
    "?query={q}&fields=accession,gene_names,protein_name,cc_function"
    "&format=json&size=1"
)


def fetch(symbol: str) -> dict:
    q = urllib.parse.quote(f"gene_exact:{symbol} AND reviewed:true AND organism_id:9606")
    url = UNIPROT.format(q=q)
    req = urllib.request.Request(url, headers={"User-Agent": "cardio-genome-xr/0.2"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def primary_symbol(entry: dict) -> str | None:
    genes = entry.get("genes") or []
    if genes and (genes[0].get("geneName") or {}).get("value"):
        return genes[0]["geneName"]["value"]
    return None


def resolve_entry(symbol: str, data: dict) -> tuple[dict | None, str]:
    """Pick the entry whose PRIMARY gene name equals the query symbol.

    gene_exact: matches synonyms too, and synonym collisions are real
    (NAT8 carries the EMBL synonym "GLA" and outranked the true GLA / P06280
    in v0.1 of this script — the accession audit on 2026-09-30 caught it).
    """
    results = data.get("results", [])
    for r in results:
        if primary_symbol(r) == symbol:
            return r, "primary_symbol_match"
    if results:
        return None, "no_primary_symbol_match_needs_review"
    return None, "no_reviewed_entry"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--panel", default="data/gene_panel/panel_v1.json")
    ap.add_argument("--out", default="data/gene_panel/panel_enrichment.json")
    ap.add_argument("--sleep", type=float, default=0.3)
    ap.add_argument("--revalidate", action="store_true", help="re-resolve cached entries")
    args = ap.parse_args()

    panel_path = REPO_ROOT / args.panel if not Path(args.panel).is_absolute() else Path(args.panel)
    panel = json.loads(panel_path.read_text(encoding="utf-8"))
    symbols = [g["symbol"] for g in panel["genes"]]

    out_path = REPO_ROOT / args.out if not Path(args.out).is_absolute() else Path(args.out)
    overlay = {"updated": "", "genes": {}}
    if out_path.exists():
        overlay["genes"] = json.loads(out_path.read_text(encoding="utf-8")).get("genes", {})

    ok, failed = [], []
    for i, sym in enumerate(symbols, 1):
        entry = overlay["genes"].setdefault(sym, {})
        if entry.get("uniprot") and not args.revalidate:
            ok.append(sym)
            continue
        try:
            data = fetch(sym)
            r, why = resolve_entry(sym, data)
            if r is not None:
                entry["uniprot"] = r["primaryAccession"]
                entry["uniprot_primary_symbol"] = primary_symbol(r) or ""
                descr = r.get("proteinDescription", {})
                desc = descr.get("recommendedName", {})
                entry["uniprot_name"] = desc.get("fullName", {}).get("value") or (
                    descr.get("submissionNames", [{}])[0].get("value", "")
                )
                entry["uniprot_resolution"] = why
                entry["uniprot_resolved"] = time.strftime("%Y-%m-%d")
                ok.append(sym)
            else:
                failed.append({"symbol": sym, "error": why})
        except Exception as exc:
            failed.append({"symbol": sym, "error": type(exc).__name__})
        if i % 20 == 0:
            print(f"[{i}/{len(symbols)}] uniprot ok: {len(ok)}, failed: {len(failed)}")
        time.sleep(args.sleep)

    overlay["updated"] = time.strftime("%Y-%m-%d")
    overlay["uniprot_report"] = {"resolved": len(ok), "failed": failed}
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(overlay, indent=2, sort_keys=True), encoding="utf-8")
    print(f"UniProt resolved: {len(ok)}/{len(symbols)}; failed: {len(failed)}")
    for f in failed[:10]:
        print("  -", f, file=sys.stderr)
    print(f"overlay written: {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
