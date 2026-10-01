#!/usr/bin/env python3
"""Fetch experimental PDB fragments for genes without an AlphaFold structure.

Why: TTN/RYR2/FBN1 exceed the AlphaFold DB ~2,700 aa cutoff — but FBN1 has
REAL experimental structures in the PDB (domain constructs). A measured
X-ray/NMR fragment beats a predicted model inside its covered range.

Mapping strategy (strictest first, honest failure otherwise):
  1. SIFTS (PDBe /mappings/uniprot) is the AUTHORITY for PDB<->UniProt
     residue correspondence; used when present (chain + unp range).
  2. Otherwise a local k-mer-anchored offset against the UniProt sequence,
     accepted only when >= min_identity of observed residues match AND the
     auth numbering inside the chain is monotonic (old entries sometimes mix
     numbering schemes — those are skipped with a recorded reason).

Residues are renumbered to UniProt positions in a normalized PDB under
data/pdb_fragments/. B-factors in these files are EXPERIMENTAL B-factors,
not pLDDT (recorded in fragments_index.json).

Usage: python scripts/download_pdb_fragments.py [--genes FBN1] [--min-identity 0.95]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "packages" / "cgen-core"))

from cgen_core.seqmap import consensus_offset  # noqa: E402

UA = {"User-Agent": "cardio-genome-xr/0.2 (+pdb-fragments)"}
RCSB_SEARCH = "https://search.rcsb.org/rcsbsearch/v2/query?json={q}"
RCSB_ENTRY = "https://data.rcsb.org/rest/v1/core/entry/{id}"
RCSB_FILE = "https://files.rcsb.org/download/{id}.pdb"
PDBE_SIFTS = "https://www.ebi.ac.uk/pdbe/api/mappings/uniprot/{id}"
UNIPROT_FASTA = "https://rest.uniprot.org/uniprotkb/{acc}.fasta"

AA3 = {
    "ALA": "A",
    "ARG": "R",
    "ASN": "N",
    "ASP": "D",
    "CYS": "C",
    "GLN": "Q",
    "GLU": "E",
    "GLY": "G",
    "HIS": "H",
    "ILE": "I",
    "LEU": "L",
    "LYS": "K",
    "MET": "M",
    "PHE": "F",
    "PRO": "P",
    "SER": "S",
    "THR": "T",
    "TRP": "W",
    "TYR": "Y",
    "VAL": "V",
}


def http(url: str, retries: int = 3) -> bytes:
    last: Exception | None = None
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=40) as resp:
                return resp.read()
        except Exception as exc:  # noqa: BLE001
            last = exc
            time.sleep(0.7 * (i + 1))
    raise OSError(f"request failed: {url} ({last})")


def search_entities(uniprot: str) -> list[str]:
    q = {
        "query": {
            "type": "terminal",
            "service": "text",
            "parameters": {
                "attribute": (
                    "rcsb_polymer_entity_container_identifiers."
                    "reference_sequence_identifiers.database_accession"
                ),
                "operator": "exact_match",
                "value": uniprot,
            },
        },
        "return_type": "polymer_entity",
        "request_options": {"paginate": {"start": 0, "rows": 50}},
    }
    data = json.loads(http(RCSB_SEARCH.format(q=urllib.parse.quote(json.dumps(q)))))
    return [r["identifier"].split("_")[0] for r in data.get("result_set", [])]


def entry_meta(pdb_id: str) -> dict:
    d = json.loads(http(RCSB_ENTRY.format(id=pdb_id)))
    info = d.get("rcsb_entry_info", {})
    method = info.get("experimental_method") or "unknown"
    res = None
    try:
        res = info["resolution_combined"][0]
    except (KeyError, IndexError, TypeError):
        pass
    return {"method": method, "resolution": res}


def sifts_mapping(pdb_id: str, uniprot: str) -> dict | None:
    try:
        d = json.loads(http(PDBE_SIFTS.format(id=pdb_id)))
    except (OSError, json.JSONDecodeError):
        return None
    block = (d.get(pdb_id.lower()) or {}).get("UniProt") or {}
    info = block.get(uniprot) or {}
    for m in info.get("mappings", []):
        return {
            "chain": m.get("chain_id"),
            "unp_start": m["unp_start"],
            "unp_end": m["unp_end"],
            "auth_start": m["start"]["author_residue_number"],
            "auth_end": m["end"]["author_residue_number"],
            "identity": m.get("identity"),
        }
    return None


def uniprot_sequence(acc: str) -> str:
    text = http(UNIPROT_FASTA.format(acc=acc)).decode("utf-8")
    return "".join(line.strip() for line in text.splitlines()[1:])


def observed_residues(text: str, chain: str) -> dict[int, str]:
    """auth resid -> 1-letter aa, standard amino acids only, one chain."""
    out: dict[int, str] = {}
    for line in text.splitlines():
        if not line.startswith(("ATOM  ", "HETATM")):
            continue
        if line[21] != chain:
            continue
        resname = line[17:20].strip()
        if resname not in AA3:
            continue
        try:
            resid = int(line[22:26])
        except ValueError:
            continue
        out.setdefault(resid, AA3[resname])
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--genes", default="FBN1")
    ap.add_argument("--enrichment", default="data/gene_panel/panel_enrichment.json")
    ap.add_argument("--out-dir", default="data/pdb_fragments")
    ap.add_argument("--min-identity", type=float, default=0.95)
    args = ap.parse_args()

    enrich = json.loads((REPO_ROOT / args.enrichment).read_text(encoding="utf-8"))
    out_dir = REPO_ROOT / args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    index: dict = {
        "entries": {},
        "skipped": {},
        "bfactor_semantics": "experimental_b_factor (NOT pLDDT)",
        "generated": time.strftime("%Y-%m-%d"),
    }

    for gene in [g.strip().upper() for g in args.genes.split(",") if g.strip()]:
        acc = enrich["genes"].get(gene, {}).get("uniprot")
        if not acc:
            print(f"{gene}: no uniprot accession — skipping")
            continue
        unip = uniprot_sequence(acc)
        pdb_ids = sorted(set(search_entities(acc)))
        print(f"{gene} ({acc}, {len(unip)} aa): {len(pdb_ids)} PDB entries: {pdb_ids}")

        for pdb_id in pdb_ids:
            try:
                text = http(RCSB_FILE.format(id=pdb_id)).decode("utf-8")
                meta = entry_meta(pdb_id)
            except OSError as exc:
                index["skipped"][pdb_id] = f"fetch failed: {exc}"
                continue

            sifts = sifts_mapping(pdb_id, acc)
            if sifts:
                chain = sifts["chain"]
                offset = sifts["unp_start"] - sifts["auth_start"]
                source = "sifts"
            else:
                # local fallback: longest chain, k-mer offset, verified per-residue
                chains: dict[str, dict[int, str]] = {}
                for line in text.splitlines():
                    if line.startswith(("ATOM  ", "HETATM")):
                        ch = line[21]
                        resname = line[17:20].strip()
                        if resname in AA3:
                            try:
                                resid = int(line[22:26])
                            except ValueError:
                                continue
                            chains.setdefault(ch, {}).setdefault(resid, AA3[resname])
                if not chains:
                    index["skipped"][pdb_id] = "no standard-residue chains"
                    continue
                chain = max(chains, key=lambda c: len(chains[c]))
                res_map = chains[chain]
                resids = sorted(res_map)
                construct = "".join(res_map[r] for r in resids)
                offset, _anchors, _sup = consensus_offset(unip, construct)
                if offset is None:
                    index["skipped"][pdb_id] = "no local alignment consensus"
                    continue
                source = "local-alignment"

            res_map = observed_residues(text, chain)
            resids = sorted(res_map)
            if not resids:
                index["skipped"][pdb_id] = f"chain {chain} empty"
                continue
            if resids[-1] - resids[0] + 1 < len(resids) * 0.5:
                index["skipped"][pdb_id] = (
                    f"chain {chain} auth numbering non-monotonic "
                    f"({resids[0]}..{resids[-1]} for {len(resids)} residues)"
                )
                continue

            mapped = {r + offset: res_map[r] for r in resids if 1 <= r + offset <= len(unip)}
            in_range = len(mapped)
            matched = sum(1 for p, a in mapped.items() if unip[p - 1] == a)
            identity = matched / in_range if in_range else 0.0
            if in_range < len(resids) * 0.9 or identity < args.min_identity:
                index["skipped"][pdb_id] = (
                    f"identity {identity:.3f} / in-range {in_range}/{len(resids)} "
                    f"below thresholds (chain {chain}, offset {offset:+d})"
                )
                continue

            # normalized PDB with UniProt residue numbering (chosen chain only)
            norm_lines = []
            for line in text.splitlines():
                if line.startswith(("ATOM  ", "HETATM")) and line[21] == chain:
                    try:
                        resid = int(line[22:26]) + offset
                        line = line[:22] + f"{resid:4d}" + line[26:]
                    except ValueError:
                        pass
                norm_lines.append(line)
            out_file = out_dir / f"{gene}_{acc}_{pdb_id}.pdb"
            out_file.write_text("\n".join(norm_lines) + "\n", encoding="utf-8")

            index["entries"][pdb_id] = {
                "gene": gene,
                "uniprot": acc,
                "chain": chain,
                "mapping_source": source,
                "method": meta["method"],
                "resolution_angstrom": meta["resolution"],
                "uniprot_start": min(mapped),
                "uniprot_end": max(mapped),
                "length_observed": len(mapped),
                "identity": round(identity, 4),
                "offset_auth_to_uniprot": offset,
                "sha256": hashlib.sha256(out_file.read_bytes()).hexdigest()[:16],
                "file": str(out_file.relative_to(REPO_ROOT)),
            }
            print(
                f"  {pdb_id}: chain {chain} uniprot {min(mapped)}-{max(mapped)} "
                f"({len(mapped)} res, identity {identity:.3f}, {source}, "
                f"{meta['method']}, {meta['resolution']})"
            )

    idx_path = out_dir / "fragments_index.json"
    idx_path.write_text(json.dumps(index, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"index -> {idx_path} ({len(index['entries'])} entries, {len(index['skipped'])} skipped)")
    for pid, why in index["skipped"].items():
        print(f"  skipped {pid}: {why}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
