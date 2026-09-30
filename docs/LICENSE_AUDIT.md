# LICENSE_AUDIT — live table (keep current; CI checks NOTICE freshness from A2)

Verdict legend: **Engine** = may be a runtime component (permissive/swappable);
**Eval-only** = comparator in `eval/`, never runtime; **Blocked** = do not use.

| Asset | License | Verdict | Notes |
|---|---|---|---|
| ESM-2 (Meta, via HF) | MIT | Engine | Pinned in `data/model_registry.json` (3B primary / 650M fallback); revision hash recorded at first Kaggle download. Stub backend is ours, clearly labeled. |
| AlphaFold DB data | CC-BY 4.0 | Engine | Attribution required (see NOTICE). PDBs downloaded per gene; FBN1 entry currently 404 (documented). |
| ClinVar | Public domain (US Gov) | Engine | Record retrieval date + hash (sha256 in manifest, reproduced byte-identical). |
| UniProt / Pfam | CC-BY 4.0 | Engine | Attribution required. UniProt features (domains/sites) fetch lands at A3 prep. |
| SpliceAI | MIT | Engine | **Status: NOT YET INTEGRATED** — coordinate rules engine shipped (ours, deterministic); SpliceAI weights integrate later; no delta is fabricated meanwhile. |
| VariantValidator / Mutalyzer APIs | Open source, free APIs | Engine (optional) | Used for normalization cross-check; offline fallback exists. |
| gnomAD | Free for research; commercial needs partnership | Engine (research v1) — **keep swappable** | **Swapped-by-design: FrequencySource interface** (null/local/gnomad-api, one config change). API 403 from dev sandbox (WAF); live verify pending. |
| HPO / ClinGen / PanelApp | Open; per-resource nuances | Engine — verify per resource at first use | ClinGen validity ratings fetched via API where available. |
| SimVascular | BSD-family (verify at clone) | Engine (Track B) | — |
| FNO official repo | MIT | Engine (Track B) | — |
| DeepVariant | Apache-2.0 (verify at clone) | Deferred to Phase A5 | Most labs already produce VCFs. |
| REVEL / CADD / AlphaMissense / EVE | Research-only / NC | **Eval-only** | Baselines in `eval/` only — never runtime, keeps our chain clean. |
| Vascular Model Repository | Research w/ attribution (verify) | Engine (Track B) — verify before use | — |
| Ensembl REST / UniProt REST APIs | Free, open data | Engine (data fetching) | Rate-limited; scripts are idempotent + resumable. |

**Rules of engagement:**

1. Any new dependency or dataset enters this table BEFORE first use, with a
   license verdict.
2. Research-only/NC assets are physically isolated in `eval/` — CI fails if
   they appear in a service's import graph or requirements (gate lands A2).
3. Engine components must be permissive or swappable so a future commercial
   distribution remains possible.
4. NOTICE.md mirrors this table for anything actually bundled/downloaded.

## gnomAD v4.1 — public bucket slices (added 2026-09-30)

- Source: `gs://gcp-public-data--gnomad/release/4.1/vcf/exomes/` (also
  mirrored on S3 `gnomad-public-us-east-1`). Consumed via HTTP range
  requests with a pure-Python tabix reader; only per-variant slices are
  retrieved (KB-scale), never whole files.
- License: gnomAD data are free for research use, including production of
  derived scientific publications; commercial use requires a partnership
  with the Broad. Our artifacts (AF table + per-variant record hashes) are
  research-use; any future commercial path must re-source frequency data
  (the FrequencySource interface keeps this a config change, not a code
  change).
- Provenance: .tbi sha256 + slice record sha256 + bucket URL recorded in
  data/manifest.json and eval/reports/golden_frequencies.json.
