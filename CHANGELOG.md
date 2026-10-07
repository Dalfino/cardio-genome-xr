# Changelog

All notable changes are documented here. One entry per evidence gate or
milestone. Format loosely follows Keep a Changelog; versions follow semver
until v1.0.0, then paper/artifact releases.

## [0.7.0-soloboundary] — 2026-10-07 (remote-synced, CI GREEN @ 8603585)

> The solo engineering queue is exhausted to the user-involvement boundary.
> Commercial ~89% / clinical ~65% NO GO. Everything remaining is an operator
> action (OSF deposit, classic PAT, IEC signature, paper submission) or
> institutional (EXTERNAL_PATHWAY.md).

### Added
- **C21 — HL7 v2.5.1 ORU^R01 flat-file export (A6.2 green)**:
  `packages/cgen-core/cgen_core/hl7v2.py` — deterministic ORU^R01 builder
  (MSH/PID/OBR/OBX/NTE; HL7 escaping incl. \F\\S\\T\\R\\E\; NM values use
  uppercase-E notation per the v2.5.1 grammar; CR segment terminators, no
  MLLP framing — transport concern). LOINC 81247-9 is the only asserted
  code (terminology-honesty rule preserved); content-derived control IDs.
  New endpoint `POST /v1/report/hl7v2` (report-builder) + orchestrator
  E2E path (`hl7v2` block in every report, byte-deterministic, no
  wall-clock in the demo path). +21 tests (19 unit + 2 endpoint).
- **C22 — SQLite shared-store rate limiting (multi-worker correct)**:
  `SqliteFixedWindowLimiter` in `cgen_core/ratelimit.py` — WAL +
  BEGIN IMMEDIATE writer serialization, wall-clock (rows outlive
  processes; monotonic is per-process), opportunistic pruning, unpicklable
  guard. Config: `CGX_RATE_LIMIT_STORE=memory|sqlite` +
  `CGX_RATE_LIMIT_STORE_PATH` (default `.cgx/ratelimit.sqlite`). Proof
  test: 6 real processes hammering one file — global budget enforced
  exactly (40/60 hits allowed at limit 40). Multi-HOST Redis stays
  institutional. +8 tests.
- **C23 — gnomAD genomes+exomes merged AF (golden frequency source v2)**:
  `scripts/fetch_gnomad_genomes_frequencies.py` re-fetches exomes
  (crosschecking every record against frozen v1 — zero drift) and fetches
  genomes slices; combined AF = site-level AC/AN union (approximation of
  the official joint AF, labeled everywhere). Result: 37 found (21 both /
  16 exomes-only / 0 genomes-only) / 13 absent in both. TTR Val30Met
  0.000494→0.000888. `scripts/apply_merged_frequencies.py` surgically
  upgrades ONLY the frequency blocks of golden_features.json (ESM/structure
  untouched — regenerating in a data-light env would destroy real data);
  TSV rewritten with v2 schema (provenance columns); orchestrator cache
  loader v2-aware (v1 fallback). Evidence codes INVARIANT across the
  upgrade (no ACMG code flipped). Manifest entry `gnomad_v4_1_merged_slices`.
- **C14 package — OSF pre-registration (my side complete)**:
  `docs/research/PREREGISTRATION.md` (frozen sha256 518ce709…, retrospective
  label honest: lock evidence = git chain 87404a6→df91cea→e02cb08, NOT the
  deposit timestamp), `eval/exports/preregistration_frozen.json`,
  `docs/OSF_DEPOSIT_GUIDE.md` (5-min web UI or token), `scripts/osf_deposit.py`
  (stdlib-only; token from env only; --dry-run verified; idempotent project
  reuse; records URLs back into the frozen record). The deposit itself is
  the operator's 5-minute action.
- **C13 v0.2 — paper polish**: 22-entry reference list (4 memory-drafted
  entries carry explicit verify-flags), in-text citation markers, venue
  plan (bioRxiv preprint → npj Genomic Medicine; alternates PLoS ONE /
  F1000Research / Bioinformatics), `docs/research/COVER_LETTER.md`
  (primary + venue-specific notes), stale content refreshed (merged AF,
  HL7v2, shared-store RL, 351 tests).

