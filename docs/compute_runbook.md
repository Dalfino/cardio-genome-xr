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
