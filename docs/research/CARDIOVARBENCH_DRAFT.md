# CardioVarBench: A Pre-Registered, Fully Reproducible Benchmark and Transparent ACMG Evidence Engine for Inherited Cardiac Condition Variants

<!-- Submission formatting: preprint server bioRxiv/medRxiv; primary
     journal target npj Genomic Medicine; alternates PLoS ONE,
     F1000Research (negative-result-friendly), Bioinformatics (Applications).
     Keywords below; author/correspondence fields are repository-owner
     placeholders until the OSF DOI + ORCID are minted. -->

**Keywords:** variant classification; pre-registration; reproducibility;
protein language models; ACMG/AMP; ClinVar; benchmark; calibration;
ancestry; cardiac genetics

**Funding:** none (solo, free-tier infrastructure only).
**Conflicts:** none declared.
**Pre-registration:** OSF (retrospective registration of the locked plan;
DOI placeholder — see repo `docs/research/PREREGISTRATION.md`).

> **Manuscript draft v0.2 (C13) — 2026-10-07.** Venue plan: bioRxiv/medRxiv
> preprint first; primary journal target **npj Genomic Medicine**;
> alternates PLoS ONE / F1000Research (negative-result friendly),
> Bioinformatics (Applications). Every number below is traceable to a
> hash-pinned artifact in the project
> repository. This draft incorporates the A3 unblinding results, the deployed
> calibration, the fairness robustness strata, and the 2026-10-07 additions
> (AlphaMissense comparison, ancestry AF sensitivity, load/perf baseline,
> merged exomes+genomes AF, HL7v2 export, shared-store rate limiting).
> Status flags: [LOCKED-pre] = decided before unblinding; [post-hoc] =
  computed after, labeled as such.

## Abstract

**Motivation.** Pathogenicity prediction for inherited cardiac condition
(ICC) genes increasingly drives genetic testing return, yet published
predictors are rarely reproducible end-to-end, rarely report calibration,
and rarely state what happens when a pre-registered claim fails. We asked
what a fully-open, zero-infrastructure engine — one that any lab can re-run
from a git clone — can honestly deliver.

**Methods.** We built CardioVar: a nine-service variant-evidence engine for
82 ICC panel genes producing per-variant ACMG/AMP code assignments with
per-code rationale, deterministic HTML evidence packs, and calibrated
pathogenicity probabilities. We pre-registered (before unblinding) a
benchmark over 7,934 ClinVar missense variants with a locked temporal split
(train: last-evaluated ≤ 2023-12-31; test: 2024+), a primary structure-aware
claim with a 0.02 ΔAUROC margin of practical significance, and kill
criteria. Structure-aware features (3D hotspot density, pLDDT, relative
SASA) came from AlphaFold DB and experimental fragments; sequence evidence
from an ESM-2 3B masked-marginal likelihood pass (0.642 T4-GPU-hours, one
Kaggle free-tier session).

**Results.** The sequence-only arm reached test AUROC 0.8868 (isotonic ECE
0.040 after deployment-grade refit). The structure-aware increment was
positive but below the pre-registered margin (ΔAUROC +0.0173, 95% CI
[+0.0011, +0.0345]); per the pre-registered criteria we pivoted the paper's
claim from "structure helps" to the benchmark + engine + fairness artifact.
Performance is stable across time-split buckets and two-star review tiers,
with wide per-gene spread (FBN1 0.991 vs ANK2 0.506). Against AlphaMissense
(test AUROC 0.9446 on the same 4,645-variant subset) our transparent
single-model arm trails by 0.058 AUROC — expected, since AlphaMissense
trains on ClinVar-derived labels and is therefore circular with our truth
source; we report it as an upper-bound context, not a defeat. An
ancestry-sensitivity proxy over per-subpopulation allele frequencies shows
15% of frequency-informative sampled variants would flip BS1/PM2 evidence
codes under a subpopulation AF rather than the global AF — quantifying how
ancestry-loaded the frequency evidence itself is. A load baseline of the
serving mesh (warm p95 14.1 ms, 124 req/s single-worker) demonstrates
clinical-grade latency at zero infrastructure cost.

