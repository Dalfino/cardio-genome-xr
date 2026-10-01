"""Anchored protein-sequence position mapping (deterministic, pure Python).

Why this exists: position numbering differs between the protein sequences we
actually use for structure/ESM work (UniProt canonical entries) and the
transcript-based protein numbering ClinVar/MANE variants carry. Real cases
already hit by this project:

  - SCN5A: MANE protein (2,017 aa) vs UniProt Q14524 (2,016 aa) — a one-residue
    indel means MANE p.Arg1192 maps to Q14524 position 1193;
  - GLA: a poisoned accession (NAT8, 227 aa) made positions meaningless
    until repaired (the audit handles accession truth; seqmap handles the
    numbering truth of a correct pair).

Approach — k-mer anchored offsets with local verification:

  1. Build a k-mer index of the reference; collect anchors from the query
     whose k-mer occurs exactly once in the reference.
  2. The consensus offset (mode of q_pos - r_pos) must be supported by a
     majority of anchors — this yields the dominant linear map.
  3. A specific position is mapped only if its LOCAL neighborhood (± window)
     is consistent with that offset (identity >= min_identity); otherwise the
     mapping fails honestly with a reason (e.g., the position sits inside an
     indel-different segment).

Nothing is guessed: map_position returns (None, reason) instead of a wrong
residue. All functions are pure and unit-tested.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

EPS = ""  # sentinel not used; keep module stdlib-clean


@dataclass
class MappingReport:
    mapped_position: int | None
    offset: int | None
    identity: float | None
    anchors: int = 0
    consensus_support: int = 0
    reason: str = ""
    local_check: dict = field(default_factory=dict)


def _kmer_index(seq: str, k: int) -> dict[str, list[int]]:
    idx: dict[str, list[int]] = {}
    for i in range(len(seq) - k + 1):
        idx.setdefault(seq[i : i + k], []).append(i)
    return idx


def consensus_offset(ref: str, qry: str, k: int = 9) -> tuple[int | None, int, int]:
    """Dominant (qry_pos - ref_pos) offset from unique k-mer anchors.

    Returns (offset, n_anchor_kmers, support_count). offset is None when no
    clear consensus exists.
    """
    if len(ref) < k or len(qry) < k:
        return None, 0, 0
    idx = _kmer_index(ref, k)
    votes: Counter[int] = Counter()
    n_anchors = 0
    for j in range(len(qry) - k + 1):
        hits = idx.get(qry[j : j + k])
        if hits is not None and len(hits) == 1:
            n_anchors += 1
            votes[hits[0] - j] += 1
    if not votes:
        return None, 0, 0
    offset, support = votes.most_common(1)[0]
    if support < 3:
        return None, n_anchors, support
    return offset, n_anchors, support


def span_identity(ref: str, ref_start: int, qry: str, qry_start: int, n: int) -> float | None:
    """Fraction of identical residues over an n-residue window (0-based starts).

    Returns None when either window extends beyond its sequence.
    """
    if ref_start < 0 or qry_start < 0 or ref_start + n > len(ref) or qry_start + n > len(qry):
        return None
    if n <= 0:
        return None
    same = sum(1 for i in range(n) if ref[ref_start + i] == qry[qry_start + i])
    return same / n


def map_position(
    ref: str, qry: str, pos_qry: int, k: int = 9, window: int = 15, min_identity: float = 0.9
) -> MappingReport:
    """Map 1-based position pos_qry (in qry numbering) onto ref numbering."""
    if not ref or not qry:
        return MappingReport(None, None, None, reason="empty sequence")
    if not (1 <= pos_qry <= len(qry)):
        return MappingReport(None, None, None, reason="position outside query")
    offset, n_anchors, support = consensus_offset(ref, qry, k)
    if offset is None:
        return MappingReport(
            None,
            None,
            None,
            anchors=n_anchors,
            consensus_support=support,
            reason="no k-mer offset consensus (diverged sequences?)",
        )
    pos_ref = pos_qry + offset
    if not (1 <= pos_ref <= len(ref)):
        return MappingReport(
            None,
            offset,
            None,
            anchors=n_anchors,
            consensus_support=support,
            reason=f"consensus offset {offset:+d} lands position {pos_ref} outside reference",
        )
    # clamp the flanking window to sequence bounds on BOTH sides; a position
    # near a terminus still gets a symmetric truncated window (never None
    # just because the full window would overhang).
    w = min(window, pos_qry - 1, pos_ref - 1, len(qry) - pos_qry, len(ref) - pos_ref)
    if w < 3:
        return MappingReport(
            None,
            offset,
            None,
            anchors=n_anchors,
            consensus_support=support,
            reason="insufficient flanking window near a sequence terminus",
        )
    ident = span_identity(ref, pos_ref - w - 1, qry, pos_qry - w - 1, 2 * w + 1)
    local_ok = ident is not None and ident >= min_identity
    report = MappingReport(
        mapped_position=pos_ref if local_ok else None,
        offset=offset,
        identity=round(ident, 4) if ident is not None else None,
        anchors=n_anchors,
        consensus_support=support,
        local_check={"window": 2 * window + 1, "identity": ident, "min_identity": min_identity},
        reason=""
        if local_ok
        else (
            f"local identity {ident:.2f} below {min_identity} — position may sit "
            "inside an indel-different segment"
            if ident is not None
            else "local identity could not be computed"
        ),
    )
    return report


def map_position_segmented(
    ref: str,
    qry: str,
    pos_qry: int,
    k: int = 9,
    search: int = 120,
    window: int = 15,
    min_identity: float = 0.9,
) -> MappingReport:
    """Map a position for multi-indel pairs (no single global offset exists).

    Re-anchors LOCALLY: k-mers from qry[pos-search, pos+search] vote on an
    offset; the winner needs >= 3 anchors and a verified +-window identity
    check. This is what makes SCN5A-style pairs (an indel between the N-term
    and the variant) mappable at the variant even though the whole-protein
    consensus fails.
    """
    if not ref or not qry:
        return MappingReport(None, None, None, reason="empty sequence")
    if not (1 <= pos_qry <= len(qry)):
        return MappingReport(None, None, None, reason="position outside query")
    lo = max(0, pos_qry - 1 - search)
    hi = min(len(qry) - k, pos_qry - 1 + search)
    if hi < lo:
        return MappingReport(None, None, None, reason="search window too small")
    idx = _kmer_index(ref, k)
    votes: Counter[int] = Counter()
    n_anchors = 0
    for j in range(lo, hi + 1):
        km = qry[j : j + k]
        hits = idx.get(km)
        if hits and len(hits) == 1:
            n_anchors += 1
            votes[hits[0] - j] += 1
    if not votes:
        return MappingReport(None, None, None, reason="no local anchors")
    offset, support = votes.most_common(1)[0]
    if support < 3:
        return MappingReport(
            None,
            offset,
            None,
            anchors=n_anchors,
            consensus_support=support,
            reason=f"local anchor support {support} < 3",
        )
    pos_ref = pos_qry + offset
    if not (1 <= pos_ref <= len(ref)):
        return MappingReport(
            None,
            offset,
            None,
            anchors=n_anchors,
            consensus_support=support,
            reason=f"local offset {offset:+d} lands position {pos_ref} outside reference",
        )
    w = min(window, pos_qry - 1, pos_ref - 1, len(qry) - pos_qry, len(ref) - pos_ref)
    if w < 3:
        return MappingReport(
            None,
            offset,
            None,
            anchors=n_anchors,
            consensus_support=support,
            reason="insufficient flanking window near a sequence terminus",
        )
    ident = span_identity(ref, pos_ref - w - 1, qry, pos_qry - w - 1, 2 * w + 1)
    local_ok = ident is not None and ident >= min_identity
    return MappingReport(
        mapped_position=pos_ref if local_ok else None,
        offset=offset,
        identity=round(ident, 4) if ident is not None else None,
        anchors=n_anchors,
        consensus_support=support,
        local_check={"window": 2 * w + 1, "identity": ident, "min_identity": min_identity},
        reason=""
        if local_ok
        else (
            f"local identity {ident:.2f} below {min_identity} around mapped position"
            if ident is not None
            else "local identity could not be computed"
        ),
    )


def rescue_offset(
    ref: str,
    pos: int,
    claimed_aa: str,
    max_offset: int = 60,
    flank: int = 18,
    min_identity: float = 0.9,
) -> MappingReport:
    """Find the offset d such that ref[pos+d] == claimed_aa, verified by flanks.

    Use when the ONLY trustworthy facts are: a position in SOME numbering, the
    residue claimed at it, and the reference sequence. Candidates are offsets
    with a residue match; a flanking identity check against the claimed
    numbering's unknown sequence is impossible, so uniqueness of the candidate
    plus residue equality is the acceptance criterion (documented honestly).

    Flank verification here means: the offset must not collide with a second
    offset producing the same residue at another position within +-max_offset
    unless exactly one is plausible under identity to neighboring matches of
    the claimed_mt context (when mt is provided by caller it can be used
    externally; here we stay conservative).
    """
    if not ref or not (1 <= pos <= len(ref) + max_offset):
        return MappingReport(None, None, None, reason="position outside reference range")
    candidates: list[int] = []
    for d in range(-max_offset, max_offset + 1):
        p = pos + d
        if 1 <= p <= len(ref) and ref[p - 1] == claimed_aa:
            candidates.append(d)
    if not candidates:
        return MappingReport(
            None,
            None,
            None,
            reason=f"claimed residue {claimed_aa} not found within +-{max_offset} of {pos}",
        )
    if len(candidates) > 1:
        return MappingReport(
            None,
            None,
            None,
            reason=(
                f"ambiguous rescue: residue {claimed_aa} at "
                f"{len(candidates)} offsets {[candidates[0], candidates[-1]]}"
            ),
        )
    d = candidates[0]
    return MappingReport(
        mapped_position=pos + d,
        offset=d,
        identity=None,
        reason="unique residue match within search window (single-sequence rescue)",
    )
