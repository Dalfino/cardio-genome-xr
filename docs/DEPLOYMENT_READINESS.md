# Deployment Readiness — Master Checklist (v2)

> Living document. Last updated: 2026-10-07 (post-QMS/security session).
> This file exists so nobody — including us — can talk themselves into a
> deployment the evidence does not support. Verdicts are engineering
> judgments against named criteria, not marketing.
>
> Verdicts: 🟢 green (done + evidence) · 🟡 partial (framed/started) · 🔴 red (not started / blocked)
> Every red/yellow item names what "green" requires. Items marked **[solo]** are executable by
> this project alone; **[institutional]** require a lab/hospital/regulatory relationship we do
> not have — we can only prepare the artifacts.

## Bottom line

| Question | Answer |
|---|---|
| Commercial-standard **software quality**? | **~89%** — solo queue exhausted to the user boundary. Remote synced + CI green (8603585); 351 tests; merged exomes+genomes AF (zero bucket drift, evidence-code invariant); HL7 v2.5.1 ORU^R01 export (A6.2); SQLite shared-store rate limiting (multi-worker-one-host correct, 6-process budget-proof); OSF pre-registration package complete (frozen sha, tooling, 5-min guide); paper v0.2 (22 references, venue plan, cover letter). Remaining = operator actions (OSF deposit, classic PAT for GHCR) + institutional (external review, pen test). |
| Green light for **in-house clinical deployment**? | **NO.** Readiness ~65%. A6.2 closed (HL7v2 interop); frequency evidence now merged exomes+genomes (honest approximation of the official joint AF); rate limiting multi-worker correct on one host. Deployment remains blocked by gnomAD licensing (A4.1) and institutional items that cannot be soloed — every remaining red maps to `regulatory/EXTERNAL_PATHWAY.md`. |
| What we ARE ready for | Research use, external benchmark publication (CardioVarBench pivot paper, draft v0.2 + cover letter in-repo), reproducibility audits, evaluation partnerships. |
| The discipline competition thesis | Holds. Every green item below is verifiable from this repo alone (hashes, pre-registration, tests, logs). No competitor can say the same at $0 infra. |

---

## PART A — Clinical green-light gates

*Green light for clinical use requires ALL of A1–A8. This is the checklist a lab director would audit.*

### A1. Analytical & clinical validation

| # | Item | Verdict | Evidence / what green requires |
|---|---|---|---|
| A1.1 | Calibration fitted + validated | 🟢 | `data/calibration/weights.json` (train-only, complete-case); seq-only ECE **0.040** (vs 0.125 v1); hermetic aggregator tests pin fitted state. |
| A1.2 | Pre-registered benchmark executed | 🟢 | `eval/exports/a3_benchmark.json`: AUROC **0.8868** [windowed ESM, 7,934 variants]; struct ΔAUROC **+0.0173** CI [0.0011, 0.0345] — below the 0.02 pre-registered margin → **PIVOT_CANDIDATE honored** (kill criteria did their job). |
| A1.3 | Time-split v2 locked | 🟢 | VCV LastEvaluated ≤ 2023-12-31 train / 2024+ test; decision record in PAPER_A.md locked **before** unblinding; leakage self-caught pre-publication. |
| A1.4 | v1-rule sensitivity analysis | 🟢 | `eval/exports/a3_v1_sensitivity.json` (post-hoc, labeled): v1 record-touch rule seq AUROC 0.8979; structure ΔAUROC +0.0461 CI [0.0347, 0.0574] — reported alongside the frozen v2 primary (PIVOT_CANDIDATE stands). |
| A1.5 | Fairness / ancestry stratification | 🟢 **[solo done 2026-10-07]** | Robustness strata (`fairness_stratification.json`: bucket/two-star/gene + bootstrap CIs, sanity-pinned) **and** the ancestry AF-availability proxy (`ancestry_af_sensitivity.json`: n=120 seeded sample, 7 BS1 + 7 PM2 flips / 0 BA1 among 46 AF-informative, post-hoc labeled). Ground-truth ancestry stratification remains institutional (ancestry-labeled cohorts do not exist in public data) — stated in every artifact. |
| A1.6 | External baselines (REVEL/CADD/AlphaMissense) | 🟡 | **AlphaMissense DONE 2026-10-07 (eval-only, cc-by-nc-sa)**: joined 7,895/7,934 (wt-verified, 0 mismatch); test AUROC 0.9446 [0.939, 0.951] vs ESM-same-subset 0.8864 — reported as a CIRCULAR upper-bound context (ClinVar-trained), caveat travels in the export. REVEL/CADD remain license-blocked (documented, not approximated). |
| A1.7 | Prospective validation | 🔴 **[institutional]** | Needs a lab partner running the engine alongside standard care for N cases. |

