# Pre-registration (retrospective) — CardioVarBench: structure-aware vs sequence-only pathogenicity discrimination on an inherited-cardiomyopathy gene panel

**Registration type (honest label):** retrospective registration of an
analysis plan that was locked in a private git repository **before
unblinding**. The lock evidence is the git commit chain (SHAs + author
timestamps listed in §10), **not** the timestamp of this OSF deposit, which
was made after the analysis was complete. Post-hoc analyses are labeled as
such throughout and never replace the pre-registered verdict.

| Field | Value |
|---|---|
| Study title | CardioVarBench: structure-aware protein-language-model evidence vs sequence-only baselines for missense variant pathogenicity in 82 inherited-cardiomyopathy genes |
| Artifact version | 1.0.0 (frozen) |
| Analysis plan locked | 2026-10-05 (commits `87404a6`, `66e353c`, `df91cea`) |
| Benchmark unblinded | 2026-10-05 (commit `e02cb08`), same repository, after the lock commits |
| Plan document | `docs/research/PAPER_A.md`, sections "Time-split decision", "Calibration cohort definition", "ESM-2 scoring protocol for the cohort", "A3 benchmark analysis plan" (all marked LOCKED) |
| Frozen result record | `eval/exports/a3_benchmark.json` (sha256 prefix `e49cfeee18adfc9c`) |
| Registration prepared | 2026-10-07 |
| Registrant | Repository author (solo researcher; AI-assisted engineering, deterministic pipeline, tests pinned) |
| License of this document | CC BY 4.0 (repo code: MIT; data per upstream sources) |

## 1. Research questions

1. **Primary.** Do structure-aware features (residue-level pLDDT,
   relative solvent accessibility from AlphaFold DB models, and a
   leave-one-out 3D hotspot density score derived from ClinVar missense
   labels) improve discrimination between pathogenic/likely-pathogenic
   (PLP) and benign/likely-benign (BLB) missense variants over a
   sequence-only protein-language-model baseline (ESM-2 3B masked-marginal
   log-likelihood ratio) on a held-out, later-labelled time-split of
   ClinVar?
2. **Secondary.** Is the sequence-only baseline clinically communicable —
   i.e., can a one-feature logistic calibration reach expected calibration
   error (ECE) ≤ 0.10 on held-out data while retaining clinically usable
   sensitivity at a train-set-derived specificity ≥ 95% threshold?

## 2. Hypotheses (as locked pre-unblinding)

- H1 (primary, one-sided practical-significance framing): the
  structure-aware arm improves pooled held-out AUROC over the sequence-only
  arm by **≥ 0.02** (pre-registered margin of practical significance), with
  a 95% bootstrap CI excluding 0.
- H2: the 3D hotspot feature carries information beyond the sequence
  baseline (odds ratio CI excluding 1 in the structure-aware logistic arm).
- H0-rejection alone (CI excluding 0) **without** meeting the 0.02 margin
  is treated as **not** a win for the structure-aware claim — this
  asymmetric rule was locked in advance to prevent post-hoc margin shopping.

## 3. Study design

Retrospective benchmark on public, versioned data (no new data collection,
no human subjects). Deterministic pipeline: fixed seeds, pinned inputs,
hash-manifested data spine, reproducible offline from a fresh clone.

- **Gene panel:** 82 inherited-cardiomyopathy / arrhythmia genes (curated,
  MANE Select transcripts; 81/82 have MANE Select, TAZ absent by design).
- **Label source:** NCBI ClinVar `variant_summary` snapshot 2026-09-30
  (sha256 recorded in-repo), filtered to panel genes; PLP vs BLB with
  conflicting classifications excluded; stratified by star level with a
  two-star-only sensitivity arm.
- **Time-split (v2 label-date rule, PRIMARY, locked before scoring):**
  variant-level max(RCV LastEvaluated) ≤ 2023-12-31 → train; later-dated
  variants → test, split into `test_reclassified` (variant existed before
  cutoff but was re-labelled later) and `test_new` (first labelled after
  cutoff). Locked counts: train 75,439 variants / test_reclassified 64,547 /
  test_new 47,835 / 3,829 unresolved (excluded, counted).
  - Sensitivity bound: v1 record-touch rule (pre-registered, labeled as
    sensitivity, never primary).
- **Cohort for scoring (locked):** complete-case missense variants with an
  ESM-2 score obtainable under the window protocol, joined to structure
  features where an AlphaFold DB model exists (structure arm is
  complete-case by construction; the arms are compared on their common
  complete-case subset for the ΔAUROC contrast, and the sequence arm is
  additionally reported at its full coverage).
- **Sample size:** fixed cohort (all eligible panel missense variants in
  the snapshot); no power calculation — the benchmark is exhaustive over
  the eligible population, which is stated in lieu of power analysis.

## 4. Variables

- **Outcome:** PLP=1 vs BLB=0 (ClinVar clinical significance).
- **Primary predictor:** ESM-2 3B (`facebook/esm2_t36_3B_UR50D`, HF
  revision `476b6399…` pinned) masked-marginal log-likelihood ratio at the
  variant position (orientation derived on TRAIN only).
- **Structure predictors (structure arm only):** per-residue pLDDT;
  relative solvent accessibility (Shrake-Rupley, Tien et al. maxima group
  radii); leave-one-out 3D hotspot Gaussian-KDE z-score (the variant's own
  label excluded from its own feature — leakage guard tested in CI).
- **Stratifiers (post-hoc, labeled):** review status bucket (two-star vs
  other), split bucket, gene.

## 5. Analysis plan (locked verbatim in PAPER_A.md)

