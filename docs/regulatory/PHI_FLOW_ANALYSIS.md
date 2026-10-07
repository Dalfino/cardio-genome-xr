# PHI Flow Analysis — CardioVar deployment context (A5.6)

> Status: solo-drafted 2026-10-07. Scope: **mapping for a future clinical
> deployment**. The research repository today contains **no PHI** — inputs are
> public variants, and outputs are deterministic evidence packs. This document
> answers the question a security reviewer will ask first: *"if this engine
> were deployed in a lab, where would PHI go, and what already protects it?"*
>
> Companion documents: `CYBERSECURITY_THREAT_MODEL.md` (STRIDE-lite),
> `SOP_DATA_RETENTION.md` (6-class inventory + retention),
> `IEC_62304_CLASSIFICATION_RECORD.md` (RC1–RC7 risk controls),
> `EXTERNAL_PATHWAY.md` (who must sign what before any PHI touches the system).

## 1. What becomes PHI in a deployment (and what does not)

| Element | Research repo (today) | Clinical deployment | Classification |
|---|---|---|---|
| Variant HGVS strings (e.g. `NM_000257.4:c.1208G>A`) | Public ClinVar seeds | Patient-derived germline variant | **PHI** (identifiable when paired with the submission) |
| Submission envelope (variant + order metadata) | Absent | Patient/order identifiers | **PHI** — must be stripped at ingress or never sent |
| Evidence pack output (HTML/JSON + SHA) | Deterministic, public-data-derived | Derived from PHI input | **PHI-linked** (safe-harbor does not apply to a 1-variant report) |
| Audit log (`logs/audit.jsonl`: who/what/when) | Subjects are local reviewer IDs | Subject = staff identity; resource = variant | **PHI-linked** (who-run-which-variant is linkage data) |
| Feature/model caches (`data/cache/**`) | Public-data keyed | Keyed by variant content hash | **PHI-derived** if variant strings appear in keys/logs |
| Public data spine (MANE/UniProt/ClinVar/AFDB/gnomAD) | Public, hash-pinned | Unchanged | Not PHI (integrity-controlled, not confidentiality-controlled) |
| Model weights, calibration, code | Public | Unchanged | Not PHI |

**Ingress principle (the load-bearing rule):** the engine is designed as a
*stateless evidence function* — variant in, evidence out, no patient
registry, no demographics store, no names/DOB/accession numbers anywhere in
the request schema (`VariantIn`: id, hgvs, gene, protein, condition, coords).
The deployment MUST keep it that way: **the only patient-derived datum that
ever enters is the variant itself**, and the only identifier the client may
send is a client-side pseudonym in `id` (documented in
`CLINICIAN_QUICKSTART.md`).

## 2. Flow map (deployment context)

```
Lab client (EHR/LIS integration, TLS)
  │  Bearer token (CGX_API_TOKEN); per-IP rate limit 120/60
  ▼
Orchestrator (single node, 1 uvicorn worker — the documented unit)
  │  auth dependency (fail-closed default)          [control C-AUTH]
  │  audit JSONL append (who/what/when/why)         [control C-AUDIT]
  │  in-process fan-out to the 8 services — NO network hop, NO PHI egress
  ▼
  ├── variant-ingest      (parse; strict grammar; length caps)
  ├── gene-panel / seqmap (public reference data)
  ├── esm-scorer          (model cache keyed by content hash)
  ├── structure-mapper    (public structures)
  ├── splice-scorer       (rules)
  ├── frequency-annotator (gnomAD slice / cached golden slice)
  ├── acmg-aggregator     (deterministic rules)
  └── report-builder      (deterministic HTML/JSON pack + SHA256)
  ▼
Evidence pack → returned over the SAME TLS response. Not written to disk by
default (packs are generated on demand; `make demo` writes them for the
public golden set only — that path is disabled in deployment).
```