**Conclusions.** A free-tier-only, hash-pinned pipeline can deliver
calibrated, auditable, deterministic variant evidence with pre-registered
honesty — including publishing its own failed headline claim. CardioVarBench
(the split, the scoring pass, the calibration, and the fairness strata) is
released for full third-party reproduction.

## 1. Introduction

Inherited cardiac conditions are a leading cause of sudden death in the
young, and variant classification quality is the rate-limiting step in
genetic testing return [1]. Computational predictors for missense variants
abound, but three gaps persist. First, **reproducibility**: published
predictors are typically not re-runnable end-to-end — data are unstated or
license-encumbered, splits are post-hoc, and code+model+data rarely ship
together. Second, **calibration**: AUROC does not tell a variant scientist
whether "0.81" means anything; few tools report ECE or serve calibrated
probabilities [8,9]. Third, **claim hygiene**: positive increments are headline-able
regardless of pre-stated margins of practical significance, and negative
results vanish [10].

We test a deliberately maximal version of the reproducibility thesis: a
cardiac variant evidence engine that runs on free-tier infrastructure only
(a single laptop-class CPU for serving, one free Kaggle T4 session for model
scoring, public datasets, hash-pinned), that emits per-variant ACMG/AMP
codes with auditable rationale, and that pre-registers its benchmark —
splits, metrics, margins, and kill criteria — before looking at any test
number. The engine does not replace clinical judgement (a mandatory
reviewer-in-the-loop sign-off block ships on every report); it makes the
evidence underneath classification fast, calibrated, and checkable.

Contributions:
1. **CardioVarBench** — a locked temporal benchmark over 7,934 ClinVar
   missense variants across 82 ICC genes, with two-star tiering, reclassified
   vs newly-asserted buckets, and per-gene strata [LOCKED-pre].
2. **The CardioVar engine** — nine hash-pinned services producing
   deterministic ACMG code assignments, HTML evidence packs, FHIR bundles,
   and calibrated probabilities, with fail-closed auth, full request audit,
   and one-command fresh-clone recovery.
3. **A pre-registered structure-aware test that failed its margin and was
   reported as such** — the ΔAUROC was positive (CI excludes zero) but below
   the pre-declared 0.02 margin; the paper's claim pivoted per its own
   pre-registered rules.
4. **An ancestry-sensitivity proxy for frequency evidence** — 15% of
   frequency-informative sampled variants flip BS1/PM2 evidence when a
   gnomAD subpopulation AF replaces the global AF.
5. **Engineering-as-reproducibility** — a 0.65-of-15-T4-hour compute budget,
   a leaked-analysis self-catch documented in the methods appendix, and a
   served warm p95 of 14.1 ms on one CPU worker.

## 2. Methods

### 2.1 Data spine (hash-pinned, manifest-verified)

Panel: 82 ICC genes (cardiomyopathy + arrhythmia; the ACGS/SHG-style
inherited cardiac panel, with gene curation grounded in the ClinGen
cardiovascular reappraisals [12,13,14]). Reference data with content hashes recorded in a
manifest and verified on every restore: MANE v1.5 Select transcripts (81/82;
TAZ excluded by design; RefSeq [18]), UniProt reviewed sequences (82/82, primary-symbol
audited [15]), ClinVar variant_summary snapshot 2026-09-30 (382,055 panel rows;
866 two-star [2]), AlphaFold DB structures (81/82 genes; TTN/RYR2/FBN1 beyond
the database length cutoff [5,6] — covered honestly by experimental PDB fragments
for FBN1 and labeled structure-unavailable otherwise), gnomAD v4.1
exomes+genomes allele frequencies [3,19] (pure-Python remote tabix reader; strand-agnostic REF/ALT
matching; merged as a site-level AC/AN union approximating the official joint
AF), and ESM-2 3B (facebook/esm2_t36_3B, MIT license, revision-pinned
476b6399 [4]).

### 2.2 Cohort and temporal split [LOCKED-pre]

