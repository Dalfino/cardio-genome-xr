# SOP — Data Retention & Deletion (CGX-DR-01)

> Status: v1.0, 2026-10-07 (C15). Companion: `SOP_INCIDENT_RESPONSE.md`,
> `LICENSE_AUDIT.md`, threat model. Governs every data class the project
> holds today or could receive at deployment.

## 1. Data inventory (what actually exists, 2026-10-07)

| Class | Contents | Where | PHI possible? |
|---|---|---|---|
| D1 Data spine | Public open data: ClinVar snapshot, MANE, UniProt, AFDB PDBs, gnomAD slices (research terms) | `data/`, sha256-manifested | No — variant-level public data |
| D2 Derived artifacts | Feature/evidence tables, calibration weights, benchmark exports | `eval/`, `data/calibration/` | No |
| D3 Caches | ESM scores, structure features, frequency lookups (regenerable) | `data/cache/` (DiskCache) | No |
| D4 Audit logs | Request records: subject token-holder label, variant IDs, outcomes | `logs/audit.jsonl` | **Variant IDs only.** If a deployment ever submits patient-linked identifiers as variant IDs → reclassified D6, see §4 |
| D5 Run records | Frozen benchmark/eval JSONs (immutable provenance) | `eval/exports/`, git-tracked | No |
| D6 (future) Case data | Any partner-lab submissions at deployment | — by design not accepted yet | Policy below |

## 2. Retention periods

| Class | Retention | Rationale |
|---|---|---|
| D1 | Replaced on refresh; previous snapshot hashes kept in git history indefinitely | Reproducibility of any published number |
| D2/D5 | Indefinite (git) | Frozen provenance; never rewritten (deletion of a frozen record is a new version + CHANGELOG entry, not a silent removal) |
| D3 | Evicted freely; regenerable from D1 + code | No retention obligation |
| D4 | Rolling 90 days locally; at deployment, **7 years** (aligned to lab-record norms), exported monthly to cold storage | Incident forensics + CAP/CLIA record expectations |
| D6 | Defined in the partner agreement BEFORE first case; default proposal: retain 7 years, delete on partner written request within 30 days | HIPAA/contractual |

## 3. Deletion procedure ("delete" means what, per class)

- **D3 cache**: `rm -rf data/cache/<namespace>` — safe anytime; regenerable.
- **D4 logs**: filter-and-rewrite script (backlog) or full file purge after
  export; purge is logged itself (a deletion that leaves no trace did not
  happen).
- **D5 frozen records**: never silently deleted. Deletion request →
  documented decision record + CHANGELOG entry naming the artifact + hash.
- **D6 case data**: partner request → (1) locate via audit trail, (2)
  purge from all stores incl. caches and backups within 30 days, (3)
  written confirmation with purge evidence, (4) deletion event in the
  audit log.

## 4. PHI policy (the load-bearing rule)

**The engine accepts de-identified variant descriptions only.** The API
contract (HGVS/VCF strings + optional gene/protein context) carries no
patient identifiers by design, and the RUO posture forbids clinical use.
If PHI is ever received (e.g., a partner pastes patient-linked IDs into
`variant_id`):

1. Treat as an **S2 security event** (`SOP_INCIDENT_RESPONSE.md` §3.2).
2. Quarantine the affected logs; do not propagate the identifiers into
   caches, exports, or git.
3. Notify the sender; purge per §3 (D6 procedure).
4. At deployment, the fix is contractual (BAA + input spec), not software.

## 5. Storage locations & residency

All current data lives in this repository / local machine / Kaggle
ephemeral kernels (Kaggle datasets used for scoring carry only protein
sequences + scores — D1/D3-equivalent, no case data). At deployment:
hospital on-prem (preferred, §E3.6 of `EXTERNAL_PATHWAY.md`) or BAA-backed
cloud; residency constraints are a partner-agreement item and must be
recorded here when known.

## 6. Review

Re-reviewed at first deployment and annually. Any period change requires a
new version of this SOP + CHANGELOG entry.
