# STATE.md — project anchor (update every session)

> Protocol: git is the source of truth; commit and push everything except
> secrets. New sessions read this file → last 2 `worklog.md` entries →
> `CHANGELOG.md` before working.

| Field | Value |
|---|---|
| Version | 0.2.0-a2real (Phase A2 REALIZED + A3 core shipped) |
| Date | 2026-09-30 |
| Phase | 0 ✅ · A1 ✅ · A2 ✅ (real data) · A3 core ✅ (rules+evidence table) · A3 calibration ⏳ · A4 next |
| Track focus | Track A — CardioVar |
| Remote | github.com/Dalfino/cardio-genome-xr (private) — pushed, CI live |
| Blockers | none technical — whole-panel ESM pass (≈15 T4-h budget, 0.010 spent) unlocks calibration |
| Next actions | 1) Whole-panel ESM pass on Kaggle (82 proteins, every ClinVar-missense position — ~15 T4-h) · 2) `scripts/fit_calibration.py` + weights file + ECE report (A3 gate) · 3) Time-split refinement (first-submitted dates; see caveat 1) · 4) A4: report-builder (8208) + orchestrator (8280) + demo |
| Recovery | Fresh clone → `make install && make test && make features && make evidence` (offline-safe) must be green before anything else |

## Evidence gates status

| Gate | Status |
|---|---|
| P0: fresh-clone bootstrap green | ✅ 152/152 tests, ruff clean, CI live (matrix 3.11/3.12, coverage ≥80%, SBOM artifact) |
| A1: golden 50-variant set ingests + normalizes reproducibly | ✅ 50/50 parse deterministic; 49/50 gene checks (PKP2 legacy transcript, by design); 0 FAIL — seed set v1.1.0 verified |
| A2: feature table complete for golden set | ✅ **REAL DATA**: 46 missense resolved; 40 real ESM-2 3B LLRs (0 stubs); 42 structure+hotspot; 37 gnomAD AFs; 50 splice classes; 0 fabricated |
| A3-partial: evidence table | ✅ golden_evidence.json: 40/50 with ≥1 ACMG code (PS3_supporting 25, PM2_supporting 13, PP3 8, BS1 1); conflicts surfaced; all suggestions honest VUS pending calibration |
| A3-full: benchmark + calibration | ⏳ needs whole-panel ESM pass → fit_calibration → AUROC/ΔAUROC vs sequence-only baselines + ancestry stratification (KILL-CRITERIA CHECKPOINT) |

## Data spine status (all hashed in data/manifest.json)

- MANE v1.5 summary: 81/82 panel genes with MANE Select (TAZ null by design).
- UniProt reviewed human: 82/82 accessions resolved (FBN1 = P35555, verified).
- ClinVar variant_summary snapshot 2026-09-30 (sha256 a6a58df4…): 382,055
  panel rows / 866 two-star; **now with GRCh38 coordinate columns**.
- gnomAD v4.1 exomes (GCS public bucket): pure-Python tabix reader
  (`cgen_core.tabix_remote`) — golden set 37 found / 13 absent / 0
  unresolved; .tbi hashes in manifest; strand-agnostic REF/ALT matching.
- AlphaFold DB: 82 genes indexed; 81 PDB files; **TTN/RYR2/FBN1 confirmed
  beyond the AFDB ~2,700 aa cutoff** (systematic boundary, not transient —
  verified live 2026-09-30). ESMAtlas/ESMFold = documented A4 alternative
  for FBN1.
- ESM-2 3B (facebook/esm2_t36_3B): 40 real scores from 2 Kaggle T4 passes
  (36 GPU-seconds total). Budget spent: 0.010 / 15 T4-h.
- Model registry: ESM-2 3B (pinned, revision from the pass), AFDB v4,
  ClinVar snapshot, gnomAD v4.1-exomes, SpliceAI deferred.

## Known caveats (do not lose these)

1. **Time-split rule is coarse**: ClinVar `LastEvaluated` year (train ≤2023:
   157k / test ≥2024: 225k rows). Bulk re-evaluations skew recent rows into
   "test". Refine via first-submission dates (eutils per-VCV for the
   calibration set) or ClinVar XML release-history reconstruction BEFORE the
   A3 benchmark — record the decision in docs/research/PAPER_A.md.
2. PKP2 SEED-009 sits on legacy transcript NM_004572.4 — genomic truth
   pinned (chr12:32802558 A/G, splice_acceptor, VEP-verified); MANE c.
   remap queued for A4 (transcript-map task, not blocking).
3. Calibration weights deliberately NOT fitted yet — needs whole-panel ESM
   features on the ClinVar train split (no fake probabilities anywhere).
4. Exome-only AF: gnomAD v4.1 exomes AN ≈ 1.46M; official gnomAD AF merges
   genomes — documented in every frequency artifact.
5. AFDB length cutoff: FBN1/TTN/RYR2 have no AlphaFold structure
   (5 golden rows structure-unavailable, honestly labeled).

## Kill criteria (signed — from brief §12)

- End of Phase A3: if structure-aware features do not improve discrimination
  over sequence-only baselines by the pre-registered margin (ΔAUROC < 0.02 or
  non-significant OR on the 2024+ time-split) → pivot to (a) open cardiac
  variant annotation + fairness benchmark paper, or (b) annotation engine alone.
- Track B: after 3 FNO iterations held-out gradient error > 10% → scope to
  QOI regression or park Track B.
- Any phase: compute spend > 2× budget without shippable artifact → stop,
  post-mortem here, re-plan.
