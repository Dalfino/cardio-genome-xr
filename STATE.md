# STATE.md — project anchor (update every session)

> Protocol: git is the source of truth; commit and push everything except
> secrets. New sessions read this file → last 2 `worklog.md` entries →
> `CHANGELOG.md` before working.

| Field | Value |
|---|---|
| Version | 0.7.0-soloboundary (C21/C22/C23/C24/C13v0.2/C14-package DONE: HL7v2 ORU^R01 export; SQLite shared-store rate limiting with 6-process budget proof; gnomAD genomes+exomes merged AF zero-drift + evidence-code invariant; remote re-synced + CI GREEN; paper v0.2 + cover letter; OSF prereg package frozen+tooled; 351 tests; commercial ~89% / clinical ~65% NO GO — **solo queue exhausted to the user boundary**) |
| Date | 2026-10-07 |
| Phase | 0 ✅ · A1 ✅ · A2 ✅ · A3 core ✅ · time-split v2 ✅ LOCKED · **A3 FULL ✅ (PIVOT_CANDIDATE honored; calibration deployed)** · A4 mesh ✅ + FHIR E2E + HL7v2 E2E · **solo engineering queue EXHAUSTED (C1–C24 all green or operator/institutional-boundary)** |
| Track focus | Track A — CardioVar (+ CardioVarBench paper v0.2) |
| Remote | github.com/Dalfino/cardio-genome-xr (private) — **PAT REVIVED + SYNCED: main @ 8603585 CI GREEN (43 commits pushed 2026-10-07 after PAT came alive; first push 444f256 had CI-red ruff-format — caught + fixed same day)**. GHCR images still need a classic PAT (write:packages). |
| Blockers | none integrity. gnomAD clinical licensing = the standing deployment blocker (research-only terms). Everything else remaining = operator actions + EXTERNAL_PATHWAY.md (institutional). |
| Next actions | 1) **USER: OSF deposit** (account acquired — 5 min: `docs/OSF_DEPOSIT_GUIDE.md` web UI or `scripts/osf_deposit.py` with token) → record DOI → paper DOI-verify refs 7/13/15/17 → submit bioRxiv → npj Genomic Medicine · 2) **USER: classic PAT** (write:packages) → GHCR images + docs site · 3) **USER: sign IEC 62304 record** (one line) · 4) everything else = EXTERNAL_PATHWAY.md (institutional) — **the solo queue is exhausted; nothing engineering-side remains** |
| Recovery | Fresh clone → `make install && make restore-data && make test && make demo` (offline-safe) must be green before anything else |

## Evidence gates status

