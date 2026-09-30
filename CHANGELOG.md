# Changelog

All notable changes are documented here. One entry per evidence gate or
milestone. Format loosely follows Keep a Changelog; versions follow semver
until v1.0.0, then paper/artifact releases.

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
