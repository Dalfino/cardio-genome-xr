#!/usr/bin/env python3
"""Remap PKP2 SEED-009 from legacy NM_004572.4 to MANE Select NM_001005242.3.

Method (offline, sequence-alignment based; inputs are the two RefSeq
GenBank records fetched via NCBI eutils — see compute_runbook for egress
notes; genomic truth chr12:32802558 A>G splice_acceptor was VEP-verified
when the seed set was built):

  1. Legacy c.2146-2A>G: c.2146 is the FIRST BASE of an exon (the -2 base
     sits in the preceding intron = acceptor). Legacy CDS starts at
     transcript position 47 -> exon-first-base transcript position 2192.
  2. Take the 40-mer at the legacy exon start (spliced context).
  3. Locate that 40-mer uniquely in the MANE transcript sequence.
  4. MANE CDS also starts at 47 -> MANE c.X = manE_pos - 46; the variant
     is then c.X-2A>G on the MANE transcript.
  5. Sanity: the two isoforms must share the exon boundary at that site
     (identical exon-start context), else the remap FAILS LOUDLY.

Fetched 2026-10-06 from NCBI eutils (records dated 07-SEP-2026).
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

LEGACY = Path("/tmp/pkp2_legacy.gb")  # NM_004572.4 (isoform 2b, 4361 bp)
MANE = Path("/tmp/pkp2_mane.gb")  # NM_001005242.3 (isoform 2a, 4229 bp)

LEGACY_ACC = "NM_004572.4"
MANE_ACC = "NM_001005242.3"
LEGACY_CDS_START = 47
MANE_CDS_START = 47
LEGACY_C_POS = 2146  # first base of the acceptor exon (variant: c.2146-2A>G)


def parse_sequence(path: Path) -> tuple[str, int, int]:
    """GenBank flat file -> (sequence, cds_start, cds_end)."""
    text = path.read_text()
    cds = re.search(r"^     CDS\s+(\d+)\.\.(\d+)", text, re.M)
    if not cds:
        sys.exit(f"no CDS feature in {path}")
    parts = []
    for line in text.split("ORIGIN")[-1].splitlines()[1:]:
        m = re.match(r"\s*\d+\s+(.*)", line)
        if m:
            parts.append(m.group(1).replace(" ", ""))
    seq = "".join(parts).upper()
    return seq, int(cds.group(1)), int(cds.group(2))


def main() -> int:
    legacy_seq, l_start, l_end = parse_sequence(LEGACY)
    mane_seq, m_start, m_end = parse_sequence(MANE)
    print(f"{LEGACY_ACC}: {len(legacy_seq)} bp, CDS {l_start}..{l_end}")
    print(f"{MANE_ACC}: {len(mane_seq)} bp, CDS {m_start}..{m_end}")

    # 1) legacy exon-first-base transcript position for c.2146
    exon1_pos = LEGACY_CDS_START + LEGACY_C_POS - 1  # 1-based transcript pos
    print(f"legacy exon-first-base: c.{LEGACY_C_POS} -> transcript pos {exon1_pos}")

    # 2) 40-mer exon-start context
    k = 40
    ctx = legacy_seq[exon1_pos - 1 : exon1_pos - 1 + k]
    print(f"exon-start {k}-mer: {ctx}")
    if len(ctx) < k or set(ctx) - set("ACGT"):
        sys.exit("bad legacy context (unexpected characters)")

    # 3) unique location in MANE
    hits = [m.start() + 1 for m in re.finditer(ctx, mane_seq)]
    print(f"MANE context hits (1-based transcript pos): {hits}")
    if len(hits) != 1:
        sys.exit(
            f"remap FAILED: exon-start context found {len(hits)} times in MANE "
            "(isoforms may not share this boundary) — DO NOT remap blindly"
        )
    mane_pos = hits[0]
    mane_c = mane_pos - MANE_CDS_START + 1
    print(f"MANE exon-first-base transcript pos {mane_pos} -> c.{mane_c}")

    # 4) sanity: exon start must be CDS-internal in both (acceptor exon)
    for name, pos, start in (("legacy", exon1_pos, l_start), ("MANE", mane_pos, m_start)):
        if not (start <= pos):
            sys.exit(f"{name} exon start outside CDS — unexpected structure")

    # 5) the acceptor -2 base is intronic in BOTH transcripts (not present in
    # the mRNA records); the genomic pin (chr12:32802558 A>G, VEP-verified)
    # identifies it. The remap asserts boundary identity via the context match.
    print()
    print(f"REMAPPED HGVS: {MANE_ACC}:c.{mane_c}-2A>G")
    print(
        f"  (legacy {LEGACY_ACC}:c.{LEGACY_C_POS}-2A>G; same genomic base "
        "chr12:32802558 A>G, splice_acceptor)"
    )

    # 6) protein-level: report the flanking exon protein context for the record
    prot_start_mane = (mane_c - 1) // 3 + 1
    print(f"  MANE exon starts at protein residue ~{prot_start_mane} (isoform 2a)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
