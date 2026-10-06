# Monitoring & Drift Plan — CardioGenome XR (RUO tier)

> Status: v1 plan (2026-10-06). Implementation hooks land with the first
> long-running deployment; the definitions below are the contract the
> hooks must implement. Clinical-grade alerting (on-call, paging) is an
> institutional deployment concern — see docs/DEPLOYMENT_READINESS.md A8.2.

## 1. What can drift, and why it matters

| # | Drift surface | Risk | Detection signal |
|---|---|---|---|
| D1 | **Data spine** (ClinVar snapshot, gnomAD release, AFDB release, ESM revision) | New upstream data silently changes evidence codes / probabilities | Manifest sha256 set vs last-released manifest; row counts + two-star counts per snapshot |
| D2 | **Model inputs** (ESM LLR distribution for the same variant) | Model/serving regression changes scores | Golden-50 determinism gate (byte-identical evidence packs — already a test) + LLR spot-check against the pinned Kaggle pass |
| D3 | **Upstream labels** (ClinVar re-classifications) | The benchmark's test set rots; reported AUROC no longer describes reality | Monthly ClinVar diff: count of cohort VCVs whose significance changed (track `test_reclassified` growth) |
| D4 | **Population AF drift** (gnomAD AN grows between releases) | BS1/PM2 thresholds behave differently | AN/AF delta report per golden variant between releases |
| D5 | **Serving drift** (code change alters pipeline behavior) | Eval path ≠ serving path (the project kill-switch) | Orchestrator-vs-gate-scripts parity test (already enforced, 50/50) + `make demo` byte-determinism |

## 2. Gates already implemented (no new infra needed)

1. **Byte-determinism**: `make demo` regenerates 50 evidence packs + FHIR
   bundles; any diff is drift by definition (D2/D5).
2. **Parity drift-guard**: pytest suite pins serving path == eval path on
   the golden 50 (runs in the data environment; hermetic mini-spine suite
   keeps the plumbing exercised in CI).
3. **Manifest verification**: `restore_manifest_data.py --verify` fails on
   any spine file that diverges from the pinned sha256 (D1).
4. **Golden eval gate**: CI runs `run_eval.py --suite golden_ingest` on
   every push.

## 3. Hooks to implement at first long-running deployment

- **H1 nightly spine check**: cron `restore --verify` + ClinVar row-count
  report -> `eval/monitoring/spine_report.json`; alert when any D1/D3/D4
  threshold trips (row-count delta > 0.5%, AN delta > 2%, any golden AF
  sign-flip).
- **H2 weekly golden determinism run**: `make demo` on a clean clone of the
  deployed tag; diff vs the release artifact. Alert on any byte diff.
- **H3 quarterly benchmark refresh (labeled)**: re-run the frozen cohort
  analysis against the CURRENT ClinVar snapshot with `post_hoc=true` and
  date-stamped output; the frozen 2026-10-05 record is never mutated. Track
  AUROC/ECE trajectory in `eval/monitoring/benchmark_trajectory.jsonl`.
- **H4 service health**: all 9 services expose `/healthz` (+`/readyz` with
  spine counts); the compose healthchecks (docker-compose.yml) are the
  deployment-ready probes.

## 4. Alert routing (deployment-time decision)

Research tier: file issues + weekly digest email. Clinical tier (only if a
deployment is ever green-lit): on-call paging for H1/H2 failures, D3
quarterly report to the governance board, D5 any-instance = stop-ship.
