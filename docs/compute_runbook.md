# Compute Runbook — free-tier fleet (hard constraints)

> Doctrine: free-tier compute only. Any plan needing a paid GPU is a wrong
> plan. Log every session's spend below. Never start a job that cannot finish
> inside one session window; chunk + resume everything.

| Resource | Role | Quota |
|---|---|---|
| Local mid-tier computer | Orchestration, CPU geometry (structure-mapper), reports, tests | Owned |
| Kaggle | ESM-2 3B fp16 inference (T4 16GB); FNO training (Track B) | 30 h/wk × 2×T4; 30 h/wk × 4 CPU cores |
| GitHub Codespaces | Data prep, tests, CI, docs | 120 core-h/month |
| HF Spaces (+PRO) | Public demo of the evidence-pack report | ZeroGPU tier |
| Modal | A100 bursts if Kaggle windows don't fit | $30/month credits |
| Vast.ai (optional) | Emergency GPU ~$0.20/h | ~$20–50 total budget |

**Phase A realistic GPU total: < 15 T4-hours for the whole v0** (one cached
ESM-2 pass per panel protein; ~82 proteins, one forward pass per residue).

## Rules

1. Checkpoint after every stage to persistent storage (Kaggle Datasets / repo
   LFS for small artifacts). Caches are content-hashed → crashed jobs resume,
   never redo.
2. All heavy jobs: chunk size set so any chunk fits one session window.
3. Weekly spend logged below (agent responsibility).

## Spend log

| Week | Resource | Hours | Purpose | Notes |
|---|---|---|---|---|
| 2026-W40 | local | ~2 CPU-h | Scaffold + tests | Phase 0/A1, no GPU |
| 2026-W40 | local | ~3 CPU-h | A2 services + feature table (47s SASA pipeline) | Phase A2, no GPU |
| 2026-W40 | dev sandbox | ~0.2 CPU-h | Data re-fetch (ClinVar 450MB resumable; AFDB 13 PDB) | sha256 reproduced byte-identical |

## ESM-2 Kaggle pass procedure (A2 tooling — ready)

1. Local: `make export-seq` → `eval/exports/panel_sequences.fasta`
   (13 proteins / 10,728 residues as of 2026-09-29).
2. Local: `make esm-plan` → dry-run budget (golden set: 11 proteins,
   37 positions ≈ **0.92 T4-h**; whole-panel v0 extrapolates to < 15 T4-h).
3. Upload FASTA + `eval/reports/golden_features.json` as a Kaggle Dataset
   (e.g. `cgx-sequences`); attach to a T4×2 notebook.
4. Notebook: `pip install torch transformers`, run
   `scripts/kaggle/esm2_pass.py --fasta .../panel_sequences.fasta --golden
   .../golden_features.json --model facebook/esm2_t36_3B_UR50D --out
   esm2_scores.jsonl` (script also lives in the repo; copy it into the
   dataset alongside the FASTA).
5. Download `esm2_scores.jsonl` + `.meta.json`; local:
   `python scripts/import_esm_scores.py esm2_scores.jsonl` → cache merge +
   registry revision pin.
6. Log the pass's `gpu_seconds` in the spend table above (meta file carries it).

## Kaggle ESM-2 pass — actuals + procedure (updated 2026-09-30)

**Spent so far:** 2 passes, 36 GPU-seconds total (0.010 T4-h of the <15
T4-h project budget). esm2_t36_3B on T4 16 GB fp16 handles the golden
proteins comfortably; the longest (MYH7 1,935 aa) is not close to the
context limit.

**Procedure (verified twice end-to-end):**
1. `make export-seq` → `eval/exports/panel_sequences.fasta`.
2. Build/re-version the Kaggle dataset `aminurhakim/cgx-sequences`
   (files: panel_sequences.fasta, golden_features.json, esm2_pass.py;
   `kaggle datasets version -p <staging> -m "..."`).
3. Wait for `kaggle datasets status` → ready (60 s is usually enough).
4. `kaggle kernels push` (script kernel, enable_gpu + enable_internet).
   NOTE the current dataset mount layout:
   `/kaggle/input/datasets/<owner>/<slug>/` (legacy
   `/kaggle/input/<slug>/` is kept as a fallback in kernel.py).
5. Poll `kaggle kernels status`; on COMPLETE, `kaggle kernels output`.
6. `python scripts/import_esm_scores.py <scores.jsonl>` → DiskCache (real
   backend keys; stub entries never overwritten) + registry revision pin.