### Fixed
- **C24 — remote sync + CI**: the previously-dead GitHub PAT came alive
  mid-session; 43 local commits pushed via subtree-split (444f256). First
  CI run RED (6 last-session files failed `ruff format --check`) — caught
  within minutes by monitoring the Actions API, fixed, re-pushed (8603585,
  fast-forward): CI + mesh-smoke GREEN. Stale `cgx-standalone` branch from
  a prior session was the cause of a silent no-op push — branch deleted,
  split re-run, verified by ls-remote. Lesson recorded: verify the pushed
  SHA equals the split head, not just that push exits 0.

### Tests
- 351 passed + 15 by-design data-spine skips (322 baseline + 21 HL7v2 +
  8 SQLite limiter); ruff check + format clean repo-wide.

## [0.6.0-sologreen] — 2026-10-07 (local; push pending PAT re-supply)

### Added
- **C9 load/perf baseline (A8.4 -> green)**: `scripts/load_baseline.py` —
  deadline-driven async harness (uvicorn server, token auth ON, limiter off
  for the harness), cold/warm separated, budget drift-guard test
  (tests/test_load_baseline.py). Export `eval/exports/load_baseline.json`:
  warm batch-10 p50 5.5 / p95 14.1 / p99 14.7 ms at 124 rps (c=1..16,
  0 errors); single-variant HTML pack p95 20.8 ms at 389 rps; cold warm-up
  74 s / 50 variants documented as a deploy-time step.
- **TWO perf defects found BY the baseline and fixed** (values identical,
  recomputation eliminated; 334 tests incl. golden parity green):
  whole-structure geometry (plddt_map + relative_sasa = Shrake-Rupley over
  every atom) was recomputed per request -> memoized per structure
  (warm p50 2952 ms -> 5.5 ms); experimental-fragment fallback re-parsed
  PDBs per request (FBN1 66 s tail, deterministic) -> bounded memo per
  (gene, acc, pos).
- **C20 incident scoping**: `scripts/incident_scope.py` — audit-log ->
  affected-variant/gene/service export + DRAFT S1 partner-notification
  packet (SOP_INCIDENT_RESPONSE cross-refs; auto-generated text never
  notifies). Orchestrator audit detail now carries the per-variant list
  (capped 500) + engine version. 9 tests incl. CLI end-to-end.
- **C11 AlphaMissense eval-only baseline (A1.6 feasible third -> done)**:
  1.2 GB GCS snapshot streamed + UniProt-keyed filter (2,013,354 canonical
  rows / 82/82 panel accessions; provenance meta with source+output
  sha256); joined to the frozen benchmark via (acc, pos, wt, mt):
  7,895/7,934 matched, 0 wt mismatches, 39 no-row. TEST (n=4,645):
  AM 0.9446 [0.9387, 0.9507] vs ESM-same-subset 0.8864 [0.8768, 0.8955];
  Delta 95% CI [0.0506, 0.0671]. CIRCULARITY caveat (AM is ClinVar-trained;
  our truth is ClinVar -> upper-bound context, not a peer) travels in the
  export. Fetch/restore chain in compute_runbook.
- **C10 ancestry half (A1.5 -> green with documented institutional
  remainder)**: `scripts/ancestry_af_sensitivity.py` — seeded stratified
  sample (n=120; seed 20260101), NCBI eutils SPDI coords (120/120),
  gnomAD v4.1 per-subpopulation AFs (resumable, checkpointed). Finding:
  among 46 AF-informative variants, BA1 flips 0, BS1 flips 7, PM2 flips 7
  -> 15% of frequency evidence is ancestry-sensitive at serving
  thresholds. Post-hoc labeled; proxy design stated in the artifact.
- **C13 paper draft v0.1**: `docs/research/CARDIOVARBENCH_DRAFT.md` — full
  manuscript (abstract, methods incl. locked splits + leak self-catch,
  results with C9/C10/C11 folded in, discussion, limitations, availability).
- **C18 PHI-flow half (A5.6 -> green)**:
  `docs/regulatory/PHI_FLOW_ANALYSIS.md` — deployment-context PHI
  inventory, flow map, store-by-store disposition, HIPAA 164.312
  technical-safeguards mapping, honest institutional gap list, and one
  queued hardening decision (audit variant-detail hashing mode).

