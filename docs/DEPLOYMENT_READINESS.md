# Deployment Readiness — Master Checklist (v2)

> Living document. Last updated: 2026-10-06 (v0.5.1-v2deploy era).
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
| Commercial-standard **software quality**? | **~73%** and climbing. CI green on remote with coverage gate ≥90 (93% measured); evidence layer producing real results (A3 benchmark, v2 calibrated serving, FHIR E2E); release engineering + mesh-level ops still open. |
| Green light for **in-house clinical deployment**? | **NO.** Readiness ~40%. The scientific core (calibration, benchmark, time-split) is green; deployment is blocked by gnomAD licensing, QMS gaps, security enforcement, and institutional items that cannot be soloed. |
| What we ARE ready for | Research use, external benchmark publication (CardioVarBench pivot paper), reproducibility audits, evaluation partnerships. |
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
| A1.4 | v1-rule sensitivity analysis | 🔴 **[solo]** | Run benchmark under v1 record-touch split; report both. Queued — `scripts/a3_benchmark.py --split v1`. |
| A1.5 | Fairness / ancestry stratification | 🔴 **[solo]** | Design exists (STATE next-actions); requires stratified AUROC/calibration by population group. Limitation to document: ClinVar labels carry no patient ancestry — stratification is by gnomAD subpopulation AF availability, an honest proxy, and must be labeled as such. |
| A1.6 | External baselines (REVEL/CADD/AlphaMissense) | 🔴 **[solo]** | Eval-only comparison table. REVEL/CADD are licensed downloads — blocked on licensing; AlphaMissense cc-by-nc-sa via Kaggle is feasible. |
| A1.7 | Prospective validation | 🔴 **[institutional]** | Needs a lab partner running the engine alongside standard care for N cases. |

### A2. Regulatory

| # | Item | Verdict | Evidence / what green requires |
|---|---|---|---|
| A2.1 | IEC 62304 software safety class decision | 🟡 **[solo]** | `docs/regulatory/IEC_62304_SDLCP.md` frames SDLCP; the classification decision (likely Class B with harm analysis) must be formally recorded + signed. |
| A2.2 | Intended-use statement + claims boundaries | 🟡 **[solo]** | RUO banners exist everywhere; a formal intended-use / not-intended-for document is drafted but not finalized. |
| A2.3 | Jurisdiction pathway decision | 🔴 **[institutional]** | FDA LDT vs 510(k) vs EU IVDR — a business/legal decision. |

### A3. Quality management system (QMS)

| # | Item | Verdict | Evidence / what green requires |
|---|---|---|---|
| A3.1 | V&V records compiled | 🟡 **[solo]** | 263-test suite + eval gates + benchmark JSON = the raw evidence; must be compiled into formal V&V summary records. |
| A3.2 | Versioned releases | 🟢 | Tag v0.5.1-v2deploy + GitHub Release with CycloneDX SBOM asset (2026-10-06). |
| A3.3 | Incident-response SOP + drill | 🔴 **[solo to draft]** | Write the SOP; run one tabletop drill; record it. |
| A3.4 | Data-retention / deletion SOP | 🔴 **[solo to draft]** | Needed for any PHI-adjacent use. |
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
| A5.4 | Auth enforced by default | 🔴 **[solo]** | JWT framework exists but optional; green = default-on with escape hatch for local eval. |
| A5.5 | Rate limiting | 🔴 **[solo]** | Middleware per service. |
| A5.6 | PHI-flow security assessment | 🔴 **[solo to draft]** | Threat model exists (`CYBERSECURITY_THREAT_MODEL.md`); PHI-flow mapping for a deployment context does not. |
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
| A7.1 | Reviewer SOP + disagreement protocol | 🔴 **[solo to draft]** | Write it: who signs, what happens on system-vs-curator disagreement. |
| A7.2 | Sign-off workflow in reports | 🟡 | HTML evidence packs render per-variant rationale; no signature block yet. |
| A7.3 | Clinician-facing documentation | 🔴 **[solo]** | Quickstart + interpretation guide. |

### A8. Operations

| # | Item | Verdict | Evidence / what green requires |
|---|---|---|---|
| A8.1 | Install/restore runbook | 🟢 | `make install && make restore-data && make test && make demo` — verified by use after environment wipes. |
| A8.2 | Monitoring / alerting | 🟡 | Health endpoints + compose healthchecks + drift plan (docs/MONITORING_DRIFT.md); no metrics/alerting stack yet. |
| A8.3 | Docker mesh E2E | 🟢 | docker-compose.yml + mesh-smoke CI job: build 9 images, up --wait, 9/9 healthz, orchestrator E2E run (data-light honest mode). GREEN 2026-10-06. |
| A8.4 | Load/perf baseline | 🔴 **[solo]** | Green = p95 latency + throughput numbers for the mesh. |
| A8.5 | DR drill | 🟡 | Restore path tested repeatedly (env wipes); full DR runbook not drilled. |

---

## PART B — Commercial software quality (weighted dimensions)

