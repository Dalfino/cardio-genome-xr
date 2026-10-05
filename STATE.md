# STATE.md — project anchor (update every session)

> Protocol: git is the source of truth; commit and push everything except
> secrets. New sessions read this file → last 2 `worklog.md` entries →
> `CHANGELOG.md` before working.

| Field | Value |
|---|---|
| Version | 0.4.0-timesplit (refined VCV-level time-split LOCKED pre-benchmark) |
| Date | 2026-10-05 |
| Phase | 0 ✅ · A1 ✅ · A2 ✅ (real data) · A3 core ✅ · **time-split refined ✅ (v2 locked)** · A3 calibration ⏳ · A4 mesh ✅ (orchestrator 8280 + demo) |
| Track focus | Track A — CardioVar |
| Remote | github.com/Dalfino/cardio-genome-xr (private) — **push pending: PAT not present in this environment; commits ready locally** |
| Blockers | none technical — whole-panel ESM pass (≈15 T4-h, 0.010 spent) unlocks calibration; push needs the user to re-supply the GitHub PAT (ephemeral-URL policy, never stored) |
| Next actions | 1) Push (needs PAT) · 2) Whole-panel ESM pass on Kaggle (chunked; split artifact ready) · 3) `scripts/fit_calibration.py` + ECE report (A3 gate; harness next) · 4) FHIR end-to-end demo wiring |
| Recovery | Fresh clone → `make install && make restore-data && make test && make demo` (offline-safe) must be green before anything else |

## Evidence gates status

| Gate | Status |
|---|---|
| P0: fresh-clone bootstrap green | ✅ **201/201 tests** (was 176 — report-builder + orchestrator tests were silently uncollected; fixed), ruff clean, Makefile recipes repaired (spaces→tabs — `make *` was silently broken), CI now + gitleaks + pip-audit |
| A1: golden 50-variant set ingests + normalizes reproducibly | ✅ 50/50 parse deterministic; seed set v1.1.0 verified |
| A2: feature table complete for golden set | ✅ REAL DATA: 46 missense resolved; **41 real ESM-2 3B LLRs** (0 stubs); 43 structure+hotspot (GLA restored, 0 mismatches); 37 gnomAD AFs; 0 fabricated |
| A3-partial: evidence table | ✅ golden_evidence.json: 48/50 with ≥1 ACMG code (PM1 40, PS3_supporting 25, PM2_supporting 13, PP3 8, BS1 1, PVS1_supporting 1); rebuilt + orchestrator-parity-locked (drift-guard test) |
| A3-full: benchmark + calibration | ⏳ time-split REFINED+LOCKED (2026-10-05): v2 primary = variant-level max(RCV LastEvaluated) ≤ 2023-12-31 → train (75,439 variants / 230 two-star); test stratified test_reclassified 64,547 vs test_new 47,835; v1 record-touch rule kept as sensitivity bound. Whole-panel ESM pass → fit_calibration → AUROC/ΔAUROC (KILL-CRITERIA CHECKPOINT) |
| **A4: mesh + demo** | ✅ orchestrator (8280) one-call E2E over all 8 services; `make demo` → 50/50 parsed, 48 with codes, 50 deterministic HTML packs in 112 s; golden-parity test pins serving path == eval path |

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

1. **Time-split rule: LOCKED (was coarse)**. Refined via the ClinVar VCV
   monthly XML release (ClinVarVCVRelease_2026-09.xml.gz, official md5
   5da42f3b…, sha 4c763a12…, deleted post-parse — re-fetch documented).
   Decision record in docs/research/PAPER_A.md (locked BEFORE benchmark
   unblinding): v2 label-date rule primary (75,439 train / 64,547
   test_reclassified / 47,835 test_new / 3,829 unresolved), v1 record-touch
   rule as strict sensitivity bound. Any post-unblinding change must be
   labeled post-hoc in the paper.
2. PKP2 SEED-009 sits on legacy transcript NM_004572.4 — genomic truth
   pinned (chr12:32802558 A/G, splice_acceptor, VEP-verified); MANE c.
   remap queued for A4 (transcript-map task, not blocking).
3. Calibration weights deliberately NOT fitted yet — needs whole-panel ESM
   features on the ClinVar train split (no fake probabilities anywhere).
4. Exome-only AF: gnomAD v4.1 exomes AN ≈ 1.46M; official gnomAD AF merges
   genomes — documented in every frequency artifact. **Clinical-use
   licensing of gnomAD data is a deployment blocker** (research-only terms);
   see docs/DEPLOYMENT_READINESS.md.
5. AFDB length cutoff: FBN1/TTN/RYR2 have no AlphaFold structure
   (FBN1 covered by experimental PDB fragments; 4 golden rows
   structure-unavailable, honestly labeled). ESMAtlas/ESMFold = documented
   alternative for TTN/RYR2.
6. **GLA poisoned-file event (2026-10-01, closed)**: data/afdb/GLA_Q9UHE5.pdb
   held the WRONG PROTEIN (NAT8, 227 aa) under GLA's name and the manifest
   faithfully pinned it. Detected via orchestrator parity test; fixed by
   re-fetching AF-P06280 (429 aa, Asn215 verified direct) + new
   accession-verified structure loader (silently-mismatched files are now
   SKIPPED with a warning, never loaded). Manifest re-pinned.
7. **AFDB v4 sunset**: the old `/files/AF-*-model_v4.pdb` URLs 404; current
   release is v6 (Aug 2025). The restore path resolves URLs via the API
   (browser UA required — the API 403s the plain python UA from datacenter
   egress). All 13 golden-gene files re-fetched BYTE-IDENTICAL to the
   manifest (the v4-pinned hashes were already v6-era content).
8. ClinVar snapshot advances daily: the 2026-09-29 manifest entries were
   stale vs the 2026-09-30 snapshot actually used (STATE's recorded hash
   a6a58df4…). Manifest re-pinned 2026-10-01 after rebuilding the panel TSV
   (382,055 rows / 866 two-star — identical to the recorded state).
9. Remote push pending: the GitHub PAT is intentionally not stored
   (ephemeral push URLs only). All commits are local and ready; the push
   command is documented in docs/compute_runbook.md.

## Kill criteria (signed — from brief §12)

- End of Phase A3: if structure-aware features do not improve discrimination
  over sequence-only baselines by the pre-registered margin (ΔAUROC < 0.02 or
  non-significant OR on the 2024+ time-split) → pivot to (a) open cardiac
  variant annotation + fairness benchmark paper, or (b) annotation engine alone.
- Track B: after 3 FNO iterations held-out gradient error > 10% → scope to
  QOI regression or park Track B.
- Any phase: compute spend > 2× budget without shippable artifact → stop,
  post-mortem here, re-plan.
