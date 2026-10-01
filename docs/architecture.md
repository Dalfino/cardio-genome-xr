# Architecture — CardioGenome XR (Track A: CardioVar)

> Status: Phase A2 gate MET. Track B (CardioFlow Twin) architecture lands with Phase B0.

## Service topology (ports 8201+)

| Service | Port | Phase | Function |
|---|---|---|---|
| `variant-ingest` | 8201 | A1 ✅ | Accept HGVS (preferred) or VCF; parse + normalize; transcript→gene resolution; optional VariantValidator cross-check. |
| `gene-panel` | 8202 | A1 ✅ | ICC panel registry v1 (82 genes): categories, inheritance, evidence tier; enrichment overlay (MANE, UniProt, ClinGen). |
| `esm-scorer` | 8203 | A2 ✅ | ESM-2 zero-shot variant effect (masked-marginal LLR); backend interface: `hf:<model>` real / `stub` offline (labeled, never benchmarked); per-variant score cache; Kaggle pass tooling + import. |
| `structure-mapper` | 8204 | A2 ✅ | AlphaFold DB structures → per-residue pLDDT, relative SASA (Shrake-Rupley), 3D hotspot score (Gaussian KDE, pathogenic-vs-benign, LEAVE-ONE-OUT); Pfam domains + functional-site distance land with the UniProt feature fetch (A3 prep). |
| `splice-scorer` | 8205 | A2 ✅ | Deterministic coordinate rules (canonical donor/acceptor, splice region ±3–8, deep-intron cutoff); SpliceAI backend interface ships, weights integrate later — no delta fabricated. |
| `frequency-annotator` | 8206 | A2 ✅ | Swappable `FrequencySource` (null / local TSV / gnomAD API); inheritance-aware max-credible-AF (Whiffin-style); BA1/BS1/PM2_supporting with coverage honesty; ancestry breakdown always surfaced. |
| `acmg-aggregator` | 8207 | **A3 SHIPPED (core)** | Rules engine → ACMG/AMP codes; calibrated confidence (logistic on ClinVar, isotonic, ECE reported); advisory suggestion only. Calibration weights honestly pending the whole-panel ESM pass. |
| `report-builder` | 8208 | **A4 SHIPPED** | Deterministic HTML evidence pack + FHIR R4 DiagnosticReport (presentedForm embed); byte-identical output; report hashes audit-logged. |
| `orchestrator` | 8280 | **A4 SHIPPED** | One-call end-to-end pipeline: `POST /v1/pipeline/run` (variant list → feature rows + ACMG codes), `POST /v1/pipeline/report` (single-variant evidence pack); in-process wiring of all eight services (offline-safe); live gnomAD via coords when online; golden-parity drift-guard test pins it to the gate scripts. |

All services: FastAPI, healthz/readyz, OpenAPI, bearer auth via `cgen-core`
(disabled when `CGX_API_TOKEN` unset), audit JSONL per request, Dockerfile
(repo-root build context). One-command demo: `make demo` (golden 50 →
evidence + 50 HTML packs in `eval/reports/`).

## Data flow (Phase A2 shipped; later phases dashed)

```
HGVS / VCF input
   └─> variant-ingest (parse, normalize, transcript→gene via panel MANE index)
         └─> esm-scorer (LLR; stub offline / real via Kaggle import) ─┐
             splice-scorer (coordinate rules; always computable) ─┤
             frequency-annotator (source-swappable; offline→honest null) ─┼─> acmg-aggregator (8207, SHIPPED) ─> (A4) report-builder
             structure-mapper (AFDB features + leave-one-out hotspot) ┘         (A3 calibration pending whole-panel pass)
```

Pipeline driver (offline, deterministic): `scripts/build_feature_table.py` →
`eval/reports/golden_features.json` (the A2 gate artifact; CI-enforced), then
`scripts/build_evidence_table.py` → `eval/reports/golden_evidence.json`
(A3-partial gate artifact). gnomAD acquisition runs offline of CI via
`scripts/fetch_gnomad_frequencies.py` (public GCS buckets through
`cgen_core.tabix_remote`, a pure-Python remote tabix reader — no htslib,
no API keys, WAF-proof; .tbi and slice hashes pinned in the manifest).

