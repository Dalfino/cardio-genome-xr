# STATE.md — project anchor (update every session)

> Protocol: git is the source of truth; commit and push everything except
> secrets. New sessions read this file → last 2 `worklog.md` entries →
> `CHANGELOG.md` before working.

| Field | Value |
|---|---|
| Version | 0.1.0-dev (Phase 0 complete, Phase A1 **gate met**) |
| Date | 2026-09-29 |
| Phase | 0 (scaffold) ✅ · A1 (data spine) ✅ gate met · A2 next |
| Track focus | Track A — CardioVar |
| Blockers | none technical — owner must create GitHub repo + push |
| Next actions | 1) Push repo to GitHub (owner) · 2) Phase A2 kickoff: esm-scorer (8203), structure-mapper (8204), splice-scorer (8205), frequency-annotator (8206) · 3) Kaggle account check for ESM-2 T4 passes · 4) Refine time-split rule before A3 calibration (see caveat below) |
| Recovery | Fresh clone → `make install && make test` (offline-safe) must be green before anything else |

## Evidence gates status

| Gate | Status |
|---|---|
| P0: fresh-clone bootstrap green | ✅ 46/46 tests, lint clean, CI workflow in place |
| A1: golden 50-variant set ingests + normalizes reproducibly | ✅ 50/50 parse deterministic; 49/50 gene checks pass (PKP2 seed on legacy transcript, unresolved by design); 0 FAIL |
| A2: feature table complete for golden set | — next |
| A3: benchmark + calibration | — |

## Data spine status (fetched this session, all hashed in data/manifest.json)

- MANE v1.5 summary (sha256 d10ace27…): **81/82 panel genes have MANE Select** (TAZ not in MANE — null by design).
- UniProt reviewed human: 82/82 accessions resolved.
- ClinVar variant_summary snapshot (sha256 5dc8016a…): **381,646 panel-gene rows; 866 two-star**; filtered TSV + meta with time-split labels.
- AlphaFold DB index: 79/82 proteins (3 transient API failures — re-run `make download-afdb` anytime; idempotent).
- Golden set: golden50.json = 10 seeds + 40 ClinVar two-star (deterministic selection, provenance embedded).

## Known caveats (do not lose these)

1. **Time-split rule is coarse**: based on ClinVar `LastEvaluated` year (train ≤2023: 157k / test ≥2024: 224k rows). Bulk re-evaluations skew recent rows into "test". Before A3 calibration, refine (e.g., first-submitted date or release-history reconstruction) — record the decision in docs/research/PAPER_A.md.
2. PKP2 golden seed sits on legacy transcript NM_004572.4 (MANE = NM_001005242.3); c. position not remapped — VariantValidator remap queued for A2.
3. gnomAD acquisition strategy is documented but NOT executed (A2 dependency; see scripts/download_gnomad.py).

## Kill criteria (signed — from brief §12)

- End of Phase A3: if structure-aware features do not improve discrimination
  over sequence-only baselines by the pre-registered margin (ΔAUROC < 0.02 or
  non-significant OR on the 2024+ time-split) → pivot to (a) open cardiac
  variant annotation + fairness benchmark paper, or (b) annotation engine alone.
- Track B: after 3 FNO iterations held-out gradient error > 10% → scope to
  QOI regression or park Track B.
- Any phase: compute spend > 2× budget without shippable artifact → stop,
  post-mortem here, re-plan.
