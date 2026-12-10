# CardioGenome XR

[![CI](https://github.com/Dalfino/cardio-genome-xr/actions/workflows/ci.yml/badge.svg)](https://github.com/Dalfino/cardio-genome-xr/actions/workflows/ci.yml)

**Precision cardiology platform: structure-aware genomic variant evidence
(Track A — "CardioVar") + hemodynamic digital twins (Track B — "CardioFlow Twin").**

Status: **v0.7.0 — 9 services shipped, CI green** (evidence gates in
[`CHANGELOG.md`](CHANGELOG.md), session state in [`STATE.md`](STATE.md),
paper-path blockers in `STATE.md` § next-actions).

Research-use disclaimer: v1 outputs are advisory to credentialed clinicians
and curation teams; **not for clinical decision-making**. Human experts sign
off. No patient data — public open databases only.

## What this is

- **Track A — CardioVar:** an open-source, structure-aware, ACMG-transparent
  variant evidence engine for inherited cardiac conditions (ICCs). Protein
  language models (ESM-2) + precomputed 3D structures (AlphaFold DB) +
  population frequency (gnomAD) + curation knowledge (ClinVar/ClinGen) → an
  **auditable, calibrated evidence pack** per variant. Never an autonomous
  pathogenicity call.
- **Track B — CardioFlow Twin:** FNO surrogates over SimVascular CFD for
  near-real-time transvalvular hemodynamic screening (planned, Phase 18+).


## Reported results (development records)

Measured on the locked, leakage-safe time-split (train ≤ 2023 ClinVar releases,
test 2024+); reported from the development records and the CI-gated pipeline in
this repo — re-run via `make features` / `make eval-golden` and the Kaggle runbook
(`docs/compute_runbook.md`):

- ESM-2 (3B) as variant-pathogenicity feature backbone on the **7,934-variant** ClinVar
  time-split: test **AUROC 0.8868** (AUPRC 0.9257, ECE 0.040, n = 4,682), pre-registered
  analysis plan, 1,000-sample bootstrap CIs.
- 0.642 GPU-hours for the full-cohort scoring run on a Kaggle T4.
- Fairness stratification across 19 genes; AlphaMissense reported as the external baseline.
- Test suite: 153 test functions (hundreds of collected cases incl. parametrization) across
  `services/` + `packages/`, CI-green at v0.7.0 — per-release counts in `CHANGELOG.md`.

## Quickstart (all 9 services shipped)

```bash
python3 -m venv .venv && source .venv/bin/activate
make install          # installs cgen-core + all service requirements
make test             # full test suite (offline-safe, 201 tests)
make restore-data     # re-fetch gitignored data assets (afdb/clinvar; hash-verified vs manifest)
make demo             # ONE COMMAND: golden 50 -> evidence + HTML report packs (eval/reports/)
make up-panel         # gene-panel           → http://localhost:8202
make up-ingest        # variant-ingest        → http://localhost:8201
make up-esm           # esm-scorer (stub)     → http://localhost:8203
make up-structure     # structure-mapper      → http://localhost:8204
make up-splice        # splice-scorer         → http://localhost:8205
make up-freq          # frequency-annotator   → http://localhost:8206
make up-acmg          # acmg-aggregator       → http://localhost:8207
make up-report        # report-builder        → http://localhost:8208
make up-orchestrator  # orchestrator (E2E)    → http://localhost:8280

# Pipeline gate (offline-safe):
make features         # golden-set feature table → eval/reports/golden_features.json
make eval-golden      # golden-set parse/normalize gate

# ESM-2 real pass (Kaggle T4 — see docs/compute_runbook.md):
make export-seq       # panel_sequences.fasta for the notebook
make esm-plan         # budget dry-run (0.92 T4-h for the golden set)
```

Example:

```bash
curl -s localhost:8202/v1/panel/genes/MYH7 | jq .
curl -s -XPOST localhost:8201/v1/ingest/hgvs \
     -H 'content-type: application/json' \
     -d '{"hgvs": "NM_000257.4:c.1208G>A"}' | jq .
```

## Repository map

| Path | Purpose |
|---|---|
| `services/` | Track A microservices: variant-ingest 8201, gene-panel 8202, esm-scorer 8203, structure-mapper 8204, splice-scorer 8205, frequency-annotator 8206 (acmg-aggregator 8207 + report-builder 8208 + orchestrator 8280 land A3/A4) |
| `packages/cgen-core/` | Shared package: config, audit log, auth, model registry, FHIR builders, cache |
| `data/` | Curated panel + downloaded open datasets; every file hashed in `data/manifest.json` |
| `scripts/` | Downloaders, MANE resolver, manifest builder, golden-set builder |
| `eval/` | Golden sets + eval harness + CI gates |
| `docs/` | Architecture (with kill criteria), LICENSE_AUDIT (live), research plan, regulatory scaffold |

## Honest limitations (mandatory section — keep current)

1. **Advisory-only.** Outputs are evidence packs for experts; no autonomous
   classification; no diagnostic claims.
2. **Not validated clinically.** No patient data, no prospective evaluation
   in v1.
3. **Calibration is retrospective** — fitted on ClinVar two-star variants with
   a time-split (train ≤ 2023 releases, test 2024+). Euro-centric training
   data means ancestry-stratified performance is reported, not assumed fair.
4. **The gene panel v1 is manually curated** — ClinGen gene-disease validity
   ratings and MANE transcripts are fetched by script and marked `null` until
   fetched; `tier` is a curation-confidence label, not a clinical assertion.
5. **Seed variants in `eval/golden_sets/` are hand-entered** and verified
   against Ensembl VEP + ClinVar canonical records (seed set v1.1.0 repaired
   2026-09-30 — five fixes, provenance in the seed file); they remain
   developer fixtures, not a curated clinical reference set.
6. **No AlphaFold structure for FBN1/TTN/RYR2** — these exceed the AlphaFold
   DB ~2,700 aa cutoff (verified live, not transient). Their variants get
   `structure_available: false`, never fabricated features.
7. **Allele frequencies are exome-only** (gnomAD v4.1 exomes, AN ≈ 1.46M);
   the official gnomAD AF merges genomes — never compared apples-to-oranges.
8. **Calibration probabilities are absent until fitted** — the calibration
   module ships unfitted on purpose; no fake confidence numbers.
9. Track B surrogate errors are **screening-grade** (target ≤ 10% on
   transvalvular gradient vs CFD), never final-planning-grade.

## Conventions

- `STATE.md` is the session anchor; `worklog.md` is the append-only session
  log; `CHANGELOG.md` is the milestone ledger.
- Compute doctrine: free-tier fleet only (Kaggle/Codespaces/HF/Modal), jobs
  chunked + resumable, never start what can't finish in one session window.
  See `docs/compute_runbook.md`.
- Standalone doctrine: this repo relates to no other project (brief §13).

## License

MIT — see `LICENSE`. Upstream attributions in `NOTICE.md`; license verdicts in
`docs/LICENSE_AUDIT.md`.