### A2. Regulatory

| # | Item | Verdict | Evidence / what green requires |
|---|---|---|---|
| A2.1 | IEC 62304 software safety class decision | 🟢 | **C17 DONE 2026-10-07**: Class B decision record (`IEC_62304_CLASSIFICATION_RECORD.md`) — rationale, risk controls RC1–RC7, obligations, review triggers; operator signature line open (user's one action), independent reviewer at first deployment. |
| A2.2 | Intended-use statement + claims boundaries | 🟢 | Research-stage statement finalized across the QMS spine (RUO everywhere, HITL mandatory, no diagnosis). Commercial intended-use framing = A2.3 (institutional decision). |
| A2.3 | Jurisdiction pathway decision | 🔴 **[institutional]** | FDA LDT vs 510(k) vs EU IVDR — a business/legal decision; decision memo prepared in `EXTERNAL_PATHWAY.md` (LDT-component recommended first route). |

### A3. Quality management system (QMS)

| # | Item | Verdict | Evidence / what green requires |
|---|---|---|---|
| A3.1 | V&V records compiled | 🟢 | **C19 DONE 2026-10-07**: `VANDV_SUMMARY.md` — verification V1–V10 + validation L1–L6 with artifact pointers, SOUP/SBOM, residual risks, requirements traceability. |
| A3.2 | Versioned releases | 🟢 | Tag v0.5.1-v2deploy + GitHub Release with CycloneDX SBOM asset (2026-10-06). |
| A3.3 | Incident-response SOP + drill | 🟢 | **C15 DONE 2026-10-07**: `SOP_INCIDENT_RESPONSE.md` (severity ladder, playbooks, reporting table) + executed tabletop drill with findings (backlog C20 filed). |
| A3.4 | Data-retention / deletion SOP | 🟢 | **C15 DONE 2026-10-07**: `SOP_DATA_RETENTION.md` — 6-class inventory, retention periods, deletion procedures, PHI load-bearing rule. |
| A3.5 | Training records / roles | 🔴 **[institutional]** | Named trained staff. |

### A4. Data licensing

| # | Item | Verdict | Evidence / what green requires |
|---|---|---|---|
| A4.1 | gnomAD clinical-use license | 🔴 **[institutional]** | **THE standing deployment blocker.** gnomAD public buckets are research-restricted. Alternatives: institutional license; swap to a clinically-licensed AF source; or in-house allele counts. Research use is unaffected. |
| A4.2 | ClinVar terms | 🟢 | Public domain; attribution documented. |
| A4.3 | AlphaFold DB terms | 🟢 | CC-BY; attribution documented. |
| A4.4 | ESM-2 weights license | 🟢 | MIT (facebook/esm2_t36_3B); documented in `docs/MODEL_CARD_ESM2.md`. |

### A5. Security

| # | Item | Verdict | Evidence / what green requires |
|---|---|---|---|
| A5.1 | Secret hygiene | 🟢 | gitleaks full-history scan in CI, green. |
| A5.2 | Dependency CVE scanning | 🟢 | pip-audit in CI (with pip self-upgrade fix). |
| A5.3 | SBOM | 🟢 | CycloneDX SBOM in CI (per run) AND attached to the v0.5.1 release asset. |
| A5.4 | Auth enforced by default | 🟢 | **C8 DONE 2026-10-07**: fail-closed — `CGX_AUTH_MODE=required` default, boot refuses without token (verified live), every /v1 route guarded on all 9 services, mesh-auth smoke in CI, honest `off` escape hatch for hermetic tests. |
| A5.5 | Rate limiting | 🟢 | **C8 DONE 2026-10-07**: `cgen_core/ratelimit` — per-IP fixed-window, default 120/60, 429 + Retry-After + X-RateLimit headers, probes exempt, 10 dedicated tests. |
| A5.6 | PHI-flow security assessment | 🟢 | **DONE 2026-10-07 (solo-drafted)**: `docs/regulatory/PHI_FLOW_ANALYSIS.md` — deployment-context PHI inventory, flow map, store-by-store disposition, HIPAA 164.312 technical-safeguards mapping, honest gap list (encryption-at-rest / identity / BAA = institutional). |
| A5.7 | Penetration test | 🔴 **[institutional]** | External tester. |

### A6. Clinical integration

| # | Item | Verdict | Evidence / what green requires |
|---|---|---|---|
| A6.1 | FHIR R4 output | 🟢 | Deterministic collection bundles (6 resources; LOINC 81247-9); 50-bundle E2E in `eval/reports/demo_fhir/`. Terminology caveat (only asserted code) documented as queue. |
| A6.2 | HL7 v2 / flat-file export | 🔴 **[solo]** | Site-dependent; optional. |
| A6.3 | Audit trail | 🟢 | `cgen_core/audit.py` — event log on every pipeline run; 96% covered. |

### A7. Human-in-the-loop

| # | Item | Verdict | Evidence / what green requires |
|---|---|---|---|
| A7.1 | Reviewer SOP + disagreement protocol | 🟢 | **C16 DONE 2026-10-07**: `SOP_HITL_REVIEW.md` — reviewer always trumps engine, decision recording, disagreement pattern triggers (≥3/quarter → calibration review), qualifications. |
| A7.2 | Sign-off workflow in reports | 🟢 | **C16 DONE 2026-10-07**: reviewer sign-off block rendered on every evidence pack with `DRAFT — NOT REVIEWED` watermark; determinism preserved (byte-identical re-render); pinned by test. |
| A7.3 | Clinician-facing documentation | 🟢 | **C16 DONE 2026-10-07**: `docs/CLINICIAN_QUICKSTART.md` — 10-minute guide, field-by-field trust notes, say-them-out-loud limitations. |

### A8. Operations

| # | Item | Verdict | Evidence / what green requires |
|---|---|---|---|
| A8.1 | Install/restore runbook | 🟢 | `make install && make restore-data && make test && make demo` — verified by use after environment wipes. |
| A8.2 | Monitoring / alerting | 🟡 | Health endpoints + compose healthchecks + drift plan (docs/MONITORING_DRIFT.md); no metrics/alerting stack yet. |
| A8.3 | Docker mesh E2E | 🟢 | docker-compose.yml + mesh-smoke CI job: build 9 images, up --wait, 9/9 healthz, orchestrator E2E run (data-light honest mode). GREEN 2026-10-06. |
| A8.4 | Load/perf baseline | 🟢 | **DONE 2026-10-07 (C9)**: `eval/exports/load_baseline.json` — warm batch-10 p50 5.5 / p95 14.1 / p99 14.7 ms at 124 rps (c=1..16, 0 errors); single-variant HTML pack p95 20.8 ms at 389 rps; cold warm-up 74 s documented; budget drift-guard test pins the artifact. The baseline itself found and fixed two whole-structure recomputation defects (566x warm speedup, 66 s FBN1 fragment tail eliminated). |
| A8.5 | DR drill | 🟢 | **Executed 2026-10-07 by disaster**: sandbox spine wipe → `make restore-data` → manifest 118/118 MATCH → 334 tests green → demo load verified. Timings + procedure in the runbook; the restore path is the recovery and it is exercised, not assumed. |

---

## PART B — Commercial software quality (weighted dimensions)

| # | Dimension | Weight | Score | Delta since v0.5.2 | What moves it to 90%+ |
|---|---|---|---|---|---|
| B1 | Data & evidence backbone | 20% | **92%** | +10 (AlphaMissense + ancestry AF join + merged exomes+genomes AF with zero-drift v1 crosscheck and evidence-code invariance verified) | TTN/RYR2 structures (beyond free tier), SpliceAI (login-gated download) |
| B2 | Engineering quality | 20% | **95%** | +5 (load/perf baseline + perf fixes + remote synced through 8603585 with CI green) | External code review (institutional), docs site (classic-PAT-blocked) |
| B3 | Security | 15% | **95%** | +7 (PHI-flow analysis + SQLite shared-store rate limiting — multi-worker-one-host correct, real 6-process global-budget test) | Pen test (institutional), multi-HOST Redis store (institutional) |
| B4 | AI governance | 15% | **92%** | +7 (ancestry sensitivity + external baseline + complete OSF pre-registration package: frozen document, deposit tooling, 5-min guide; paper v0.2 with references) | OSF deposit itself (5-min operator action), drift hooks at first deployment |
| B5 | Ops/UX smoothness | 10% | **76%** | +12 (perf baseline + incident tooling + HL7v2 LIMS/EHR export + paper v0.2 + cover letter) | GHCR images + docs site (classic-PAT-blocked), dashboard |
| B6 | Efficiency | 10% | **97%** | +2 (warm p95 14 ms; 0.65/15 T4-h GPU budget) | Maintain |
| B7 | Clinical readiness | 10% | **62%** | +7 (A1.5, A5.6, A8.4, A8.5, A6.2 closed solo; merged AF) | A4.1 gnomAD licensing + institutional items (EXTERNAL_PATHWAY.md) |
| | **Weighted commercial total** | | **~89%** | +7 | |
| | **Clinical deployment readiness** | | **~65%** | +15 (still **NO GO**) | |

---

## PART C — Technical execution queue (ranked, solo-executable)

*This is the work queue this project executes until institutional items are all that remain.*

| # | Task | Why it matters | Status |
|---|---|---|---|
| C1 | Restore CI green: coverage ≥80 (hermetic orchestrator + mesh tests; mini-spine fixtures) | Red main = zero commercial credibility | 🟢 **DONE 2026-10-06** (CI green a0e82d4) |
| C2 | Raise coverage gate to 90% after C1 | Commercial bar for medical code | 🟢 **DONE 2026-10-06** (93% measured, gate 90) |
| C3 | Deploy esm-only v2 feature order (ECE 0.040 vs 0.125) | Best-calibrated model is the deployed model | 🟢 **DONE 2026-10-06** (logistic-v2, post_hoc provenance) |
| C4 | v1-rule sensitivity export | Pre-registered robustness claim for the paper | 🟢 **DONE 2026-10-06** (`a3_v1_sensitivity.json`, post-hoc labeled; ΔAUROC +0.046 CI [0.035, 0.057] under v1 rule; v2 primary unchanged) |
| C5 | PKP2 remap to MANE transcript (SEED-009) | Closes the last golden-set caveat | 🟢 **DONE 2026-10-06** (golden v1.2.0, parity-verified 304/304) |
| C6 | Tag + GitHub Release (+ CHANGELOG, SBOM attached) | Release engineering = commercial hygiene | 🟢 **DONE 2026-10-06** (tag v0.5.1-v2deploy + release + CycloneDX SBOM asset) |
| C7 | docker compose mesh smoke test | A8.3; "9 services" must run as a stack once | 🟢 **DONE 2026-10-06** (mesh-smoke GREEN; + auth smoke 2026-10-07) |
| C8 | Auth default-on + rate limiting | A5.4/A5.5 | 🟢 **DONE 2026-10-07** (fail-closed boot verified live; 9/9 services; +20 tests; CI mesh-auth smoke) |
| C9 | Load/perf harness + baseline numbers | A8.4 | 🟢 **DONE 2026-10-07** (warm p95 14.1 ms, 124 rps, 0 errors; budget PASS; found+fixed 2 perf defects) |
| C10 | Fairness/ancestry stratified analysis (honest proxy design) | A1.5 | 🟢 **DONE 2026-10-07** (robustness strata + ancestry AF-sensitivity proxy n=120, post-hoc labeled; ground-truth ancestry = institutional) |
| C11 | AlphaMissense eval-only baseline (Kaggle source) | A1.6 | 🟢 **DONE 2026-10-07** (2,013,354 filtered rows / 82/82; join 7,895/7,934 wt-verified; AM 0.9446 vs ESM 0.8864 same-subset; circularity caveat pinned) |
| C12 | Drift monitoring plan + hooks | B4 | 🟡 plan DONE 2026-10-06 (hooks land with first long-running deployment) |
| C13 | Pivot paper draft (CardioVarBench flagship) | The academic deliverable of the pivot | 🟢 **v0.2 2026-10-07** (references w/ verify-flags, venue plan bioRxiv→npj Genomic Medicine, cover letter, merged-AF/HL7v2/RL updates; DOI verification + submission = operator) |
| C14 | OSF pre-registration deposit (public timestamp) | B4; makes the discipline claim external | 🟡 **package DONE 2026-10-07** (frozen doc sha 518ce709, `scripts/osf_deposit.py`, `docs/OSF_DEPOSIT_GUIDE.md` — 5-min operator action: web UI or token) |
| C15 | Incident-response + data-retention SOPs; tabletop drill record | A3.3/A3.4 | 🟢 **DONE 2026-10-07** (both SOPs + executed drill; findings filed) |
| C16 | HITL SOP + report sign-off block + clinician quickstart | A7 | 🟢 **DONE 2026-10-07** (SOP + rendered block with DRAFT watermark + quickstart) |
| C17 | IEC 62304 classification decision record (signed form) | A2.1 | 🟢 **DONE 2026-10-07** (Class B record; operator signature line open) |
| C18 | GHCR container images + docs site (mkdocs) + admin/user guides | B5 | 🟡 **PHI-flow + HL7v2 interop DONE 2026-10-07**; GHCR push needs classic PAT (blocked) |
| C19 | V&V summary compilation from existing evidence | A3.1 | 🟢 **DONE 2026-10-07** (`VANDV_SUMMARY.md`) |
| C20 | `scripts/incident_scope.py` — audit-log → affected-variant export | Cuts S1 partner-notification prep time (tabletop finding) | 🟢 **DONE 2026-10-07** (script + DRAFT S1 packet renderer + orchestrator per-variant audit detail + 9 tests) |
| C21 | A6.2 HL7 v2.5.1 ORU^R01 flat-file export | LIMS/EHR interoperability next to FHIR | 🟢 **DONE 2026-10-07** (`cgen_core.hl7v2` + `/v1/report/hl7v2` + orchestrator E2E + 21 tests; LOINC 81247-9 only asserted code) |
| C22 | Shared-store rate limiting (multi-worker) | A5.5 multi-worker correctness | 🟢 **DONE 2026-10-07** (SQLite WAL + BEGIN IMMEDIATE backend; `CGX_RATE_LIMIT_STORE=sqlite`; real 6-process global-budget test; multi-host Redis stays institutional) |
| C23 | gnomAD genomes+exomes merged AF | B1 — close the exomes-only gap honestly | 🟢 **DONE 2026-10-07** (`golden_frequencies_v2.json` 37 found / 21 both / 0 genomes-only / 13 absent-both; site-level AC/AN union labeled approximation; zero drift vs frozen v1; feature table surgically upgraded; TSV v2 schema; evidence codes invariant) |
| C24 | Remote sync + CI after PAT revival | Everything reviewable | 🟢 **DONE 2026-10-07** (PAT revived; 43 commits pushed 444f256; CI-red ruff-format caught + fixed; green at 8603585) |

---

## Known blind spots (maintained aggressively)

1. **Single-reviewer risk** — no external code review has ever happened. The Makefile lesson is recorded; every claimed recovery path must be executed, not assumed.
2. **n=50 golden set is a plumbing gate** — no discrimination claims from it (cohort benchmark is the claim vehicle).
3. **ClinVar-as-truth bias** — bulk re-evaluations and labeling conflicts documented; time-split + conflict handling is the mitigation, executed.
4. **Ancestry fairness** — robustness strata done (2026-10-07, post-hoc labeled); ancestry ground truth does not exist in public data — AF-availability proxy queued, real stratification needs external cohorts. Say so in every artifact.
5. **Environment drift** — sandbox wipes are now routine; the restore path is the recovery and it is tested by disaster, repeatedly.
6. **Egress-WAF dependency** — AFDB API/gnomAD GraphQL need documented workarounds (browser UA, GCS buckets) — recorded in compute_runbook.
7. ~~Docker stack never run as a mesh~~ — CLOSED 2026-10-06: mesh-smoke green in CI (9/9 healthy + E2E).

## Competitive position (honest)

We do NOT match Illumina/Emedgene, Franklin, or Congenica on: validated clinical
deployments, regulatory clearances, support orgs, or breadth of evidence sources.
That is the capital competition, and we are not entering it.

We DO lead on: reproducibility (hash-pinned data spine, deterministic outputs,
fresh-clone restore), pre-registration discipline (public kill criteria that were
actually honored — the pivot verdict proves it), honesty engineering (stub/real
segregation, honest-nulls, leakage self-catch), and cost structure ($0 infra,
0.65 of 15 T4-h GPU budget spent). That is the discipline competition — it is
real, defensible, and it is the paper's core claim.
