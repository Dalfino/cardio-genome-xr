# IEC 62304 SDLCP Scaffold — CardioVar

> Position: CardioVar v1 is a **non-deployed research artifact** (advisory
> evidence packs for experts, public open data only) — it is not placed on the
> market and makes no medical claims, so IEC 62304 obligations are not
> triggered in v1. This scaffold exists so that IF a commercial/clinical path
> opens, the software life-cycle documentation already has a home and a
> history. Re-assess at every phase gate (see RISK_REGISTER, R1).

## 1. Software safety classification (working position)

- **Class A** (no injury possible) is NOT claimable for a variant-evidence
  tool; working position: if it ever becomes a regulated device, expect
  **Class B** with advisory-use risk controls. Do not design anything that
  would force Class C.

## 2. Software development plan (mapping to our process)

| 62304 clause | Our artifact |
|---|---|
| 5.1 Development planning | `docs/architecture.md` + phase gates in `STATE.md` |
| 5.2 Requirements | service docstrings + OpenAPI + `eval/` gates (requirements-as-tests) |
| 5.3 Architecture | `docs/architecture.md` (services + data flow) |
| 5.4 Detailed design | per-service module docs (grow with A2+) |
| 5.5 Unit verification | `pytest` suites per service (CI-enforced) |
| 5.6 Integration | orchestrator integration tests (Phase A4) |
| 5.7 Validation | CardioVarBench + calibration report (Phase A3) |

## 3. Problem records / maintenance

- Defects and deviations: `worklog.md` entries + `CHANGELOG.md`.
- Post-v1: dedicated issue tracker labels `safety`, `calibration`.

## 4. Open items

- [ ] Decide tool name + versioning scheme for any future released artifact.
- [ ] If deployed: SOUP list == SBOM (CI-generated from Phase A2).
- [ ] Usability engineering file (IEC 62366) only if a clinician-facing UI
      ships beyond the demo.
