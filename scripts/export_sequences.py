#!/usr/bin/env python3
"""Export protein sequences (from local AFDB structures) for the ESM-2 pass.

Writes a FASTA of every panel protein with a structure on disk. The Kaggle
notebook needs ONLY this file + the golden variant list — no repo clone, no
private-token plumbing (the repo is private; artifacts travel as Kaggle
Datasets).

Usage: python scripts/export_sequences.py [--out eval/exports/panel_sequences.fasta]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "packages" / "cgen-core"))
sys.path.insert(0, str(REPO_ROOT / "services" / "structure-mapper"))

from cgen_core.config import Settings  # noqa: E402
from structure_mapper.pdb import parse_pdb_file  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="eval/exports/panel_sequences.fasta")
    args = ap.parse_args()

    settings = Settings.from_env()
    afdb_dir = REPO_ROOT / settings.afdb_dir
    out_path = REPO_ROOT / args.out
    out_path.parent.mkdir(parents=True, exist_ok=True)

    n, residues = 0, 0
    with out_path.open("w", encoding="utf-8") as fh:
        for pdb in sorted(afdb_dir.glob("*.pdb")):
            gene = pdb.name.split("_")[0]
            acc = pdb.name.split("_")[1].removesuffix(".pdb")
            st = parse_pdb_file(pdb, gene=gene, uniprot=acc)
            seq = st.sequence()
            if len(seq) < 30:
                continue
            fh.write(f">{gene}|{acc}|len={len(seq)}\n")
            for i in range(0, len(seq), 60):
                fh.write(seq[i : i + 60] + "\n")
            n += 1
            residues += len(seq)
    print(f"exported {n} proteins ({residues} residues) -> {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
