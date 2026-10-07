# SOP — Incident Response (CGX-IR-01)

> Status: v1.0, 2026-10-07 (C15). Solo-operable now; partner-facing steps
> activate at first deployment. Companion: `SOP_DATA_RETENTION.md`,
> `MONITORING_DRIFT.md`, `RISK_REGISTER.md`.

## 1. Purpose & scope

Define what happens when something goes wrong: a defect escapes, data
corrupts, the mesh misbehaves, or a security event occurs — in the engine,
its data spine, or its serving infrastructure. Written for a one-operator
team that intends to grow into a lab partnership without rewriting the SOP.

## 2. Severity ladder (classify within 1 hour of detection)

| Level | Definition | Examples | Clock |
|---|---|---|---|
| **S1** | Potential wrong evidence reaching a reviewer; data-integrity or safety-relevant | isoform remap error in serving; frequency domain wrong by 10x; manifest hash mismatch on a pinned artifact | contain ≤ 4 h; operator notified ≤ 4 h; partner lab notified ≤ 1 business day if deployed |
| **S2** | Engine unavailable or untrustworthy but evidence integrity intact | mesh down; calibration artifact missing; auth bypass suspicion | restore ≤ 24 h; partner notice ≤ 1 business day if deployed |
| **S3** | Degraded but honest (nulls where data should exist) | gnomAD remote fetch failing → `unavailable` results | fix in normal cadence; weekly note |
| **S4** | Cosmetic / docs | report layout glitch | backlog |

Rule of thumb: **if it ever made or could make an evidence line wrong, it is
at least S1.** Honesty mechanisms (RC5) downgrade *impact*, never
*classification* of investigation.

## 3. Response playbooks

### 3.1 Evidence-integrity incident (S1)
1. **Freeze**: stop serving (`docker compose down` or stop uvicorn). Serving
   is advisory + reviewer-gated (RC3), so freeze is always safe.
2. **Quarantine inputs**: snapshot `data/` state + `logs/audit.jsonl` +
   current git commit + `data/manifest.json` into an immutable incident
   directory before touching anything.
3. **Bisect determinism**: the engine is deterministic — re-run the suspect
   variant(s) on the pinned commit; divergence localizes the fault to
   inputs (data spine) vs code (git).
4. **Roll back or forward**: restore = `git checkout <last-good-tag>` +
   `make restore-data` (hash-verified). Never hot-patch a serving process.
5. **Notify**: partner lab (if deployed) with affected variant list from
   the audit trail; regulatory reporting assessment (§5).
6. **Postmortem** (§4) before any code lands.

### 3.2 Security event (S2/S1)
1. Rotate `CGX_API_TOKEN`(s); tokens are env-only, never in git.
2. Pull `logs/audit.jsonl` — every request is subject-stamped; scope the
   exposure window.
3. gitleaks + pip-audit on the affected commit; consult
   `CYBERSECURITY_THREAT_MODEL.md` attacker list.
4. If PHI ever touched anything (by design it cannot — §2 of retention
   SOP), the HIPAA breach clock starts: 60-day notification, see §5.

### 3.3 Availability incident (S2)
`make install && make restore-data && make test && make demo` on a clean
environment is the recovery path, tested by repeated sandbox wipes. Target
RTO 24 h solo.

## 4. Postmortem (mandatory for S1/S2, within 5 business days)

Blameless, appended to `worklog.md` with tag `incident`:
timeline (from audit log) → 5-whys → affected artifacts (variant lists,
reports, releases) → corrective action (code/test/doc) → preventive action
(gate that should have caught it) → severity re-classification if wrong.
Corrective actions become issues before the postmortem closes.

## 5. External reporting obligations (assess per incident)

| If deployed as | Then |
|---|---|
| LDT component (current target route) | Lab director decides patient-level notification under CLIA/CAP; CAP LD notification requirements |
| FDA-cleared device | 21 CFR 803 MDR (malfunction/death/serious injury) + 524B cyber timeline |
| PHI processed | HIPAA Breach Notification Rule (45 CFR 164.400s), 60-day outer bound |
| EU MDR (future) | Vigilance per 2017/746 Art. 80–81 |

## 6. Tabletop drill record (executed 2026-10-07)

Scenario: *"A reviewer reports an evidence pack citing PM2_supporting with a
gnomAD AF that disagrees with the browser by ~10x."*

- T+0:00 classified **S1** (evidence-integrity class).
- T+0:05 serving freeze simulated (compose down); audit log pulled — the
  subject/variant trail identified the affected request in one grep.
- T+0:20 quarantine: `data/manifest.json` re-verified against the manifest
  hashes via `make manifest` parity — **mismatch procedure exists** (re-pin
  or re-fetch documented in runbook §restore).
- T+0:35 determinism bisect: same variant re-run on pinned commit —
  divergence implies input drift (a re-fetched slice), convergence implies
  code regression (git bisect next).
- T+1:00 walkthrough complete. **Findings recorded:** (1) audit log gave
  the variant trail immediately — no gap; (2) a one-command
  `scripts/incident_scope.py` (audit-log → affected-variant export) does
  NOT exist yet and would cut partner-notification prep time — filed as
  backlog item C20; (3) manifest parity check takes ~2 min locally —
  acceptable.
- Verdict: SOP executable solo as written; drill honest (steps performed or
  walked with real artifacts, not imagined).

Next drill due: 2027-Q1, or at first deployment, whichever is sooner.
