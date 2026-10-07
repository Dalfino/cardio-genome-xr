# External Pathway — What This Project CANNOT Do Alone

> Companion to `DEPLOYMENT_READINESS.md`. That file tracks what we can verify
> from this repo. This file lists everything that requires **you** (the
> operator) to involve a third party: regulators, accreditation bodies,
> auditors, vendors, partners, counsel, or paid infrastructure.
>
> Last updated: 2026-10-07. Regulatory facts dated as of writing — verify
> with counsel before spending money; rules move.

## How to read this

Every item has: **who you involve**, **why**, **rough cost (USD, 2026)**,
and **what the repo already prepared** (so you never pay someone to rebuild
what exists). Items are grouped into phases on the critical path. None of
these require giving up the discipline-competition thesis; they are the
price of the *deployment* claim, which was always going to be institutional.

---

## Phase 0 — Decisions and credibility ($0, solo-able, mostly done)

| # | Item | Who you involve | Why | Cost | Repo already prepared |
|---|---|---|---|---|---|
| E0.1 | Finalize intended-use statement + claims boundaries | Nobody — decision | Every later step keys off it (device vs CDS vs LDT component) | $0 | Draft in `IEC_62304_SDLCP.md`; RUO banners everywhere |
| E0.2 | IEC 62304 safety-class decision, signed | Nobody — decision | Class A/B/C sets the rigor bar for everything | $0 | **C17 (done 2026-10-07)**: signed decision record |
| E0.3 | OSF pre-registration deposit | OSF account (10 min, free) | External timestamp on the benchmark + kill criteria = the discipline claim | $0 | C14 deposit bundle in `docs/research/` |
| E0.4 | CardioVarBench paper submission | Journal / preprint server | Peer review is the cheapest external validation that exists | $0 | PAPER_A.md outline + all exports |

## Phase 1 — Advisors and legal ($8k–25k)

| # | Item | Who you involve | Why | Cost | Repo already prepared |
|---|---|---|---|---|---|
| E1.1 | Regulatory-affairs consultant | Independent RAC (or fractional firm) | Pathway decision (below) + submission-readiness gap list. You want 20–40 h at $150–300/h | $5k–12k | Full SDLCP, risk register, V&V summary, traceability — the deliverables they normally bill weeks to create |
| E1.2 | FDA pathway decision | RAC (+ optional FDA Pre-Sub) | See "FDA" section below. The fork: 510(k) vs De Novo vs LDT-component. Pre-Sub (Q-Sub) meeting is free | $0–12k | Intended-use drafts, evidence table, benchmark record |
| E1.3 | IP / data-license counsel | Healthtech IP attorney | License stack review: gnomAD (research-only terms), CADD (non-commercial free / commercial paid), AlphaMissense (CC-BY-NC-SA), ESM-2 (MIT ok), ClinVar (public domain), AlphaFold (CC-BY ok) | $3k–10k | `LICENSE_AUDIT.md` with every source's terms + license fields in SBOM |
| E1.4 | Business entity + insurance | State filing + broker | LLC/C-corp, E&O + cyber liability policies | $1k–4k/yr | — |
| E1.5 | Lab-partner conversations | Molecular lab directors (hospital/reference/academic) | Everything clinical runs through a lab relationship (see CAP/CLIA). Start with 1–3 LOIs | $0 | Evaluation-partner offer: reproducible $0-cost engine, FHIR output, demo pack |

## Phase 2 — The clinical relationship ($20k–80k)

| # | Item | Who you involve | Why | Cost | Repo already prepared |
|---|---|---|---|---|---|
| E2.1 | CLIA-lab validation study | Partner lab (CAP-accredited, CLIA-certified) | The software enters patient care as a validated component of the lab's assay — under lab director sign-off, not as a standalone device | Lab's budget | Validation-plan template + V&V package (C19), SOP set (C15/C16), HITL protocol, report sign-off block |
| E2.2 | Lab director ownership | ABMGG / MGP-boarded MD/PhD | 42 CFR 493.1441 et seq. — the director owns the validation and results release | Retainer / equity | HITL SOP defines the disagreement protocol (C16) |
| E2.3 | IRB + Data Use Agreements | Partner's IRB office | If the validation study is research-intended or touches retrospective cases | $0–5k | Deterministic de-identified pipeline (no PHI by design), audit trail |
| E2.4 | Usability / human-factors study | 5–8 genetic counselors + lab staff (IEC 62366-1 summative) | Required for any device-route submission; also finds real UX defects | $10k–40k if outsourced | Clinician quickstart (C16) is the study's training material |

## Phase 3 — Certifications, audits, servers ($30k–150k+, mostly only if selling commercially)

