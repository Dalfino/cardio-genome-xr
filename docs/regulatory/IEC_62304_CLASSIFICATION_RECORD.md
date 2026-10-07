# IEC 62304 §4.3 — Software Safety Classification Decision Record

> Status: **DECIDED 2026-10-07** (C17). Supersedes the "working position" in
> `IEC_62304_SDLCP.md` §1. This record is the formal classification decision
> required before any regulated deployment; it is signed by the operator of
> record and reviewed at every phase gate.

## 1. Decision

**Software safety class: B** (IEC 62304 §4.3.3 — injury possible, including
death or serious injury is NOT conceivable before risk controls, and
non-serious injury IS conceivable).

Scope: the CardioVar evidence engine (all 9 services + orchestrator +
calibrated serving model) as a candidate regulated medical device software
system. As of this date the software remains a **research-use-only artifact,
not placed on the market**, so §4.3 is not yet *triggered* — this record
fixes the class in advance so lifecycle rigor is never retrofitted.

## 2. Rationale

- **Class A rejected.** The software produces variant-evidence outputs
  (ACMG codes, calibrated pathogenicity probability) intended for expert
  review of hereditary cardiovascular disease variants. A systematic
  evidence error (e.g., wrong frequency domain, wrong isoform mapping) is
  conceivable and would reach a diagnostic decision unless controls hold.
  "No injury possible" is not honestly claimable.
- **Class C rejected.** The software never directly drives therapy, has no
  closed-loop control of any life-sustaining function, and its advisory
  design (human-in-the-loop review is a MANDATORY risk control, not a
  courtesy — see `SOP_HITL_REVIEW.md`) means death or serious injury is not
  conceivable **after** implementation of the risk controls below. Should
  intended use ever change to autonomous reporting, this record is void and
  Class C assessment restarts.
- **Harm analysis (ISO 14971, see `RISK_REGISTER.md`):** the credible
  worst-case residual harm is a delayed or additional-review diagnosis
  (non-serious injury class), mediated entirely through the reviewer chain.

## 3. Risk controls the Class B decision depends on (all in place)

| # | Control | Evidence |
|---|---|---|
| RC1 | Advisory-only outputs; no diagnosis claims; RUO banner on every artifact | `render.py` RUO_BANNER; service descriptions; all docs |
| RC2 | Deterministic, hash-pinned outputs (reproducibility = inspectability) | byte-deterministic demo; report sha256; data spine manifest |
| RC3 | Mandatory qualified-reviewer sign-off before any downstream use | `SOP_HITL_REVIEW.md`; report signature block |
| RC4 | Evidence provenance per code (every ACMG code names its source + values) | evidence packs; audit trail (`cgen_core/audit.py`) |
| RC5 | Honest-null engineering (missing data renders `unavailable`, never fabricated) | golden-set 37/13/0 gnomAD honesty; structure-unavailable labels |
| RC6 | Fail-closed serving security | auth default-on + rate limiting (A5.4/A5.5, 2026-10-07) |
| RC7 | Change control with immutable frozen benchmark records | `a3_benchmark.json` never mutated; git-tagged releases + SBOM |

## 4. Consequences of Class B (lifecycle obligations)

1. Full IEC 62304 §5 lifecycle documentation — mapping maintained in
   `IEC_62304_SDLCP.md` §2 (development plan, requirements, architecture,
   detailed design, unit/integration verification, *system validation* —
   the latter now compiled in `VANDV_SUMMARY.md`).
2. SOUP (software of unknown provenance) management — the CI-generated
   CycloneDX SBOM per build + release-attached SBOM (v0.5.1) is the SOUP
   list; pip-audit scans it for CVEs.
3. Problem resolution process (§9) — defects via worklog + CHANGELOG now;
   dedicated tracker labels `safety` / `calibration` on deployment.
4. Verification of release — CI gates (tests ≥ 289+, coverage ≥ 90,
   gitleaks, pip-audit, mesh-smoke incl. auth smoke) must be green on the
   exact commit being released.

## 5. Review triggers (re-open this record)

- Intended-use change (autonomy, direct patient-facing output, therapy
  decision support).
- Any prospective-validation partnership or regulatory submission.
- Any S1/S2 incident per `SOP_INCIDENT_RESPONSE.md`.
- Annual review even if nothing changes.

## 6. Signatures

| Role | Name | Signature | Date |
|---|---|---|---|
| Operator of record (author) | ____________________ | ______________ | 2026-10-07 |
| Independent reviewer (required at first external deployment; not yet engaged — see `EXTERNAL_PATHWAY.md` E2.2) | ____________________ | ______________ | ______ |
