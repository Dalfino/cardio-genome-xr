"""Calibrated confidence — pure Python, no ML framework dependency.

Design (brief §3.3 "calibrate, don't hand-wave"):
- A logistic model over the pipeline's numeric features (ESM LLR, hotspot
  z, pLDDT, splice-class ordinals) is fitted on the ClinVar TRAIN split
  (scripts/fit_calibration.py — Phase A3, needs the whole-panel ESM pass).
- Probabilities are then recalibrated with isotonic regression
  (pool-adjacent-violators), and Expected Calibration Error (ECE) is
  reported alongside every probability.
- Until fitted weights exist, the service returns calibrated_p = null with
  an explicit reason — never a fabricated number.

Everything is stdlib: a fixed-iteration batch gradient-descent logistic
regression (~60 lines) and PAV isotonic (~50 lines) are deterministic,
auditable, and dependency-free. Weights are versioned JSON with sha256
provenance, registered in the model registry before use.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

FEATURE_ORDER = ("esm_llr", "hotspot_z", "plddt", "splice_ordinal")
# v2 (post-pivot deploy, 2026-10-06): weights documents carry their own
# feature order ("features" list); LogisticModel honors it. The deployed
# serving model is esm-only ("logistic-v2", features ["esm_llr"]) — ECE
# 0.040 vs 0.125 and 2.3x cohort coverage vs the v1 4-feature model.
FEATURE_ORDER_V1 = FEATURE_ORDER  # backward-compat alias


def splice_ordinal(splice_class: str | None) -> float:
    """Canonical splice positions rank highest (0 = other, 3 = canonical)."""
    return {"canonical_donor": 3.0, "canonical_acceptor": 3.0, "splice_region": 1.0}.get(
        (splice_class or "").lower(), 0.0
    )


def features_from_bundle(bundle: dict) -> dict[str, float | None]:
    esm = bundle.get("esm") or {}
    structure = bundle.get("structure") or {}
    splice = bundle.get("splice") or {}
    return {
        "esm_llr": esm.get("llr") if esm.get("is_stub") is False else None,
        "hotspot_z": structure.get("hotspot_z") if structure.get("hotspot_leave_one_out") else None,
        "plddt": structure.get("plddt_at_position"),
        "splice_ordinal": splice_ordinal(splice.get("class")),
    }


class LogisticModel:
    """Batch gradient-descent logistic regression on complete-case rows."""

    def __init__(
        self,
        weights: dict[str, float] | None = None,
        bias: float = 0.0,
        iterations: int = 4000,
        lr: float = 0.1,
        l2: float = 1e-3,
        features: list[str] | tuple[str, ...] | None = None,
    ) -> None:
        self.weights = dict(weights or {})
        self.bias = bias
        self.iterations = iterations
        self.lr = lr
        self.l2 = l2
        # v2: the model's feature order is declared by the weights document
        # (defaults to the v1 four-feature schema for legacy documents).
        self.features = tuple(features) if features else FEATURE_ORDER

    def fit(self, rows: list[dict[str, float | None]], labels: list[int]) -> LogisticModel:
        cols = self.features
        w = {c: 0.0 for c in cols}
        b = 0.0
        xs, ys = [], []
        for row, y in zip(rows, labels):
            if all(row.get(c) is not None for c in cols):
                xs.append([float(row[c]) for c in cols])
                ys.append(float(y))
        n = len(xs)
        if n == 0:
            raise ValueError("no complete-case rows to fit")
        for _ in range(self.iterations):
            grads = [0.0] * len(cols)
            gb = 0.0
            for xi, yi in zip(xs, ys):
                z = b + sum(w[c] * v for c, v in zip(cols, xi))
                p = 1.0 / (1.0 + pow(2.718281828459045, -z))
                err = p - yi
                for j, c in enumerate(cols):
                    grads[j] += err * xi[j]
                gb += err
            for j, c in enumerate(cols):
                w[c] -= self.lr * (grads[j] / n + self.l2 * w[c])
            b -= self.lr * (gb / n)
        self.weights, self.bias = w, b
        return self

    def predict(self, features: dict[str, float | None]) -> float | None:
        if not self.weights:
            return None
        if any(features.get(c) is None for c in self.features):
            return None  # complete-case only: no silent imputation
        z = self.bias + sum(self.weights[c] * float(features[c]) for c in self.features)
        return 1.0 / (1.0 + pow(2.718281828459045, -z))

    def to_json(self) -> dict:
        return {
            "weights": self.weights,
            "bias": self.bias,
            "features": list(self.features),
            "type": "logistic-v1" if self.features == FEATURE_ORDER_V1 else "logistic-v2",
        }


def isotonic_fit(x: list[float], y: list[float]) -> tuple[list[float], list[float]]:
    """Pool-adjacent-violators isotonic regression (monotone increasing).

    Returns (sorted_x, fitted_y) aligned per input point.
    """
    pairs = sorted(zip(x, y))
    xs = [p[0] for p in pairs]
    vals = [p[1] for p in pairs]
    stack: list[list[float]] = []  # [mean, weight]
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


def ece(probs: list[float], labels: list[int], bins: int = 10) -> float:
    """Expected Calibration Error over equal-width probability bins."""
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


@dataclass
class CalibrationResult:
    calibrated_p: float | None
    raw_p: float | None
    ece: float | None
    note: str


class Calibrator:
    """Loads fitted weights (if any) + isotonic mapping; predicts calibrated."""

    def __init__(self, weights_path: str | Path | None = None) -> None:
        self.model: LogisticModel | None = None
        self.isotonic: tuple[list[float], list[float]] | None = None
        self.meta: dict = {}
        if weights_path and Path(weights_path).exists():
            doc = json.loads(Path(weights_path).read_text(encoding="utf-8"))
            self.meta = doc
            self.model = LogisticModel(
                weights=doc.get("weights"),
                bias=doc.get("bias", 0.0),
                features=doc.get("features"),
            )
            iso = doc.get("isotonic") or {}
            if iso.get("x") and iso.get("y"):
                self.isotonic = (list(map(float, iso["x"])), list(map(float, iso["y"])))
            self.sha256 = hashlib.sha256(json.dumps(doc, sort_keys=True).encode()).hexdigest()

    def predict(self, bundle: dict) -> CalibrationResult:
        if self.model is None:
            return CalibrationResult(
                None,
                None,
                None,
                "calibration weights not fitted yet — Phase A3 whole-panel ESM "
                "pass pending; no probability is fabricated",
            )
        feats = features_from_bundle(bundle)
        raw = self.model.predict(feats)
        if raw is None:
            return CalibrationResult(
                None,
                None,
                self.meta.get("ece"),
                "incomplete feature vector — complete-case policy, no imputation",
            )
        calibrated = raw
        if self.isotonic is not None:
            xs, ys = self.isotonic
            calibrated = ys[0]
            for xv, yv in zip(xs, ys):
                if xv <= raw:
                    calibrated = yv
        return CalibrationResult(
            round(calibrated, 4),
            round(raw, 4),
            self.meta.get("ece"),
            f"weights sha256 {getattr(self, 'sha256', '')[:16]}…; report ECE "
            f"{self.meta.get('ece')} — advisory only",
        )
