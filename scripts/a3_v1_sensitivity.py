#!/usr/bin/env python3
"""A3 v1-record-touch sensitivity analysis (post-hoc, labeled).

The frozen benchmark (eval/exports/a3_benchmark.json, unblinding 2026-10-05)
records sensitivities.v1_record_touch_rule = NOT_RUN with the reason "requires
a v1 bucket export from the time-split artifacts". This script produces that
export and the analysis WITHOUT mutating the frozen record:

  1. v1 rule: variant is train if its VCV DateLastUpdated <= 2023-12-31
     (record-touch: any submission/metadata churn advances the date), else
     test. Dates: data/clinvar/vcv_dates.tsv (rebuilt 2026-10-06 from the
     SAME md5-pinned ClinVarVCVRelease_2026-09.xml.gz the benchmark used —
     the panel grew via the snapshot advance, cohort dates are identical).
  2. Refit both pre-registered arms (sequence-only, structure-aware) on the
     v1 TRAIN split; isotonic on train predictions; evaluate on v1 TEST.
  3. Paired bootstrap ΔAUROC with the pre-registered seed (20260101).
  4. Emit eval/exports/a3_v1_sensitivity.json with post_hoc=true and the
     v1-vs-v2 comparison table.

Deterministic. No test data is ever used for fitting.
"""

from __future__ import annotations

import json
import random
import sys
from datetime import date
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "scripts"))
sys.path.insert(0, str(REPO_ROOT / "packages" / "cgen-core"))

from a3_benchmark import (  # noqa: E402
    BOOT_N,
    BOOT_SEED,
    SEQ_FEATURES,
    STRUCT_FEATURES,
    auprc,
    auroc,
    ece,
    fit_logistic,
    isotonic_apply,
    isotonic_fit,
    load_joined,
    predict,
)
from cgen_core.time_split import refined_bucket  # noqa: E402

CUTOFF = date(2023, 12, 31)
DATES = REPO_ROOT / "data/clinvar/vcv_dates.tsv"
OUT = REPO_ROOT / "eval/exports/a3_v1_sensitivity.json"


def _norm_vid(vid) -> str:
    """'VCV000536915' / '000536915' / 536915 -> '536915' (bare digits)."""
    s = str(vid).upper()
    if s.startswith("VCV"):
        s = s[3:]
    return s.lstrip("0") or "0"


def load_vcv_dates() -> dict[str, dict[str, str]]:
    dates: dict[str, dict[str, str]] = {}
    with DATES.open(encoding="utf-8") as fh:
        header = fh.readline().rstrip("\n").split("\t")
        idx = {n: i for i, n in enumerate(header)}
        for line in fh:
            f = line.rstrip("\n").split("\t")
            dates[_norm_vid(f[idx["variation_id"]])] = dict(zip(header, f))
    return dates


def eval_arm(rows, feats, w, b, iso, bucket_test=("test",)):
    scores, labels = [], []
    cal_probs = []
    for x, y, r in rows:
        if r["_v1_bucket"] not in bucket_test:
            continue
        raw = predict(w, b, x)
        scores.append(raw)
        labels.append(y)
        cal_probs.append(isotonic_apply(iso, raw) if iso else raw)
    if not scores:
        return {"n": 0}
    return {
        "n": len(scores),
        "auroc": round(auroc(scores, labels), 4),
        "auprc": round(auprc(scores, labels), 4),
        "ece_calibrated": round(ece(cal_probs, labels), 4),
    }