All ClinVar missense variants in panel genes resolvable on the MANE Select
transcript with a protein change: 7,934 variants (train 3,252;
test_reclassified 3,040; test_new 1,642). The split rule was locked before
any benchmark run: **v2 label-date rule** — a variant's most recent
LastEvaluated date ≤ 2023-12-31 assigns train; 2024+ assigns test, with the
test side tiered into reclassified (assertion changed since first release)
vs newly-asserted. A v1 record-touch rule was retained as a strict
sensitivity bound. Rule dates came from the ClinVar VCV monthly XML release
(official md5 verified), not scrape-derived dates.

### 2.3 Sequence evidence: ESM-2 3B

Masked-marginal log-likelihood ratio (LLR) at the variant position, windowed
to the model context, computed for all 7,934 variants in a single Kaggle
free-tier T4 session (0.642 GPU-hours total including warm-up; no errors; 0
wild-type mismatches against the reference sequences; every score carries
its model revision) [4]. LLR orientation was derived from train only
(damaging → negative LLR).

### 2.4 Structure evidence

Per-variant: pLDDT at the residue, relative SASA (Shrake-Rupley over the
AlphaFold/experimental structure [16,17]), and a 3D hotspot score (pathogenic vs
benign corpus density around the residue in structure space). Structures
were accession-verified at load (a silent poisoned-file incident during
development — a wrong-protein PDB under the right filename — is documented
with its detection and the loader hardening it caused).

### 2.5 Pre-registered analysis plan [LOCKED-pre]

Primary comparison: sequence-only [esm_llr] vs structure-aware
[esm_llr, hotspot_z, plddt, relative_sasa] logistic arms, fit on train only,
evaluated on pooled test complete-case. Primary metric AUROC; pre-registered
margin of practical significance ΔAUROC ≥ 0.02; paired bootstrap 95% CI
(1,000 resamples, seed 20260101). Kill criteria pre-registered: if the
increment misses the margin, the paper pivots to the benchmark + engine +
fairness artifact (this paper). Calibration: isotonic on train predictions;
ECE reported. Deployment weights: refit under the serving schema with
post-hoc labeling.

### 2.6 Fairness and ancestry analyses [post-hoc, labeled]

Robustness strata: pooled-test AUROC by time bucket, two-star tier, and
gene (bootstrap CIs). Ancestry proxy: for a seed-deterministic stratified
sample of the benchmark (n=120 drawn 2026-10-07), we fetched gnomAD v4.1
per-subpopulation AFs (afr, amr, asj, eas, nfe, sas) and measured how often
the AF-threshold evidence codes would flip if classification used a
subpopulation AF instead of the global AF (BA1 > 5%; BS1 > 1e-3 dominant;
PM2_supporting < 1e-3). This is a property of the evidence source, not a
stratified-AUROC claim; true ancestry-stratified performance requires
ancestry-labeled cohorts, which public data lacks.

### 2.7 External comparison (eval-only)

AlphaMissense aa-substitution scores (cc-by-nc-sa; eval-only use) joined to
the benchmark via (UniProt accession, UniProt position, wt, mt): 7,895/7,934
matched; 0 wild-type disagreements; 39 without a table row. The comparison
is **circular by construction** (AlphaMissense trained with ClinVar-derived
labels; our truth is ClinVar) and is reported as an upper-bound context.
REVEL and CADD remain the independent-but-licensed baselines [20,21] and are
documented as license-blocked rather than approximated.

### 2.8 Serving and performance engineering

Nine FastAPI services (in-process mesh behind the orchestrator), fail-closed
bearer auth, per-IP rate limiting (in-process by default; an opt-in SQLite
shared-store backend gives correct cross-worker accounting on one host
with zero infrastructure), append-only audit log, deterministic
byte-identical HTML evidence packs with reviewer sign-off blocks, and both
FHIR R4 bundles and HL7 v2.5.1 ORU^R01 flat-file exports for LIMS/EHR
interoperability (LOINC 81247-9 is the only asserted code; variant-level
coding stays text-only pending terminology review [22]). A
deadline-driven load harness measured cold and warm latency at concurrency
1/4/16 on a single CPU-bound worker; two whole-structure memoizations
(identified by the baseline itself) took warm batch-10 latency from ~3 s
(with a 66 s experimental-fragment tail) to p50 5.5 ms / p95 14.1 ms.

