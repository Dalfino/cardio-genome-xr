# SOP — Human-in-the-Loop Review & Sign-off (CGX-HL-01)

> Status: v1.0, 2026-10-07 (C16). This SOP is the RC3 risk control the IEC
> 62304 Class B decision depends on (`IEC_62304_CLASSIFICATION_RECORD.md`).
> At research stage, "reviewer" = the operator; at deployment, "reviewer" =
> a qualified molecular scientist acting under the lab director's authority.

## 1. The rule

**The engine never releases anything. A qualified human always does.**
Engine outputs are advisory evidence packs; the reviewer's judgment is the
product. No ACMG classification, calibrated probability, or report leaves
the system as a conclusion without reviewer sign-off, and the reviewer can
always overrule the engine — in either direction — with a recorded reason.

## 2. What the reviewer sees (the evidence pack)

Per variant: parse result; gene + inheritance context; every ACMG code
fired **with its provenance** (which source, which value, which threshold);
calibrated pathogenicity probability with its feature vector; frequency
domain caveat (exome-only AN); honest `unavailable` labels where evidence
is absent; deterministic sha256; RUO banner. Interpretation guide:
`docs/CLINICIAN_QUICKSTART.md`.

## 3. Review workflow

1. Run the batch → packs render (deterministic, byte-identical on re-run).
2. Reviewer evaluates each variant against their own expertise + local
   standards; the engine's codes and probability are inputs, not votes.
3. Reviewer records: agree / disagree-upgrade / disagree-downgrade /
   insufficient-evidence, plus a one-line rationale.
4. Sign-off block (see §4) completed on the report; the completed report +
   decision are written to the audit trail.
5. Signed packs are immutable records; corrections are NEW versions with
   the correction reason visible (never edit a signed report).

## 4. Disagreement protocol

- **Single disagreement**: reviewer's call is final; rationale recorded;
   variant ID added to the disagreement log.
- **Pattern trigger**: ≥3 disagreements of the same code-type per quarter
   (e.g., PM2_supporting repeatedly over-called on low-AN variants) →
   mandatory calibration review (inspect feature distribution on the
   disagreeing set; check `MONITORING_DRIFT.md` drift surfaces) before the
   next batch.
- **Suspected engine defect**: raise per `SOP_INCIDENT_RESPONSE.md`
   severity ladder (wrong evidence = S1 even if the reviewer caught it).
- The disagreement log is the highest-value dataset this project can
   accumulate toward prospective validation (E2.1 of `EXTERNAL_PATHWAY.md`).

## 5. Sign-off block (rendered on every report since 2026-10-07)

```
REVIEWER SIGN-OFF (required before any use)
  Reviewer name / credentials: ______________________
  Reviewer decision:  [ ] agree   [ ] upgrade   [ ] downgrade   [ ] VUS/insufficient
  Rationale (1 line): _______________________________
  Date / signature:   _______________________________
  Engine output is ADVISORY. This signature, not the engine, is the record.
```

Un-signed packs are watermarked `DRAFT — NOT REVIEWED` by the renderer.

## 6. Qualifications & training (deployment stage)

Reviewer: molecular genetics/genetics-pathology qualified per the partner
lab's personnel requirements (42 CFR 493 subpart M; ABMGG/MGP or
lab-defined equivalent). Training on this engine: read
`CLINICIAN_QUICKSTART.md` + run the demo batch; first 20 reviews
second-read by the lab director or designate. Records of training are held
by the lab (A3.5 readiness item — institutional).
