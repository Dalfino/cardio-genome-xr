# CardioGenome XR

**Precision cardiology platform: structure-aware genomic variant evidence
(Track A — "CardioVar") + hemodynamic digital twins (Track B — "CardioFlow Twin").**

Status: **Phase 0–A1 in progress** (scaffold + data spine). Track B starts only
after Track A v0 ships. See `STATE.md` for the current phase and blockers.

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

## Quickstart (Phase A1 services)

```bash
python3 -m venv .venv && source .venv/bin/activate
make install          # installs cgen-core + service requirements
make test             # full test suite (offline-safe)
make up-panel         # gene-panel service      → http://localhost:8202
make up-ingest        # variant-ingest service  → http://localhost:8201

# Data spine (optional now, required from A2):
make fetch-mane       # resolve MANE Select transcripts for the panel (Ensembl)
make download-uniprot # UniProt accessions + function summaries
make download-clinvar # ClinVar panel-gene variant summary + hashed manifest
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
| `services/` | Track A microservices (variant-ingest 8201, gene-panel 8202, more from Phase A2) |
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
5. **Seed variants in `eval/golden_sets/` are hand-entered** and validated
   through the pipeline (VariantValidator cross-check where online); they are
   developer fixtures, not a curated clinical reference set.
6. Track B surrogate errors are **screening-grade** (target ≤ 10% on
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
