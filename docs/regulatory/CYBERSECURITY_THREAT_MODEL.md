# Cybersecurity Threat Model — CardioVar v1

> Scope: research artifact, public open data, no PHI. Model: STRIDE-lite,
  reviewed each phase gate.

## Assets

1. Public open datasets (integrity matters: manifests + sha256).
2. Model/feature caches (integrity matters — poisoning would corrupt evidence
   packs).
3. Service endpoints (availability + abuse).
4. Future: demo Space (public abuse surface).

## Trust boundaries

- Local services (localhost, dev) — no exposure by default.
- External APIs (Ensembl, UniProt, ClinVar, VariantValidator) — responses are
  inputs to our pipeline → **untrusted input**.
- Future public demo (HF Space) — fully untrusted users.

## Threats and controls (v1)

| Threat | Vector | Control |
|---|---|---|
| Tampering: poisoned download | MITM/altered upstream | HTTPS everywhere + sha256 manifests (`scripts/build_manifest.py`); CI verifies |
| Tampering: API responses drive pipeline | Malformed/shifted API schema | Defensive parsing; provenance recorded; validation_status surfaced per record |
| Spoofing: unauthenticated service use (later, multi-user) | — | Bearer auth now (CGX_API_TOKEN); JWT at orchestrator phase (A4) |
| DoS/abuse of external APIs | Our scripts hammering Ensembl/UniProt | Rate-limited, idempotent, resumable fetchers; retries with backoff |
| Repudiation | "who asked for this evidence pack?" | Audit JSONL on every request (who/what/when/why) |
| Injection: malformed HGVS/VCF payloads | Public demo later | Strict regex grammars in parser; length caps; no eval of input |
| Info disclosure: secrets | Repo leak | .env gitignored; no secrets in code; PAT policy inline-only |

## Open items

- [ ] A4: JWT issuance/rotation policy for orchestrator consumers.
- [ ] A2: SBOM + dependency-vulnerability scan in CI (pip-audit).
- [ ] Demo phase: HF Space rate limiting + output sanitization review.
