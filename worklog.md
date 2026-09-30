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


---

## Entry 3 — 2026-09-29 · Task ID A2-1 · Main agent (Super Z)

**What was done:**
- GitHub repo created + pushed: `Dalfino/cardio-genome-xr` (private; token
  held outside the repo, ephemeral push URL, never in git config).
- Phase A2 built end-to-end, four new services (all with Dockerfiles,
  healthz/readyz, auth dependency, audit logging, ≥8 tests each):
  - `esm-scorer` (8203): backend interface (stub / hf:<model>), masked-marginal
    LLR, per-variant DiskCache, leakage guard (is_stub label enforced).
  - `structure-mapper` (8204): AFDB PDB parser, pLDDT map, Shrake-Rupley SASA
    (KD-tree + Tien maxima), 3D hotspot score (Gaussian KDE, LEAVE-ONE-OUT),
    ClinVar corpus extraction (conflicting rows dropped, stricter class wins).
  - `splice-scorer` (8205): deterministic coordinate rules; canonical donor/
    acceptor, splice region ±3–8, deep-intron cutoff; SpliceAI deferred,
    nothing fabricated.
  - `frequency-annotator` (8206): FrequencySource protocol (null/local/gnomad),
    Whiffin-style max-credible-AF, BA1/BS1/PM2_supporting + coverage honesty,
    ancestry breakdown always surfaced.
- Data spine (re-fetched, byte-identical sha256 vs A1): ClinVar 450MB via
  resumable curl (python urlopen died on long transfers); AFDB PDB files for
  14 golden genes (13 ok; FBN1 404s on AFDB — real gap, documented).
- `scripts/build_feature_table.py` — A2 gate artifact: 50/50 parsed +
  splice-classified, 45 missense, 41 structure+hotspot, 40 stub-labeled ESM,
  5 structure-unavailable (FBN1), 1 honest mismatch (GLA mature numbering).
- ESM-2 Kaggle tooling: `export_sequences.py`, `kaggle/esm2_pass.py`
  (dry-run budget planner + GPU runner), `import_esm_scores.py`.
- Model registry (`data/model_registry.json`) pins ESM-2/AFDB/ClinVar/gnomAD/
  SpliceAI before first use. cgen-core Settings extended (data dirs, registry).
- Docs: architecture (A2 shipped + honesty-architecture section), LICENSE_AUDIT
  live, compute_runbook (Kaggle procedure + spend), README, STATE, CHANGELOG.
- CI: installs all six services' requirements + feature-table gate step.

**Gates:** A2 **PASS** (feature table, above); 114/114 tests; ruff clean;
ESM budget plan 0.92 T4-h (<15 budget); fresh-clone simulation of the
feature gate passes honestly (all-null structure coverage).

**Decisions:**
- Stub/real score coexistence via backend-in-cache-key; import never
  overwrites stub entries — no silent benchmark contamination possible.
- Hotspot score is leave-one-out by design (leakage guard found in testing).
- ClinVar-based hotspot corpora (not gnomAD-benign yet): benign missense
  from ClinVar LB/B rows stand in for v0; gnomAD benign mapping lands with
  the frequency data acquisition (documented gap, not hidden).
- gnomAD API 403 from this sandbox (WAF/datacenter egress) — client shipped,
  live verification deferred to a residential/Kaggle network; GCS bucket
  option documented in scripts/download_gnomad.py.

**Artifacts:** 4 services + tests (68 new tests), model_registry.json,
golden_features.json, panel_sequences.fasta, manifest (22 files hashed).

**Blockers/needs:** none technical. Next: Kaggle ESM-2 real pass; A3
kickoff (time-split refine FIRST); FBN1 AFDB re-fetch; gnomAD live verify.

---

## Entry 4 — 2026-09-30 · Task ID A2R-1 · Main agent (Super Z)

**What was done (Phase A2 realized + A3 core shipped):**

1. **Credentials + infrastructure**: verified GitHub PAT (Dalfino), HF token,
   Kaggle (aminurhakim, GPU kernels available). Cloned remote as canonical
   (it was ahead: A2 services from the lost-context session). Local A1 copy
   kept as backup.

2. **Pure-Python gnomAD access (the infrastructure win)**: gnomAD browser
   API is WAF-blocked from datacenter egress; the public GCS/S3 buckets are
   not. Built `cgen_core.tabix_remote` — a stdlib-only remote tabix reader
   (.tbi parsing, UCSC binning, BGZF block walking, virtual offsets,
   range-request batching, POS-sorted early stop). 11 offline tests with an
   independently-implemented byte-level VCF+TBI builder fixture. Bugs found
   and fixed by tests: BC-subfield byte order, absolute-vs-relative buffer
   offsets, carry-across-batch line assembly, impossible-voff in the
   fixture itself. Live verification: MYH7 R403Q chr14:23429278 C>T =
   rs121913624, AC=1, AF=6.84e-07 — textbook-correct, 2.4 s, one range
   request.

