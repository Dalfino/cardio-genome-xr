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

## Competitive landscape (2026-09-30 — the "challenge our competitors" audit)

Who we are up against, and the ONE axis where we can be world-best:
**verifiable, fully reproducible, structure-aware cardiac variant evidence
that anyone can rebuild from a fresh clone.** Nobody on this list ships
that. The audit below is deliberately blunt.

| System | Class | Reproducible from scratch? | Cardiac-specific? | Structure-aware? | Open evidence trace | Calibration reported? |
|---|---|---|---|---|---|---|
| OpenCRAVAT (main open competitor) | open annotator | partially (server deps, data mixes) | no (general) | limited plugins | partial (per-annotator provenance) | no |
| VarSome | commercial SaaS | no | no | yes (bundled predictors) | no (score soup) | no |
| Franklin (Genoox) | commercial SaaS | no | no | partial | no | no |
| Emedgene (Illumina) | commercial enterprise | no | no | yes | no | marketing claims only |
| Illumina Variant Interpreter | commercial enterprise | no | no | via plugins | partial | no |
| Saphyre / Ambry / Color in-house platforms | clinical enterprise | no (CLIA-walled) | partial | internal | no | internal QA only |
| **CardioGenome XR (this repo)** | **open engine** | **yes — fresh clone, `make install && make test && make features && make evidence`; every artifact sha256-hashed, every model pinned** | **yes (ICC 82-gene panel, inheritance-aware thresholds, LoF-gated splice evidence)** | **yes (AlphaFold pLDDT/SASA/leave-one-out 3D hotspots; AFDB cutoff honestly documented)** | **yes — per-code rationale + source, stub/real separation, conflicts surfaced** | **yes — logistic+isotonic, ECE reported (weights fitted at A3; never fabricated)** |

Attack surface we exploit:
1. **The reproducibility gap.** Every commercial system is a black box;
   even OpenCRAVAT's result depends on server-side data mixes. Our entire
   pipeline (parser → scorers → aggregator) runs from a clean clone with
   zero system dependencies — including gnomAD access via a pure-Python
   tabix reader over public buckets (no API keys, no WAF, no htslib).
   That is a methodological contribution in itself (reproducibility
   engineering as IP).
2. **The honesty gap.** "Score soup" systems emit numbers without
   provenance. We emit evidence CODES with rationale strings, surface
   conflicts instead of averaging them, refuse to fabricate calibration,
   and label every limitation (AFDB 2,700-aa cutoff, exome-only AN,
   contested ClinVar variants kept with their conflict intact).
3. **The cardiac-depth gap.** General tools apply generic thresholds. We
   use inheritance-aware maximum-credible-frequency (Whiffin-style), an
   LoF-mechanism-gated splice rule, and ICC panel curation.
4. **The fairness angle.** gnomAD per-population AFs are surfaced for
   every variant (never just gnomAD-wide), enabling the ancestry-stratified
   analysis most tools hide.

Defensive honesty (say it before a reviewer does): we do NOT beat REVEL /
CADD / AlphaMissense on raw AUROC today — they are massive supervised
systems and we are a transparent evidence engine. The pre-registered claim
is the structure-aware INCREMENT + calibration + reproducibility, with
those baselines included eval-only. If the increment is null, the kill
criteria pivot to the fairness-benchmark paper — still novel, still
publishable.

## Methodology notes locked at A2-realized (2026-09-30)

- Coordinates: ClinVar canonical SPDI (eutils) for CV rows; Ensembl VEP
  (strand-complemented) for seeds — recorded per variant with source label.
- Frequencies: gnomAD v4.1 exomes only, matched strand-agnostically,
  record sha256 per variant; absence ≠ evidence of absence.
- ESM: esm2_t36_3B masked-marginal LLR, exact model pinned in the
  registry; stub/real separation enforced by the feature-table gate.
- Time-split decision (pending refinement): LastEvaluated-year split is
  coarse — bulk re-evaluations leak recent labels. Plan: first-submission
  dates per VCV (eutils) for the calibration set, or ClinVar XML release
  history; the decision + rationale must be recorded HERE before the A3
  benchmark unblinds anything.

## Time-split decision (LOCKED 2026-10-05, before any A3 benchmark unblinding)

Replaces the "pending refinement" note above. Evidence: the ClinVar VCV
monthly XML release (pinned ClinVarVCVRelease_2026-09.xml.gz, official NCBI
md5 5da42f3becdd8e9a90cd46b1727c08b8, sha256
4c763a12698037aabda3701e78b6ab7c856ec0c0fa9d4f291ca53ae80340def0) carries
per-variation DateCreated / DateLastUpdated / MostRecentSubmission for all
4,560,253 archives — 188,692 of 191,650 panel VCVs matched (2,958
merged/deleted upstream -> honestly unresolved).

