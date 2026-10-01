"""Experimental PDB fragment loading (fallback for genes beyond the AFDB cutoff).

AlphaFold DB cuts off around ~2,700 aa (TTN/RYR2/FBN1). For FBN1 the PDB
holds real experimental domain constructs (see scripts/download_pdb_fragments.py,
which renumbers residues to UniProt positions via SIFTS).

This module loads those normalized fragments for feature computation:
- geometry (SASA, 3D hotspot) works exactly as for AFDB models;
- B-factors are EXPERIMENTAL (not pLDDT) — they are surfaced as b_factor
  with explicit semantics; pLDDT stays null (never fabricated);
- residues near a fragment boundary get an edge_caveat (their SASA is
  overestimated: the rest of the protein is absent by construction).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from .pdb import Structure, parse_pdb_file

EDGE_WINDOW = 10  # residues from a fragment end where SASA is inflated


@dataclass(frozen=True)
class FragmentChoice:
    pdb_id: str
    entry: dict  # index entry (method, resolution, range, ...)


@lru_cache(maxsize=1)
def _load_index(fragments_dir: Path) -> dict:
    idx_path = fragments_dir / "fragments_index.json"
    if not idx_path.exists():
        return {"entries": {}}
    return json.loads(idx_path.read_text(encoding="utf-8"))


def entries_for_gene(fragments_dir: Path, gene: str) -> dict[str, dict]:
    idx = _load_index(fragments_dir)
    return {
        pid: e
        for pid, e in idx.get("entries", {}).items()
        if e.get("gene", "").upper() == gene.upper()
    }


def covering_entry(fragments_dir: Path, gene: str, position: int) -> FragmentChoice | None:
    """Best experimental entry covering `position` (resolution, then PDB id)."""
    candidates = [
        (pid, e)
        for pid, e in entries_for_gene(fragments_dir, gene).items()
        if e["uniprot_start"] <= position <= e["uniprot_end"]
    ]
    if not candidates:
        return None

    def sort_key(item):
        _pid, e = item
        res = e.get("resolution_angstrom")
        # NMR has no resolution: rank after X-ray, deterministically by id
        return (res is None, res if res is not None else 0.0, _pid)

    pid, entry = sorted(candidates, key=sort_key)[0]
    return FragmentChoice(pdb_id=pid, entry=entry)


def load_fragment(
    fragments_dir: Path, gene: str, uniprot: str, choice: FragmentChoice
) -> Structure:
    pdb_path = fragments_dir / f"{gene}_{uniprot}_{choice.pdb_id}.pdb"
    return parse_pdb_file(pdb_path, gene=gene, uniprot=uniprot)


def position_metadata(pdb_id: str, entry: dict, position: int) -> dict:
    """Provenance + honesty metadata for a position inside a fragment."""
    edge = min(position - entry["uniprot_start"], entry["uniprot_end"] - position)
    return {
        "structure_source": f"pdb-experimental:{pdb_id}",
        "method": entry.get("method"),
        "resolution_angstrom": entry.get("resolution_angstrom"),
        "mapping_source": entry.get("mapping_source"),
        "bfactor_semantics": "experimental_b_factor",
        "edge_caveat": edge < EDGE_WINDOW,
        "edge_distance_residues": edge,
    }