## Honesty architecture (binding)

- Stub ESM scores are ALWAYS labeled `is_stub: true`; the feature-table gate
  fails if a stub score loses its label; benchmarks never consume them.
- Structure features are `null` + `structure_available: false` when a PDB is
  absent (FBN1 currently 404s on AFDB — documented, not fabricated).
- The 3D hotspot score is leave-one-out: a variant never counts its own
  ClinVar label inside its own feature (leakage guard).
- Frequency evidence asserts PM2 only with data; absence of data is never
  treated as absence of the variant (coverage honesty).
- Position/residue numbering mismatches (e.g. GLA mature numbering vs
  UniProt) are recorded as explicit mismatch rows, never silently scored.
- Stub ESM scores never generate ACMG evidence; real (Kaggle-pass) scores
  are preferred and labeled `source: kaggle-t4-pass`; the two never mix.
- Calibration probabilities are null until weights are fitted on the
  ClinVar train split — no fabricated confidence, ever.
- Conflicting ACMG evidence is surfaced in the verdict, never averaged
  into a single suggestion.
- Exome-only allele frequencies are labeled as such (AN ≈ 1.46M; the
  official gnomAD AF merges genomes).
- FBN1/TTN/RYR2 exceed the AlphaFold DB ~2,700 aa cutoff — structure
  features honestly null (ESMAtlas alternative documented for A4).

## Data spine

- `data/gene_panel/panel_v1.json` — curated, human-authored (82 genes).
  Fields: symbol, name, categories, inheritance, evidence tier, notes.
- `data/gene_panel/panel_enrichment.json` — script-fetched overlay
  (MANE transcript, Ensembl gene ID, UniProt accession, ClinGen validity).
  Never hand-edited. Built by `scripts/fetch_mane_transcripts.py` +
  `scripts/download_uniprot.py`.
- `data/clinvar/` — ClinVar variant_summary filtered to panel genes +
  retrieval date + sha256 in `data/manifest.json` (time-split recorded:
  train ≤ 2023 releases, test 2024+).
- `data/afdb/` — AlphaFold DB per-protein predictions (pLDDT-filtered indices
  + PDB files for fetched genes; FBN1 absent: AFDB 404 as of 2026-09-29).
- `data/model_registry.json` — version pins for every external model/asset
  BEFORE first use (ESM-2 primary/fallback, AFDB, ClinVar, gnomAD, SpliceAI).
- `data/cache/` — content-addressed caches (ESM scores, structure SASA,
  frequency lookups); regenerated, never committed.

**Provenance rule:** every file under `data/` is either curated (hand-authored,
tracked in git) or downloaded (regenerated by script, hashed in
`data/manifest.json`). Nothing in between.

## Kill criteria (binding — signed at Phase 0)

1. **End of Phase A3:** if the structure-aware feature set does not improve
   discrimination over sequence-only baselines by the pre-registered margin
   (ΔAUROC < 0.02, or non-significant OR on the 2024+ time-split) → pivot:
   (a) open cardiac variant annotation + ancestry-fairness benchmark paper,
   (b) annotation engine alone. Pivot, don't die.
2. **Track B:** after 3 FNO iterations, held-out gradient error > 10% →
   scope to QOI regression only, or park Track B and bank Track A.
3. **Any phase:** compute spend > 2× the fleet budget without a shippable
   artifact → stop, post-mortem in STATE.md, re-plan.

## Security posture (v1)

- No patient data; no PHI anywhere in the pipeline (de-ID-first).
- Optional bearer token on all services; JWT arrives when a real consumer
  does (Phase A4). Audit log records who/what/when for every request.
- Services bind localhost by default in dev; remote exposure only via the
  orchestrator + edge layer in a later phase. See
  `docs/regulatory/CYBERSECURITY_THREAT_MODEL.md`.