### Fixed
- **golden50.json manifest pin regression**: commit 9267841 claimed a
  "spine re-pin" it never performed (manifest still pinned the v1.1 file);
  caught by the restore verifier during the 2026-10-07 DR drill; re-pinned
  to the committed v1.2.0 file. Restore now verifies 118/118 MATCH.

### Changed
- DR drill (A8.5 -> green): spine wiped by environment -> restore-data ->
  118/118 manifest MATCH -> 334 tests green. The recovery path is exercised,
  not assumed.
- Readiness scorecard: commercial **~82% -> ~86%**, clinical **~50% -> ~62%
  (still NO GO)**. Solo queue now exhausted to PAT/user boundaries:
  remaining reds are C14 (OSF, operator), C18 GHCR/docs-site (PAT), and
  institutional items (EXTERNAL_PATHWAY.md).

## [0.5.2-qms] — 2026-10-07 (local; push pending PAT re-supply)

### Added
- **A5.4/A5.5 security posture (C8)**: fail-closed auth —
  `CGX_AUTH_MODE=required` is the DEFAULT; a service booting without
  `CGX_API_TOKEN` refuses to start (verified live); every `/v1` route on
  all 9 services guarded (9 previously-open routes closed); honest `off`
  escape hatch for hermetic tests; healthz discloses the auth posture.
  Per-IP fixed-window rate limiting (`cgen_core/ratelimit`), default
  120/60, 429 + Retry-After + X-RateLimit headers, probes exempt.
  Mesh-auth smoke added to CI (401-without-token / 200-with-token).
  +20 dedicated tests (310 total).
- **QMS document spine (C15/C16/C17/C19)**: IEC 62304 §4.3 Class B
  classification decision record (RC1–RC7 controls, review triggers);
  SOP_INCIDENT_RESPONSE (S1–S4 ladder, playbooks, reporting table,
  executed tabletop drill, finding → C20); SOP_DATA_RETENTION (6-class
  inventory, PHI load-bearing rule); SOP_HITL_REVIEW (reviewer trumps
  engine, disagreement pattern triggers); CLINICIAN_QUICKSTART;
  VANDV_SUMMARY (verification V1–V10, validation L1–L6, SOUP, residual
  risks, requirements traceability).
- **Reviewer sign-off block on every evidence pack (A7.2)** with
  `DRAFT — NOT REVIEWED` watermark; determinism preserved; pinned by test.
- **C10 robustness strata (post-hoc, labeled)**:
  `eval/exports/fairness_stratification.json` — pooled test AUROC 0.8868
  (sanity == frozen benchmark); stable across buckets (0.8888 new /
  0.8860 reclassified) and two-star status (0.8896 / 0.8867); per-gene
  spread FBN1 0.991 vs ANK2 0.506 (wide CI) — gene-dependence honestly
  reported. Ancestry half remains queued (per-variant AF join needed).
- `docs/regulatory/EXTERNAL_PATHWAY.md`: every item requiring external
  involvement (FDA routes incl. LDT-vs-510(k) memo, CAP/CLIA, IVDR,
  SOC 2/pen test, BAA servers, licensing counsel, lab partner, HF study)
  with costs and repo-prepared artifacts per item.

### Changed
- Readiness scorecard: commercial **~73% → ~82%**, clinical **~40% →
  ~50% (still NO GO)** — every remaining red is institutional or mapped
  in EXTERNAL_PATHWAY.md; solo queue now C9/C11/C13/C14/C18/C20.

## [0.5.1-v2deploy] — 2026-10-06

### Fixed
- **Red main restored to green**: the orchestrator drift-guard suite skips
  without the gitignored data spine, so CI never exercised pipeline.py /
  main.py and coverage slid to 79% vs the 80% gate. Added hermetic
  mini-spine suites (orchestrator E2E + structure-mapper API): real
  sequences / real committed ESM+frequency rows, synthetic geometry;
  TPM1 structure-absent + PKP2 no-accession honest paths; fragment
  fallback with experimental-semantics guards.
