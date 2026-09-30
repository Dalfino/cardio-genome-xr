"""ACMG/AMP evidence code definitions and combination rules.

Implements the ACMG/AMP 2015 combination matrix (Richards et al., Genet Med
2015) with the conservative ClinGen SVI-style supporting-strength handling.
Every classification the service outputs is a SUGGESTION, clearly labeled
advisory — this is a research system, not a clinical diagnostic device.

Evidence strength scale (ordinal, additive semantics only via the rules
matrix — never summed numerically):
  supporting < moderate < strong < very_strong
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class Strength(StrEnum):
    SUPPORTING = "supporting"
    MODERATE = "moderate"
    STRONG = "strong"
    VERY_STRONG = "very_strong"

    @property
    def rank(self) -> int:
        return {"supporting": 1, "moderate": 2, "strong": 3, "very_strong": 4}[self.value]


@dataclass(frozen=True)
class Code:
    """One asserted ACMG code with rationale + provenance."""

    code: str  # e.g. "BA1", "PM2_supporting", "PP3"
    strength: Strength
    rationale: str
    source: str  # which pipeline stage produced the underlying fact
    caveats: tuple[str, ...] = ()


PATHOGENIC_CODES = {
    "PS1",
    "PS2",
    "PS3",
    "PS4",
    "PM1",
    "PM2",
    "PM3",
    "PM4",
    "PM5",
    "PM6",
    "PP1",
    "PP2",
    "PP3",
    "PP4",
    "PP5",
}
BENIGN_CODES = {"BA1", "BS1", "BS2", "BS3", "BS4", "BP1", "BP2", "BP3", "BP4", "BP5", "BP6", "BP7"}


def classify(evidence: list[Code]) -> dict:
    """Apply the ACMG 2015 combination criteria.

    Returns {"suggestion": str, "basis": str, "conflicts": [...]}.
    Conflicting combinations are surfaced, never averaged away.
    """
    p = [e for e in evidence if e.code.split("_")[0] in PATHOGENIC_CODES]
    b = [e for e in evidence if e.code.split("_")[0] in BENIGN_CODES]

    def count(codes: list[Code], strength: Strength) -> int:
        return sum(1 for e in codes if e.strength == strength)

    p_vs = count(p, Strength.VERY_STRONG)
    p_s = count(p, Strength.STRONG)
    p_m = count(p, Strength.MODERATE)
    p_p = count(p, Strength.SUPPORTING)
    b_vs = count(b, Strength.VERY_STRONG)
    b_s = count(b, Strength.STRONG)
    b_p = count(b, Strength.SUPPORTING)

    # ACMG 2015 pathogenic criteria (i)-(iv), conservatively coded:
    pathogenic = (
        (p_vs >= 2)
        or (
            p_vs >= 1
            and (
                p_s >= 3
                or (p_s >= 2 and p_m >= 2)
                or (p_s >= 2 and p_p >= 2)
                or (p_s >= 1 and p_m >= 4)
            )
        )
        or (p_s >= 2 and p_m >= 2)  # rule (i)(4) variant: 2 strong + 2 moderate
    )
    likely_pathogenic = (
        p_vs == 1 and (p_m >= 2 or (p_m == 1 and p_p >= 2) or (p_s >= 1 and p_m >= 1 and p_p >= 1))
    ) or (p_s == 1 and (p_m >= 3 or (p_m >= 2 and p_p >= 2) or (p_m == 1 and p_p >= 4)))
    benign = b_vs >= 1 or b_s >= 2
    likely_benign = (b_s == 1 and b_p == 1) or b_p >= 2

    conflicts = []
    p_side = p_vs >= 1 or p_s >= 1 or p_m >= 2
    b_side = b_vs >= 1 or b_s >= 1 or b_p >= 2
    if p_side and b_side:
        conflicts.append(
            "pathogenic-direction and benign-direction evidence both present "
            "(>= strong on one side, or moderate/supporting accumulation) — "
            "resolve with segregation/functional data before any use"
        )

    if benign:
        suggestion, basis = "benign", "BA1 or >=2 strong benign codes"
    elif pathogenic:
        suggestion, basis = "pathogenic", "ACMG combination rule (pathogenic)"
    elif likely_pathogenic and not conflicts:
        suggestion, basis = "likely_pathogenic", "ACMG combination rule (likely pathogenic)"
    elif likely_benign and not conflicts:
        suggestion, basis = "likely_benign", ">=2 supporting benign or 1 strong + 1 supporting"
    else:
        suggestion, basis = "uncertain_significance", "default when criteria unmet"
    return {"suggestion": suggestion, "basis": basis, "conflicts": conflicts}