| Gate | Status |
|---|---|
| P0: fresh-clone bootstrap green | ✅ **334/334 tests** offline suite (310 + 15 data-spine skips by design when the spine is absent; spine-restored runs all green) + 3 new artifacts drift-guarded (load baseline, incident scope, manifest pin), ruff clean, **CI GREEN on remote (a0e82d4): coverage gate ≥90 (93% measured) + gitleaks + pip-audit**. Hermetic mini-spine suites keep the orchestrator + structure-mapper serving paths exercised in data-light CI. **DR drill 2026-10-07: spine wiped → restore 118/118 manifest MATCH → 334 tests green.** |
| A1: golden 50-variant set ingests + normalizes reproducibly | ✅ 50/50 parse deterministic; seed set v1.2.0 (PKP2 remapped to MANE Select; rebuilt + parity-verified 304/304) |
| A2: feature table complete for golden set | ✅ REAL DATA: 46 missense resolved; **41 real ESM-2 3B LLRs** (0 stubs); 43 structure+hotspot (GLA restored, 0 mismatches); 37 gnomAD AFs; 0 fabricated |
| A3-partial: evidence table | ✅ golden_evidence.json: 48/50 with ≥1 ACMG code (PM1 40, PS3_supporting 25, PM2_supporting 13, PP3 8, BS1 1, PVS1_supporting 1); rebuilt + orchestrator-parity-locked (drift-guard test) |
| A3-full: benchmark + calibration | ✅ UNBLINDED 2026-10-05: windowed ESM pass 7,934/7,934 (0.642 T4-h, rev 476b6399); seq-only AUROC 0.8868 / ECE 0.040; struct ΔAUROC +0.0173 CI [0.0011,0.0345] — BELOW 0.02 margin -> PIVOT_CANDIDATE per locked criteria; leakage bug self-caught before any number was reported; weights deployed (train-only, complete-case). See eval/exports/a3_benchmark.json + PAPER_A.md RESULTS. (Historical: time-split REFINED+LOCKED (2026-10-05): v2 primary = variant-level max(RCV LastEvaluated) ≤ 2023-12-31 → train (75,439 variants / 230 two-star); test stratified test_reclassified 64,547 vs test_new 47,835; v1 record-touch rule kept as sensitivity bound. DONE — see above |
| **A4: mesh + demo** | ✅ orchestrator (8280) one-call E2E over all 8 services; `make demo` → 50/50 parsed, 48 with codes, 50 deterministic HTML packs in 112 s; golden-parity test pins serving path == eval path |

## Data spine status (all hashed in data/manifest.json)

- MANE v1.5 summary: 81/82 panel genes with MANE Select (TAZ null by design).
- UniProt reviewed human: 82/82 accessions resolved (FBN1 = P35555, verified).
- ClinVar variant_summary snapshot 2026-09-30 (sha256 a6a58df4…): 382,055
  panel rows / 866 two-star; **now with GRCh38 coordinate columns**.
- gnomAD v4.1 exomes+genomes (GCS public buckets): pure-Python tabix reader
  (`cgen_core.tabix_remote`) — golden set merged report v2: 37 found
  (21 in both callsets / 16 exomes-only / 0 genomes-only) / 13 absent in
  both / 0 unresolved; combined AF = site-level AC/AN union (approximation
  of the official joint AF, labeled); exomes records byte-identical to the
  frozen v1 evidence (zero bucket drift); evidence code set invariant
  across the upgrade; .tbi hashes in manifest.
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
2. PKP2 SEED-009 REMAPPED to MANE Select (2026-10-06, golden set v1.2.0):
   NM_001005242.3:c.2014-2A>G (was legacy NM_004572.4:c.2146-2A>G; isoform
   2b->2a offset -132 nt; scripts/remap_pkp2_seed009.py, exon-start 40-mer
   unique-hit alignment; genomic truth unchanged chr12:32802558 A/G,
   splice_acceptor). Rebuilt atomically with the spine present: 304/304
   tests incl. the parity drift-guard; evidence counts unchanged
   (PVS1_supporting still fires for SEED-009).
3. Calibration: v1 four-feature weights were fitted at unblinding
   (2026-10-05); post-pivot the SERVING model is the esm-only logistic-v2
   (2026-10-06, post_hoc=true, ECE 0.040, 2.3x coverage). History:
   eval/exports/calibration_deploy.json; deployer:
   scripts/deploy_calibration.py (deterministic, never mutates the frozen
   a3_benchmark.json record).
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
10. **Fairness stratification (2026-10-07) is POST-HOC, labeled**: robustness
   strata only (bucket / two-star / gene); score orientation derived from
   TRAIN only (-llr; damaging missense -> negative LLR); pooled test
   AUROC 0.8868 sanity-matches the frozen benchmark. Ancestry stratification
   NOT done — needs per-variant gnomAD AF join + external cohorts. Under the
   v1 record-touch sensitivity rule the structure increment EXCEEDS the
   margin (+0.046 CI [0.035, 0.057]) — reported alongside, never replacing
   the frozen v2 primary verdict (PIVOT_CANDIDATE stands).
11. Auth flip (2026-10-07): production defaults are fail-closed
   (CGX_AUTH_MODE=required + CGX_RATE_LIMIT=120/60). The hermetic test
   suite opts out via root conftest env defaults and exercises both
   mechanisms in dedicated unit tests — the opt-out is the documented
   escape hatch, not a backdoor. Rate limiting is in-process (single-worker
   correct; multi-replica needs a shared store — deployment item).
12. Perf memoizations (2026-10-07, C9 finding): the orchestrator now
   memoizes whole-structure geometry (plddt_map + relative_sasa per
   structure object) and the experimental-fragment fallback (per
   gene/acc/position, 64-entry bounded LRU). Values are IDENTICAL — only
   recomputation is eliminated (verified: 334 tests incl. golden parity
   drift-guards). Without these, warm batch-10 latency was ~3 s with a 66 s
   FBN1-fragment tail; with them, p95 14.1 ms.
13. golden50.json manifest pin regression (fixed 2026-10-07): commit
   9267841 (PKP2 remap, golden v1.2.0) claimed a "spine re-pin" but never
   updated the manifest's golden50.json entry — caught by the restore
   verifier during the DR drill; re-pinned to the committed file (sha
   405517f0bb52, 21,648 bytes). Lesson: commit messages are not evidence;
   the verifier is.
14. AlphaMissense data (2026-10-07): eval-only (cc-by-nc-sa), joined via
   (UniProt acc, pos, wt, mt) — 7,895/7,934 matched, 0 wt mismatches. The
   comparison is CIRCULAR (AM trains on ClinVar-derived labels) and is
   labeled as an upper-bound context in every artifact citing it. Restore
   chain in compute_runbook (1.2 GB source cached, never committed).
15. Merged AF upgrade (2026-10-07, golden frequency source v2): combined
   AF = (AC_ex+AC_gn)/(AN_ex+AN_gn) — a site-level union APPROXIMATING the
   official gnomAD joint AF, never claimed to be the official number.
   TTR Val30Met moved 0.000494 → 0.000888 (+80%, genomes carriers); 12
   both-found variants shifted >5%; no ACMG code flipped (13 PM2 variants
   absent in BOTH callsets). v1 report kept frozen; feature table
   frequency blocks surgically upgraded (ESM/structure untouched);
   orchestrator cache loader v2-aware (v1 fallback).

## Kill criteria (signed — from brief §12)

- End of Phase A3: if structure-aware features do not improve discrimination
  over sequence-only baselines by the pre-registered margin (ΔAUROC < 0.02 or
  non-significant OR on the 2024+ time-split) → pivot to (a) open cardiac
  variant annotation + fairness benchmark paper, or (b) annotation engine alone.
- Track B: after 3 FNO iterations held-out gradient error > 10% → scope to
  QOI regression or park Track B.
- Any phase: compute spend > 2× budget without shippable artifact → stop,
  post-mortem here, re-plan.