- Coverage completion pass (esm dispatch contract, gnomAD GraphQL source
  mocked-socket parsing, LocalTsvSource null handling, VariantValidator
  branches). **Measured 93%; CI gate raised 80 -> 90.** 289 offline tests.
- Kaggle whole-cohort run records preserved in-repo (byte-exact pushed
  kernel + wrapper, kernel/dataset metadata, T4 pass log, GPU pilot
  notebook) — recovered from an automated workspace snapshot; frozen
  artifacts ruff-excluded, never reformatted.

### Changed
- **PKP2 SEED-009 remapped to MANE Select** (golden set v1.2.0):
  NM_001005242.3:c.2014-2A>G (legacy NM_004572.4:c.2146-2A>G; exon-start
  40-mer unique-hit alignment, isoform offset -132 nt; genomic truth
  unchanged). Features + evidence rebuilt atomically with the spine
  present — 304/304 tests incl. the parity drift-guard; code counts
  unchanged. ClinVar snapshot advanced upstream -> manifest re-pinned
  (384,046 panel rows; corpus-neutral for the golden 50).
- **Post-pivot serving deploy**: data/calibration/weights.json is now the
  esm-only `logistic-v2` (features ["esm_llr"]) — ECE 0.040 vs 0.125 and
  2.3x complete-case coverage vs the v1 four-feature schema. LogisticModel
  honors the weights document's declared feature order (v1 documents
  remain served-compatible). Labeled post_hoc=true with full provenance
  (scripts/deploy_calibration.py + eval/exports/calibration_deploy.json);
  the frozen a3_benchmark.json record is never mutated.
- scripts/remap_pkp2_seed009.py: offline MANE remap method (sequence
  alignment; Ensembl REST is egress-filtered from this environment).
- docs/DEPLOYMENT_READINESS.md rewritten as the master deployability
  checklist (Parts A clinical gates / B commercial dimensions / C solo
  execution queue, item-by-item verdicts).

## [0.5.0-a3bench] — 2026-10-05

### A3 milestone (the pre-registered benchmark ran; the discipline held)

- **Whole-cohort ESM-2 3B pass on Kaggle T4**: 7,934/7,934 variants scored,
  0 wt-mismatches, 0 errors, 0.642 T4-h (4% of budget). New pre-registered
  **centered-1022-or-full window protocol** (fixes silent RoPE extrapolation
  on 23 genes >1022 aa from the golden pass); HF revision pinned per record
  (476b6399).
- **A3 benchmark (scripts/a3_benchmark.py, plan locked pre-unblinding)**:
  sequence-only ESM LLR AUROC **0.8868** / AUPRC 0.9257 / ECE 0.040 on the
  pooled time-split test; structure-aware ΔAUROC **+0.0173**
  (bootstrap 95% CI [+0.0011, +0.0345]) — CI excludes zero but BELOW the
  pre-registered 0.02 margin -> **verdict PIVOT_CANDIDATE** (paper pivots to
  the open annotation + fairness benchmark flagship, per the locked rule).
  A train+test leakage bug in the first run was self-caught (sensitivity arm
  disagreed with the primary) before any number was reported; the leaked
  numbers are documented as a cautionary example in PAPER_A.md.
- **Calibration deployed**: data/calibration/weights.json (aggregator v1
  schema, train-only fit, complete-case) — the service now serves honest
  calibrated probabilities (ECE 0.125 documented); tests updated (hermetic
  unfitted case + fitted case + missing-feature case).
- **FHIR R4 end-to-end**: deterministic collection bundles per variant
  (Patient + Observation with ACMG/ESM/gnomAD/calibration components +
  DiagnosticReport LOINC 81247-9 + DocumentReference + Device + Provenance);
  report-builder, orchestrator and `make demo` all wired; 50 bundles in
  eval/reports/demo_fhir/. Honest text-only variant coding (terminology
  review queue documented), research-use markers on every resource.
- **CI hardened**: gitleaks full-history scan (subtree-split-safe), ruff
  format stragglers fixed.
- Data: cohort structure features (train-only LOU corpora; coverage 5,018
  structure / 3,398 hotspot of 7,934 — TTN/RYR2/FBN1 AFDB cutoff honestly
  excluded).
- 263 tests green (was 226), ruff clean, make demo byte-deterministic.

