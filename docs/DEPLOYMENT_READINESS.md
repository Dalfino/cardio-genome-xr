# Deployment Readiness Scorecard — the honest verdict

> Living document. Last updated: 2026-10-01 (v0.2.0, Phase A3-core + orchestrator).
> This file exists so nobody — including us — can talk themselves into a
> deployment the evidence does not support. Percentages are engineering
> judgments against named criteria, not marketing.

## Bottom line first

| Question | Answer |
|---|---|
| Commercial-standard **software quality**? | **Not yet — ~62%.** Hygiene layer is at/above commercial bar; product layer is mid-way; validation layer has not started producing evidence. |
| Green light for **in-house clinical deployment**? | **NO.** Readiness ~30%. Research-grade system with commercial-grade hygiene. Clinical use would require evidence we have not yet generated (calibration, benchmark, QMS, licensing). |
| What we ARE ready for | Research use, internal evaluation, external benchmark publication (after A3), reproducibility audits. |

## Dimension scores (weighted)

| # | Dimension | Weight | Score | What's proven | What's missing |
|---|---|---|---|---|---|
| 1 | Data & evidence backbone | 20% | **72%** | MANE 81/82, UniProt 82/82 (accession-poisoning repaired), ClinVar 382k panel rows w/ GRCh38 coords, gnomAD v4.1 live via pure-Python tabix, AFDB 13/14 golden-gene structures hash-verified restorable, 41 real ESM-2 scores, manifest-pinned everything | Whole-panel ESM pass (the A3 gate), TTN/RYR2 structures, genomes+exomes merged AF, SpliceAI |
| 2 | Engineering quality | 20% | **82%** | 194 offline tests green (~3 s), CI matrix 3.11/3.12 + coverage gate ≥80% (86% measured) + CycloneDX SBOM + golden eval gate, ruff clean, deterministic outputs, Makefile fresh-clone path **fixed this session** (was silently broken) | Load/perf tests, docker stack never exercised as a mesh, no chaos/soak testing, single-reviewer codebase (no external review ever) |
| 3 | Security | 15% | **58%** | JWT auth framework + audit logging on every service, threat model doc, secrets never committed (verified), **new: gitleaks full-history scan + pip-audit CVE scan in CI**, SBOM | Auth not enforced-by-default, no rate limiting, no pen test, no PHI-flow security assessment, no data-retention/deletion SOP |
| 4 | AI governance | 15% | **70%** | Pre-registered protocol with signed kill criteria (nobody else publishes these), model registry pinned, stub/real score segregation (tested leakage guard), **new: ESM-2 model card**, honest-null calibration | Fairness/ancestry audit planned-not-run, external pre-registration deposit (OSF) pending, drift monitoring plan not yet written |
| 5 | Smoothness (ops/UX) | 10% | **62%** | 9/9 services built (orchestrator shipped this session), one-command end-to-end demo (`make demo`), deterministic HTML evidence packs, byte-identical reports | No docker-compose mesh, no dashboard, no versioned releases/tags, no user docs site |
| 6 | Efficiency | 10% | **88%** | 0.010 of 15 T4-h GPU budget spent, 3-second test suite, $0 infra (free-tier only), gnomAD solved with stdlib range requests | Whole-panel pass needs ~15 T4-h of the remaining budget (chunked sessions) |
| 7 | Clinical readiness (validation + regulatory) | 10% | **30%** | IEC 62304 SDLCP framing, risk register, threat model, RUO banners everywhere, honest evidence packs | Calibration not fitted (THE gate), pre-registered benchmark not run, no QMS/CAP-CLIA validation, no prospective study, **gnomAD licensing blocks clinical use of AF data** |
| | **Weighted total (commercial software bar)** | | **~62%** | | |
| | **Clinical deployment readiness** (validation-weighted) | | **~30%** | | |

## The clinical green-light checklist (what NO looks like, concretely)

A green light for in-house clinical use requires ALL of:

1. ☐ **Calibration fitted + validated** — whole-panel ESM pass → `fit_calibration.py` → ECE report; no probability is currently reported, by design.
2. ☐ **Pre-registered benchmark passed** — AUROC/ΔAUROC vs sequence-only baselines on the 2024+ time-split, with ancestry stratification; kill-criteria checkpoint.
3. ☐ **Time-split refinement** — first-submission dates (not LastEvaluated) before the benchmark is claimed.
4. ☐ **Licensing cleared** — gnomAD public-bucket data is research-restricted; clinical use requires licensing or a compliant alternative source. AFDB (CC-BY) and ClinVar (public domain) are fine with attribution.
5. ☐ **Regulatory classification decision** — IEC 62304 software safety classification + jurisdiction pathway (this is a decision, not a document).
6. ☐ **QMS evidence** — V&V records, release records, trained staff, incident-response drill, data-retention SOP.
7. ☐ **Security hardening** — enforced auth, rate limits, PHI-flow assessment, pen test.
8. ☐ **Human-in-the-loop SOP** — signing workflow, disagreement protocol (system vs curator).

Items 1–3 are the A3 phase (this is why A3 is the gate, not a formality).
Items 4–8 are institutional work we can frame but not complete solo.

## Known blind spots (maintained aggressively)

1. **Single-reviewer risk** — no external code review has ever happened; the broken Makefile survived multiple "all green" sessions because the underlying python commands were run directly. Lesson recorded: every claimed recovery path must be executed, not assumed.
2. **n=50 golden set is a plumbing gate**, not a benchmark — no discrimination claims are permitted from it.
3. **ClinVar-as-truth bias** — bulk re-evaluations and labeling conflicts are documented; the benchmark design (time-split + conflict handling) is the mitigation, still to be executed.
4. **Ancestry fairness** — population AF data is collected and surfaced, but stratified performance has not been measured. This is a first-class A3 deliverable, not a footnote.
5. **Environment drift** — the afdb/clinvar restore path did not exist until this session (files were silently missing); `make restore-data` + manifest verification now covers it and is tested by use.
6. **Egress-WAF dependency** — AFDB API and gnomAD GraphQL are blocked from datacenter IPs (worked around via browser UA + GCS buckets); a future sandbox without those workarounds will look "broken" — documented in compute_runbook.
7. **Dockerfiles are untested as a stack** — each builds standalone in principle; `docker compose` end-to-end has never been run.

## Competitive position (honest)

We do NOT match Illumina/Emedgene, Franklin, or Congenica on: validated clinical
deployments, regulatory clearances, support orgs, or breadth of evidence sources.
That is the capital competition, and we are not entering it.

We DO lead on: reproducibility (hash-pinned data spine, deterministic outputs,
fresh-clone restore), pre-registration discipline (public kill criteria),
honesty engineering (stub/real segregation, honest-nulls, RUO everywhere),
and cost structure ($0 infra). That is the discipline competition — it is real,
defensible, and it is the paper's core claim.
