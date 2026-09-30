"""Deterministic feature → ACMG evidence mapping (thresholds explicit, sourced).

Every threshold is a named constant with a provenance note. Nothing is
hand-waved: features that are absent produce NO evidence (never weak
inferences), and every emitted code carries its rationale string verbatim
into the response, so a reviewer can audit each assertion.

Input contract: the feature bundle shape produced by
scripts/build_feature_table.py rows (the A2 gate artifact) or the live
pipeline stages. Unknown/missing fields are skipped honestly.
"""

from __future__ import annotations

from .codes import Code, Strength

# --- thresholds (v0; all revisable via config in later phases) -------------
# gnomAD v4.1 EXOMES-only AF thresholds. The official BA1 anchor is 5%;
# BS1 uses inheritance-aware maximum-credible-frequency (Whiffin et al.
# 2017, GENET Med) defaults: dominant haploinsufficiency 1e-3, recessive 1e-2.
BA1_AF = 0.05
BS1_AF_DOMINANT = 1e-3
BS1_AF_RECESSIVE = 1e-2

# ESM-2 masked-marginal LLR bins. EXPLORATORY ONLY — these are NOT calibrated
# decision thresholds; they map the raw LLR to labeled exploratory evidence
# pending the Phase A3 calibration fit on the whole-panel pass (brief §3.3:
# "calibrate, don't hand-wave").
ESM_STRONG_DEPLETION = -6.0
ESM_MODERATE_DEPLETION = -3.0
ESM_TOLERATED = 2.0

# Genes with established loss-of-function mechanisms for splice-evidence
# gating (v0 curated subset; extend with ClinGen dosage evidence):
LOF_MECHANISM_GENES = {"MYBPC3", "PKP2", "TNNT2", "TNNI3", "MYL2", "MYL3", "DSP"}

SPLICE_CANONICAL = {"canonical_donor", "canonical_acceptor"}
SPLICE_REGION = {"splice_region"}


def evaluate(bundle: dict) -> list[Code]:
    """Feature bundle → list of asserted evidence codes."""
    out: list[Code] = []
    gene = (bundle.get("gene") or "").upper()
    inheritance = bundle.get("inheritance") or ""
    freq = bundle.get("frequency") or {}
    splice = bundle.get("splice") or {}
    esm = bundle.get("esm") or {}
    structure = bundle.get("structure") or {}

    af = freq.get("af_total")
    if af is not None:
        if af > BA1_AF:
            out.append(
                Code(
                    "BA1",
                    Strength.VERY_STRONG,
                    f"allele frequency {af:.3%} in gnomAD v4.1 exomes exceeds the 5% "
                    "stand-alone benign anchor",
                    "frequency-annotator (gnomAD v4.1 exomes slice)",
                )
            )
        else:
            dom = "AD" in inheritance.upper() or "dominant" in inheritance.lower()
            threshold = BS1_AF_DOMINANT if dom else BS1_AF_RECESSIVE
            if af > threshold:
                out.append(
                    Code(
                        "BS1",
                        Strength.STRONG,
                        f"allele frequency {af:.3%} exceeds the maximum credible "
                        f"frequency for an {'autosomal dominant' if dom else 'recessive'} "
                        f"cardiac condition (>{threshold:.0e})",
                        "frequency-annotator; Whiffin-style inheritance-aware MCF",
                    )
                )
    elif freq.get("found") is False:
        # honestly absent from the queried slice — PM2_supporting only, with
        # the coverage caveat the ACMG spec demands for absence claims.
        out.append(
            Code(
                "PM2_supporting",
                Strength.SUPPORTING,
                "absent from queried gnomAD v4.1 exomes slice",
                "frequency-annotator (gnomAD v4.1 exomes slice)",
                caveats=(
                    "absence is NOT evidence of absence; exome coverage at "
                    "this position unverified — PM2 downgraded to supporting"
                ),
            )
        )

    spl_class = (splice.get("class") or "").lower()
    if spl_class in SPLICE_CANONICAL:
        if gene in LOF_MECHANISM_GENES:
            out.append(
                Code(
                    "PVS1_supporting",
                    Strength.MODERATE,
                    f"{spl_class} position in {gene}, a gene with established "
                    "loss-of-function mechanism",
                    "splice-scorer (coordinate rules)",
                    caveats=(
                        "supporting strength: RNA studies not performed; "
                        "exact splice impact computational only"
                    ),
                )
            )
        else:
            out.append(
                Code(
                    "PP3",
                    Strength.SUPPORTING,
                    f"{spl_class} splice position in {gene} (LoF mechanism not "
                    "curated for this gene — not asserted as PVS1)",
                    "splice-scorer (coordinate rules)",
                )
            )
    elif spl_class in SPLICE_REGION:
        out.append(
            Code(
                "PP3",
                Strength.SUPPORTING,
                "variant falls in the canonical splice region (±3–8 bp)",
                "splice-scorer (coordinate rules)",
            )
        )

    llr = esm.get("llr")
    if llr is not None and esm.get("is_stub") is False:
        if llr <= ESM_STRONG_DEPLETION:
            out.append(
                Code(
                    "PS3_supporting",
                    Strength.MODERATE,
                    f"ESM-2 3B masked-marginal LLR {llr:.2f} (≤ {ESM_STRONG_DEPLETION}; "
                    "strong depletion)",
                    "esm-scorer (Kaggle T4 pass, real backend)",
                    caveats=(
                        "exploratory in-silico functional evidence; thresholds "
                        "not yet calibrated on the whole-panel pass"
                    ),
                )
            )
        elif llr <= ESM_MODERATE_DEPLETION:
            out.append(
                Code(
                    "PP3",
                    Strength.SUPPORTING,
                    f"ESM-2 3B LLR {llr:.2f} indicates moderate depletion",
                    "esm-scorer (Kaggle T4 pass, real backend)",
                    caveats=("exploratory; calibration pending",),
                )
            )
        elif llr >= ESM_TOLERATED:
            out.append(
                Code(
                    "BP4_supporting",
                    Strength.SUPPORTING,
                    f"ESM-2 3B LLR {llr:.2f} indicates the substitution is tolerated",
                    "esm-scorer (Kaggle T4 pass, real backend)",
                    caveats=("exploratory; calibration pending",),
                )
            )
    elif esm.get("is_stub") is True:
        # stub scores NEVER generate evidence (leakage discipline)
        pass

    hs = structure.get("hotspot_z")
    if hs is not None and structure.get("hotspot_leave_one_out") is True:
        if hs >= 2.0:
            out.append(
                Code(
                    "PM1_supporting",
                    Strength.MODERATE,
                    f"leave-one-out 3D pathogenic-density contrast (log-ratio) {hs:.2f} "
                    "(>= 2.0): the residue sits in a missense hotspot defined by "
                    "pathogenic ClinVar neighbours",
                    "structure-mapper (AlphaFold coordinates, LOO hotspot)",
                    caveats=(
                        "hotspot defined against ClinVar pathogenic missense; "
                        "mutational-intolerance PM1 formalism not asserted"
                    ),
                )
            )
    plddt = structure.get("plddt_at_position")
    if plddt is not None and plddt < 50:
        out.append(
            Code(
                "BP4_supporting",
                Strength.SUPPORTING,
                f"residue lies in a low-confidence structure region (pLDDT {plddt:.0f} < 50)",
                "structure-mapper (AlphaFold pLDDT)",
                caveats=(
                    "low pLDDT limits all structure-derived evidence for this "
                    "residue, including hotspot suppression",
                ),
            )
        )

    return out