## [0.4.0-timesplit] — 2026-10-05 — Refined time-split LOCKED + restore hardening

### Added
- **Refined VCV-level time-split (Paper A blocker, LOCKED pre-benchmark)**
  — `cgen_core.time_split` + `scripts/fetch_vcv_dates.py`: the ClinVar VCV
  monthly XML release (ClinVarVCVRelease_2026-09.xml.gz, official NCBI md5
  verified) carries per-variation DateCreated/DateLastUpdated/
  MostRecentSubmission for all 4,560,253 archives; 188,692/191,650 panel
  VCVs matched (2,958 merged/deleted → honestly unresolved).
  - **v2 PRIMARY rule (locked)**: variant-level max(RCV LastEvaluated)
    ≤ 2023-12-31 → train. 75,439 train variants (230 two-star);
    test stratified by VCV DateCreated into 64,547 test_reclassified +
    47,835 test_new. Decision record in docs/research/PAPER_A.md.
  - **v1 strict record-touch rule** kept as sensitivity bound — spot-checks
    proved record churn without label change (MYH7 E403K: label 2016,
    record touched 2026), so v1's train collapse (10,347 rows / 0 two-star)
    measures strictness, not truth.
  - `eval/reports/time_split_refined.json` (deterministic from pinned
    sources); `data/clinvar/vcv_dates.tsv` manifest-pinned + restorable.
- **`scripts/parallel_fetch.py`** — parallel resumable range-downloader
  (6 streams ≈ 4× NCBI per-connection throughput; sparse-file os.pwrite to
  disjoint regions; ETag/Last-Modified rotation guard; per-region crash-safe
  sidecar; official-md5 + gzip-integrity verification). Fixed two real bugs
  found by its own tests/fixtures: a Lock deadlock at first flush and a
  truthiness completion bug that burned a 3GB run.
- **Quote-aware VariationArchive tag parser** — VariationName legally
  contains `>` (e.g. `c.1207G>A`); a naive `[^>]*` regex corrupts the parse
  (caught by fixture test before the 6GB run).

### Fixed
- **Environment-reset recovery (2026-10-05)**: the workspace re-provision
  wiped gitignored data (13 AFDB PDBs + ClinVar stack) → 6 orchestrator
  test failures (the drift-guard did its job). All restored, 51/51
  manifest-verified; `make restore-data` gained HTTP Range resume + ETag
  rotation guard + staged single-run rebuilds.
- **Deterministic ClinVar meta**: `retrieved` now derives from the gzip
  header's embedded mtime (snapshot build time) instead of wall clock —
  rebuilds from the same gz are now byte-stable (was: every rebuild
  diverged from the manifest pin).
- **Byte-deterministic demo artifacts**: wall-clock timing moved out of
  tracked outputs; `make demo && git diff --exit-code` is now a real gate.
- **Registry honesty**: ClinVar sha corrected to the actual pinned
  snapshot; gnomAD entry updated to the tabix_remote/GCS reality.

## [0.3.0-a4mesh] — 2026-10-01 — Phase A4 mesh shipped + honesty repairs

### Added
- **`orchestrator` service (8280)** — the ninth and final service: one-call
  end-to-end pipeline wiring all eight evidence services IN-PROCESS
  (offline-safe, no HTTP hops). `POST /v1/pipeline/run` (variant list →
  feature rows + ACMG codes + suggestions), `POST /v1/pipeline/report`
  (single-variant deterministic HTML evidence pack), `GET /v1/pipeline/plan`.
  Reuses the gate scripts as the single source of truth (no logic fork).
- **Golden-parity drift-guard test** — the orchestrator's codes/suggestions
  must match `golden_evidence.json` exactly on all 50 variants; a divergence
  between the serving path and the eval path is a kill-switch tier failure.
- **`scripts/demo_e2e.py` + `make demo`** — one command: golden 50 →
  evidence table + 50 deterministic HTML evidence packs + browsable index
  (`eval/reports/demo_evidence.html`); 50/50 parsed, 48 with ≥1 code, 112 s.
