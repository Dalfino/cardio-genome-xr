# OSF deposit guide — C14 pre-registration (5 minutes)

> Everything on the engineering side is DONE. This page is the only manual
> step left for C14. Two options: **A (web UI, ~5 min, no token)** or
> **B (API, ~1 min, needs an OSF personal access token)**.

## What to deposit (files ready in this repo)

| File | Role |
|---|---|
| `docs/research/PREREGISTRATION.md` | The registration document (frozen sha256 `518ce709…`, recorded in `eval/exports/preregistration_frozen.json`) |
| `eval/exports/a3_benchmark.json` | Frozen benchmark record (sha256 prefix `e49cfeee18adfc9c`) |
| `eval/reports/time_split_refined.json` | Locked split (sha256 prefix `2448b76d98cc4087`) |
| `eval/exports/calibration_deploy.json` | Deployed calibration (sha256 prefix `8c107e4d8b3f220b`) |

**Title to use:**
`CardioVarBench: pre-registration (retrospective) — structure-aware vs sequence-only pathogenicity discrimination on an 82-gene inherited-cardiomyopathy panel`

**Description / abstract to paste:**
`Retrospective registration of an analysis plan locked in-git before unblinding (lock evidence: commit chain 87404a6 -> df91cea -> e02cb08, 2026-10-05). Primary contrast: structure-aware (ESM-2 3B + AlphaFold pLDDT/SASA/hotspot) vs sequence-only (ESM-2 3B LLR) logistic arms on a ClinVar time-split (train <=2023-12-31). Pre-registered verdict rule: claim advanced only if delta-AUROC >= 0.02 with 95% bootstrap CI excluding 0. Frozen result: delta-AUROC +0.0173 CI [0.0011, 0.0345] -> PIVOT_CANDIDATE (structure-aware claim not advanced). Includes calibration (ECE 0.040), sensitivity analyses, and labeled post-hoc items.`

**Keywords:** variant pathogenicity; protein language models; ESM-2; ClinVar; pre-registration; benchmark; cardiomyopathy; AlphaFold

**License:** CC BY 4.0 (the document). Do NOT upload gnomAD-derived or
AlphaMissense-derived data files (upstream terms: research-only / nc-sa);
the benchmark JSON contains only ClinVar/AFDB/ESM-derived metrics and
hashes, which is why the whitelist above stops at those four files.

---

## Option A — web UI (~5 minutes)

1. Log in at <https://osf.io> (the account you created).
2. Go to <https://osf.io/registrations> -> **New registration** (or the
   "Register" button on your profile's Registrations tab).
3. Template: choose **"Preregistration of a Secondary Data Analysis
   (Retrospective)"** if offered; otherwise **"OSF-Standard Registration"**
   (any template works — the document carries the substance; the honest
   "retrospective" labeling is inside the document itself, section "Registration type").
4. Fill: paste the **Title**, **Description**, and **Keywords** from above.
   Set license to CC BY 4.0 for the registration. Answer template questions
   briefly — the uploaded document is authoritative.
5. Upload the **4 files** listed above (drag and drop into the registration).
6. **Submit** (you can keep the project private/public as you prefer —
   "embargoed" is also fine; the DOI is issued either way).
7. Copy the registration URL / DOI back to the project:
   update `STATE.md` (field "Remote" or "Next actions") and
   `eval/exports/preregistration_frozen.json` -> add
   `"osf_registration_url": "..."` — then commit.

## Option B — API (~1 minute, needs a token)

1. Create a token: OSF -> Settings -> **Personal access tokens** ->
   New token -> scopes: `osf.full_write` (or at minimum registrations write
   + file write). Copy it.
2. From the repo root, run (paste your token where shown):

```bash
export OSF_TOKEN=<paste-token-here>
python3 scripts/osf_deposit.py --dry-run   # prints the exact calls it would make
python3 scripts/osf_deposit.py             # real deposit (creates project + uploads + wiki)
```

3. `scripts/osf_deposit.py` prints the project URL on success and records it
   in `eval/exports/preregistration_frozen.json` automatically. The formal
   "registration" step (one click: project -> Registrations -> New
   registration -> template -> submit) is done in the UI in ~60 s with all
   files already in place.

> The token is never written to git; the script reads it from the
> environment only (same policy as the GitHub PAT).

## After the deposit (either option)

- Record the DOI in `STATE.md` + `CHANGELOG.md`.
- The manuscript (`docs/research/CARDIOVARBENCH_DRAFT.md`) cites the
  registration in its availability section — fill the DOI placeholder there.