| # | Item | Who you involve | Why | Cost | Repo already prepared |
|---|---|---|---|---|---|
| E3.1 | ISO 13485 (device QMS) — only on the device route | Registrar (BSI, TÜV, SGS…) | Certification cycle 3 yrs; needed for 510(k) commercialization maturity + EU | $15k–40k/cycle | QMS document spine: SOPs, V&V, risk file, traceability, release process with SBOM |
| E3.2 | EU IVDR (Class IIa/IIb software) | Notified Body | Selling in EU. Also UKCA (UK) / MDSAP (Canada) | €50k–150k+ | Same QMS spine + IEC 62304/14971/62366 artifacts |
| E3.3 | Penetration test | Third-party pentest vendor | FDA cyber plan (524B) + any hospital procurement will demand it | $5k–20k | Threat model, gitleaks+pip-audit CI, SBOM per release, auth default-on + rate limiting (C8, 2026-10-07) |
| E3.4 | SOC 2 Type I → II | CPA firm + compliance tooling (Vanta/Drata) | What enterprise/hospital procurement actually asks SaaS vendors for | $10k–30k/yr | Controls already evidenced: secret hygiene, dependency CVE scanning, SBOM, audit logging, DR runbook |
| E3.5 | HIPAA stack | Cloud vendor BAA (AWS/Azure/GCP) + your Security Risk Analysis | Only if PHI ever flows through hosted infra. Our design keeps PHI out of the engine entirely (de-identified variant strings in, evidence out) — keep it that way and this shrinks to a BAA + SRA | $0–5k | PHI-flow doc (A5.6), incident + data-retention SOPs (C15) |
| E3.6 | Production servers + SLA | Cloud or on-prem at the lab | Two viable models: (a) **on-prem inside the hospital network** (their servers — most common for CAP labs, dodges BAA/PHO), (b) cloud SaaS under BAA. Either way: uptime 99.5%+, backups, DR (RPO/RTO), on-call | $200–2k/mo | docker-compose mesh (9/9 healthy), monitoring/drift plan, restore runbook tested by repeated disaster |
| E3.7 | 21 CFR Part 11 e-signature process | Notarized/controlled process (institutional) | If report sign-off is electronic rather than wet-ink | Process cost | Sign-off block in reports (C16) is the technical hook |

---

## FDA — the decision, spelled out

Three realistic routes for a variant-evidence engine, in ascending cost/order:

1. **LDT component (cheapest, fastest).** The engine runs inside a
   CLIA-certified lab as part of a laboratory-developed test. FDA does not
   clear LDT components under current enforcement discretion (the 2024
   final rule that would have phased this out was vacated by a federal
   court in March 2025; the VALID Act never passed — *verify with counsel,
   this is a moving target*). Your obligations shift to CLIA/CAP and the
   lab director. **This is the route the current artifacts target.**
2. **510(k) clearance.** As a standalone clinical variant-interpretation
   software, likely Class II with predicates existing in the
   variant-annotation space. Fees: ~$24k standard / ~$6k qualified small
   business (FY2025-ish; check current MDUFA table) + eSTAR + 524B cyber
   package. Timeline: months of prep + 90-day review. Only needed if
   selling outside the LDT wrapper.
3. **De Novo.** If no predicate is defensible. Longer, costlier; unlikely
   to be the right first move.

**What FDA will want that the repo already generates:** software
description + architecture (docs/architecture.md), risk analysis (ISO 14971
register), SDLCP (IEC 62304), V&V summary (C19), cybersecurity documentation
(threat model + SBOM + patch policy — 524B requires an SBOM, which CI
already produces per build), usability file (needs E2.4), and labeling
(evidence-pack report = the labeling skeleton).

## CAP / CLIA — what "cpacs" needs, concretely

The lab partner must hold CLIA certification and (for credibility) CAP
accreditation. Our software enters as a *validated informatics component*
of their assay, which means:

- **Analytic validation** of the bioinformatics pipeline per CAP Molecular
  Pathology checklist (MOL.30000-series + NGS informatics items):
  accuracy, precision/reproducibility, report range, reference range,
  establish performance specs — the lab director signs the summary.
- **42 CFR 493.1255/1256**: procedure manual (our SOP set maps to it),
  QC, and the director's review. **Personnel**: qualified director
  (ABMGG/MGP), testing personnel with appropriate credentials.
- **Proficiency testing** enrollment for the assay (external PT provider —
  the lab's existing program covers it).
- **Documentation the lab will demand from us on day 1** (all exist or
  land this session): validation plan, V&V summary, version-controlled
  release with SBOM, restore/DR runbook, incident SOP, HITL SOP,
  change-control (git history + CHANGELOG is the raw material), training
  materials (clinician quickstart).

## Servers — the honest fork

- **On-prem at the lab (recommended first deployment):** docker-compose
  mesh ships with the repo; a single 16-core box with 64 GB RAM runs all
  9 services. No PHI egress, no BAA, hospital IT owns the box. Our
  monitoring/drift plan documents what their IT must hook up.
- **Cloud SaaS (later):** BAA-backed AWS/Azure/GCP, HIPAA-eligible
  services only, SOC 2 before enterprise procurement, real SLA + on-call.
  Do not start here.

## What this session (2026-10-07) closed so the gap is ONLY the items above

C17 IEC 62304 signed classification record · C15 incident-response +
data-retention SOPs with tabletop drill · C16 HITL SOP + report sign-off
block + clinician quickstart · C19 V&V summary compilation · C8 auth
default-on + per-service rate limiting. After this, every remaining red
item in `DEPLOYMENT_READINESS.md` is `[institutional]` — i.e., on this
page, not in the codebase.
