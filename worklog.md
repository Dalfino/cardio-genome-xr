# worklog.md — append-only, one entry per session

Format: Task ID · agent · what was done · decisions · artifacts.
Never edit past entries; append at the bottom.

---

## Entry 1 — 2026-09-29 · Task ID 0/A1-1 · Main agent (Super Z)

**What was done:**
- Phase 0 scaffold: repo tree, MIT LICENSE + NOTICE, README with honest
  limitations, STATE.md/CHANGELOG, Makefile, CI workflow, .gitignore/.env.example.
- Docs: architecture.md (services + data flow + kill criteria),
  LICENSE_AUDIT.md (live table from brief §8), compute_runbook.md,
  research/PAPER_A.md stub, regulatory/ scaffold (risk register, IEC 62304
  SDLCP skeleton, cybersecurity threat model).
- `packages/cgen-core` v0.1.0: config (env-driven), JSONL audit logger,
  bearer-token auth dependency (disabled when CGX_API_TOKEN unset), model
  registry (version+sha256 pinning), FHIR R4 builders, disk cache. Unit tests.
- Phase A1 kickoff: curated ICC gene panel v1 (82 genes, categories /
  inheritance / evidence-tier, manually curated; enrichment fields null until
  fetched) at `data/gene_panel/panel_v1.json`.
- `services/gene-panel` (8202): panel API (list/filter/gene/transcript lookup)
  merging curated panel + enrichment overlay. Tests.
- `services/variant-ingest` (8201): HGVS (c./g./m./p.) + VCF parsing,
  offline normalization, optional VariantValidator API cross-check (skipped
  when CGX_OFFLINE=1), transcript→gene resolution via panel MANE index.
  Tests incl. seed-variant consistency.
- Scripts: `fetch_mane_transcripts.py` (Ensembl REST, defensive MANE field
  detection, writes enrichment overlay), `download_uniprot.py`,
  `download_clinvar.py` (panel-gene filter + sha256 manifest),
  `download_afdb.py`, `download_gnomad.py` (documented strategy stub for A2),
  `build_golden_set.py`, `build_manifest.py`.
- Eval: 10 hand-entered seed variants (confidence-flagged) + CI-gated runner.
- Test suite: 30+ tests, offline-safe, green locally.

**Decisions:**
- Curated panel and script-fetched enrichment (MANE/UniProt/ClinGen) are kept
  in separate files (`panel_v1.json` + `panel_enrichment.json` overlay) for
  clean provenance — hand curation never mixed with fetched data.
- Seed HGVS strings are developer fixtures with confidence labels; correctness
  is enforced by pipeline validation (VariantValidator) and the ClinVar-based
  expansion script, not by trust in hand entry.
- variant-ingest reads the panel file directly (same repo) instead of calling
  gene-panel over HTTP in A1; service-to-service orchestration arrives with
  the `orchestrator` in Phase A4.
- Python 3.11+ / FastAPI / pytest / ruff. Dockerfiles use repo-root build
  context.

**Artifacts:** this repo; see `CHANGELOG.md` 0.1.0.

**Blockers/needs:** owner to create GitHub repo + push; license copyright line
("Dalfino") to confirm; Kaggle/HF accounts only needed from Phase A2.

---

## Entry 2 — 2026-09-29 · Task ID A1-2 · Main agent (Super Z)

**What was done (live data fetches + gate):**
- Fetched MANE v1.5 summary from NCBI RefSeq FTP (single deterministic file —
  replaces the per-gene Ensembl REST approach, which was erroring; the file
  is hashable + offline-rebuildable). Bug found+fixed: genes with BOTH a
  Select and a Plus Clinical row (LMNA, MYH11, TRDN) had the wrong row kept —
  now Select is preferred. Result: **81/82 panel genes with MANE Select**
  (TAZ genuinely absent from MANE → honest null).
- UniProt reviewed-human fetch: **82/82 accessions** into the enrichment overlay.
- ClinVar variant_summary snapshot downloaded (450 MB, sha256 recorded) and
  filtered to panel genes: **381,646 rows, 866 two-star**; time-split labels
  (train ≤2023 / test ≥2024) written into the filtered TSV. Bug found+fixed:
  LastEvaluated is "Jul 01, 2025" style, not ISO — year now regex-parsed.
  Column-name reality: RCVaccession / "RS# (dbSNP)"; HGVS derived from the
  Name column (no HGVS columns exist in variant_summary).
- AlphaFold DB index: 79/82 proteins (3 transient API failures; idempotent
  re-run will clear them).
- Golden set expanded: **golden50.json = 10 seeds + 40 ClinVar two-star**
  (Pathogenic/Likely pathogenic/Benign/Likely benign only, deterministic
  selection, source sha256 embedded).
- Live validation of hand-entered seeds (the pipeline doing its job): 9/10
  seed transcripts resolve to their expected genes via MANE; PKP2 seed is on
  legacy NM_004572.4 (MANE = NM_001005242.3) — flagged, remap queued for A2.
- Ruff lint + format clean repo-wide.

**Gate results:**
- `make test`: **46/46 passed** (offline).
- `scripts/run_eval.py --suite golden_ingest`: **50/50 parsed, 50/50
  deterministic, 49/50 gene checks pass, 0 FAIL → GATE PASS.**
- A1 evidence gate is **met** (see STATE.md).

**Decisions:**
- MANE summary file > per-gene API calls (determinism, provenance, no rate
  limits). Ensembl REST `expand=1` was returning 500s from this environment
  anyway; recorded in case it matters later.
- ClinVar time-split uses LastEvaluated year for now — recorded as a known
  coarse approximation; refine before A3 calibration (STATE.md caveat #1).
- Heavy downloads (variant_summary.txt.gz, filtered TSV) stay out of git
  (.gitignore) but ARE hashed in data/manifest.json — reproducibility via
  re-run + sha256 verification, not via committing blobs.

**Artifacts:** data/manifest.json (9 files hashed), panel_enrichment.json,
data/clinvar/*, data/afdb/afdb_index.json, eval/golden_sets/golden50.json,
eval/reports/golden_ingest.json.

**Blockers/needs:** owner GitHub push (only remaining P0/A1 item);
Kaggle account for Phase A2 ESM-2 passes.

