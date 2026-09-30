# NOTICE — Third-Party Assets and Attribution

This project (CardioGenome XR) is MIT-licensed. This file lists every upstream
asset used, directly or at runtime, with its license and version. It is kept
live in CI; see `docs/LICENSE_AUDIT.md` for the full audit table and verdicts.

Research-use disclaimer: v1 outputs are advisory to credentialed clinicians;
NOT for clinical decision-making.

| Asset | Use | License | Version (pin at first use) |
|---|---|---|---|
| — (none bundled yet) | — | — | — |

Upstream assets planned for Phase A2+ (see brief §8): ESM-2 (MIT),
AlphaFold DB (CC-BY 4.0), ClinVar (public domain), UniProt/Pfam (CC-BY 4.0),
SpliceAI (MIT), gnomAD (research-free, swappable), VariantValidator/Mutalyzer
(free APIs). Any research-only/NC asset (REVEL, CADD, AlphaMissense, EVE) is
used as an **eval/ comparator only, never a runtime component**.

## Data attribution requirements

- ClinVar: "Data was retrieved from ClinVar, National Center for
  Biotechnology Information (NCBI)." Record the retrieval date + file hash in
  `data/manifest.json`.
- AlphaFold DB: cite Jumper et al., Nature 2021 + Varadi et al., NAR 2022
  (AlphaFold Protein Structure Database).
- UniProt: cite UniProt Consortium (NAR 2023).