- **`scripts/restore_manifest_data.py` + `make restore-data`** — re-fetch
  gitignored-but-manifested data assets with sha256 verification; AFDB URLs
  resolved via the API (v4 file URLs are sunset), ClinVar panel TSV rebuilt
  from the source snapshot. The honest fresh-clone recovery path.
- **CI security scans** — gitleaks (full-history secret scan) and pip-audit
  (dependency CVE scan) jobs; report-builder + orchestrator added to the
  install/coverage matrix.
- **`docs/MODEL_CARD_ESM2.md`** — AI-governance record for the ESM-2 3B
  usage: identity, intended use, quantitative state, limitations, guardrails.
- **`docs/DEPLOYMENT_READINESS.md`** — quantified deployment scorecard
  (dimension scores, clinical green-light checklist, blind-spot register,
  honest competitive position). The answer to "are we commercial-standard".

### Fixed (honesty repairs — all found by actually running the claimed paths)
- **Makefile was silently broken** (spaces instead of TABs): every `make *`
  target failed; the documented fresh-clone recovery had never actually run.
  Recipes repaired; `make` verified working.
- **25 tests were silently uncollected**: report-builder and orchestrator
  test dirs were missing from `testpaths` (176 → **201 collected/passed**);
  a `tests/__init__.py` package-name collision removed.
- **GLA poisoned-structure file**: `data/afdb/GLA_Q9UHE5.pdb` held the WRONG
  PROTEIN (NAT8, 227 aa) under GLA's name; the manifest faithfully pinned the
  bad bytes. Detected via the parity test; re-fetched AF-P06280 (429 aa,
  Asn215 verified direct). New accession-verified structure loader SKIPS
  name/accession mismatches with a warning instead of loading them.
- **AFDB v4 sunset handled**: old file URLs 404; current release is v6-era.
  All 13 golden-gene structures re-fetched BYTE-IDENTICAL to the manifest.
- **Stale manifest entries** (ClinVar 2026-09-29 vs the 09-30 snapshot in
  use): panel TSV rebuilt (382,055 rows / 866 two-star — identical to the
  recorded state), manifest re-pinned.
- **Lint debt in report-builder** (E501s that would fail CI): fixed with
  byte-identical output preserved (implicit string concatenation).

### Changed
- STATE.md: version 0.3.0; A4 gate row added; caveats 6–9 (GLA event, AFDB
  v6, manifest re-pin, push-pending note); recovery now includes
  `make restore-data`.
- README quickstart: all 9 services + `make demo` + `make restore-data`.
- Model registry: AFDB entry corrected to v6-era content reality.

### Honest status
- 201/201 tests green offline (2:18), ruff clean, demo E2E green.
- **NOT pushed**: the GitHub PAT is not present in this environment
  (ephemeral-URL policy — it is never stored). Commits are local and ready;
  push procedure documented in docs/compute_runbook.md.
- Clinical deployment: **NO green light** (~30% readiness) — see
  docs/DEPLOYMENT_READINESS.md for the full verdict and unlock path.

## [0.2.0-a2real] — 2026-09-30 — Phase A2 REALIZED + A3 core shipped

### Added
- `cgen_core.tabix_remote` — pure-Python remote tabix/BGZF reader (stdlib
  only): parses .tbi indexes, walks BGZF blocks, serves region queries over
  HTTP range requests. 11 offline tests with a byte-level synthetic VCF+TBI
  fixture (builder + reader independently implemented). Enables WAF-proof,
  zero-dependency gnomAD v4.1 access from the public GCS/S3 buckets.
- `scripts/fetch_gnomad_frequencies.py` — golden-set frequency acquisition:
  ClinVar canonical SPDI coordinates via NCBI eutils (batched, cached),
  Ensembl VEP for seeds (strand-complemented), gnomAD v4.1 exome slices via
  the pure-Python reader. Output: frequency_panel.tsv (LocalTsvSource
  input) + eval/reports/golden_frequencies.json (tracked evidence:
  37 found / 13 absent / 0 unresolved, per-variant record sha256).
- `services/acmg-aggregator` (8207, Phase A3) — ACMG/AMP 2015 evidence
  codes with per-code rationale + provenance, conservative combination
  matrix (conflicts surfaced, never averaged), pure-Python calibration
  module (logistic + isotonic PAV + ECE; complete-case only; honest
  null until weights fitted). FastAPI + FHIR DiagnosticReport endpoint,
  27 tests.