Three rules were evaluated:

1. **v0 coarse (rejected as primary):** RCV LastEvaluated year. Cannot
   reason about multi-RCV variants; conflates per-row evaluation dates.
2. **v1 strict record-touch (sensitivity bound only):** VCV
   DateLastUpdated <= 2023-12-31 -> train. Spot-checks (e.g. MYH7 E403K /
   VCV 14087: label last evaluated 2016-12-15, record touched 2026-08-04)
   prove record-touch churn without label change. Result: 91% of
   coarse-train rows exile to test; train collapses to 10,347 rows / 0
   two-star. Too strict to be the primary — kept as the strictness upper
   bound for sensitivity analysis.
3. **v2 label-date (PRIMARY, locked):** variant-level
   max(RCV LastEvaluated) <= 2023-12-31 -> train (any post-cutoff
   evaluation of any contributing RCV pulls the variant to test).
   Test is stratified by VCV DateCreated into **test_reclassified**
   (existed pre-cutoff; label re-evaluated after) vs **test_new**
   (first registered after cutoff) — the stratification is itself a
   reported result (generalization to never-seen variants vs re-read ones).

Locked split (cutoff 2023-12-31; artifact
eval/reports/time_split_refined.json, deterministic from pinned sources):
191,650 panel variants -> train 75,439 (230 two-star) /
test_reclassified 64,547 (200 two-star) / test_new 47,835 (3 two-star) /
unresolved 3,829 (excluded, never guessed).

Reported analyses: primary metric on v2; sensitivity on v1-strict; the
v0 row-level view included as the migration matrix. Any future change to
this rule after unblinding must be labeled post-hoc in the paper.

## Calibration cohort definition (LOCKED 2026-10-05, with the v2 split)

Cohort criteria (scripts/export_calibration_cohort.py, rules in
cgen_core.cohort): v2 time-split bucket · SNV · true missense
p.Xxx#Yyy (Xxx != Yyy, neither Ter) · UNAMBIGUOUS label (every RCV row of
the variant on one PLP or BLB side; VUS / conflicting / not-provided
excluded, never guessed) · MANE ref-aa verified · MANE->UniProt position
mapped with ref-aa agreement at both ends (global k-mer consensus mapping,
segmented local re-anchoring as rescue — the GLA accession lesson applied).

Exported cohort (deterministic from pinned sources; manifest in
eval/exports/esm_cohort/manifest.json): 8,211 selected -> 7,934 mapped
(96.6%; 7,318 global + 616 segmented) across 81 genes; 277 honestly
unmapped (72 MANE ref-aa mismatch — mostly legacy-transcript naming;
204 unmappable isoform divergence; 1 out-of-range). Buckets: train 3,252 /
test_reclassified 3,040 / test_new 1,642. Labels: PLP 5,256 / BLB 2,678.
Estimated whole-cohort ESM-2 3B cost: ~0.66 T4-h at the measured
~0.3 s/position (4.4% of the 15 T4-h project budget).

## ESM-2 scoring protocol for the cohort (LOCKED 2026-10-05, pre-run)

Locked BEFORE any cohort score was computed (the kernel that computes them
did not exist yet at lock time; the lock is this section + the pinned tests
in tests/test_esm_cohort_pass.py):

- **Model**: facebook/esm2_t36_3B_UR50D, fp16, eval mode, loaded pinned to
  the exact HF revision sha resolved at run time; the sha is recorded in
  every score record and the pass meta.
- **Score**: masked-marginal LLR = log p(mt) - log p(wt) at the variant
  residue (single forward per unique (gene, position); wt/mt log-probs from
  the same softmax; float32 log-softmax). Identical math to the A2 golden
  pass (esm2_pass.py), which is retained untouched for <=1022-aa proteins —
  for those, full-length scoring IS the window rule.
- **Window rule (new, fixes a real extrapolation flaw)**: ESM-2 3B uses
  ROTARY position embeddings with a ~1022-residue trained range (config:
  max_position_embeddings 1026, position_embedding_type rotary). The golden
  pass fed full-length sequences and silently relied on RoPE extrapolation
  for the 4 genes >1022 aa it touched (MYH7 1935, SCN5A 2016, KCNH2 1159,
  MYBPC3 1274) — out-of-distribution context; TTN (34,350 aa) could never
  have been scored that way. Protocol: every variant is scored inside a
  local window of at most 1022 residues centered on the variant
  (floor-left/ceil-right split), clipped at protein termini; proteins
  <=1022 aa are scored full-length. Uniform across all 81 genes -> every
  score in-distribution, cross-gene comparable. Window provenance
  (seq_len, window_start, window_len, rule string) rides in every record.
