# LICENSE_AUDIT — live table (keep current; CI checks NOTICE freshness from A2)

Verdict legend: **Engine** = may be a runtime component (permissive/swappable);
**Eval-only** = comparator in `eval/`, never runtime; **Blocked** = do not use.

| Asset | License | Verdict | Notes |
|---|---|---|---|
| ESM-2 (Meta, via HF) | MIT | Engine | Verify model card at first pin; pin revision + sha256 in model registry. |
| AlphaFold DB data | CC-BY 4.0 | Engine | Attribution required (see NOTICE). |
| ClinVar | Public domain (US Gov) | Engine | Record retrieval date + hash. |
| UniProt / Pfam | CC-BY 4.0 | Engine | Attribution required. |
| SpliceAI | MIT | Engine | Verify repo license at clone. |
| VariantValidator / Mutalyzer APIs | Open source, free APIs | Engine (optional) | Used for normalization cross-check; offline fallback exists. |
| gnomAD | Free for research; commercial needs partnership | Engine (research v1) — **keep swappable** | Abstract the AF source behind an interface; document swap path. |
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
