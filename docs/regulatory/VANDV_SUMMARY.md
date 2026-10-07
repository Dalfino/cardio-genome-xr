# V&V Summary — Verification & Validation Compilation (v1.0)

> Status: compiled 2026-10-07 (C19, readiness A3.1). This document exists so
> a lab director, auditor, or regulator can see ALL verification and
> validation evidence in one place, each line pointing at a verifiable
> artifact in this repository. Nothing here is asserted without a pointer.
> Frozen records are never regenerated; this summary is a view over them.

## 1. System identity under test

CardioVar / CardioGenome XR v0.5.1-v2deploy — 9-service mesh (8 evidence
services + orchestrator), calibrated esm-only logistic-v2 serving model,
81-gene ICC panel backbone (MANE-pinned), advisory/research use only.

## 2. Verification (built right) — unit / integration / system

| # | Verification activity | Result | Evidence |
|---|---|---|---|
| V1 | Unit + integration test suite (offline, hermetic mini-spine for data-light CI) | **309 passed / 15 data-spine skips by design** (289 baseline + 20 auth/ratelimit, 2026-10-07) | CI logs; `make test` |
| V2 | Coverage gate | ≥ 90% enforced, **93% measured** | `.github/workflows/ci.yml` |
| V3 | Lint + format | ruff check + format clean (117 files) | CI "Lint" step |
| V4 | Static security | gitleaks full-history scan green; pip-audit green (with pip self-upgrade fix) | CI steps |
| V5 | Serving security (new 2026-10-07) | Auth fail-closed verified (boot refuses without token); 401/200 paths; rate-limit 429 + Retry-After; probe exemption | `test_auth.py`, `test_ratelimit.py`, mesh-smoke auth step |
| V6 | Container/system mesh | 9/9 services healthy in compose stack; E2E pipeline through orchestrator container; auth smoke 401-without-token | `mesh-smoke.yml` GREEN |
| V7 | Reproducibility / recovery | Fresh-clone bootstrap (`make install && make restore-data && make test && make demo`) green after repeated environment wipes | runbook; worklog records |
| V8 | Determinism | Golden-set 50/50 byte-identical re-parse; demo packs deterministic (sha256-stable) | A1 eval gate; demo parity tests |
| V9 | Golden-set plumbing gate | 50/50 parse deterministic; 48/50 with ≥1 ACMG code; 41 real ESM scores; 0 fabricated | `eval/exports/`, A2 gate |
| V10 | Data spine integrity | sha256 manifest over every data file; drift-guard tests pin spine; poisoned-file detection (GLA event) fixed + accession-verified loader | `data/manifest.json`; parity tests; caveat #6 |

## 3. Validation (built the right thing) — analytical/clinical evidence

| # | Validation activity | Result | Evidence |
|---|---|---|---|
| L1 | Discrimination, held-out 2024+ | AUROC **0.8868** (windowed ESM, n=7,934) | `eval/exports/a3_benchmark.json` (frozen) |
| L2 | Structure-aware increment | ΔAUROC **+0.0173** CI [0.0011, 0.0345] — below the pre-registered 0.02 margin → **pivot honored** | same; decision record in PAPER_A.md |
| L3 | Calibration | serving model ECE **0.040** (v1: 0.125); train-only complete-case fit | `eval/exports/calibration_deploy.json` |
| L4 | Time-split integrity | VCV LastEvaluated ≤2023-12-31 train / 2024+ test, LOCKED pre-unblinding; leakage self-caught pre-publication | PAPER_A.md decision record |
| L5 | Golden parity serving==eval | drift-guard test pins the serving path to the eval path | orchestrator parity tests |
| L6 | Pre-registration discipline | public kill criteria defined, locked, and honored — the pivot verdict is the proof | STATE.md; PAPER_A.md §kill-criteria |

**Not yet done (honest gaps):** prospective validation (needs partner lab,
E2.1); ancestry-stratified fairness (A1.5, queued); external score
baselines REVEL/CADD (licensing) / AlphaMissense (C11, queued); v1-rule
sensitivity export (C4, queued); usability/human-factors study (E2.4,
needs real users).

## 4. SOUP (software of unknown provenance)

CycloneDX SBOM generated per CI build from the exact environment and
attached to releases (v0.5.1 asset). Dependency CVE surface scanned by
pip-audit each run. Data-side SOUP equivalents (external datasets) are
license-audited in `LICENSE_AUDIT.md` + hash-pinned in the manifest.

## 5. Residual risk statement

Top residual risks after controls (see `RISK_REGISTER.md` for the full
register): (R-truth) ClinVar-label bias inherited by calibration —
mitigated by time-split + honest caveats, not eliminated; (R-equity)
performance across ancestries uncharacterized; (R-domain) exome-only AF;
(R-hazard) single-reviewer engineering — no external code review yet
(blind-spot #1); (R-licensing) gnomAD research-only terms block clinical
deployment (A4.1). None of these is hidden; each maps to a named queue item
or external pathway entry.

## 6. Traceability (requirements → evidence)

| Requirement | Evidence |
|---|---|
| Strict HGVS/VCF ingestion with honest failures | V9 + variant-ingest tests |
| Panel + transcript context (MANE) | V10 + gene-panel tests; PKP2 remap record |
| Structure features with honest unavailability | V9/V10 + structure-mapper tests |
| ESM scoring, real-vs-stub never conflated | V9 + esm-scorer tests + model registry pins |
| Frequency evidence, exome-only domain disclosed | V9 + frequency tests + every artifact's caveat |
| ACMG codes with per-code provenance | V9 + acmg-aggregator tests |
| Deterministic reports + FHIR | V8 + A6.1 gate (50-bundle E2E) |
| Calibrated probability | L3 + aggregator hermetic tests |
| Auth + rate limiting fail-closed | V5 + V6 |
| Reproducibility from nothing | V7 |

## 7. Version & signature

Compiled against repo state 966c802 (2026-10-07). Frozen records referenced
here predate this document and were not modified in its production.
Reviewer countersignature: pending first external review (E2.4/E3 items).
