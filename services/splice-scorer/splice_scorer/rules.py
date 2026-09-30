"""Splice-region evidence from HGVS c. coordinates (deterministic rules, port 8205).

What this scorer does TODAY (fully deterministic, no weights, no network):
- tokenizes the position part of an HGVS c. change (plain / +N / -N / *N);
- classifies intronic offset positions against splice geometry:
    +1, +2    canonical donor   (first two intronic bases, GT consensus)
    -1, -2    canonical acceptor(last two intronic bases, AG consensus)
    +3..+8 / -3..-8  splice region (ACMG PP3-supporting territory)
    |offset| > 20    deep intronic — no splice evidence from coordinates alone
- reports the class + a human-readable rationale. NO Δ-score is invented.

What it does NOT do (honest nulls, never fabrications):
- SpliceAI delta scores: backend interface ships, weights integrate later
  (see data/model_registry.json, spliceai entry);
- exonic splice-region calls (first/last 3 exonic bases): need exon
  boundary tables — deferred to the transcript-model fetch (A3 prep);
- GT/AG consensus verification: needs the transcript sequence (same fetch).

Grammar note: variant-ingest owns the full HGVS grammar for THIS repo; the
position tokenizer here is the minimal subset the scorer needs so services
stay independently deployable. Both grammars are strict: match or reject.
"""

from __future__ import annotations

import re

_POS_RE = re.compile(r"^(\d+)([+-]\d+)?(\*\d+)?$")


class UnparseablePosition(ValueError):
    pass


def tokenize_position(change: str) -> dict:
    """'1208G>A' / '2146-2del' / '123+5A>G' / '*99A>G' -> position token info."""
    m = re.match(r"^(\*\d+|\d+(?:[+-]\d+)?)(?=[A-Z>\[a-z_]|$)", change.strip(), re.I)
    if not m:
        raise UnparseablePosition(f"cannot read a position from {change!r}")
    token = m.group(1)
    if token.startswith("*"):  # 3' UTR position
        digits = token[1:]
        if not digits.isdigit():
            raise UnparseablePosition(f"bad 3' UTR token {token!r}")
        return {
            "token": token,
            "base": None,
            "offset": 0,
            "utr3": int(digits),
            "kind": "utr3",
        }
    pm = _POS_RE.match(token)
    if not pm:
        raise UnparseablePosition(f"bad position token {token!r}")
    base, offset = pm.group(1), pm.group(2)
    return {
        "token": token,
        "base": int(base),
        "offset": int(offset) if offset else 0,
        "utr3": None,
        "kind": "intronic" if offset else "exonic",
    }


CANONICAL_DONOR = {1, 2}
CANONICAL_ACCEPTOR = {-1, -2}
REGION_MIN, REGION_MAX = 3, 8
DEEP_INTRON_CUTOFF = 20


def classify_splice_position(change: str) -> dict:
    """Full splice-evidence record for one HGVS c. change token."""
    pos = tokenize_position(change)

    def result(splice_class: str, evidence: str | None, rationale: str) -> dict:
        return {
            "position": pos,
            "splice_class": splice_class,
            "rule_evidence": evidence,
            "rationale": rationale,
            "spliceai_delta": None,
            "spliceai_note": "SpliceAI backend not yet integrated (weights deferred); "
            "no delta score is fabricated",
        }

    if pos["kind"] == "utr3":
        return result("three_prime_utr", None, "3' UTR position; no splice evidence")
    if pos["kind"] == "exonic":
        return result(
            "exonic",
            None,
            "exonic position; exonic splice-region calls need exon boundaries "
            "(deferred with transcript-model fetch)",
        )
    offset = pos["offset"]
    side = "donor" if offset > 0 else "acceptor"
    magnitude = abs(offset)
    if magnitude in CANONICAL_DONOR and offset > 0:
        return result(
            "canonical_donor",
            "canonical_splice_disrupted",
            f"intronic +{offset}: within the canonical donor dinucleotide "
            "(strongest coordinate-based splice evidence)",
        )
    if magnitude in {abs(o) for o in CANONICAL_ACCEPTOR} and offset < 0:
        return result(
            "canonical_acceptor",
            "canonical_splice_disrupted",
            f"intronic {offset}: within the canonical acceptor dinucleotide",
        )
    if REGION_MIN <= magnitude <= REGION_MAX:
        return result(
            f"splice_region_{side}",
            "splice_region_variant",
            f"intronic offset {offset}: within the extended splice region (+/-3..8)",
        )
    if magnitude > DEEP_INTRON_CUTOFF:
        return result("deep_intronic", None, "no splice evidence from coordinates alone")
    return result(
        "intronic_near_junction",
        None,
        f"intronic offset {offset}: between the splice region and the deep-intron cutoff; "
        "no coordinate-based evidence",
    )
