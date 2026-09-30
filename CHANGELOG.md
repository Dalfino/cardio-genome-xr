# Changelog

All notable changes are documented here. One entry per evidence gate or
milestone. Format loosely follows Keep a Changelog; versions follow semver
until v1.0.0, then paper/artifact releases.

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
