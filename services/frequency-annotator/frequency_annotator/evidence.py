"""ACMG frequency evidence: BA1 / BS1 / PM2 with inheritance-aware ceilings.

Max-credible-allele-frequency follows the population-genetics logic of
Whiffin et al. (Genet Med 2017), simplified and DOCUMENTED per mode:

- autosomal dominant (AD):    AF_max = prevalence * penetrance / 2
  (upper bound on the disease-allele frequency for a rare dominant disease)
- autosomal recessive (AR):   AF_max = sqrt(prevalence * penetrance) / 2
  (carrier-frequency ceiling for a rare recessive disease)
- X-linked:                   AF_max = prevalence * penetrance (males)

Prevalence is per-gene where the panel records it, else per category default
(HCM 1/500, DCM 1/2500, ARVC 1/5000, LQTS 1/2000, Marfan 1/5000, ...).
Penetrance defaults to 0.5 (conservative half); callers may override.

Evidence rules (2023-updated ACMG wording, conservative):
- BA1  asserted when AF > 5% in ANY population (stand-alone benign)
- BS1  asserted when AF > AF_max(gene) (prevalence-adjusted)
- PM2_supporting when AF absent or < 0.0001 — WITH the explicit caveat that
  gnomAD coverage must be confirmed before PM2 counts in a real curation.
"""

from __future__ import annotations

from dataclasses import dataclass

BA1_THRESHOLD = 0.05
PM2_THRESHOLD = 0.0001
DEFAULT_PENETRANCE = 0.5

# per-disease-category prevalence upper bounds (1/x form) — documented defaults
CATEGORY_PREVALENCE = {
    "HCM": 1 / 500,
    "DCM": 1 / 2500,
    "ARVC": 1 / 5000,
    "LQTS": 1 / 2000,
    "CPVT": 1 / 10000,
    "Aortopathy": 1 / 5000,
    "Restrictive": 1 / 25000,
    "Muscular": 1 / 8000,
    "Metabolic": 1 / 10000,
    "Conduction": 1 / 5000,
    "Congenital": 1 / 2000,
    "Syndromic": 1 / 5000,
}

# explicit high-confidence per-gene overrides where a single gene dominates
# the category (first-pass literature defaults; refined at A3 with ClinGen)
GENE_PREVALENCE = {
    "MYH7": 1 / 500,
    "MYBPC3": 1 / 500,
    "TNNI3": 1 / 2500,
    "TNNT2": 1 / 2500,
    "FBN1": 1 / 5000,
    "TTR": 1 / 25000,
    "LMNA": 1 / 2500,
    "GLA": 1 / 40000,
}


@dataclass(frozen=True)
class FrequencyEvidence:
    code: str
    asserted: bool
    detail: str
    values: dict


def max_credible_af(
    prevalence: float,
    penetrance: float = DEFAULT_PENETRANCE,
    inheritance: str = "AD",
) -> float:
    if inheritance.upper().startswith("AD"):
        return prevalence * penetrance / 2.0
    if inheritance.upper().startswith("AR"):
        return (prevalence * penetrance) ** 0.5 / 2.0
    if inheritance.upper().startswith("XL"):
        return prevalence * penetrance
    # unknown -> conservative (use AD form, the strictest of the three)
    return prevalence * penetrance / 2.0


def evaluate_frequency(
    record: dict | None,
    gene: str,
    categories: list[str] | None = None,
    inheritance: str = "AD",
    penetrance: float = DEFAULT_PENETRANCE,
) -> dict:
    """Full frequency-evidence block for one variant. record may be None."""
    prevalence = GENE_PREVALENCE.get(gene.upper())
    if prevalence is None:
        prevalence = max(
            (CATEGORY_PREVALENCE[c] for c in (categories or []) if c in CATEGORY_PREVALENCE),
            default=1 / 2500,
        )
    af_max = max_credible_af(prevalence, penetrance, inheritance)

    af_total = (record or {}).get("af_total")
    af_pop = (record or {}).get("af_pop") or {}
    af_any_pop = max(af_pop.values()) if af_pop else None

    evidence: list[FrequencyEvidence] = []
    top_af = (
        max(v for v in (af_total, af_any_pop) if v is not None)
        if (af_total is not None or af_any_pop is not None)
        else None
    )

    if top_af is not None and top_af > BA1_THRESHOLD:
        evidence.append(
            FrequencyEvidence(
                "BA1",
                True,
                "AF > 5% in at least one population",
                {"af": top_af, "threshold": BA1_THRESHOLD},
            )
        )
    elif top_af is not None and top_af > af_max:
        evidence.append(
            FrequencyEvidence(
                "BS1",
                True,
                "AF exceeds prevalence-adjusted maximum credible frequency",
                {"af": top_af, "af_max": round(af_max, 8)},
            )
        )
    else:
        evidence.append(
            FrequencyEvidence(
                "BS1",
                False,
                "AF below the prevalence-adjusted maximum (or absent with coverage caveat)",
                {"af": top_af, "af_max": round(af_max, 8)},
            )
        )

    if top_af is None:
        evidence.append(
            FrequencyEvidence(
                "PM2_supporting",
                False,
                "no frequency data available — PM2 is NOT asserted; "
                "absence from a source is not absence from the population "
                "until coverage is confirmed",
                {"af": None},
            )
        )
    elif top_af < PM2_THRESHOLD:
        evidence.append(
            FrequencyEvidence(
                "PM2_supporting",
                True,
                "rare/absent (< 1e-4); gnomAD coverage must still be "
                "confirmed before this counts in a curation",
                {"af": top_af, "threshold": PM2_THRESHOLD},
            )
        )
    else:
        evidence.append(
            FrequencyEvidence(
                "PM2_supporting",
                False,
                "AF too common for PM2",
                {"af": top_af, "threshold": PM2_THRESHOLD},
            )
        )

    return {
        "gene": gene.upper(),
        "frequency": record,
        "ancestry_breakdown": af_pop,  # the fairness angle: always surfaced
        "parameters": {
            "prevalence": round(prevalence, 8),
            "penetrance": penetrance,
            "inheritance": inheritance,
            "af_max_credible": round(af_max, 8),
        },
        "evidence": [
            {"code": e.code, "asserted": e.asserted, "detail": e.detail, **e.values}
            for e in evidence
        ],
    }