- `scripts/build_evidence_table.py` — A3 partial gate artifact
  (golden_evidence.json): ACMG codes + suggestions for the golden set with
  panel-inheritance join (BS1 inheritance-aware).
- First REAL ESM-2 passes on Kaggle T4 (facebook/esm2_t36_3B): 40 real
  masked-marginal LLR scores across 37 positions in 2 passes, 36 GPU-seconds
  total (0.010 T4-h vs <15 budget). Import path preserves stub/real
  separation; registry pins the exact model.
- Feature table now carries REAL data end-to-end: 40 real ESM scores
  (0 stubs), 37 gnomAD AFs, 42 structure/hotspot features.
- CI hardening: coverage gate >= 80% repo-wide + CycloneDX SBOM artifact on
  the 3.12 leg.

### Changed
- `scripts/download_clinvar.py` now retains GRCh38 coordinate columns
  (Chromosome/PositionVCF/Reference/Alternate VCF).
- Feature-table builder prefers real (Kaggle) ESM scores; stub fallback
  always labeled; frequency column consumes the gnomAD report when present.
- CI installs and covers the acmg-aggregator service.

### Fixed
- Golden seed set v1.1.0: five seeds repaired after a VEP/ClinVar
  verification pass (TTR off-by-one c.424G>A; LMNA mislabeled nonsense →
  p.Arg453Trp; SCN5A alternate numbering → c.3575G>A p.Arg1192Gln with
  honest contested/BLB label; KCNH2 retired transcript .3 → MANE .4;
  FBN1 nonexistent p.Cys1196Tyr → expert-panel p.Cys1989Phe). PKP2 legacy
  transcript resolves via VEP (chr12:32802558, splice_acceptor) — caveat
  closed.
- gnomAD acquisition strategy executed (was documented-not-executed);
  AFDB 404 mystery resolved: FBN1/TTN/RYR2 exceed the AlphaFold DB
  ~2,700 aa cutoff — documented as a systematic boundary, not transient.

### Gates
- A2 realized: 50/50 parsed, 46 missense resolved, 40 REAL ESM scores,
  37 frequencies, 42 structure features — 0 fabricated values.
- A3 partial: evidence table 40/50 variants with >=1 ACMG code;
  calibration weights honestly pending the whole-panel pass.

## [0.1.0-dev] — 2026-09-29 — Phase 0 complete, Phase A1 started

### Added
- Phase 0 scaffold: repo layout, LICENSE (MIT), NOTICE, README (honest
  limitations), STATE/worklog/CHANGELOG protocol, Makefile, GitHub Actions CI
  (install + offline test matrix).
- `packages/cgen-core` 0.1.0 — config, audit JSONL logger, optional bearer
  auth, model registry, FHIR R4 builders, disk cache.
- `data/gene_panel/panel_v1.json` — curated ICC panel, 82 genes.
- `services/gene-panel` (8202) and `services/variant-ingest` (8201) with
  Dockerfiles and tests.
- Data scripts: MANE resolver, UniProt/ClinVar/AlphaFold downloaders,
  manifest hasher, golden-set builder.
- `eval/golden_sets/seed_variants.json` (10 seeds) + offline-safe eval runner.
- Docs: architecture + kill criteria, live LICENSE_AUDIT, compute runbook,
  Paper A stub, regulatory scaffold (risk register / IEC 62304 / threat model).

### Gates
- P0 fresh-clone bootstrap: **green** (CI + local `make test`).
- A1 golden-set gate: pending (seed set parses; expansion to 50 after
  ClinVar download).

## [0.1.0-a1] — 2026-09-29 — Phase A1 evidence gate MET

### Added
- Live data spine, all hashed in `data/manifest.json`:
  - MANE v1.5 summary (81/82 panel genes with MANE Select; TAZ null).
  - UniProt reviewed-human accessions (82/82).
  - ClinVar snapshot filtered to panel genes: 381,646 rows / 866 two-star,
    with train(≤2023)/test(≥2024) time-split labels (coarse; refine pre-A3).
  - AlphaFold DB index (79/82; idempotent re-run).
