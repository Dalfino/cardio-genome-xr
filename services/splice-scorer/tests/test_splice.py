"""splice-scorer tests — offline, deterministic rules."""

import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT / "packages" / "cgen-core"))
sys.path.insert(0, str(REPO_ROOT / "services" / "splice-scorer"))

from fastapi.testclient import TestClient  # noqa: E402
from splice_scorer import main as svc  # noqa: E402
from splice_scorer.rules import (  # noqa: E402
    UnparseablePosition,
    classify_splice_position,
    tokenize_position,
)

client = TestClient(svc.app)


class TestTokenizer:
    def test_exonic_plain(self):
        p = tokenize_position("1208G>A")
        assert p["kind"] == "exonic" and p["base"] == 1208 and p["offset"] == 0

    def test_intronic_donor(self):
        p = tokenize_position("1208+5G>A")
        assert p["kind"] == "intronic" and p["offset"] == 5

    def test_intronic_acceptor(self):
        p = tokenize_position("2146-2del")
        assert p["kind"] == "intronic" and p["offset"] == -2

    def test_utr3(self):
        p = tokenize_position("*99A>G")
        assert p["kind"] == "utr3" and p["utr3"] == 99

    def test_garbage_rejected(self):
        with pytest.raises(UnparseablePosition):
            tokenize_position("not-a-position")


class TestClassifier:
    def test_canonical_donor(self):
        r = classify_splice_position("1208+1G>T")
        assert r["splice_class"] == "canonical_donor"
        assert r["rule_evidence"] == "canonical_splice_disrupted"

    def test_canonical_donor_second_base(self):
        assert classify_splice_position("1208+2T>C")["splice_class"] == "canonical_donor"

    def test_canonical_acceptor(self):
        r = classify_splice_position("2146-1G>A")
        assert r["splice_class"] == "canonical_acceptor"
        assert r["rule_evidence"] == "canonical_splice_disrupted"

    def test_splice_region_donor(self):
        r = classify_splice_position("1208+5G>A")
        assert r["splice_class"] == "splice_region_donor"
        assert r["rule_evidence"] == "splice_region_variant"

    def test_splice_region_acceptor(self):
        assert classify_splice_position("2146-7A>G")["splice_class"] == "splice_region_acceptor"

    def test_deep_intronic_no_evidence(self):
        r = classify_splice_position("1208+50G>A")
        assert r["splice_class"] == "deep_intronic" and r["rule_evidence"] is None

    def test_between_region_and_deep(self):
        r = classify_splice_position("1208+15G>A")
        assert r["splice_class"] == "intronic_near_junction" and r["rule_evidence"] is None

    def test_exonic_no_evidence(self):
        r = classify_splice_position("1208G>A")
        assert r["splice_class"] == "exonic" and r["rule_evidence"] is None

    def test_spliceai_never_fabricated(self):
        r = classify_splice_position("1208+1G>T")
        assert r["spliceai_delta"] is None
        assert "not yet integrated" in r["spliceai_note"]


class TestApi:
    def test_healthz(self):
        r = client.get("/healthz")
        assert r.status_code == 200 and r.json()["service"] == "splice-scorer"

    def test_readyz(self):
        r = client.get("/readyz")
        body = r.json()
        assert body["ready"] is True and body["spliceai_integrated"] is False

    def test_batch_roundtrip(self):
        payload = {
            "variants": [
                {"transcript": "NM_000257.4", "change": "2146-2del"},
                {"transcript": "NM_000257.4", "change": "1208+5G>A"},
                {"transcript": "NM_000257.4", "change": "1208G>A"},
            ]
        }
        r = client.post("/v1/splice/score", json=payload)
        assert r.status_code == 200
        body = r.json()
        assert [x["splice_class"] for x in body["scored"]] == [
            "canonical_acceptor",
            "splice_region_donor",
            "exonic",
        ]
        assert body["errors"] == []

    def test_bad_change_422(self):
        payload = {"variants": [{"change": "???"}]}
        r = client.post("/v1/splice/score", json=payload)
        assert r.status_code == 422

    def test_auth_enforced_when_token_set(self, monkeypatch):
        # Production posture (A5.4, fail-closed): CGX_AUTH_MODE=required +
        # token set — data endpoints 401 without the token, pass with it.
        monkeypatch.setenv("CGX_API_TOKEN", "seekrit")
        monkeypatch.setenv("CGX_AUTH_MODE", "required")
        import importlib

        import cgen_core.config as cfg

        importlib.reload(cfg)
        # build a fresh app instance with the token active
        from cgen_core.auth import make_auth_dependency
        from fastapi import Depends, FastAPI

        test_app = FastAPI()
        dep = make_auth_dependency(cfg.Settings.from_env())

        @test_app.get("/v1/needs-auth")
        def ep(subject: dict = Depends(dep)):
            return {"ok": True}

        c2 = TestClient(test_app)
        assert c2.get("/v1/needs-auth").status_code == 401
        assert (
            c2.get("/v1/needs-auth", headers={"Authorization": "Bearer seekrit"}).status_code == 200
        )