3. **Golden-set verification pass (found 5 seed errors)**: Ensembl VEP +
   ClinVar eutils esummary cross-check of every golden variant surfaced:
   TTR off-by-one (c.425→c.424G>A), LMNA mislabeled nonsense (c.991C>T is
   p.Arg331Trp-conflicting; replaced with p.Arg453Trp VCV14478), SCN5A
   alternate numbering (R1193Q → c.3575G>A p.Arg1192Gln, ClinVar BLB —
   kept as the contested-anchor with honest label), KCNH2 retired
   transcript (.3 → MANE .4), FBN1 nonexistent p.Cys1196Tyr (codon 1196 =
   Val; replaced with expert-panel p.Cys1989Phe VCV638559). Seed set
   v1.1.0 with full repair provenance. PKP2 legacy transcript
   VEP-resolved (chr12:32802558, splice_acceptor) — caveat closed.

4. **gnomAD frequency acquisition (was documented-not-executed)**:
   `scripts/fetch_gnomad_frequencies.py` — ClinVar canonical SPDI via
   eutils (batched+cached) for CV rows, VEP (strand-complemented) for
   seeds, gnomAD v4.1 exome slices via tabix_remote with strand-agnostic
   REF/ALT matching. Result: 37 found / 13 absent / 0 unresolved.
   Standouts: LMNA R453W absent; SCN5A R1192Q AF=0.285% (contested
   founder); MYH7 ultra-rare (6.84e-07); TTR V142I 4.9e-04.

5. **Real ESM-2 passes on Kaggle T4**: kernel push retries (v1 dataset
   race; v2 pre-2025 mount path; v3 correct /kaggle/input/datasets/<owner>/
   <slug>/ layout). Two passes, 40 real esm2_t36_3B masked-marginal LLR
   scores, 36 GPU-seconds total (0.010 T4-h vs <15 budget). Import
   preserves stub/real separation; registry pinned.

6. **AFDB truth**: TTN/RYR2/FBN1 404s are NOT transient — they exceed the
   AlphaFold DB ~2,700 aa cutoff (systematic boundary, verified live).
   81/82 PDB files fetched. Overlay accession FBN1=P35555 verified correct
   (my P35505 memory was FAH — the A2 session was right).

7. **acmg-aggregator (8207, A3 core)**: ACMG 2015 evidence codes with
   per-code rationale + provenance; conservative combination matrix
   (conflicts surfaced — PS1+PS4 vs BA1 case tested); pure-Python
   calibration module (logistic + isotonic PAV + ECE, complete-case only,
   honest-null-until-fitted). FastAPI + FHIR DiagnosticReport. 27 tests.
   Evidence table artifact: 40/50 variants with ≥1 code.

8. **Quality**: 152/152 tests (was 114), ruff clean, format clean; CI now
   installs+covers acmg-aggregator, coverage gate ≥80% (measured 86%),
   CycloneDX SBOM artifact. ClinVar TSV gains GRCh38 coordinate columns.
   Feature-table builder prefers real ESM scores + consumes the gnomAD
   report; inheritance join makes BS1 inheritance-aware.

**Gates:** A2 realized with REAL data (0 fabricated values); A3-partial
evidence table PASS; A3 calibration honestly pending.

**Decisions:**
- gnomAD via public buckets + pure-Python tabix (zero deps, WAF-proof,
  runs identically in CI/Kaggle/fresh clones) over the blocked GraphQL API.
- CV-* coordinates from ClinVar canonical SPDI (eutils) — no HGVS
  re-mapping for ClinVar-derived rows.
- Calibration weights NOT fitted until the whole-panel pass — no fake
  probabilities, ever.

**Artifacts:** tabix_remote.py + 11 tests; fetch_gnomad_frequencies.py;
golden_frequencies.json; acmg-aggregator (4 modules + 27 tests);
build_evidence_table.py + golden_evidence.json; esm2_scores_v2.jsonl;
seed_variants v1.1.0; frequency_panel.tsv; 81 AFDB PDBs; STATE/CHANGELOG/
Makefile/CI updates.

**Blockers/needs:** none technical. Next: whole-panel ESM pass (~15 T4-h)
→ fit_calibration.py → time-split refine → A4 report-builder+orchestrator.