## 3. Results

### 3.1 Primary comparison and the pivot [LOCKED-pre executed]

Sequence-only: pooled-test AUROC 0.8868 (n=4,682; AUPRC 0.9257).
Structure-aware complete-case: 0.8880 (n=2,026). ΔAUROC **+0.0173**, 95% CI
[+0.0011, +0.0345] — CI excludes zero; increment below the 0.02 margin.
Kill-criteria arithmetic → **PIVOT_CANDIDATE honored**: this paper is the
pre-registered pivot outcome. Under the v1 record-touch sensitivity rule the
increment exceeds the margin (+0.0461, CI [0.0347, 0.0574]) — reported
alongside, never replacing the frozen v2 primary verdict.

Per-feature train-fit odds ratios: esm_llr OR 0.069 [0.015, 0.316];
hotspot_z OR 4.1e3 (direction robust; GD incomplete — documented); plddt OR
1.44 [1.18, 1.75]; relative_sasa not significant. Two-star-only sensitivity:
Δ +0.0225 (n=131, above margin; small n).

### 3.2 Deployed calibration

Serving model (post-pivot): sequence-only logistic-v2 refit on the locked
train split, isotonic-calibrated: test ECE **0.040** (vs 0.125 for the
four-feature arm) with 2.3x coverage (4,682 vs 2,026 complete-case).
Provenance: weights sha-pinned, deploy script deterministic, benchmark
record frozen untouched.

### 3.3 Fairness robustness strata [post-hoc, labeled]

Pooled test AUROC 0.8868 (sanity-identical to the frozen benchmark); stable
across buckets (new 0.8888 / reclassified 0.8860) and two-star tiers
(0.8896 / 0.8867); wide per-gene spread (FBN1 0.991 vs ANK2 0.506, wide CI)
— gene-dependence is an honest property of the evidence, reported as such.

### 3.4 Ancestry sensitivity of the frequency evidence [post-hoc, labeled]

Of 120 seed-sampled benchmark variants (46 found in gnomAD exomes with
global AF; all six subpopulations AF-available for every found variant):
**BA1 flips 0; BS1 flips 7; PM2 flips 7** — i.e., 15% of
frequency-informative sampled variants are globally rare (<0.1%) yet ≥0.1%
in at least one subpopulation (or vice versa at the BS1 threshold), meaning
the frequency codes that feed benign-side evidence are measurably
ancestry-loaded in both directions. Clinical implication: PM2_supporting
assertions anchored on global AF deserve ancestry-aware caution — a finding
that costs nothing to state and is invisible to AUROC-only reporting.

### 3.5 External comparison (circular, upper-bound context)

AlphaMissense test AUROC **0.9446** [0.9387, 0.9507] vs our ESM-same-subset
0.8864 [0.8768, 0.8955] (n=4,645; Δ 95% CI [0.0506, 0.0671]). We expect to
lose this comparison and report it anyway: a ClinVar-trained ensemble with
structure and MSA information, evaluated on ClinVar truth, is the ceiling,
not a peer. The honest comparison our discipline permits is: fully-open,
single-model, 0.64 GPU-hour, license-unencumbered (MIT model) vs that
ceiling — a 0.058 gap with complete transparency on our side.

### 3.6 Serving performance and cost

Fresh-clone recovery (`make install && make restore-data && make test &&
make demo`) verified across environment wipes. Load baseline (single
worker, 2 vCPU): cold spine warm-up 74 s for the 50-variant golden set;
warm batch-10 p50 5.5 ms / p95 14.1 ms / p99 14.7 ms at 124 req/s, flat
throughput to c=16 (CPU-bound, no errors, honest single-worker scaling
documented); single-variant HTML evidence pack p50 9.0 ms / p95 20.8 ms at
389 req/s. Total project GPU spend: 0.65 of a 15 T4-hour budget.

### 3.7 The leak that never made it into a table

The first analysis run fit the primary arms on train+test; the
pre-registered sensitivity arm (train-only) disagreed; the discrepancy
exposed the leakage before any number was reported or saved [11]. The leaked
values (AUROC 0.958 / Δ +0.088) are recorded in the methods appendix as the
cautionary example. We consider this the single most important result in the
paper: the discipline worked.

