# Cover letter — CardioVarBench manuscript submission

> Fill the [SQUARE BRACKETS] fields before sending. Primary target:
> **npj Genomic Medicine** (Nature Portfolio). Alternates, in order:
> PLoS ONE, F1000Research, Bioinformatics (Applications Note). The letter
> below is written for the primary target; the positioning works for all
> four with venue-name swaps only.

---

Dear Editors,

We are pleased to submit our manuscript, "CardioVarBench: A Pre-Registered,
Fully Reproducible Benchmark and Transparent ACMG Evidence Engine for
Inherited Cardiac Condition Variants," for consideration as a
methods/resource article in npj Genomic Medicine.

Computational pathogenicity predictors are abundant; reproducible ones are
not. Our manuscript makes four contributions that we believe fit the
journal's scope squarely:

1. **A locked temporal benchmark** (CardioVarBench) over 7,934 ClinVar
   missense variants in 82 inherited-cardiac-condition genes, with
   train/test separation by label date (train: last evaluated ≤ 2023-12-31;
   test: 2024+, tiered into reclassified vs newly-asserted buckets) — a
   split designed to resist the circularity that inflates most
   ClinVar-trained predictors.

2. **A pre-registered negative result, reported as such.** Our
   structure-aware claim was locked before unblinding with an explicit
   margin of practical significance (ΔAUROC ≥ 0.02). The measured increment
   (+0.0173, 95% CI [+0.0011, +0.0345]) was statistically positive but
   below the pre-declared margin, and the paper's claim pivoted per its own
   pre-registered rules. The full analysis plan, its lock-before-unblinding
   git evidence chain, and the frozen benchmark record are deposited
   (OSF, DOI: [FILL AFTER DEPOSIT]).

3. **A deployed, calibrated, auditable engine** — not just a benchmark: an
   end-to-end evidence engine (nine services, free-tier infrastructure
   only) that serves deterministic ACMG/AMP code assignments with per-code
   rationale, isotonic-calibrated probabilities (test ECE 0.040), FHIR R4
   bundles and HL7 v2.5.1 ORU^R01 exports, reviewer sign-off blocks, and
   warm p95 latency of 14.1 ms on a single CPU worker. Any lab can re-run
   the entire pipeline from a git clone on free infrastructure; we verified
   fresh-clone recovery end-to-end.

4. **An ancestry-sensitivity analysis of the evidence itself**: 15% of
   frequency-informative sampled variants flip BS1/PM2 ACMG evidence codes
   when a gnomAD subpopulation allele frequency replaces the global one —
   a fairness property of the ACMG frequency criteria, upstream of any
   model, that pooled-AUROC reporting cannot surface at any sample size.

We are transparent that the manuscript documents a solo-author,
free-tier-only project; we consider this a feature of the reproducibility
claim rather than a limitation of the science, and every number in the
paper traces to a hash-pinned artifact in the accompanying repository. The
work used only public data (ClinVar, gnomAD v4.1, AlphaFold DB, UniProt,
MANE) under research-use terms; no patient data, no human subjects.

This manuscript is not under consideration elsewhere, is planned as a
bioRxiv preprint (or already posted: [FILL]), and all code is MIT-licensed.
We have no conflicts of interest to declare.

Suggested reviewer properties (not names): expertise in clinical variant
classification/ACMG, protein language models, and benchmark methodology /
research reproducibility.

Thank you for your consideration.

Sincerely,
[FULL NAME]
[AFFILIATION]
[EMAIL] / [ORCID]
[DATE]

---

## Venue-specific notes (for the author — delete before sending)

- **npj Genomic Medicine**: methods + resource articles welcome; emphasize
  contribution 1+2+4 (clinical-genomics audience). ~4,000-6,000 words.
- **PLoS ONE**: technically sound, negative results explicitly in scope;
  emphasize 2+3; formatting burden is lowest.
- **F1000Research**: open peer review + "negative results" article type +
  reproducibility-friendly (can version the manuscript); fastest to public
  record; cite the OSF deposit in the data availability statement.
- **Bioinformatics (Applications)**: would need the framing shifted to the
  ENGINE (software) with the benchmark as validation; 4-page limit for the
  proceedings track — a different (condensed) manuscript.
- Before sending anywhere: verify the four DOI-flagged references
  (entries 7, 13, 15, 17 in the draft) against PubMed; fill the OSF DOI;
  decide the author name/publication policy (currently placeholder).
