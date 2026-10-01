# Model Card — ESM-2 3B (facebook/esm2_t36_3B_UR50D) as used in CardioGenome XR

> AI-governance record per NIST AI RMF-style documentation. The model is a
> THIRD-PARTY foundation model used as a feature extractor, not a classifier
> trained by us. This card records exactly how WE use it, its known limits in
> our context, and the guardrails around it.

## 1. Model identity

| Field | Value |
|---|---|
| Model | ESM-2 (Evolutionary Scale Modeling 2), 3B parameters, 36 layers |
| Source | https://huggingface.co/facebook/esm2_t36_3B_UR50D (MIT license) |
| Pinned revision | recorded per inference pass in `eval/exports/esm2_scores*.meta.json` |
| Registry entry | `data/model_registry.json` → `esm2_t36_3B_UR50D` |
| Type | Pretrained protein language model; masked-marginal scoring (zero-shot) |

## 2. Intended use in this system

- **Purpose**: compute a per-variant masked-marginal log-likelihood-ratio (LLR)
  for missense substitutions on the panel's full-length protein sequences.
  The LLR feeds the ACMG PS3_supporting (computational evidence) rule and the
  calibration feature set — always as ONE input among several, never alone.
- **Who uses the output**: the acmg-aggregator service (rule suggestions) and,
  after Phase A3 calibration, a fitted probability model. Outputs are advisory
  evidence for credentialed clinicians, never an autonomous classification.
- **Out of scope**: insertion/deletion/splice variants (not scored by ESM here),
  non-panel genes, standalone clinical decisions.

## 3. Quantitative summary (current state)

| Metric | Value |
|---|---|
| Real scores on golden set | 41 variants, 2 Kaggle T4 passes, 36 GPU-seconds |
| Coverage of golden missense | 40/46 resolved missense positions |
| Fabricated / placeholder values | 0 (stub rows exist only for plumbing tests and are ALWAYS labeled `is_stub=true`) |
| Calibration | NOT fitted — no probability is reported until the whole-panel pass + `fit_calibration.py` |

## 4. Known limitations (in our context)

1. **Domain shift**: ESM-2 was trained on UniRef50 sequences; cardiac
   sarcomeric/ ion-channel proteins are well-represented, but LLR calibration
   on ClinVar-curated variants may not transfer to novel VUS.
2. **Transcript/isoform sensitivity**: scores are computed on the structure
   (UniProt) sequence; MANE→UniProt coordinate truth is enforced via
   `cgen_core.seqmap` + residue verification, so isoform offsets are never
   silently absorbed into a score.
3. **Population bias**: training data over-represents well-studied organisms
   and residues; ancestry-stratified evaluation is planned as part of the
   Phase A3 benchmark (fairness audit pending — see RISK_REGISTER.md).
4. **No indel/splice support** in this pipeline; those variants rely on
   deterministic coordinate rules instead (never on ESM extrapolation).
5. **AFDB cutoff interaction**: FBN1/TTN/RYR2 have no AFDB structure; ESM
   scores for them use the cached UniProt sequence (scoring position mapping
   still residue-verified).

## 5. Guardrails we apply

- Model + revision pinned in the registry; every Kaggle pass records the
  exact revision, dataset snapshot, and hash in `.meta.json` sidecars.
- Real vs stub scores are segregated by cache key namespace; the feature
  builder REFUSES to import a stub score as real (leakage guard, tested).
- ESM LLR alone can never push a suggestion past `VUS` at current stage:
  PS3 is asserted only at supporting strength and only with the computed LLR
  attached as rationale.
- Kill criterion signed (STATE.md): if structure-aware features (incl. ESM)
  do not beat sequence-only baselines by the pre-registered margin on the
  time-split, the approach is parked — no post-hoc rescue.

## 6. Update policy

- A new ESM pass requires: same pinned model revision (or a NEW registry
  entry + explicit agreement measurement between revisions), feature-table
  rebuild, and evidence-table rebuild before any downstream artifact is
  considered current. The 650M fallback model is registered separately and
  must never be mixed with 3B scores in one table without an agreement
  study (registry note, brief §3.2).

## 7. Human oversight

- Every output artifact carries the RUO banner; a qualified human signer is
  required for any clinical use (none is currently permitted — see
  docs/DEPLOYMENT_READINESS.md).