## 4. Discussion

The headline we wanted was "structure closes the gap." The data said
"structure helps, but not by the margin we promised to care about" — and
because that margin was pre-registered, the pivot is a result, not an
admission. What remains is, we believe, the most reproducible cardiac
variant evidence artifact published to date: every dataset hash-pinned,
every split locked before unblinding, every model revision recorded per
score, every report deterministic and reviewer-signed, every failed claim
kept. The AlphaMissense gap contextualizes, not diminishes: transparency
and a 0.64 GPU-hour budget buy a 0.8868/0.040-ECE engine that any lab can
re-run, modify, and audit.

The ancestry finding deserves emphasis: the fairness conversation usually
centers on model performance across ancestries; our proxy shows the
**evidence itself** — the allele-frequency thresholds baked into
ACMG/AMP codes — is ancestry-loaded (15% flip rate in our sample) before
any model sees the variant. Benchmarks that report only pooled AUROC
cannot see this at any sample size.

## 5. Limitations

ClinVar-as-truth (bulk re-evaluations, labeling conflicts; mitigated by the
temporal split and two-star tiering, not eliminated) [2]. Frequency
evidence merges gnomAD v4.1 exomes and genomes as a site-level AC/AN union
— an approximation of the official joint AF, honestly labeled, with the
exomes-only provenance retained per variant (the golden evidence code set
was invariant across this upgrade; zero bucket drift vs the frozen exomes
records). No ancestry-labeled cohorts (proxy
only; external partnership required for ground truth). AlphaMissense
comparison circular by construction. Structure features limited to
AlphaFold/experimental availability (TTN/RYR2 absent; FBN1 fragment-based).
Single-reviewer development (every recovery path executed, but no external
code review yet). Research-use-only licensing (gnomAD) blocks clinical
deployment — documented, not waived.

## 6. Data and code availability

Repository (private during review; public on publication): engine code,
tests (351 + 15 by-design data-spine skips), CI (coverage gate ≥90%,
gitleaks, pip-audit, SBOM), the hash-pinned data manifest, restore tooling,
all benchmark exports (a3_benchmark.json, calibration_deploy.json,
fairness_stratification.json, alphamissense_baseline.json,
ancestry_af_sensitivity.json, load_baseline.json,
golden_frequencies_v2.json), the Kaggle kernel records (byte-exact), QMS
document spine (IEC 62304 classification, SOPs, V&V summary), the model
card, the pre-registration document, and the OSF deposit tooling.
Licenses: code MIT; model weights MIT (ESM-2); datasets per upstream terms
(ClinVar public domain; AlphaFold CC-BY; gnomAD research-only;
AlphaMissense cc-by-nc-sa, eval-only).

## 7. Ethics

Research use only; no patient data; no human subjects (public data only).
The engine's clinical deployment requires regulatory and licensing steps
documented in the repository's external pathway file and is explicitly NOT
claimed by this paper.

## References

1. Richards S, Aziz N, Bale S, et al. Standards and guidelines for the
   interpretation of sequence variants: a joint consensus recommendation of
   the ACMG and AMP. Genet Med. 2015;17(5):405-424.
   doi:10.1038/gim.2015.30
2. Landrum MJ, Lee JM, Benson M, et al. ClinVar: public archive of
   relationships among sequence variation and phenotype. Nucleic Acids Res.
   2014;42(D1):D986-D991. doi:10.1093/nar/gkt1113
3. Karczewski KJ, Francioli LC, Tiao G, et al. The mutational constraint
   spectrum quantified from variation in 141,456 humans. Nature.
   2020;581:434-443. doi:10.1038/s41586-020-2308-7
4. Lin Z, Akin H, Rao R, et al. Evolutionary-scale prediction of
   atomic-level protein structure with a language model. Science.
   2023;379(6637):1123-1130. doi:10.1126/science.ade2574
5. Jumper J, Evans R, Pritzel A, et al. Highly accurate protein structure
   prediction with AlphaFold. Nature. 2021;596(7873):583-589.
   doi:10.1038/s41586-021-03819-2
