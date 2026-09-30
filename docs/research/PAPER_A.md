# Paper A — Track A flagship (working notes)

- **Working title:** "Structure-Aware Calibration of Computational Evidence
  for Inherited Cardiac Condition Variants: An Open-Source ACMG-Transparent
  Engine"
- **Claims (pre-registered before A3 unblinding):**
  1. Structure-aware features (3D hotspot density, domain/interface proximity,
     SASA, functional-site distance) improve discrimination over sequence-only
     baselines on ICC genes.
  2. Output is calibrated + auditable (per-code rationale, ECE reported,
     isotonic calibration, time-split: train ≤ 2023 ClinVar releases, test
     2024+).
  3. Ancestry-stratified performance across gnomAD super-populations —
     Euro-centric data, who gets better answers (equity contribution).
- **Primary metric:** AUROC + AUPRC on 2024+ time-split; **VUS-reduction rate
  at fixed 95% specificity** as the clinical-facing number.
- **Baselines (eval-only):** REVEL, CADD, AlphaMissense, EVE (where weights
  available).
- **Venues, realistic first:** Circulation: Genomic and Precision Medicine /
  npj Precision Medicine / Genetics in Medicine; tool note: Bioinformatics
  (Applications); workshop abstract: ASHG/ESHG.
- **Honesty rules:** negative results published as negative
  (`beats_sota: false` in result files); model + data cards; weights/artifacts
  released on HF/GitHub.
- **TODO:** fresh literature pass at Phase A2 start (structure-clustering
  variant studies, cardiac curation practice, ClinGen VCEP experience).

## CardioVarBench (the benchmark artifact)

- Gold: ClinVar two-star P/LP/LB/B in panel genes; ClinGen VCEP assertions as
  secondary gold.
- Golden sets live in `eval/golden_sets/` with provenance (source, retrieval
  date, file sha256).
- Fairness slice: per gnomAD super-population AF-derived features; report
  performance stratified by ancestry proxy where derivable.