- `eval/golden_sets/golden50.json` — 10 seeds + 40 ClinVar two-star,
  deterministic selection, provenance embedded.
- Eval harness `scripts/run_eval.py` (CI gate; `beats_sota` honesty field
  reserved per project doctrine).

### Fixed
- MANE row preference: Select wins over Plus Clinical for genes with both
  (LMNA, MYH11, TRDN).
- ClinVar LastEvaluated parsing ("Jul 01, 2025" style) and column names
  (RCVaccession, RS# (dbSNP)); HGVS extracted from Name.
- HGVS grammar: intronic (`2146-2A>G`) and 3'UTR (`*99A>G`) positions.

### Gates
- **A1 golden ingest: PASS — 50/50 parsed, 50/50 deterministic, 49/50
  gene checks (1 by-design unresolved), 0 FAIL.**
- 46/46 unit tests; ruff lint + format clean.

## [0.1.0-a2] — 2026-09-29 — Phase A2 evidence gate MET

### Added
- `services/esm-scorer` (8203): ESM-2 masked-marginal LLR; backend interface
  (`stub` offline / `hf:<model>` real via transformers); per-variant
  content-addressed score cache; 16 tests.
- `services/structure-mapper` (8204): AFDB PDB parsing; per-residue pLDDT;
  Shrake-Rupley relative SASA (KD-tree, Tien maxima); 3D hotspot score
  (Gaussian KDE pathogenic-vs-benign, LEAVE-ONE-OUT); ClinVar corpus
  extraction; 18 tests.
- `services/splice-scorer` (8205): deterministic coordinate rules (canonical
  donor/acceptor, splice region ±3–8, deep-intron cutoff); SpliceAI interface
  ships un-fabricated; 19 tests.
- `services/frequency-annotator` (8206): swappable FrequencySource (null /
  local TSV / gnomAD API); Whiffin-style max-credible-AF per inheritance;
  BA1/BS1/PM2_supporting with coverage honesty; ancestry breakdown always
  surfaced; 15 tests.
- `scripts/build_feature_table.py` — the A2 gate artifact
  (`eval/reports/golden_features.json`), CI-enforced offline.
- `scripts/export_sequences.py`, `scripts/kaggle/esm2_pass.py` (dry-run
  budget planner + real GPU runner), `scripts/import_esm_scores.py`
  (cache merge + registry revision pin).
- `data/model_registry.json` — version pins for ESM-2, AFDB, ClinVar, gnomAD,
  SpliceAI before first use.
- cgen-core Settings: cache/afdb/clinvar/gnomad dirs + model registry path.
- Makefile targets (`features`, `export-seq`, `esm-plan`, four `up-*`) and
  CI steps (new service installs + feature-table gate).

### Fixed
- Missense classifier rejects `p.Arg332Ter`-style tokens (Ter passed the
  3-letter regex; now AA-code-validated).
- Hotspot score is leave-one-out (a variant never contributes its own label
  to its own feature — leakage guard).
- AFDB downloader: `--genes` filter + index merge (accumulate, never clobber).

### Gates
- **A2 feature table: PASS — 50/50 parsed + splice-classified; 45 missense
  resolved; 41/50 structure features + hotspots; 40 stub-labeled ESM scores;
  5 FBN1 structure-unavailable (AFDB 404); 1 honest numbering mismatch (GLA
  mature numbering).**
- **ESM budget plan: 11 proteins / 37 positions ≈ 0.92 T4-h — inside the
  <15 T4-h project budget** (dry-run evidence, `make esm-plan`).
- 114/114 unit tests; ruff lint + format clean.
- Repo pushed to GitHub (private): Dalfino/cardio-genome-xr.

### Known gaps (recorded, not hidden)
- FBN1 AFDB structure: API + files endpoints 404 (verified 2026-09-29);
  5 golden variants run structure-less until re-fetch succeeds.
- gnomAD API: 403 from the dev sandbox (WAF/datacenter egress); client
  shipped, live verification pending from a residential/Kaggle network.
- GLA golden seed uses mature-protein numbering vs UniProt (classic Fabry
  pitfall) — needs an isoform-numbering map at A3.
- Real ESM-2 scores pending the first Kaggle pass (tooling complete).
