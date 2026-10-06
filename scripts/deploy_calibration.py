"""Deploy a calibration weights document (v2: declared feature order).

Post-pivot serving decision (PAPER_A.md, 2026-10-05 unblinding → STATE
next-action): the DEPLOYED model is the sequence-only (esm_llr) arm —
ECE 0.040 vs 0.125 and 2.3x complete-case coverage vs the v1 four-feature
schema (structure features exist for a subset of the cohort only).

This deployer is deliberately separate from scripts/a3_benchmark.py so the
benchmark JSON stays the frozen record of unblinding day; every deploy is
labeled post_hoc=true with full provenance and recorded in
eval/exports/calibration_deploy.json (append history).

Deterministic: same inputs -> byte-identical weights document.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "scripts"))

from a3_benchmark import (  # noqa: E402
    ece,
    fit_logistic,
    isotonic_apply,
    isotonic_fit,
    load_joined,
    predict,
)

V1_SET = {"esm_llr", "hotspot_z", "plddt", "splice_ordinal"}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--features",
        default="esm_llr",
        help="comma-separated feature list (default: esm_llr — the pivot serving model)",
    )
    ap.add_argument("--out", default="data/calibration/weights.json")
    ap.add_argument("--record", default="eval/exports/calibration_deploy.json")
    ap.add_argument("--date", default="2026-10-06")
    args = ap.parse_args()

    feats = [f.strip() for f in args.features.split(",") if f.strip()]
    if not feats:
        sys.exit("empty feature list")
    known = ("esm_llr", "hotspot_z", "plddt", "splice_ordinal", "relative_sasa")
    unknown = [f for f in feats if f not in known]
    if unknown:
        sys.exit(f"unknown features: {unknown}")

    out_path = REPO_ROOT / args.out
    record_path = REPO_ROOT / args.record
    prev_sha = None
    if out_path.exists():
        prev_sha = hashlib.sha256(out_path.read_bytes()).hexdigest()

    joined = load_joined()
    train = [(r, r["label"]) for r in joined if r["bucket"] == "train"]
    test = [r for r in joined if r["bucket"] in ("test_reclassified", "test_new")]

    def row_x(r: dict) -> list[float] | None:
        if any(r.get(f) is None for f in feats):
            return None
        return [float(r[f]) for f in feats]

    # label mapping identical to a3_benchmark.prep: PLP -> 1, else 0
    pairs = [(row_x(r), 1.0 if r["label"] == "PLP" else 0.0) for r, _ in train]
    pairs = [(x, y) for x, y in pairs if x is not None]
    n_train_cc = len(pairs)
    if not pairs:
        sys.exit("no complete-case train rows for the requested features")
    w, b = fit_logistic([x for x, _ in pairs], [y for _, y in pairs], feats)

    # isotonic recalibration on TRAIN predictions only (leakage rule)
    train_preds = [predict(w, b, x) for x, _ in pairs]
    iso_x, iso_y = isotonic_fit(train_preds, [y for _, y in pairs])

    # honest test ECE of the CALIBRATED model (eval-only; never refit on test)
    test_cal, test_y = [], []
    for r in test:
        x = row_x(r)
        if x is None:
            continue
        raw = predict(w, b, x)
        test_cal.append(isotonic_apply((iso_x, iso_y), raw))
        test_y.append(1 if r["label"] == "PLP" else 0)
    n_test_cc = len(test_cal)
    test_ece = round(ece(test_cal, test_y), 4) if test_cal else None

    weights_doc = {
        "bias": round(b, 6),
        "features": feats,
        "isotonic": {"x": [round(v, 6) for v in iso_x], "y": [round(v, 6) for v in iso_y]},
        "meta": {
            "decision": (
                "post-pivot serving deploy: sequence-only arm (PAPER_A "
                "unblinding 2026-10-05; structure increment sub-marginal -> "
                "PIVOT_CANDIDATE). ECE 0.040 vs 0.125 and 2.3x complete-case "
                "coverage vs the v1 four-feature schema."
            ),
            "fitted": args.date,
            "n_train_complete_case": n_train_cc,
            "n_test_complete_case_evaluated": n_test_cc,
            "post_hoc": True,
            "source": "scripts/deploy_calibration.py on the locked v2 train split",
            "supersedes_sha256": prev_sha,
            "test_ece_calibrated": test_ece,
        },
        "type": (
            "logistic-v1" if set(feats) == V1_SET and len(feats) == len(V1_SET) else "logistic-v2"
        ),
        "weights": {f: round(v, 6) for f, v in zip(feats, w)},
    }
    out_path.write_text(json.dumps(weights_doc, indent=2) + "\n", encoding="utf-8")
    new_sha = hashlib.sha256(out_path.read_bytes()).hexdigest()

    history = []
    if record_path.exists():
        history = json.loads(record_path.read_text()).get("deploys", [])
    history.append(
        {
            "date": args.date,
            "features": feats,
            "n_train_complete_case": n_train_cc,
            "n_test_complete_case": n_test_cc,
            "sha256": new_sha,
            "test_ece_calibrated": test_ece,
            "type": weights_doc["type"],
        }
    )
    record_path.write_text(json.dumps({"deploys": history}, indent=2) + "\n", encoding="utf-8")

    print(f"deployed {args.out}: features={feats} type={weights_doc['type']}")
    print(f"  train complete-case n={n_train_cc}; test evaluated n={n_test_cc}")
    print(f"  test ECE (calibrated) = {test_ece}")
    print(f"  sha256 {new_sha}")
    print(f"  history -> {args.record} ({len(history)} deploys)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