| # | Dimension | Weight | Score | Delta since v0.2.0 | What moves it to 90%+ |
|---|---|---|---|---|---|
| B1 | Data & evidence backbone | 20% | **82%** | +10 (whole-cohort ESM 7,934/7,934; gnomAD golden 37/13/0; run records preserved) | TTN/RYR2 structures (ESMFold), genomes+exomes merged AF, SpliceAI |
| B2 | Engineering quality | 20% | **90%** | +10 (**CI GREEN: coverage gate 90, 93% measured** — hermetic mini-spine suites keep the serving paths exercised in data-light CI; 289 offline tests) | Load tests, compose mesh, external review |
| B3 | Security | 15% | **62%** | +4 (gitleaks+pip-audit green) | Auth default-on, rate limits, release SBOM, PHI-flow doc, pen test |
| B4 | AI governance | 15% | **80%** | +2 (post-hoc v2 deploy with full provenance; frozen benchmark record never mutated) | Fairness audit, OSF deposit, drift monitoring, external baselines |
| B5 | Ops/UX smoothness | 10% | **64%** | +2 (FHIR E2E) | Release tags, GHCR images, dashboard, docs site |
| B6 | Efficiency | 10% | **95%** | +7 (0.642 of 15 T4-h total spend; $0 infra) | Maintain |
| B7 | Clinical readiness | 10% | **45%** | +15 (A1.1–A1.3 green) | A4.1 licensing + QMS + institutional items |
| | **Weighted commercial total** | | **~73%** | +5 | |
| | **Clinical deployment readiness** | | **~40%** | +10 | |

---

## PART C — Technical execution queue (ranked, solo-executable)

*This is the work queue this project executes until institutional items are all that remain.*

| # | Task | Why it matters | Status |
|---|---|---|---|
| C1 | Restore CI green: coverage ≥80 (hermetic orchestrator + mesh tests; mini-spine fixtures) | Red main = zero commercial credibility | 🟢 **DONE 2026-10-06** (CI green a0e82d4) |
| C2 | Raise coverage gate to 90% after C1 | Commercial bar for medical code | 🟢 **DONE 2026-10-06** (93% measured, gate 90) |
| C3 | Deploy esm-only v2 feature order (ECE 0.040 vs 0.125) | Best-calibrated model is the deployed model | 🟢 **DONE 2026-10-06** (logistic-v2, post_hoc provenance) |
| C4 | v1-rule sensitivity export | Pre-registered robustness claim for the paper | 🔴 |
| C5 | PKP2 remap to MANE transcript (SEED-009) | Closes the last golden-set caveat | 🟢 **DONE 2026-10-06** (golden v1.2.0, parity-verified 304/304) |
| C6 | Tag + GitHub Release (+ CHANGELOG, SBOM attached) | Release engineering = commercial hygiene | 🟢 **DONE 2026-10-06** (tag v0.5.1-v2deploy + release + CycloneDX SBOM asset) |
| C7 | docker compose mesh smoke test | A8.3; "9 services" must run as a stack once | 🟢 **DONE 2026-10-06** (mesh-smoke workflow GREEN: 9/9 healthy + E2E pipeline run through the orchestrator container) |
| C8 | Auth default-on + rate limiting | A5.4/A5.5 | 🔴 |
| C9 | Load/perf harness + baseline numbers | A8.4 | 🔴 |
| C10 | Fairness/ancestry stratified analysis (honest proxy design) | A1.5; first-class paper claim | 🔴 |
| C11 | AlphaMissense eval-only baseline (Kaggle source) | A1.6 without licensing problems | 🔴 |
| C12 | Drift monitoring plan + hooks | B4 | 🟡 plan DONE 2026-10-06 (docs/MONITORING_DRIFT.md: 5 drift surfaces, 4 existing gates, 4 deployment hooks); hooks land with first long-running deployment |
| C13 | Pivot paper draft (CardioVarBench flagship) | The academic deliverable of the pivot | 🔴 outline in PAPER_A.md |
| C14 | OSF pre-registration deposit (public timestamp) | B4; makes the discipline claim external | 🔴 |
| C15 | Incident-response + data-retention SOPs; tabletop drill record | A3.3/A3.4 | 🔴 |
| C16 | HITL SOP + report sign-off block + clinician quickstart | A7 | 🔴 |
| C17 | IEC 62304 classification decision record (signed form) | A2.1 | 🔴 |
| C18 | GHCR container images + docs site (mkdocs) + admin/user guides | B5 | 🔴 |
| C19 | V&V summary compilation from existing evidence | A3.1 | 🔴 |

---

## Known blind spots (maintained aggressively)

1. **Single-reviewer risk** — no external code review has ever happened. The Makefile lesson is recorded; every claimed recovery path must be executed, not assumed.
2. **n=50 golden set is a plumbing gate** — no discrimination claims from it (cohort benchmark is the claim vehicle).
3. **ClinVar-as-truth bias** — bulk re-evaluations and labeling conflicts documented; time-split + conflict handling is the mitigation, executed.
4. **Ancestry fairness** — measured only via AF-availability proxies (A1.5 limitation); no patient-ancestry ground truth exists in public data. Say so in every artifact.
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