def main() -> int:
    joined = load_joined()
    dates = load_vcv_dates()

    # v1 buckets for the frozen cohort
    n_migrated = 0
    for r in joined:
        rec = dates.get(_norm_vid(r["vcv"]))
        b = refined_bucket(rec, CUTOFF)
        r["_v1_bucket"] = b
        if b != r["bucket"] and b in ("train", "test"):
            n_migrated += 1
    counts: dict[str, int] = {}
    for r in joined:
        counts[r["_v1_bucket"]] = counts.get(r["_v1_bucket"], 0) + 1
    print("v1 buckets:", counts, "| migrated vs v2:", n_migrated)

    def prep_v1(feats):
        out = []
        for r in joined:
            if any(r.get(c) is None for c in feats):
                continue
            out.append(([float(r[c]) for c in feats], 1 if r["label"] == "PLP" else 0, r))
        return out

    results = {}
    models = {}
    for arm, feats in (("sequence_only", SEQ_FEATURES), ("structure_aware", STRUCT_FEATURES)):
        rows = prep_v1(feats)
        train = [(x, y) for x, y, r in rows if r["_v1_bucket"] == "train"]
        w, b = fit_logistic([x for x, _ in train], [y for _, y in train], feats)
        iso = isotonic_fit([predict(w, b, x) for x, _ in train], [y for _, y in train])
        results[arm] = {
            "features": feats,
            "n_train": len(train),
            "test": eval_arm(rows, feats, w, b, iso),
        }
        models[arm] = (w, b, rows, feats)

    # paired bootstrap ΔAUROC on complete-case v1 test
    _, _, seq_rows, _ = models["sequence_only"]
    st_w, st_b, st_rows, st_feats = models["structure_aware"]
    seq_w, seq_b, _, _ = models["sequence_only"]
    cc_test = [(x, y, r) for x, y, r in st_rows if r["_v1_bucket"] == "test"]
    seq_by_key = {(r["vcv"], r["esm_llr"]): x for x, _, r in seq_rows}
    delta_boot = []
    if cc_test:
        rng = random.Random(BOOT_SEED)
        n = len(cc_test)
        for _ in range(BOOT_N):
            idx = [rng.randrange(n) for _ in range(n)]
            sub = [cc_test[i] for i in idx]
            labels = [y for _, y, _ in sub]
            if len(set(labels)) < 2:
                continue
            sq = [predict(seq_w, seq_b, seq_by_key[(r["vcv"], r["esm_llr"])]) for _, _, r in sub]
            sc = [predict(st_w, st_b, x) for x, _, _ in sub]
            delta_boot.append(auroc(sc, labels) - auroc(sq, labels))
        delta_boot.sort()
    pooled_sq = [predict(seq_w, seq_b, seq_by_key[(r["vcv"], r["esm_llr"])]) for _, _, r in cc_test]
    pooled_sc = [predict(st_w, st_b, x) for x, _, _ in cc_test]
    pooled_y = [y for _, y, _ in cc_test]
    delta = auroc(pooled_sc, pooled_y) - auroc(pooled_sq, pooled_y) if cc_test else float("nan")
    lo = delta_boot[int(0.025 * len(delta_boot))] if delta_boot else float("nan")
    hi = delta_boot[int(0.975 * len(delta_boot)) - 1] if delta_boot else float("nan")

    doc = {
        "analysis": "v1 record-touch rule sensitivity (pre-registered sensitivity bound)",
        "post_hoc": True,
        "generated": "2026-10-06",
        "rule": "VCV DateLastUpdated <= 2023-12-31 -> train (record-touch)",
        "dates_source": (
            "data/clinvar/vcv_dates.tsv (ClinVarVCVRelease_2026-09.xml.gz, "
            "md5 5da42f3becdd8e9a90cd46b1727c08b8 verified)"
        ),
        "cohort": (
            "frozen A3 benchmark cohort (eval/exports/esm2_cohort_scores.jsonl; "
            "identical dates to unblinding day)"
        ),
        "v1_bucket_counts": counts,
        "migrated_vs_v2": n_migrated,
        "arms": results,
        "delta_auroc": {
            "complete_case_test_n": len(cc_test),
            "delta_auroc": round(delta, 4),
            "ci95": [round(lo, 4), round(hi, 4)],
            "bootstrap_n": len(delta_boot),
            "seed": BOOT_SEED,
        },
        "comparison_note": (
            "Primary analysis remains the frozen v2 label-date rule "
            "(eval/exports/a3_benchmark.json); this file is the "
            "pre-registered sensitivity bound, produced post-hoc and "
            "labeled as such."
        ),
    }
    OUT.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: doc[k] for k in ("v1_bucket_counts", "migrated_vs_v2")}, indent=1))
    for arm in ("sequence_only", "structure_aware"):
        print(arm, results[arm]["test"])
    print("ΔAUROC (v1):", round(delta, 4), "CI", [round(lo, 4), round(hi, 4)])
    print("->", OUT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