1. **Arms.** (a) sequence-only: logistic regression on the ESM LLR;
  (b) structure-aware: logistic regression on ESM LLR + pLDDT +
  relative SASA + hotspot z. Both fit on TRAIN, complete-case; no test
  data participates in fitting or threshold selection.
2. **Primary contrast.** ΔAUROC (structure-aware − sequence-only) on the
  pooled held-out test set, complete-case. 95% CI by paired bootstrap
  (n=1000, seed 20260101). Verdict rule: claim supported only if
  ΔAUROC ≥ 0.02 AND CI excludes 0.
3. **Secondary metrics.** AUROC/AUPRC per split bucket; calibration by
  ECE (10-bin); operating point: threshold set on TRAIN at specificity
  ≥ 95%, sensitivity/specificity reported on held-out buckets.
4. **Sensitivity analyses (pre-registered).** (a) two-star-only subset;
  (b) v1 record-touch split rule; (c) per-bucket AUROCs.
5. **Kill criteria (from project brief §12, locked):** if the
  structure-aware increment is < 0.02 or non-significant → the
  structure-aware claim is NOT advanced; project pivots to (a) an open
  cardiac variant annotation + fairness benchmark, or (b) the annotation
  engine alone, with the negative result reported honestly.

## 6. Deviations, bugs, and disclosure

- **Pre-unblinding bug (self-caught, disclosed):** an implementation error
  briefly mixed test buckets into a fitting path; caught by the locked
  leakage guards before any number was reported externally; fixed; the
  frozen benchmark was produced after the fix. Timeline preserved in git.
- **Post-hoc analyses (labeled, never replacing the primary verdict):**
  fairness stratification (bucket / two-star / gene), AlphaMissense
  upper-bound context (circular: AM trains on ClinVar-derived labels),
  ancestry AF-sensitivity of frequency evidence codes (n=120 seeded
  sample), v1-rule structure increment (+0.046 CI [0.035, 0.057] —
  reported as sensitivity only).
- **Calibration deployment:** post-pivot, the serving model is the
  esm-only logistic-v2 (fitted 2026-10-06, labeled `post_hoc=true` in
  `calibration_deploy.json`).

## 7. Frozen results (transparency: analysis complete at deposit time)

| Quantity | Value |
|---|---|
| Cohort scored | 7,934/7,934 eligible (whole-cohort ESM pass; windowed protocol) |
| Sequence-only pooled test AUROC | 0.8868 (n=4,682) |
| Structure-aware complete-case pooled test AUROC | 0.8880 (n=2,026) |
| **ΔAUROC (primary contrast)** | **+0.0173, 95% CI [0.0011, 0.0345]** |
| ΔAUROC ≥ 0.02 margin | **FALSE** |
| CI excludes 0 | TRUE |
| Hotspot OR CI excludes 1 | TRUE |
| Sequence-only ECE (calibrated) | 0.040 (pooled test) |
| **Locked verdict** | **PIVOT_CANDIDATE — structure-aware claim not advanced** |

## 8. Data and code availability

- Code: `github.com/Dalfino/cardio-genome-xr` (private during drafting;
  release planned with the paper). Fresh-clone recovery, offline test
  suite (322+ tests), and restore-from-manifest procedures are documented
  in-repo (`docs/compute_runbook.md`).
- Data: ClinVar (public domain, NCBI), MANE v1.5 (RefSeq), UniProt
  reviewed human (cc-by), AlphaFold DB (cc-by), gnomAD v4.1 exomes
  (public bucket, research-only terms), AlphaMissense (cc-by-nc-sa,
  eval-only usage). All downloads are hashed in `data/manifest.json`
  (118 entries) and never modified.
- Determinism: benchmark seeds (20260101), pinned model revisions, and
  drift-guard tests pin the frozen record.

## 9. Registration-purpose statement

This registration is deposited to (a) obtain an independent timestamp for
the frozen analysis artifacts listed in §10, (b) publicly disclose the
locked plan and the negative-result verdict as a package, and (c) provide
a citable DOI for the manuscript. It is **not** claimed as a prospective
pre-registration; §10 is the lock evidence.

## 10. Evidence chain (tamper-evident)

| Event | Commit | Artifact (sha256 prefix) |
|---|---|---|
| Time-split LOCKED (pre-benchmark) | `87404a6` 2026-10-05 | `time_split_refined.json` `2448b76d98cc4087` |
| Cohort exported from locked split | `66e353c` 2026-10-05 | `esm2_cohort_scores.jsonl.meta.json` `1dc6d78edb2f84b0` |
| Analysis plan + harness LOCKED | `df91cea` 2026-10-05 | PAPER_A.md §"A3 benchmark analysis plan" |
| Benchmark UNBLINDED | `e02cb08` 2026-10-05 | `a3_benchmark.json` `e49cfeee18adfc9c` |
| Post-pivot calibration deploy | `4521891` 2026-10-06 | `calibration_deploy.json` `8c107e4d8b3f220b` |
| v1 sensitivity run (post-hoc, labeled) | `cf436f1` 2026-10-06 | `a3_v1_sensitivity.json` `84c59290520feb5d` |
| Fairness strata (post-hoc, labeled) | `597875e` 2026-10-07 | `fairness_stratification.json` `54d3cfc0e665ee2f` |
| Remote state containing all of the above | `444f256` 2026-10-07 (GitHub, private) | — |

## 11. Post-registration change policy

Any change to the frozen verdict, margins, split rule, or arm definitions
after this deposit must be labeled post-hoc in every artifact and
reported alongside — never instead of — the registered result.
