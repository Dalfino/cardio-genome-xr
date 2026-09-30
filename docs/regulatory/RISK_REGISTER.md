# Risk Register — CardioVar (research artifact tier)

> Reviewed each phase gate. Severity = S×L (1–25). Anything ≥ 12 needs an
> active mitigation before the phase closes.

| ID | Risk | S | L | Score | Mitigation | Status |
|---|---|---|---|---|---|---|
| R1 | User treats advisory output as a diagnostic classification | 5 | 2 | 10 | Advisory-only framing on every artifact; "research use" banner in every report; docs + model card | Active (permanent) |
| R2 | Calibration leakage (train/test not time-split) | 4 | 3 | 12 | Time-split enforced in manifest (train ≤ 2023, test 2024+); leakage test in CI; pre-registered metrics before unblinding | Active |
| R3 | Euro-centric data → ancestry-unfair performance | 4 | 4 | 16 | Ancestry-stratified eval is a first-class claim (not a footnote); report per super-population; SEA underrepresentation stated | Active |
| R4 | NC/research-only asset contaminates the runtime license chain | 4 | 2 | 8 | Eval-only isolation (LICENSE_AUDIT rule 2); CI import-graph gate from A2 | Active |
| R5 | gnomAD commercial terms block future distribution | 3 | 2 | 6 | AF source behind a swappable interface; swap path documented | Active |
| R6 | Hand-entered seed variants carry curation errors | 2 | 3 | 6 | Seeds are developer fixtures only; correctness enforced via VariantValidator cross-check + ClinVer expansion script, never by trust | Active |
| R7 | Compute overrun (free-tier windows) | 3 | 2 | 6 | Chunked + resumable jobs; 2× budget kill rule; runbook spend log | Active |
| R8 | VariantValidator/Mutalyzer API downtime blocks ingest | 2 | 3 | 6 | Offline-first normalization; API is a cross-check, never a hard dependency | Active |
| R9 | Upstream model weights retracted/changed (ESM-2 revision drift) | 3 | 2 | 6 | Model registry pins revision + sha256; CI uses pinned cache | Planned A2 |
| R10 | Hospital partner later submits PHI | 5 | 1 | 5 | v1 accepts only variant nomenclature (no patient data); IRB/DUA templates to be authored before any partnership | Active |

## Change log

- 2026-09-29: register created at Phase 0. R1–R8, R10 active; R9 planned for A2.