7. `make features && make evidence` — the tables now carry real scores.

**Whole-panel pass planning (next):** all 82 proteins, every ClinVar
missense position in the train split (~15k positions) — estimate ≲ 3.5
GPU-h at the measured 0.4 s/position (plan says well under the 15 T4-h
budget; the planner in `esm2_pass.py --dry-run` recomputes it exactly).
Single kernel run: split into 2-3 kernels by chromosome batch if the
9-hour interactive limit bites.

## Remote push procedure (PAT never stored)

The GitHub PAT is supplied by the user per session and used ONLY in an
ephemeral push URL (never written to git config, files, or logs).

**IMPORTANT (2026-10-01):** the local git toplevel is the WORKSPACE
(/home/z/my-project), and this project lives under
`download/cardio-genome-xr/` — so a plain `git push main` would push the
whole workspace (old projects included) and MUST NOT be used. The remote
(Dalfino/cardio-genome-xr) is a standalone repo whose root is the XR root.

Procedure with the PAT in hand (from the workspace root):

```bash
# 1) verify the remote state first (never blind-force):
git ls-remote https://<PAT>@github.com/Dalfino/cardio-genome-xr.git

# 2) build a standalone history for the XR subtree:
git subtree split -P download/cardio-genome-xr -b cgx-standalone

# 3) push it (use --force-with-lease ONLY if ls-remote shows the remote
#    matches the previous session's state, i.e. no foreign commits):
git push https://<PAT>@github.com/Dalfino/cardio-genome-xr.git cgx-standalone:main

# 4) cleanup:
git branch -D cgx-standalone
```

Note: subtree-split rewrites SHAs (different parent history), so the remote
history will be replaced by an equivalent-content one. If preserving the
original remote SHAs matters, instead clone the remote, copy the working
tree over it, and commit there.

v0.3.0 (commit 1ebbc7a, workspace repo) is ready; CI (tests + coverage
gate + SBOM + gitleaks + pip-audit) runs on push.

## AlphaMissense eval-only baseline fetch chain (C11 — added 2026-10-07)

The filtered AlphaMissense table is gitignored (derived, cc-by-nc-sa,
eval-only). Restore chain (~3 minutes at 14 MB/s egress):

```bash
# 1) fetch the single public GCS snapshot to the cache dir (never committed)
mkdir -p data/cache/alphamissense
curl -s --retry 3 -o data/cache/alphamissense/AlphaMissense_aa_substitutions.tsv.gz \
  "https://storage.googleapis.com/dm_alphamissense/AlphaMissense_aa_substitutions.tsv.gz"
gzip -t data/cache/alphamissense/AlphaMissense_aa_substitutions.tsv.gz   # integrity

# 2) filter to the panel's UniProt accessions (zcat + grep -F, C-speed)
bash scripts/filter_am_local.sh
#    -> data/alphamissense/panel_aa_substitutions.tsv.gz + .meta.json
#    (2,013,354 canonical rows / 82/82 accessions as of 2026-10-07;
#     source sha256 in the meta; license cc-by-nc-sa, eval-only)

# 3) join to the frozen benchmark + AUROC comparison (circularity caveat in
#    the export itself)
python scripts/alphamissense_baseline.py
#    -> eval/exports/alphamissense_baseline.json (committed)
```

The snapshot is UniProt-keyed (uniprot_id, protein_variant, am_pathogenicity,
am_class) — NOT the ENST/genomic file; the join runs through
(acc, pos_uniprot, wt, mt) with wt-verification against the committed
UniProt sequences (0 mismatches on 7,895/7,934).

## Ancestry AF sensitivity fetch (C10 ancestry half — added 2026-10-07)

`scripts/ancestry_af_sensitivity.py` samples the frozen benchmark (seed
20260101), resolves coordinates via NCBI eutils SPDI (cached under
data/variant_coords/clinvar_cache), and range-fetches per-subpopulation AFs
from the gnomAD v4.1 exomes bucket (tabix indexes cached under
data/cache/tabix — first run pays one multi-MB index per chromosome, ~12 s
per variant; resumable via data/cache/ancestry_checkpoint.json, re-run until
the progress line reaches n/n). Export:
eval/exports/ancestry_af_sensitivity.json (committed, post-hoc labeled).
