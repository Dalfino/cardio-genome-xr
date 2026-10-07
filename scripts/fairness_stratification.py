#!/usr/bin/env python3
"""C10 — Fairness/robustness stratification v1 (post-hoc, labeled).

Stratifies the DEPLOYED model's held-out discrimination (esm-only
logistic-v2 is a monotone transform of the ESM LLR, so AUROC(llr) ==
AUROC(deployed)) over the locked v2 time-split test set:

  * bucket: test_new (first-classified 2024+) vs test_reclassified
  * ClinVar two-star review status (proxy for assertion quality)
  * gene (min cohort n >= 50; 81 ICC genes)

What this is NOT (honest limits, printed into the artifact):
  * NOT ancestry stratification — ClinVar labels carry no patient
    ancestry; the planned gnomAD subpopulation-AF-availability proxy
    requires a per-variant AF join that is still queued. This artifact is
    the robustness half of A1.5; the ancestry half remains open.
  * Post-hoc: computed after unblinding (2026-10-07) — labeled as such;
    never presented as pre-registered.
  * Deterministic: bootstrap CIs use a fixed seed (0) and n=1000.

Input : eval/exports/esm2_cohort_scores.jsonl (frozen whole-cohort pass)
Output: eval/exports/fairness_stratification.json (new artifact; frozen
        records are never mutated)
"""

from __future__ import annotations

import json
import random
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SRC = REPO / "eval/exports/esm2_cohort_scores.jsonl"
OUT = REPO / "eval/exports/fairness_stratification.json"

MIN_GENE_N = 50
BOOT_N = 1000
SEED = 0
POS_LABEL = "PLP"


def auroc(pairs: list[tuple[float, str]]) -> float | None:
    """Rank-based AUROC over (score, label); None if one class only."""
    pos = [s for s, y in pairs if y == POS_LABEL]
    neg = [s for s, y in pairs if y != POS_LABEL]
    if not pos or not neg:
        return None
    ranks: dict[float, float] = {}
    ordered = sorted(pairs)
    i = 0
    while i < len(ordered):
        j = i
        while j + 1 < len(ordered) and ordered[j + 1][0] == ordered[i][0]:
            j += 1
        avg_rank = (i + j) / 2 + 1  # 1-based
        for k in range(i, j + 1):
            ranks[ordered[k][0]] = avg_rank
        i = j + 1
    rank_sum_pos = sum(ranks[s] for s in pos)
    n_pos, n_neg = len(pos), len(neg)
    return (rank_sum_pos - n_pos * (n_pos + 1) / 2) / (n_pos * n_neg)


def boot_ci(pairs: list[tuple[float, str]], seed: int = SEED) -> list[float] | None:
    rng = random.Random(seed)
    n = len(pairs)
    if n == 0:
        return None
    vals = []
    for _ in range(BOOT_N):
        sample = [pairs[rng.randrange(n)] for _ in range(n)]
        a = auroc(sample)
        if a is not None:
            vals.append(a)
    if not vals:
        return None
    vals.sort()
    lo = vals[int(0.025 * len(vals))]
    hi = vals[min(int(0.975 * len(vals)), len(vals) - 1)]
    return [round(lo, 4), round(hi, 4)]


def stratum(pairs: list[tuple[float, str]]) -> dict | None:
    if not pairs:
        return None
    a = auroc(pairs)
    if a is None:
        return {
            "n": len(pairs),
            "n_pos": sum(1 for _, y in pairs if y == POS_LABEL),
            "auroc": None,
            "ci95": None,
            "note": "single-class stratum — AUROC undefined",
        }
    return {
        "n": len(pairs),
        "n_pos": sum(1 for _, y in pairs if y == POS_LABEL),
        "auroc": round(a, 4),
        "ci95": boot_ci(pairs),
    }