- **Honest skips**: out-of-range positions, non-standard residues, and
  ref-aa mismatches are skipped and counted in the pass meta — never scored
  against the wrong residue, never imputed.
- **Golden-set companion**: the same kernel rescores the golden 46 missense
  under the identical window rule (esm2_cohort_scores.jsonl.golden.jsonl)
  so the demo feature table can be made protocol-consistent; the original
  full-context golden 40 scores remain archived as v1/v2 exports with their
  own provenance. Any long-protein difference between the two is reported,
  not hidden.
- **Budget**: 5,502 unique positions; estimate 0.46 T4-h at 0.30 s/position
  (project budget <15 T4-h; Kaggle free tier 30 h/wk).

Post-hoc changes after unblinding (if any) must be labeled post-hoc in the
paper, per the time-split discipline above.

## A3 benchmark analysis plan (LOCKED 2026-10-05, pre-unblinding)

Locked BEFORE any cohort score was joined to any label. The kernel was
still running when this section was written; no AUROC exists yet.

**Data**: eval/exports/esm2_cohort_scores.jsonl (windowed LLR, protocol
above) joined to chunk metadata (bucket/label/two-star) by vcv + position;
structure features from scripts/build_cohort_structure_features.py
(AFDB v4/v6-era PDBs, accession-verified loader).

**Leakage rules**:
- Hotspot corpora are built from TRAIN-bucket cohort variants ONLY
  (pos_uniprot, labels verified). The in-code leave-one-out additionally
  excludes the query position. Test variants never contribute to corpora.
- Isotonic recalibration is fitted on TRAIN predictions only.
- The two test buckets (test_reclassified, test_new) are evaluated
  separately AND pooled; pooled is primary for the headline claim.

**Feature sets (research arms)**:
- sequence-only: [esm_llr]
- structure-aware: [esm_llr, hotspot_z, plddt, relative_sasa]
- Models: pure-Python batch-GD logistic (same math as the deployed
  calibrator, parametrized feature list), 4000 iters, lr 0.1, l2 1e-3 —
  deterministic, no framework.

**Complete-case rule**: the ΔAUROC comparison runs on variants with ALL
structure features present (both arms scored on the SAME variants).
Sequence-only AUROC on ALL variants is reported alongside for context.
Structure-feature coverage is reported per gene (TTN/RYR2/FBN1 have no
AFDB structure — honestly excluded, counted).

**Metrics** (pure-Python, deterministic):
- AUROC (Mann-Whitney rank statistic), AUPRC (step integration).
- ΔAUROC = AUROC(struct) - AUROC(seq) on the complete-case pooled test;
  95% CI via paired bootstrap over variants, 1000 resamples, seed 20260101.
- Per-feature odds ratio exp(w) with SE from the logistic fit (sandwich
  not needed at this scale; report GD-based Hessian approximation).
- ECE (10 equal-width bins) for the calibrated (isotonic) probabilities
  on each test bucket.
- VUS-reduction proxy at fixed 95% specificity (clinical-facing number):
  fraction of BLB variants scoring below the 95%-specificity threshold on
  the seq model that the struct model ALSO scores below — no, simpler and
  pre-registered: specificity@threshold set on TRAIN, reported on tests.

**Kill criteria (from brief §12, arithmetic)**: the structure-aware claim
SURVIVES only if ΔAUROC >= 0.02 AND the bootstrap 95% CI excludes 0 AND
the hotspot_z odds-ratio CI excludes 1. Otherwise: pivot to the open
cardiac variant annotation + fairness benchmark paper (decision recorded,
negative result published as negative — beats_sota: false in result
files).

**Sensitivity analyses (pre-registered)**: (a) two-star-only subset;
(b) v1 record-touch split rule as the strict bound; (c) genes with AFDB
coverage only; (d) no-TTN subset (TTN dominates counts — rule out
single-gene dominance).

**Deployed weights mapping**: the final model is exported to
data/calibration/weights.json in the aggregator's v1 feature schema
(esm_llr, hotspot_z, plddt, splice_ordinal) — relative_sasa is analyzed
in the research arm only for v1 (extending the deployed feature order is
documented future work). The weights file carries fit provenance (split
hash, n, ECE, date); the service serves calibrated_p only from these
fitted weights, never fabricated.

