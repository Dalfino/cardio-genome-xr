"""acmg-aggregator tests — codes, rules, calibration, API contract.

All tests are offline and deterministic (CGX_OFFLINE=1 by default in CI).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / ".." / "packages" / "cgen-core"))

from acmg_aggregator.calibration import (  # noqa: E402
    Calibrator,
    LogisticModel,
    ece,
    features_from_bundle,
    isotonic_fit,
)
from acmg_aggregator.codes import Code, Strength, classify  # noqa: E402
from acmg_aggregator.rules import evaluate  # noqa: E402


def _code(code: str, strength: Strength) -> Code:
    return Code(code, strength, "test rationale", "test-source")


# --- combination rules -------------------------------------------------------


def test_two_very_strong_pathogenic_is_pathogenic():
    ev = [_code("PS1", Strength.VERY_STRONG), _code("PS2", Strength.VERY_STRONG)]
    assert classify(ev)["suggestion"] == "pathogenic"


def test_two_strong_benign_is_benign():
    ev = [_code("BS1", Strength.STRONG), _code("BS2", Strength.STRONG)]
    assert classify(ev)["suggestion"] == "benign"


def test_ba1_alone_is_benign():
    assert classify([_code("BA1", Strength.VERY_STRONG)])["suggestion"] == "benign"


def test_one_strong_pathogenic_one_moderate_is_vus():
    ev = [_code("PS3", Strength.STRONG), _code("PM1", Strength.MODERATE)]
    assert classify(ev)["suggestion"] == "uncertain_significance"


def test_conflict_is_surfaced_not_averaged():
    ev = [
        _code("PS1", Strength.VERY_STRONG),
        _code("PS4", Strength.STRONG),
        _code("BA1", Strength.VERY_STRONG),
    ]
    out = classify(ev)
    assert out["conflicts"], "conflicting evidence must be surfaced"
    assert out["suggestion"] == "benign"  # BA1 dominates per ACMG


def test_supporting_only_pathogenic_stays_vus():
    ev = [_code("PP3", Strength.SUPPORTING), _code("PM2_supporting", Strength.SUPPORTING)]
    assert classify(ev)["suggestion"] == "uncertain_significance"


# --- rules --------------------------------------------------------------------


def test_ba1_above_5_percent():
    codes = evaluate({"gene": "TTN", "frequency": {"af_total": 0.08}})
    assert any(c.code == "BA1" for c in codes)


def test_bs1_inheritance_aware_thresholds():
    dom = evaluate({"gene": "MYH7", "inheritance": "AD", "frequency": {"af_total": 0.002}})
    rec = evaluate({"gene": "TTR", "inheritance": "AR", "frequency": {"af_total": 0.002}})
    assert any(c.code == "BS1" for c in dom)
    assert not any(c.code == "BS1" for c in rec)  # 0.2% < 1% recessive MCF


def test_absent_variant_pm2_supporting_with_caveat():
    codes = evaluate({"gene": "MYH7", "frequency": {"found": False}})
    pm2 = [c for c in codes if c.code == "PM2_supporting"]
    assert pm2 and pm2[0].caveats, "PM2 must carry the coverage caveat"


def test_no_frequency_no_evidence():
    codes = evaluate({"gene": "MYH7"})
    assert not any(c.code.startswith(("BA", "BS", "PM2")) for c in codes)


def test_canonical_splice_lof_gene_pvs1_supporting():
    codes = evaluate({"gene": "PKP2", "splice": {"class": "canonical_acceptor"}})
    assert any(c.code == "PVS1_supporting" for c in codes)


def test_canonical_splice_non_lof_gene_pp3_not_pvs1():
    codes = evaluate({"gene": "SCN5A", "splice": {"class": "canonical_donor"}})
    assert any(c.code == "PP3" for c in codes)
    assert not any(c.code.startswith("PVS1") for c in codes)


def test_stub_esm_never_generates_evidence():
    codes = evaluate({"gene": "MYH7", "esm": {"llr": -9.0, "is_stub": True}})
    assert not any("PS3" in c.code or "PP3" in c.code for c in codes)


def test_real_esm_depletion_ps3_supporting():
    codes = evaluate({"gene": "MYH7", "esm": {"llr": -7.5, "is_stub": False}})
    assert any(c.code == "PS3_supporting" for c in codes)


def test_hotspot_loo_required_for_pm1():
    with_loo = evaluate(
        {"gene": "MYH7", "structure": {"hotspot_z": 3.2, "hotspot_leave_one_out": True}}
    )
    without = evaluate(
        {"gene": "MYH7", "structure": {"hotspot_z": 3.2, "hotspot_leave_one_out": False}}
    )
    assert any(c.code == "PM1_supporting" for c in with_loo)
    assert not any(c.code.startswith("PM1") for c in without)


def test_low_plddt_bp4():
    codes = evaluate({"gene": "FBN1", "structure": {"plddt_at_position": 42.0}})
    assert any(c.code == "BP4_supporting" for c in codes)


# --- calibration ---------------------------------------------------------------


def test_logistic_fits_separable_data():
    rows = [
        {"esm_llr": -8.0 + i * 0.1, "hotspot_z": 2.0, "plddt": 90.0, "splice_ordinal": 0.0}
        for i in range(10)
    ] + [
        {"esm_llr": 2.0 + i * 0.1, "hotspot_z": 0.0, "plddt": 90.0, "splice_ordinal": 0.0}
        for i in range(10)
    ]
    labels = [1] * 10 + [0] * 10
    model = LogisticModel(iterations=800).fit(rows, labels)
    pos = model.predict(rows[0])
    neg = model.predict(rows[-1])
    assert pos is not None and neg is not None
    assert pos > 0.8 and neg < 0.2, "separable data must be learned"


def test_logistic_never_predicts_on_incomplete_rows():
    model = LogisticModel(
        weights={"esm_llr": 1.0, "hotspot_z": 0.0, "plddt": 0.0, "splice_ordinal": 0.0}, bias=0.0
    )
    assert (
        model.predict({"esm_llr": None, "hotspot_z": None, "plddt": None, "splice_ordinal": None})
        is None
    )


def test_isotonic_is_monotone():
    xs = [0.1, 0.2, 0.3, 0.4, 0.5, 0.6]
    ys = [0.9, 0.1, 0.8, 0.2, 0.7, 0.3]  # deliberately non-monotone
    _, fitted = isotonic_fit(xs, ys)
    assert all(a <= b + 1e-9 for a, b in zip(fitted, fitted[1:]))


def test_ece_well_calibrated_is_small():
    # 0.9 predicted, 9/10 positive -> perfectly calibrated bin
    assert ece([0.9] * 10, [1] * 9 + [0]) < 1e-9
    # and miscalibration is detected
    assert ece([0.9, 0.9, 0.9, 0.9], [1, 1, 1, 0]) > 0.1


def test_calibrator_without_weights_returns_null_honestly():
    cal = Calibrator(None)
    res = cal.predict({"gene": "MYH7"})
    assert res.calibrated_p is None
    assert "not fitted" in res.note


def test_features_from_bundle_respects_labels():
    feats = features_from_bundle(
        {
            "esm": {"llr": -5.0, "is_stub": True},  # stub must be excluded
            "structure": {"hotspot_z": 2.0, "hotspot_leave_one_out": True},
            "splice": {"class": "canonical_donor"},
        }
    )
    assert feats["esm_llr"] is None
    assert feats["hotspot_z"] == 2.0
    assert feats["splice_ordinal"] == 3.0


# --- API contract ----------------------------------------------------------------


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("CGX_AUDIT_PATH", str(tmp_path / "audit.jsonl"))
    from acmg_aggregator import main as svc
    from fastapi.testclient import TestClient

    svc.settings = svc.Settings.from_env()
    svc.audit = svc.AuditLogger(svc.settings.audit_path, "acmg-aggregator")
    return TestClient(svc.app)


def test_healthz(client):
    r = client.get("/healthz")
    assert r.status_code == 200 and r.json()["service"] == "acmg-aggregator"


def test_readyz_reports_calibration_state(client):
    r = client.get("/readyz")
    body = r.json()
    assert "calibration_fitted" in body


def test_evidence_endpoint_golden_like_bundle(client, monkeypatch):
    # Hermetic: pin the calibrator to UNFITTED so the None-p assertion is
    # independent of whether data/calibration/weights.json exists (the A3
    # benchmark now ships fitted weights — see eval/exports/a3_benchmark.json).
    import acmg_aggregator.main as _m
    from acmg_aggregator.calibration import Calibrator as _Cal

    monkeypatch.setattr(_m, "calibrator", _Cal(None))
    r = client.post(
        "/v1/variant/evidence",
        json={
            "gene": "MYH7",
            "hgvs_c": "NM_000257.4:c.1208G>A",
            "inheritance": "AD",
            "frequency": {"af_total": 6.84e-07},
            "splice": {"class": "deep_intron"},
            "esm": {"llr": -7.24, "is_stub": False},
            "structure": {
                "hotspot_z": 2.5,
                "hotspot_leave_one_out": True,
                "plddt_at_position": 92.0,
            },
        },
    )
    assert r.status_code == 200
    body = r.json()
    assert body["advisory"] is True and body["research_use_only"] is True
    codes = [e["code"] for e in body["evidence"]]
    assert "PS3_supporting" in codes and "PM1_supporting" in codes
    # two moderate codes alone do NOT reach likely-pathogenic under ACMG 2015
    assert body["classification_suggestion"]["suggestion"] == "uncertain_significance"
    assert body["calibrated_probability"]["p"] is None  # weights not fitted


def test_evidence_fhir_endpoint(client):
    r = client.post("/v1/variant/evidence/fhir", json={"gene": "MYH7"})
    assert r.status_code == 200
    report = r.json()
    assert report["resourceType"] == "DiagnosticReport"
    assert report["status"] == "preliminary"
    assert "research use only" in report["conclusion"].lower()


def test_benign_route_through_api(client):
    r = client.post(
        "/v1/variant/evidence",
        json={
            "gene": "SCN5A",
            "inheritance": "AD",
            "frequency": {"af_total": 0.06},
        },
    )
    body = r.json()
    assert "BA1" in [e["code"] for e in body["evidence"]]
    assert body["classification_suggestion"]["suggestion"] == "benign"


def test_evidence_endpoint_serves_fitted_probability(client, monkeypatch, tmp_path):
    """The A3 benchmark ships data/calibration/weights.json — the service must
    serve an honest calibrated probability when weights exist (train-only fit,
    complete-case features)."""
    import acmg_aggregator.main as m
    from acmg_aggregator.calibration import Calibrator

    weights = tmp_path / "weights.json"
    weights.write_text(
        json.dumps(
            {
                "weights": {
                    "esm_llr": -2.6759,
                    "hotspot_z": 8.3174,
                    "plddt": 0.3624,
                    "splice_ordinal": 0.0,
                },
                "bias": 5.0,
                "features": ["esm_llr", "hotspot_z", "plddt", "splice_ordinal"],
                "type": "logistic-v1",
            }
        )
    )
    monkeypatch.setattr(m, "calibrator", Calibrator(weights))
    r = client.post(
        "/v1/variant/evidence",
        json={
            "gene": "MYH7",
            "hgvs_c": "NM_000257.4:c.1208G>A",
            "inheritance": "AD",
            "frequency": {"af_total": 6.84e-07},
            "splice": {"class": "deep_intron"},
            "esm": {"llr": -7.24, "is_stub": False},
            "structure": {
                "hotspot_z": 2.5,
                "hotspot_leave_one_out": True,
                "plddt_at_position": 92.0,
            },
        },
    )
    assert r.status_code == 200
    cp = r.json()["calibrated_probability"]
    assert cp["p"] is not None and 0.0 <= cp["p"] <= 1.0


def test_calibrated_probability_absent_when_feature_missing(client, monkeypatch, tmp_path):
    """Complete-case only: no hotspot -> no probability, never imputed."""
    import acmg_aggregator.main as m
    from acmg_aggregator.calibration import Calibrator

    weights = tmp_path / "weights.json"
    weights.write_text(
        json.dumps(
            {
                "weights": {
                    "esm_llr": -2.6759,
                    "hotspot_z": 8.3174,
                    "plddt": 0.3624,
                    "splice_ordinal": 0.0,
                },
                "bias": 5.0,
                "features": ["esm_llr", "hotspot_z", "plddt", "splice_ordinal"],
                "type": "logistic-v1",
            }
        )
    )
    monkeypatch.setattr(m, "calibrator", Calibrator(weights))
    r = client.post(
        "/v1/variant/evidence",
        json={
            "gene": "MYH7",
            "hgvs_c": "NM_000257.4:c.1208G>A",
            "esm": {"llr": -7.24, "is_stub": False},
            # no structure -> hotspot_z None
        },
    )
    assert r.status_code == 200
    assert r.json()["calibrated_probability"]["p"] is None


# --- v2 deployed feature order (post-pivot esm-only serving) ----------------------


def test_v2_esm_only_weights_predict_without_structure(tmp_path):
    """The deployed logistic-v2 (features ["esm_llr"]) must produce a
    calibrated probability when ONLY a real ESM score exists — the 2.3x
    coverage win over the v1 four-feature complete-case schema."""
    from acmg_aggregator.calibration import Calibrator

    weights = tmp_path / "weights.json"
    weights.write_text(
        json.dumps(
            {
                "weights": {"esm_llr": -0.4034},
                "bias": -1.3923,
                "features": ["esm_llr"],
                "type": "logistic-v2",
            }
        )
    )
    cal = Calibrator(weights)
    res = cal.predict(
        {
            "esm": {"llr": -3.4, "is_stub": False},
            "structure": {},  # no structure features at all
            "splice": {"class": "deep_intron"},
        }
    )
    assert res.calibrated_p is not None
    assert 0.0 <= res.calibrated_p <= 1.0
    # stub ESM scores never reach the model (kill-switch honesty)
    res_stub = cal.predict({"esm": {"llr": -3.4, "is_stub": True}, "structure": {}, "splice": {}})
    assert res_stub.calibrated_p is None


def test_v1_four_feature_weights_still_serve(tmp_path):
    """Backward compat: legacy logistic-v1 documents (implicit four-feature
    order, no 'features' key) keep serving after the v2 schema change."""
    from acmg_aggregator.calibration import Calibrator

    weights = tmp_path / "weights_v1.json"
    weights.write_text(
        json.dumps(
            {
                "weights": {
                    "esm_llr": -2.6759,
                    "hotspot_z": 8.3174,
                    "plddt": 0.3624,
                    "splice_ordinal": 0.0,
                },
                "bias": 5.0,
                "type": "logistic-v1",
            }
        )
    )
    cal = Calibrator(weights)
    feats = {
        "esm_llr": -7.24,
        "hotspot_z": 2.5,
        "plddt": 92.0,
        "splice_ordinal": 0.0,
    }
    assert cal.model.features == (
        "esm_llr",
        "hotspot_z",
        "plddt",
        "splice_ordinal",
    )
    res = cal.predict(
        {
            "esm": {"llr": feats["esm_llr"], "is_stub": False},
            "structure": {
                "hotspot_z": feats["hotspot_z"],
                "hotspot_leave_one_out": True,
                "plddt_at_position": feats["plddt"],
            },
            "splice": {"class": "deep_intron"},
        }
    )
    assert res.calibrated_p is not None
    # incomplete bundle (no structure) still honestly refused under v1
    res_missing = cal.predict({"esm": {"llr": feats["esm_llr"], "is_stub": False}})
    assert res_missing.calibrated_p is None


def test_shipped_weights_are_the_v2_pivot_model():
    """The repo ships the post-pivot esm-only serving model (STATE
    next-action executed): features ['esm_llr'], logistic-v2, with the
    isotonic recalibration and honest post_hoc provenance."""
    from acmg_aggregator.calibration import Calibrator

    repo_root = Path(__file__).resolve().parents[3]
    cal = Calibrator(repo_root / "data/calibration/weights.json")
    assert cal.model is not None
    assert cal.model.features == ("esm_llr",)
    assert cal.meta["type"] == "logistic-v2"
    assert cal.meta["meta"]["post_hoc"] is True
    assert cal.isotonic is not None
    assert cal.meta["meta"]["test_ece_calibrated"] == 0.04
    assert cal.meta["meta"]["n_train_complete_case"] == 3252
