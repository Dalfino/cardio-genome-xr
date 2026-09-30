"""esm-scorer service tests — offline, deterministic, no torch required."""

import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT / "packages" / "cgen-core"))
sys.path.insert(0, str(REPO_ROOT / "services" / "esm-scorer"))

from esm_scorer import main as svc  # noqa: E402
from esm_scorer.scoring import (  # noqa: E402
    DeterministicStubBackend,
    ScoreCache,
    ValidationError,
    score_variant,
    sha8,
    validate_variant,
)
from fastapi.testclient import TestClient  # noqa: E402

client = TestClient(svc.app)

# Deterministic 22-aa test substrate
SEQ = "MADAAKLQYRVESGNEEKGKPR"


class TestValidation:
    def test_happy_path_returns_uppercase_sequence(self):
        assert validate_variant(SEQ.lower(), 3, "D", "N") == SEQ

    def test_position_out_of_range(self):
        with pytest.raises(ValidationError):
            validate_variant(SEQ, 0, "M", "K")
        with pytest.raises(ValidationError):
            validate_variant(SEQ, len(SEQ) + 1, "K", "R")

    def test_wt_mismatch_rejected(self):
        with pytest.raises(ValidationError, match="claims wt=R"):
            validate_variant(SEQ, 1, "R", "K")  # SEQ[0] is M

    def test_identical_residues_rejected(self):
        with pytest.raises(ValidationError, match="identical"):
            validate_variant(SEQ, 2, "A", "A")

    def test_non_aa_letters_rejected(self):
        with pytest.raises(ValidationError):
            validate_variant(SEQ, 2, "A", "Z")


class TestStubBackend:
    def test_deterministic(self):
        b = DeterministicStubBackend()
        a1 = score_variant(b, SEQ, 4, "A", "V")
        a2 = score_variant(b, SEQ, 4, "A", "V")
        assert a1["llr"] == a2["llr"]
        assert a1["is_stub"] is True

    def test_llr_is_mt_minus_wt(self):
        b = DeterministicStubBackend()
        rec = score_variant(b, SEQ, 4, "A", "V")
        assert rec["llr"] == pytest.approx(rec["mt_logprob"] - rec["wt_logprob"], abs=1e-5)

    def test_positions_differ(self):
        b = DeterministicStubBackend()
        r1 = score_variant(b, SEQ, 4, "A", "V")
        r2 = score_variant(b, SEQ, 12, "E", "K")
        assert r1["llr"] != r2["llr"]


class TestCache:
    def test_cache_hit_skips_backend(self, tmp_path):
        from cgen_core.caching import DiskCache

        calls = {"n": 0}

        class CountingBackend(DeterministicStubBackend):
            def logprobs_at(self, sequence, position):
                calls["n"] += 1
                return super().logprobs_at(sequence, position)

        b = CountingBackend()
        cache = ScoreCache(DiskCache(tmp_path, "esm-scores"))
        first = score_variant(b, SEQ, 4, "A", "V", protein="TEST", cache=cache)
        assert first["cached"] is False
        assert calls["n"] == 1
        second = score_variant(b, SEQ, 4, "A", "V", protein="TEST", cache=cache)
        assert second["cached"] is True
        assert calls["n"] == 1  # backend not re-consulted
        assert second["llr"] == first["llr"]

    def test_cache_key_includes_backend(self, tmp_path):
        from cgen_core.caching import DiskCache

        cache = ScoreCache(DiskCache(tmp_path, "esm-scores"))
        b1, b2 = DeterministicStubBackend(), DeterministicStubBackend()
        b2.model_version = "stub-v2"
        k1 = cache.key(b1, "P", SEQ, 4, "A", "V")
        k2 = cache.key(b2, "P", SEQ, 4, "A", "V")
        assert k1 != k2

    def test_protein_absent_falls_back_to_sequence_hash(self):
        b = DeterministicStubBackend()
        rec = score_variant(b, SEQ, 4, "A", "V")
        assert rec["protein"] == sha8(SEQ)


class TestApi:
    def test_healthz(self):
        r = client.get("/healthz")
        assert r.status_code == 200 and r.json()["service"] == "esm-scorer"

    def test_readyz(self):
        r = client.get("/readyz")
        assert r.status_code == 200
        body = r.json()
        assert body["ready"] is True
        assert body["backend"] == "deterministic-stub" and body["is_stub"] is True

    def test_score_endpoint_roundtrip(self):
        payload = {
            "variants": [
                {"protein": "TEST", "sequence": SEQ, "position": 4, "wt": "A", "mt": "V"},
                {"protein": "TEST", "sequence": SEQ, "position": 12, "wt": "E", "mt": "K"},
            ]
        }
        r = client.post("/v1/esm/score", json=payload)
        assert r.status_code == 200
        body = r.json()
        assert body["scored"][0]["is_stub"] is True
        assert body["scored"][1]["llr"] == pytest.approx(
            body["scored"][1]["mt_logprob"] - body["scored"][1]["wt_logprob"], abs=1e-5
        )
        assert body["errors"] == []

    def test_score_endpoint_validation_error_reported(self):
        payload = {
            "variants": [
                {
                    "protein": "TEST",
                    "sequence": SEQ,
                    "position": 1,
                    "wt": "W",
                    "mt": "K",
                },  # wrong wt
            ]
        }
        r = client.post("/v1/esm/score", json=payload)
        assert r.status_code == 422
        assert "claims wt=W" in r.json()["detail"][0]["error"]

    def test_backend_endpoint(self):
        r = client.get("/v1/esm/backend")
        assert r.status_code == 200
        assert r.json()["is_stub"] is True