def main() -> None:
    rows = [json.loads(line) for line in SRC.open()]
    test = [r for r in rows if r["bucket"].startswith("test")]
    train = [r for r in rows if r["bucket"] == "train"]

    # Orientation is decided on TRAIN ONLY (the deployment convention):
    # damaging missense -> negative LLR, so the discrimination score is
    # -llr. Verified, never test-peeked.
    train_pairs_llr = [(float(r["llr"]), r["label"]) for r in train]
    train_auroc_llr = auroc(train_pairs_llr)
    sign = 1.0 if (train_auroc_llr or 0) >= 0.5 else -1.0
    train_auroc_signed = max(train_auroc_llr or 0, 1 - (train_auroc_llr or 0))

    def score(r: dict) -> float:
        return sign * float(r["llr"])

    by_bucket: dict[str, list[tuple[float, str]]] = defaultdict(list)
    by_star: dict[str, list[tuple[float, str]]] = defaultdict(list)
    by_gene: dict[str, list[tuple[float, str]]] = defaultdict(list)
    for r in test:
        pair = (score(r), r["label"])
        by_bucket[r["bucket"]].append(pair)
        by_star["two_star" if r["two_star"] else "not_two_star"].append(pair)
        by_gene[r["protein"].split("|")[0]].append(pair)

    genes = {g: stratum(p) for g, p in sorted(by_gene.items()) if len(p) >= MIN_GENE_N}
    gene_aurocs = {g: s["auroc"] for g, s in genes.items() if s["auroc"] is not None}
    spread = None
    if gene_aurocs:
        best = max(gene_aurocs, key=gene_aurocs.get)
        worst = min(gene_aurocs, key=gene_aurocs.get)
        spread = {
            "best_gene": best,
            "best_auroc": gene_aurocs[best],
            "worst_gene": worst,
            "worst_auroc": gene_aurocs[worst],
            "gap": round(gene_aurocs[best] - gene_aurocs[worst], 4),
        }

    doc = {
        "artifact": "fairness_stratification",
        "generated": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "post_hoc": True,
        "post_hoc_note": (
            "Computed 2026-10-07, after A3 unblinding — robustness analysis, "
            "labeled post-hoc per pre-registration discipline; never presented "
            "as pre-registered."
        ),
        "provenance": {
            "source": "eval/exports/esm2_cohort_scores.jsonl",
            "hf_revision_sha": rows[0]["hf_revision_sha"],
            "model": rows[0]["model_version"],
            "split": "locked v2 time-split (VCV LastEvaluated rule); test buckets only",
            "n_total": len(rows),
            "n_test": len(test),
            "score": "ESM-2 LLR, train-oriented (sign determined on TRAIN bucket only; "
            "damaging missense -> negative LLR, score = -llr); deployed "
            "logistic-v2 is monotone in LLR: identical AUROC",
            "orientation_check": {
                "train_auroc_raw_llr": round(train_auroc_llr, 4) if train_auroc_llr else None,
                "sign_applied": sign,
                "train_auroc_oriented": round(train_auroc_signed, 4),
            },
            "bootstrap": {"n": BOOT_N, "seed": SEED, "method": "percentile"},
        },
        "overall_test": stratum([(score(r), r["label"]) for r in test]),
        "by_bucket": {k: stratum(v) for k, v in sorted(by_bucket.items())},
        "by_two_star": {k: stratum(v) for k, v in sorted(by_star.items())},
        "by_gene_min_n": MIN_GENE_N,
        "by_gene": genes,
        "gene_spread": spread,
        "ancestry_stratification": "NOT DONE — no per-variant gnomAD join yet; "
        "the AF-availability proxy (A1.5 ancestry half) remains queued. ClinVar "
        "labels carry no patient ancestry; any future ancestry claim requires "
        "external cohorts (EXTERNAL_PATHWAY.md E2.x).",
        "limitations": [
            "ClinVar-as-truth bias inherited by every stratum",
            "two-star stratum is sparse on test (n=88) — CI is wide; treat as directional",
            "gene strata are observational, not causal: gene correlates with "
            "variant-class mix, corpus size, and ClinVar curation intensity",
        ],
    }
    OUT.write_text(json.dumps(doc, indent=2) + "\n")
    print(f"wrote {OUT}")
    print("overall test:", doc["overall_test"])
    print("by bucket:", {k: v["auroc"] for k, v in doc["by_bucket"].items()})
    print("by two_star:", {k: v["auroc"] for k, v in doc["by_two_star"].items()})
    if spread:
        print("gene spread:", spread)


if __name__ == "__main__":
    main()
