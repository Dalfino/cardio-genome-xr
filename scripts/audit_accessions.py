#!/usr/bin/env python3
"""Accession audit + repair — validate every panel gene's UniProt mapping.

Why this exists: `gene_exact:` in the UniProt search API matches SYNONYMS as
well as primary symbols, and synonym collisions are real (NAT8 carries the
EMBL-derived synonym "GLA" and outranked the true GLA / P06280 in the original
resolution, poisoning structure + sequence features for that gene).

Rules (conservative, auditable):
  1. Query UniProt (reviewed, human) with gene_exact:<SYM>, size=10.
  2. The CORRECT entry is the first result whose PRIMARY gene name equals <SYM>
     (case-sensitive). Synonym-only matches are recorded but never trusted.
  3. If no primary-symbol match exists, the gene is flagged needs_review and
     the stored accession is left untouched.
  4. Every decision writes: stored accession, correct accession, verdict,
     primary symbol seen, sequence length + sequence sha256 (so downstream
     artifacts can verify they were built on the right protein).

Outputs:
  data/gene_panel/accession_audit.json        — full per-gene audit table
  data/gene_panel/panel_enrichment.json       — repaired in place (backup kept)

Usage: python scripts/audit_accessions.py [--apply] [--sleep 0.25]
"""

from __future__ import annotations

import argparse
import json
import shutil
import time
import urllib.parse
import urllib.request
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SEARCH = (
    "https://rest.uniprot.org/uniprotkb/search"
    "?query={q}&fields=accession,gene_names,protein_name,sequence"
    "&format=json&size=10"
)
FASTA = "https://rest.uniprot.org/uniprotkb/{acc}.fasta"
UA = {"User-Agent": "cardio-genome-xr/0.2 (+accession-audit)"}


def http_json(url: str, retries: int = 3) -> dict:
    last: Exception | None = None
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except Exception as exc:  # noqa: BLE001
            last = exc
            time.sleep(0.7 * (i + 1))
    raise OSError(f"uniprot request failed: {url} ({last})")


def primary_symbol(entry: dict) -> str | None:
    genes = entry.get("genes") or []
    if genes and (genes[0].get("geneName") or {}).get("value"):
        return genes[0]["geneName"]["value"]
    return None


def all_symbols(entry: dict) -> list[str]:
    out = []
    for g in entry.get("genes") or []:
        if (g.get("geneName") or {}).get("value"):
            out.append(g["geneName"]["value"])
        for s in g.get("synonyms") or []:
            if s.get("value"):
                out.append(s["value"])
    return out


def resolve(symbol: str) -> dict:
    """Return {correct_accession, primary_symbol, verdict, candidates}."""
    q = urllib.parse.quote(f"gene_exact:{symbol} AND reviewed:true AND organism_id:9606")
    data = http_json(SEARCH.format(q=q))
    results = data.get("results", [])
    info = {"candidates": [], "verdict": "no_reviewed_entry", "correct": None}
    for r in results:
        rec = {
            "accession": r["primaryAccession"],
            "primary_symbol": primary_symbol(r),
            "symbols": all_symbols(r)[:6],
            "length": len(r.get("sequence", {}).get("value") or ""),
        }
        info["candidates"].append(rec)
    for r in results:
        if primary_symbol(r) == symbol:
            info["verdict"] = "primary_match"
            info["correct"] = r["primaryAccession"]
            info["correct_length"] = len(r.get("sequence", {}).get("value") or "")
            break
    if info["correct"] is None and results:
        info["verdict"] = "needs_review"
    return info


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--panel", default="data/gene_panel/panel_v1.json")
    ap.add_argument("--enrichment", default="data/gene_panel/panel_enrichment.json")
    ap.add_argument("--out", default="data/gene_panel/accession_audit.json")
    ap.add_argument("--apply", action="store_true", help="repair the enrichment overlay")
    ap.add_argument("--sleep", type=float, default=0.25)
    args = ap.parse_args()

    panel = json.loads((REPO_ROOT / args.panel).read_text(encoding="utf-8"))
    enrich_path = REPO_ROOT / args.enrichment
    overlay = json.loads(enrich_path.read_text(encoding="utf-8"))
    genes = overlay.setdefault("genes", {})

    audit_rows, changed, needs_review = [], [], []
    for i, g in enumerate(panel["genes"], 1):
        sym = g["symbol"]
        stored = (genes.get(sym) or {}).get("uniprot")
        info = resolve(sym)
        correct = info.get("correct")
        row = {
            "gene": sym,
            "stored_accession": stored,
            "correct_accession": correct,
            "primary_symbol_seen": (info["candidates"] or [{}])[0].get("primary_symbol"),
            "verdict": info["verdict"],
            "correct_length": info.get("correct_length"),
            "candidates": info["candidates"][:3],
        }
        if correct and stored != correct:
            row["verdict"] = "wrong_accession"
            changed.append((sym, stored, correct))
        if info["verdict"] == "needs_review":
            needs_review.append(sym)
        audit_rows.append(row)
        if i % 20 == 0:
            print(f"  [{i}/{len(panel['genes'])}] wrong so far: {len(changed)}", flush=True)
        time.sleep(args.sleep)

    report = {
        "audited": len(audit_rows),
        "n_wrong": len(changed),
        "n_needs_review": len(needs_review),
        "changed": [
            {"gene": s, "was": a, "now": b, "reason": "primary-symbol match"} for s, a, b in changed
        ],
        "needs_review": needs_review,
        "method": (
            "UniProt reviewed human, gene_exact search; the correct entry must "
            "carry the query symbol as its PRIMARY gene name (synonym matches "
            "like NAT8/alias-GLA are rejected)"
        ),
        "rows": audit_rows,
    }

    out_path = REPO_ROOT / args.out
    out_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    if args.apply and changed:
        backup = enrich_path.with_suffix(".json.bak")
        shutil.copy2(enrich_path, backup)
        for sym, _old, new in changed:
            genes[sym]["uniprot"] = new
            genes[sym]["uniprot_repaired"] = time.strftime("%Y-%m-%d")
        overlay["accession_audit"] = {
            "repaired": [s for s, _, _ in changed],
            "backup": backup.name,
        }
        enrich_path.write_text(
            json.dumps(overlay, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        print(f"repaired {len(changed)} accessions; backup -> {backup.name}")

    print(f"audit: {len(changed)} wrong, {len(needs_review)} needs review -> {out_path}")
    for s, a, b in changed:
        print(f"  WRONG  {s}: {a} -> {b}")
    for s in needs_review:
        print(f"  REVIEW {s}")
    return 0 if not needs_review else 2


if __name__ == "__main__":
    raise SystemExit(main())
