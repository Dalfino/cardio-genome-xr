"""Calibration/benchmark cohort selection (Paper A, A3 gate).

Cohort criteria (v1, locked with the v2 split on 2026-10-05; recorded in
docs/research/PAPER_A.md):

  - variant-level bucket from the v2 time-split rule (train / test_reclassified
    / test_new; unresolved excluded)
  - Type == single nucleotide variant
  - true missense: HGVS protein change p.Xxx#Yyy with Xxx != Yyy
  - UNAMBIGUOUS label: every RCV row of the variant falls on one side —
    PLP (Pathogenic / Likely pathogenic / Pathogenic,Likely pathogenic) or
    BLB (Benign / Likely benign / Benign,Likely benign). VUS, conflicting,
    not-provided and one-sided-unknown variants are excluded (never guessed).
  - position verifiable on the MANE protein AND mappable MANE->UniProt with
    ref-aa agreement at both ends (the GLA lesson: verify the residue, not
    just the file).
"""

from __future__ import annotations

import re

PLP = frozenset({"Pathogenic", "Likely pathogenic", "Pathogenic/Likely pathogenic"})
BLB = frozenset({"Benign", "Likely benign", "Benign/Likely benign"})

_MISS = re.compile(r"\(p\.([A-Z][a-z]{2})(\d+)([A-Z][a-z]{2})\)$")
AA3_TO_1 = {
    "Ala": "A",
    "Arg": "R",
    "Asn": "N",
    "Asp": "D",
    "Cys": "C",
    "Gln": "Q",
    "Glu": "E",
    "Gly": "G",
    "His": "H",
    "Ile": "I",
    "Leu": "L",
    "Lys": "K",
    "Met": "M",
    "Phe": "F",
    "Pro": "P",
    "Ser": "S",
    "Thr": "T",
    "Trp": "W",
    "Tyr": "Y",
    "Val": "V",
    "Ter": "*",
    "Sec": "U",
    "Xaa": "X",
}


def resolve_label(significances: set[str]) -> str | None:
    """'PLP' / 'BLB' when EVERY significance agrees on one side; else None."""
    if significances and significances <= PLP:
        return "PLP"
    if significances and significances <= BLB:
        return "BLB"
    return None


def parse_missense(name: str) -> tuple[str, int, str] | None:
    """'(p.Arg403Gln)' tail of a ClinVar Name -> (wt3, pos, mt3).

    Returns None for synonymous (Xxx==Yxx), nonsense (mt=='Ter'),
    non-missense, or unparseable names. The trailing ')' is part of the
    ClinVar Name format — an earlier regex without it matched nothing.
    """
    m = _MISS.search(name or "")
    if not m:
        return None
    wt, pos, mt = m.group(1), int(m.group(2)), m.group(3)
    if wt == mt or mt == "Ter" or wt == "Ter":
        return None
    if wt not in AA3_TO_1 or mt not in AA3_TO_1:
        return None
    return wt, pos, mt


def aa1(three: str) -> str:
    return AA3_TO_1.get(three, "X")