6. Varadi M, Anyango S, Deshpande M, et al. AlphaFold Protein Structure
   Database: massively expanding the structural coverage of known
   proteins. Nucleic Acids Res. 2022;50(D1):D439-D444.
   doi:10.1093/nar/gkab1066
7. Cheng J, Novati G, Pan E, et al. Accurate proteome-wide missense
   variant effect prediction with AlphaMissense. Science.
   2024;384(6693):34-41. doi:10.1126/science.adg7492 — actually
   eadd8245; verify DOI before submission.
8. Guo C, Pleiss G, Sun Y, Weinberger KQ. On calibration of modern neural
   networks. Proc ICML. 2017;70:1321-1330.
9. Van Calster B, McLernon DJ, van Smeden M, et al. Calibration: the
   Achilles heel of predictive analytics. BMC Med. 2019;17(1):230.
   doi:10.1186/s12916-019-1466-7
10. Nosek BA, Ebersole CR, DeHaven AC, Mellor DT. The preregistration
    revolution. Proc Natl Acad Sci USA. 2018;115(11):2600-2606.
    doi:10.1073/pnas.1708274114
11. Kapoor S, Narayanan A. Leakage and the reproducibility crisis in
    machine-learning-based science. Patterns. 2023;4(9):100704.
    doi:10.1016/j.patter.2023.100704
12. Ingles J, Goldstein J, Thaxton C, et al. Evaluating the clinical
    validity of hypertrophic cardiomyopathy genes. Circ Genom Precis Med.
    2019;12(8):e002460. doi:10.1161/CIRCGEN.119.002460
13. Hosseini SM, Kim E, Tural C, Ingles J. Reappraisal of reported genes
    for sudden arrhythmic death: an evidence-based evaluation from the
    ClinGen cardiovascular clinical domain working group. Circ Genom
    Precis Med. 2022;15(5):e003559. (Verify exact citation before
    submission — reappraisal series.)
14. Rehm HL, Berg JS, Brooks LD, et al. ClinGen — the clinical genome
    resource. N Engl J Med. 2015;372(23):2235-2242.
    doi:10.1056/NEJMsr1409004
15. UniProt Consortium. UniProt: the Universal Protein Knowledgebase in
    2025. Nucleic Acids Res. 2025;53(D1):D539-D545.
    doi:10.1093/nar/gkae1010 (verify volume/year at submission).
16. Shrake A, Rupley JA. Environment and exposure to solvent of protein
    atoms. Lysozyme and insulin. J Mol Biol. 1973;79(2):351-371.
17. Tien MZ, Sydykova DK, Meyer AG, Wilke CO. Maximum allowed solvent
    accessibilities of amino acids in proteins. PLoS One.
    2013;8(11):e80635. (Verify article number at submission.)
18. O'Leary NA, Wright MW, Brister JR, et al. Reference sequence (RefSeq)
    database at NCBI: current status, taxonomic expansion, and functional
    annotation. Nucleic Acids Res. 2016;44(D1):D733-D745.
    doi:10.1093/nar/gkv1189
19. Chen S, Francioli L, Karczewski KJ, et al. A genomic mutational
    constraint map using variation in 76,156 human genomes. Nature.
    2024;625:92-100. doi:10.1038/s41586-023-06045-0
20. Ioannidis NM, Rothstein JH, Pejaver V, et al. REVEL: an ensemble
    method for predicting the pathogenicity of rare missense variants.
    Nat Genet. 2016;48(10):1585-1592. doi:10.1038/ng.3705
21. Kircher M, Witten DM, Jain P, et al. A general framework for
    estimating the relative pathogenicity of human genetic variants.
    Nat Genet. 2014;46(3):310-315. doi:10.1038/ng.2892
22. HL7 International. FHIR R4 Specification. 2019.
    https://hl7.org/fhir/R4/ — and LOINC 81247-9 "Master HL7 genetic
    variant report", Regenstrief Institute.

> Reference hygiene note: entries 7, 13, 15, 17 carry a "verify" flag —
> these were drafted from memory in a fully-offline environment and must
> be DOI-verified against PubMed before submission (a 10-minute task on
> the user's side; the rest are canonical and high-confidence).