## A3 RESULTS (unblinded 2026-10-05, post-locked-analysis)

Executed exactly per the locked plan above. One implementation bug was
caught BEFORE accepting any number: the first run of scripts/a3_benchmark.py
fit the primary arms on train+test (the pre-registered sensitivity arm fit
train-only and disagreed with the primary — the discrepancy exposed the
leakage; the leaked numbers, AUROC 0.958 / ΔAUROC +0.088, are recorded here
as the cautionary example and were NEVER reported as results). All numbers
below are from the train-only-fit, bug-fixed script (deterministic, seeds
pinned, report at eval/exports/a3_benchmark.json).

**Cohort**: 7,934/7,934 variants scored by the windowed ESM-2 3B pass
(0.642 T4-h; 0 wt-mismatches; 0 errors; HF revision 476b6399). Buckets
train 3,252 / test_reclassified 3,040 / test_new 1,642.

**Primary comparison (complete-case pooled test, n=2,026)**:
- sequence-only [esm_llr]: AUROC 0.8708
- structure-aware [esm_llr, hotspot_z, plddt, relative_sasa]: AUROC 0.8880
- **ΔAUROC = +0.0173, bootstrap 95% CI [+0.0011, +0.0345]** (1,000 paired
  resamples, seed 20260101) — the CI excludes zero, but the increment is
  BELOW the pre-registered 0.02 margin of practical significance.

**Kill-criteria arithmetic (locked)**: ΔAUROC >= 0.02: FALSE. CI excludes 0:
TRUE. hotspot_z weight CI excludes 0: TRUE. **Verdict: PIVOT_CANDIDATE.**

**Per-arm performance (pooled test)**:
- sequence-only (n=4,682): AUROC 0.8868, AUPRC 0.9257, isotonic-calibrated
  ECE 0.040 — ESM-2 3B masked-marginal LLR alone is a strong, unsupervised,
  fully-reproducible discriminator on ICC missense.
- structure-aware (n=2,026 complete-case): AUROC 0.8880, ECE 0.125 (the
  4-feature model calibrates worse than the 1-feature one — documented).

**Odds ratios (train-only fit)**: esm_llr OR 0.069 [0.015, 0.316];
hotspot_z OR 4.1e3 [33, 5.1e5] (large weights = incomplete GD convergence,
direction and significance robust); plddt OR 1.44 [1.18, 1.75] — variants in
well-ordered cores enrich pathogenic; relative_sasa OR 0.015 [0.0, 13.6]
NOT significant.

**Sensitivities**: two-star-only (n=131) Δ +0.0225 (above margin, small n);
no-TTN and AFDB-covered-genes Δ +0.0173; v1 record-touch rule NOT RUN
(requires a v1-bucket cohort export; queued).

**DECISION (per the pre-registered pivot)**: the structure-increment claim
is not confirmed at the declared margin. The paper pivots to the
pre-registered option (a): an open, fully-reproducible cardiac variant
annotation + fairness benchmark paper — CardioVarBench (time-split,
two-star tiering, ancestry-stratified), the transparent ACMG evidence
engine, calibrated probabilities (ECE reported), with the structure-aware
increment reported honestly as positive-but-sub-marginal (a finding, not a
headline). Negative-result discipline: beats_sota: false in the result
files; the leaked-run cautionary note stays in the methods appendix.

**Deployed weights**: data/calibration/weights.json (aggregator v1 schema,
train-only fit, complete-case) — the service now serves honest calibrated
probabilities with ECE 0.125 documented in the weights meta; an
esm-only v2 feature order is queued to improve ECE/coverage.

**POST-HOC SERVING DEPLOY (2026-10-06, labeled post_hoc=true)**: per the
pivot decision above, the deployed serving model is now the sequence-only
arm — `logistic-v2`, features `["esm_llr"]`, weights/bias/isotonic refit on
the same locked v2 train split (train n=3,252 complete-case vs 1,372 for
the v1 four-feature schema; test evaluated n=4,682 vs 2,026 — 2.3x
coverage), test ECE of the calibrated model **0.040** (vs 0.125). Deploy
provenance: scripts/deploy_calibration.py (deterministic, separate from
this frozen benchmark record) + eval/exports/calibration_deploy.json
history + sha 91865325cffcb23a1d710c88190dbb67b78025e4885a99cd31b3c0a6d722c415
(supersedes the v1 document, sha recorded in its meta). The v1 schema
remains served-compatible (declared-feature-order LogisticModel); the
structure-aware arm stays a research result, not the serving model.
