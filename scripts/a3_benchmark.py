#!/usr/bin/env python3
"""A3 benchmark: structure-aware vs sequence-only discrimination + calibration.

Implements the LOCKED analysis plan from docs/research/PAPER_A.md
("A3 benchmark analysis plan", locked 2026-10-05 pre-unblinding):

  * join eval/exports/esm2_cohort_scores.jsonl (windowed ESM-2 LLR)
    with eval/exports/cohort_structure_features.jsonl by (vcv, position)
  * arms: sequence-only [esm_llr] vs structure-aware
    [esm_llr, hotspot_z, plddt, relative_sasa]
  * fit on TRAIN only (logistic GD + isotonic PAV on train predictions)
  * ΔAUROC on the complete-case pooled TEST with paired bootstrap
    (1000 resamples, seed 20260101)
  * per-feature odds ratios with Hessian SEs
  * kill-criteria arithmetic: survives iff ΔAUROC >= 0.02 AND CI excludes 0
    AND hotspot_z OR CI excludes 1
  * sensitivity: two-star-only, no-TTN, AFDB-covered genes
  * export the deployed weights (aggregator v1 schema) to
    data/calibration/weights.json with fit provenance

Everything pure-Python + deterministic. Usage:
    python scripts/a3_benchmark.py [--skip-weights]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCORES = REPO_ROOT / "eval/exports/esm2_cohort_scores.jsonl"
FEATURES = REPO_ROOT / "eval/exports/cohort_structure_features.jsonl"
OUT = REPO_ROOT / "eval/exports/a3_benchmark.json"
WEIGHTS = REPO_ROOT / "data/calibration/weights.json"

SEQ_FEATURES = ["esm_llr"]
STRUCT_FEATURES = ["esm_llr", "hotspot_z", "plddt", "relative_sasa"]
DEPLOYED_FEATURES = ["esm_llr", "hotspot_z", "plddt", "splice_ordinal"]
BOOT_N = 1000
BOOT_SEED = 20260101
E8 = 2.718281828459045


# -- tiny math (no deps) -----------------------------------------------------


def sigmoid(z: float) -> float:
    return 1.0 / (1.0 + math.exp(-z)) if z > -500 else 0.0


def fit_logistic(
    rows: list[list[float]],
    ys: list[int],
    feats: list[str],
    iters: int = 4000,
    lr: float = 0.1,
    l2: float = 1e-3,
):
    """Batch-GD logistic (same hyperparams as the deployed calibrator)."""
    n, d = len(rows), len(feats)
    if n == 0 or d == 0:
        raise ValueError("empty fit")
    w = [0.0] * d
    b = 0.0
    for _ in range(iters):
        gw = [0.0] * d
        gb = 0.0
        for xi, yi in zip(rows, ys):
            z = b + sum(wj * v for wj, v in zip(w, xi))
            err = sigmoid(z) - yi
            for j in range(d):
                gw[j] += err * xi[j]
            gb += err
        for j in range(d):
            w[j] -= lr * (gw[j] / n + l2 * w[j])
        b -= lr * (gb / n)
    return w, b


def predict(w: list[float], b: float, row: list[float]) -> float:
    return sigmoid(b + sum(wj * v for wj, v in zip(w, row)))


def hessian_se(rows: list[list[float]], w: list[float], b: float) -> list[float]:
    """SEs from the logistic Hessian (X^T S X, d<=5 -> Gaussian elimination)."""
    d = len(w)
    H = [[0.0] * d for _ in range(d)]
    for xi in rows:
        p = predict(w, b, xi)
        s = p * (1.0 - p) + 1e-9
        for a in range(d):
            for c in range(d):
                H[a][c] += s * xi[a] * xi[c]
    for a in range(d):
        H[a][a] += 1e-6
    # invert via Gauss-Jordan
    n2 = d
    A = [row[:] + [1.0 if i == j else 0.0 for j in range(n2)] for i, row in enumerate(H)]
    for col in range(n2):
        piv = max(range(col, n2), key=lambda r: abs(A[r][col]))
        A[col], A[piv] = A[piv], A[col]
        pv = A[col][col]
        A[col] = [v / pv for v in A[col]]
        for r in range(n2):
            if r != col and A[r][col] != 0.0:
                f = A[r][col]
                A[r] = [v - f * c2 for v, c2 in zip(A[r], A[col])]
    return [math.sqrt(max(A[i][i + n2], 0.0)) for i in range(n2)]


def auroc(scores: list[float], labels: list[int]) -> float:
    """Mann-Whitney rank AUROC (ties -> midrank)."""
    pos = [s for s, y in zip(scores, labels) if y == 1]
    neg = [s for s, y in zip(scores, labels) if y == 0]
    if not pos or not neg:
        return float("nan")
    order = sorted(range(len(scores)), key=lambda i: scores[i])
    ranks = [0.0] * len(scores)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and scores[order[j + 1]] == scores[order[i]]:
            j += 1
        mid = (i + j) / 2 + 1
        for k in range(i, j + 1):
            ranks[order[k]] = mid
        i = j + 1
    r_pos = sum(ranks[i] for i, y in enumerate(labels) if y == 1)
    u = r_pos - len(pos) * (len(pos) + 1) / 2
    return u / (len(pos) * len(neg))


def auprc(scores: list[float], labels: list[int]) -> float:
    """Step-integrated PR curve."""
    pairs = sorted(zip(scores, labels), reverse=True)
    tp = fp = 0
    prev_rec, prev_prec = 0.0, 1.0
    area = 0.0
    P = sum(labels)
    for s, y in pairs:
        if y == 1:
            tp += 1
        else:
            fp += 1
        prec = tp / (tp + fp)
        rec = tp / P if P else 0.0
        area += (rec - prev_rec) * (prev_prec + prec) / 2  # trapezoid
        prev_rec, prev_prec = rec, prec
    return area


def isotonic_fit(x: list[float], y: list[int]):
    """PAV isotonic (same algorithm as the deployed calibrator)."""
    pairs = sorted(zip(x, [float(v) for v in y]))
    xs = [p[0] for p in pairs]
    vals = [p[1] for p in pairs]
    stack: list[list[float]] = []
    for v in vals:
        stack.append([v, 1.0])
        while len(stack) >= 2 and stack[-2][0] > stack[-1][0]:
            m2, w2 = stack.pop()
            m1, w1 = stack.pop()
            stack.append([(m1 * w1 + m2 * w2) / (w1 + w2), w1 + w2])
    expanded: list[float] = []
    for mean, weight in stack:
        expanded.extend([mean] * max(1, int(round(weight))))
    if len(expanded) != len(xs):
        expanded = (expanded + [expanded[-1]] * len(xs))[: len(xs)]
    return xs, expanded


def isotonic_apply(iso, x: float) -> float:
    xs, ys = iso
    if not xs:
        return x
    if x <= xs[0]:
        return ys[0]
    if x >= xs[-1]:
        return ys[-1]
    lo, hi = 0, len(xs) - 1
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if xs[mid] <= x:
            lo = mid
        else:
            hi = mid
    return ys[lo]


def ece(probs: list[float], labels: list[int], bins: int = 10) -> float:
    if not probs:
        return 0.0
    total = len(probs)
    acc = 0.0
    for i in range(bins):
        lo, hi = i / bins, (i + 1) / bins
        idx = [j for j, p in enumerate(probs) if lo <= p < hi or (i == bins - 1 and p == 1.0)]
        if not idx:
            continue
        avg_p = sum(probs[j] for j in idx) / len(idx)
        avg_y = sum(labels[j] for j in idx) / len(idx)
        acc += (len(idx) / total) * abs(avg_p - avg_y)
    return acc


def specificity_at(scores: list[float], labels: list[int], t: float) -> float:
    neg = [s for s, y in zip(scores, labels) if y == 0]
    if not neg:
        return float("nan")
    return sum(1 for s in neg if s < t) / len(neg)


def sensitivity_at(scores: list[float], labels: list[int], t: float) -> float:
    pos = [s for s, y in zip(scores, labels) if y == 1]
    if not pos:
        return float("nan")
    return sum(1 for s in pos if s >= t) / len(pos)


def train_threshold_for_spec(train_scores, train_labels, target=0.95):
    """Smallest threshold with train specificity >= target (max sensitivity).

    Specificity counts scores strictly BELOW the threshold, so the cutoff
    sits just above the k-th negative (nextafter for exact float steps).
    """
    neg = sorted(s for s, y in zip(train_scores, train_labels) if y == 0)
    if not neg:
        return float("nan")
    k = math.ceil(target * len(neg))
    if k > len(neg):
        return neg[-1]
    return math.nextafter(neg[k - 1], math.inf)


# -- main --------------------------------------------------------------------


def load_joined() -> list[dict]:
    if not SCORES.exists():
        sys.exit(f"missing {SCORES} — run the Kaggle pass + import first")
    if not FEATURES.exists():
        sys.exit(f"missing {FEATURES} — run scripts/build_cohort_structure_features.py first")
    feats: dict[tuple, dict] = {}
    for line in FEATURES.read_text(encoding="utf-8").splitlines():
        r = json.loads(line)
        feats[(r["vcv"], r["pos_uniprot"])] = r
    joined = []
    for line in SCORES.read_text(encoding="utf-8").splitlines():
        s = json.loads(line)
        key = (s["variant_id"], s["position"])
        f = feats.get(key)
        if f is None:
            continue
        joined.append(
            {
                "vcv": s["variant_id"],
                "gene": s["protein"].split("|")[0],
                "bucket": s.get("bucket") or f["bucket"],
                "label": s.get("label") or f["label"],
                "two_star": s.get("two_star", f.get("two_star", False)),
                "esm_llr": s["llr"],
                "hotspot_z": f["hotspot_z"],
                "plddt": f["plddt"],
                "relative_sasa": f["relative_sasa"],
                "structure_available": f["structure_available"],
            }
        )
    return joined


def prep(rows: list[dict], feats: list[str]):
    """Complete-case rows for a feature list."""
    out = []
    for r in rows:
        if all(r.get(c) is not None for c in feats):
            out.append(([float(r[c]) for c in feats], 1 if r["label"] == "PLP" else 0, r))
    return out


def eval_arm(rows_prep: list, w: list[float], b: float, feats: list[str], iso=None) -> dict:
    res: dict = {}
    by_bucket: dict[str, list] = {}
    for x, y, r in rows_prep:
        by_bucket.setdefault(r["bucket"], []).append((x, y, r))
    for bucket in sorted(set(["train", "test_reclassified", "test_new"]) | set(by_bucket)):
        grp = by_bucket.get(bucket, [])
        if not grp:
            continue
        scores = [predict(w, b, x) for x, _, _ in grp]
        labels = [y for _, y, _ in grp]
        entry = {
            "n": len(grp),
            "n_plp": sum(labels),
            "auroc": round(auroc(scores, labels), 4),
            "auprc": round(auprc(scores, labels), 4),
        }
        if iso:
            cal = [isotonic_apply(iso, s) for s in scores]
            entry["ece_calibrated"] = round(ece(cal, labels), 4)
        res[bucket] = entry
    # pooled test + threshold (train-derived)
    train = by_bucket.get("train", [])
    test = by_bucket.get("test_reclassified", []) + by_bucket.get("test_new", [])
    if train and test:
        tr_scores = [predict(w, b, x) for x, _, _ in train]
        tr_labels = [y for _, y, _ in train]
        t = train_threshold_for_spec(tr_scores, tr_labels, 0.95)
        te_scores = [predict(w, b, x) for x, _, _ in test]
        te_labels = [y for _, y, _ in test]
        pooled = {
            "n": len(test),
            "auroc": round(auroc(te_scores, te_labels), 4),
            "auprc": round(auprc(te_scores, te_labels), 4),
            "threshold_train_spec95": round(t, 4),
            "test_specificity_at_t": round(specificity_at(te_scores, te_labels, t), 4),
            "test_sensitivity_at_t": round(sensitivity_at(te_scores, te_labels, t), 4),
        }
        if iso:
            cal = [isotonic_apply(iso, s) for s in te_scores]
            pooled["ece_calibrated"] = round(ece(cal, te_labels), 4)
        res["pooled_test"] = pooled
    return res


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-weights", action="store_true")
    args = ap.parse_args()

    joined = load_joined()
    n_scores = len(joined)
    buckets: dict[str, int] = {}
    for r in joined:
        buckets[r["bucket"]] = buckets.get(r["bucket"], 0) + 1

    # ---- arms -------------------------------------------------------------
    # LEAKAGE RULE (locked plan): both arms are fit on TRAIN rows ONLY.
    # (v1 of this script fit on all rows — caught by the sensitivity arm
    # disagreeing with the primary; never fit on test.)
    seq = prep(joined, SEQ_FEATURES)
    struct = prep(joined, STRUCT_FEATURES)

    seq_train = [(x, y) for x, y, r in seq if r["bucket"] == "train"]
    w_seq, b_seq = fit_logistic(
        [x for x, _ in seq_train], [y for _, y in seq_train], SEQ_FEATURES
    )

    st_train = [(x, y) for x, y, r in struct if r["bucket"] == "train"]
    w_st, b_st = fit_logistic(
        [x for x, _ in st_train], [y for _, y in st_train], STRUCT_FEATURES
    )
    # Hessian SEs also from the train-only fit
    st_rows = [x for x, _ in st_train]

    # isotonic on TRAIN predictions only (per arm)
    def train_iso(rows_prep, w, b):
        tr = [(x, y) for x, y, r in rows_prep if r["bucket"] == "train"]
        if not tr:
            return None
        return isotonic_fit([predict(w, b, x) for x, _ in tr], [y for _, y in tr])

    iso_seq = train_iso(seq, w_seq, b_seq)
    iso_st = train_iso(struct, w_st, b_st)

    arm_seq = eval_arm(seq, w_seq, b_seq, SEQ_FEATURES, iso_seq)
    arm_st = eval_arm(struct, w_st, b_st, STRUCT_FEATURES, iso_st)

    # ---- ΔAUROC on complete-case pooled test (paired bootstrap) -----------
    cc_test = [(x, y, r) for x, y, r in struct if r["bucket"] in ("test_reclassified", "test_new")]
    delta_boot: list[float] = []
    if cc_test:
        rng = random.Random(BOOT_SEED)
        n = len(cc_test)
        for _ in range(BOOT_N):
            idx = [rng.randrange(n) for _ in range(n)]
            sub = [cc_test[i] for i in idx]
            labels = [y for _, y, _ in sub]
            if len(set(labels)) < 2:
                continue
            sq = [predict(w_seq, b_seq, [r["esm_llr"]]) for _, _, r in sub]
            sc = [predict(w_st, b_st, x) for x, _, _ in sub]
            delta_boot.append(auroc(sc, labels) - auroc(sq, labels))
        delta_boot.sort()
    pooled_scores_q = [predict(w_seq, b_seq, [r["esm_llr"]]) for _, _, r in cc_test]
    pooled_scores_c = [predict(w_st, b_st, x) for x, _, _ in cc_test]
    pooled_labels = [y for _, y, _ in cc_test]
    delta = auroc(pooled_scores_c, pooled_labels) - auroc(pooled_scores_q, pooled_labels)
    if delta_boot:
        lo = delta_boot[int(0.025 * len(delta_boot))]
        hi = delta_boot[int(0.975 * len(delta_boot)) - 1]
    else:
        lo = hi = float("nan")
    delta_block = {
        "complete_case_test_n": len(cc_test),
        "delta_auroc": round(delta, 4),
        "ci95": [round(lo, 4), round(hi, 4)],
        "bootstrap_n": len(delta_boot),
        "seed": BOOT_SEED,
        "ci_excludes_0": (lo > 0) if delta_boot else False,
        "ge_margin": delta >= 0.02,
    }

    # ---- odds ratios (structure arm) --------------------------------------
    se_st = hessian_se(st_rows, w_st, b_st)

    def _safe_exp(v: float) -> float:
        return math.exp(v) if v < 700 else 1e300

    ors = {}
    for i, f in enumerate(STRUCT_FEATURES):
        w_lo = w_st[i] - 1.96 * se_st[i]
        w_hi = w_st[i] + 1.96 * se_st[i]
        ors[f] = {
            "weight": round(w_st[i], 4),
            "odds_ratio": round(_safe_exp(w_st[i]), 4),
            "se": round(se_st[i], 4),
            "weight_ci95": [round(w_lo, 4), round(w_hi, 4)],
            "or_ci95": [round(_safe_exp(w_lo), 4), round(_safe_exp(w_hi), 4)],
            # CI excludes 1 <=> weight CI excludes 0 (no overflow)
            "ci_excludes_1": w_lo > 0 or w_hi < 0,
        }

    # ---- kill criteria ----------------------------------------------------
    verdict = {
        "delta_ge_002": delta_block["ge_margin"],
        "delta_ci_excludes_0": delta_block["ci_excludes_0"],
        "hotspot_or_ci_excludes_1": ors["hotspot_z"]["ci_excludes_1"],
    }
    verdict["verdict"] = (
        "SURVIVES"
        if all(
            [
                verdict["delta_ge_002"],
                verdict["delta_ci_excludes_0"],
                verdict["hotspot_or_ci_excludes_1"],
            ]
        )
        else "PIVOT_CANDIDATE"
    )

    # ---- sensitivities ----------------------------------------------------
    def subset_eval(rows, feats, label):
        sub = prep(rows, feats)
        if not sub:
            return {"n": 0}
        tr = [(x, y) for x, y, r in sub if r["bucket"] == "train"]
        te = [(x, y, r) for x, y, r in sub if r["bucket"] in ("test_reclassified", "test_new")]
        if not tr or not te:
            return {"n": len(sub), "note": "insufficient split"}
        w, b = fit_logistic([x for x, _ in tr], [y for _, y in tr], feats)
        # seq baseline on the same subset
        wq, bq = fit_logistic(
            [[r["esm_llr"]] for _, _, r in sub if r["bucket"] == "train"],
            [y for _, y, r in sub if r["bucket"] == "train"],
            SEQ_FEATURES,
        )
        te_sc = [predict(w, b, x) for x, _, _ in te]
        te_sq = [predict(wq, bq, [r["esm_llr"]]) for _, _, r in te]
        te_y = [y for _, y, _ in te]
        return {
            "n": len(sub),
            "auroc_struct": round(auroc(te_sc, te_y), 4),
            "auroc_seq": round(auroc(te_sq, te_y), 4),
            "delta": round(auroc(te_sc, te_y) - auroc(te_sq, te_y), 4),
        }

    sensitivities = {
        "two_star_only": subset_eval(
            [r for r in joined if r["two_star"]], STRUCT_FEATURES, "two_star"
        ),
        "no_ttn": subset_eval([r for r in joined if r["gene"] != "TTN"], STRUCT_FEATURES, "no_ttn"),
        "afdb_genes_only": subset_eval(
            [r for r in joined if r["structure_available"]], STRUCT_FEATURES, "afdb"
        ),
        "v1_record_touch_rule": {
            "status": "NOT_RUN",
            "reason": (
                "requires v1 bucket export from the time-split artifacts; "
                "run export_calibration_cohort with --rule v1 if this bound is needed"
            ),
        },
    }

    # ---- coverage ----------------------------------------------------------
    coverage = {
        "n_joined": n_scores,
        "buckets": buckets,
        "seq_arm_n": len(seq),
        "struct_arm_complete_case": len(struct),
        "struct_arm_missing": n_scores - len(struct),
        "by_missing": {
            "no_afdb_structure": sum(1 for r in joined if not r["structure_available"]),
            "no_hotspot_or_other": sum(
                1
                for r in joined
                if r["structure_available"]
                and (r["hotspot_z"] is None or r["plddt"] is None or r["relative_sasa"] is None)
            ),
        },
    }

    # ---- deployed weights (aggregator v1 schema) ---------------------------
    weights_block = None
    if not args.skip_weights:
        dep = []
        for r in joined:
            dep.append(
                (
                    [r["esm_llr"], r["hotspot_z"], r["plddt"], 0.0],
                    1 if r["label"] == "PLP" else 0,
                    r,
                )
            )
        dep = [t for t in dep if all(v is not None for v in t[0][:3])]
        # train-only fit (same leakage rule as the arms)
        dep_train = [(x, y) for x, y, r in dep if r["bucket"] == "train"]
        w_d, b_d = fit_logistic(
            [x for x, _ in dep_train], [y for _, y in dep_train], DEPLOYED_FEATURES
        )
        iso_d = None
        tr = dep_train
        if tr:
            iso_d = isotonic_fit([predict(w_d, b_d, x) for x, _ in tr], [y for _, y in tr])
        doc = {
            "weights": {f: round(v, 6) for f, v in zip(DEPLOYED_FEATURES, w_d)},
            "bias": round(b_d, 6),
            "features": DEPLOYED_FEATURES,
            "type": "logistic-v1",
            "meta": {
                "fitted": time.strftime("%Y-%m-%d"),
                "plan": "PAPER_A.md A3 benchmark analysis plan (LOCKED 2026-10-05)",
                "n_train": sum(1 for _, _, r in dep if r["bucket"] == "train"),
                "n_total": len(dep),
                "model": "esm2_t36_3B windowed LLR + train-only LOO hotspot corpora",
                "note": (
                    "splice_ordinal constant 0 for the missense cohort "
                    "(weight unidentifiable, L2-shrunk); relative_sasa "
                    "analyzed in the research arm only (v1 schema)"
                ),
            },
        }
        if iso_d:
            xs, ys = iso_d
            doc["isotonic"] = {"x": [round(v, 6) for v in xs], "y": [round(v, 6) for v in ys]}
        WEIGHTS.parent.mkdir(parents=True, exist_ok=True)
        WEIGHTS.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        sha = hashlib.sha256(json.dumps(doc, sort_keys=True).encode()).hexdigest()
        weights_block = {"path": str(WEIGHTS), "sha256": sha, "n": len(dep)}

    # ---- report ------------------------------------------------------------
    report = {
        "meta": {
            "generated": time.strftime("%Y-%m-%d"),
            "plan": "PAPER_A.md 'A3 benchmark analysis plan' (LOCKED 2026-10-05, pre-unblinding)",
            "split": "v2 label-date rule (train<=2023-12-31; test_reclassified + test_new)",
            "score_protocol": "centered-1022-or-full window (see PAPER_A.md)",
            "deterministic": True,
            "bootstrap": {"n": BOOT_N, "seed": BOOT_SEED},
        },
        "coverage": coverage,
        "arms": {
            "sequence_only": {
                "features": SEQ_FEATURES,
                "weights": [round(v, 4) for v in w_seq],
                "bias": round(b_seq, 4),
                "metrics": arm_seq,
            },
            "structure_aware": {
                "features": STRUCT_FEATURES,
                "weights": [round(v, 4) for v in w_st],
                "bias": round(b_st, 4),
                "metrics": arm_st,
            },
        },
        "delta_auroc": delta_block,
        "odds_ratios": ors,
        "sensitivities": sensitivities,
        "kill_criteria": verdict,
        "deployed_weights": weights_block,
    }
    OUT.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(
        json.dumps({k: report[k] for k in ("coverage", "delta_auroc", "kill_criteria")}, indent=2)
    )
    print(f"wrote {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