PHI never crosses the trust boundary to external APIs in deployment mode:
`CGX_OFFLINE=1` (the documented deployment posture) makes the frequency
annotator serve from the local spine and REFUSES live gnomAD. The external
APIs (Ensembl/UniProt/NCBI/gnomAD GCS) are contacted only by batch scripts on
public data during spine rebuilds, never with patient variants.

## 3. Store-by-store disposition

| Store | PHI content | Retention (per SOP_DATA_RETENTION) | Controls today | Deployment gap |
|---|---|---|---|---|
| `logs/audit.jsonl` | staff subject + variant (linkage) | Class 3 (6 y, incident reconstruction) | append-only, thread-safe, fail-loud | file permissions + integrity monitoring + access review cadence |
| `data/cache/**` | variant-derived content hash keys | Class 4 (rebuildable; purge on redeploy) | content-addressed, atomic writes | disk encryption; purge procedure at decommission |
| Evidence packs | PHI-linked output | Class 2 (delivered to requester; not retained server-side) | not persisted in serving mode | none if mode is kept |
| Public spine | none | Class 1 (public, hash-pinned) | sha256 manifest, CI-verified | n/a |
| OS/page memory | transient PHI-derived values | n/a | — | memory not zeroized on exit (single-tenant VM mitigates; document at deployment) |

## 4. HIPAA Security Rule — technical safeguards mapping (45 CFR 164.312)

| Safeguard | Where we stand | Evidence |
|---|---|---|
| 164.312(a)(1) Access control | **In repo**: fail-closed bearer auth on all 9 services, boot refuses without token, unique token per deployment, rate limiting per IP | `cgen_core/auth.py`, `ratelimit.py`; CI mesh-auth smoke; 310+ tests |
| 164.312(b) Audit controls | **In repo**: append-only JSONL audit on every pipeline run/report with subject+resource+outcome; engine version per record (C20) | `cgen_core/audit.py`, `scripts/incident_scope.py` |
| 164.312(c)(1) Integrity | **In repo**: sha256-pinned data spine (manifest-verified on restore), deterministic byte-identical outputs, report SHA256, golden parity drift-guard | `data/manifest.json`, parity tests |
| 164.312(e)(1) Transmission security | **In repo**: TLS termination is the deployment reverse proxy's job; the documented compose mesh is localhost-only | `docker-compose.yml`; runbook |
| 164.312(a)(2)(iv) Encryption at rest | **GAP — institutional**: needs the deployment environment (encrypted volumes, key management) — cannot be provided by application code alone | EXTERNAL_PATHWAY Phase 3 |
| Person/entity authentication (164.312(d)) | **Partial**: single shared token today; per-reviewer identity needs the identity layer of the deployment (SSO/LDAP) — designed for, not built | EXTERNAL_PATHWAY Phase 2/3 |

## 5. Findings and honest verdict

1. **The architecture is PHI-minimal by construction** — a stateless evidence
   function with a one-field PHI ingress (the variant) and no patient data
   store. This is the strongest structural privacy control we have: there is
   no demographic database to breach because it does not exist.
2. **The remaining PHI risk concentrates in two artifacts** (audit log,
   caches) plus the deployment environment (disk, network, identity). All
   three are institution-side and are already line-itemed in
   EXTERNAL_PATHWAY.md Phases 2–3 with costs.
3. **What is green today**: auth, audit, integrity, transmission posture,
   retention SOP, incident scoping (C20 — the audit log is now machine-
   scoped in minutes, which is exactly the S1 partner-notification input).
4. **What stays red until institutional engagement**: encryption at rest,
   workforce identity integration, formal security risk analysis sign-off
   (this document is the input, not the signature), and the BAA itself.
5. **One in-repo hardening item queued from this analysis**: the audit log
   records the variant HGVS in `resource`/`detail.variants`. For deployments
   that consider variant-level linkage too rich for the default audit, add a
   `CGX_AUDIT_VARIANT_DETAIL=hash` mode (record sha256 of the variant list,
   full detail only on incident unlock). Filed as a backlog item — not
   silently added, because it weakens the C20 scoping ability and that
   trade-off needs an explicit decision at deployment time.
