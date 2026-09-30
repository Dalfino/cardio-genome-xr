"""cgen-core unit tests."""

import json

import pytest
from cgen_core.audit import AuditLogger
from cgen_core.caching import DiskCache
from cgen_core.config import Settings
from cgen_core.fhir import (
    RESEARCH_USE_NOTE,
    build_diagnostic_report,
    build_observation_genomic,
)
from cgen_core.model_registry import ModelRegistry


@pytest.fixture()
def audit(tmp_path):
    return AuditLogger(tmp_path / "audit" / "audit.jsonl", service="test-svc")


class TestAudit:
    def test_log_appends_jsonl(self, audit):
        rec = audit.log("request", subject="user1", resource="/v1/x")
        lines = audit.path.read_text().strip().splitlines()
        assert len(lines) == 1
        parsed = json.loads(lines[0])
        assert parsed["id"] == rec["id"]
        assert parsed["service"] == "test-svc"
        assert parsed["subject"] == "user1"

    def test_tail_and_ordering(self, audit):
        for i in range(5):
            audit.log("request", detail={"i": i})
        tail = audit.tail(3)
        assert [t["detail"]["i"] for t in tail] == [2, 3, 4]

    def test_audit_survives_reopen(self, tmp_path):
        path = tmp_path / "a.jsonl"
        AuditLogger(path, "svc1").log("request")
        AuditLogger(path, "svc2").log("request")
        lines = path.read_text().strip().splitlines()
        assert len(lines) == 2


class TestSettings:
    def test_offline_flag(self):
        assert Settings(offline=True).offline is True

    def test_defaults(self):
        s = Settings()
        assert s.panel_path.as_posix() == "data/gene_panel/panel_v1.json"
        assert s.api_token is None


class TestModelRegistry:
    def test_register_and_pin(self, tmp_path):
        reg = ModelRegistry(tmp_path / "reg.json")
        reg.register("esm2-650m", "v0.1", "hf:facebook/esm2_t12_35M", "a" * 64)
        reg.pin("esm2-650m", "v0.1")
        reg.save()
        reloaded = ModelRegistry(tmp_path / "reg.json")
        assert reloaded.get("esm2-650m")["sha256"] == "a" * 64
        assert reloaded.get("esm2-650m")["pinned_version"] == "v0.1"

    def test_duplicate_register_raises(self, tmp_path):
        reg = ModelRegistry(tmp_path / "reg.json")
        reg.register("x", "1", "src", "h")
        with pytest.raises(ValueError, match="already registered"):
            reg.register("x", "2", "src", "h")

    def test_unknown_pin_raises(self, tmp_path):
        with pytest.raises(KeyError):
            ModelRegistry(tmp_path / "reg.json").pin("nope", "1")


class TestFhir:
    def test_observation_shape(self):
        obs = build_observation_genomic("MYH7:c.1208G>A", "esm-llr", "-2.31")
        assert obs["resourceType"] == "Observation"
        assert obs["status"] == "preliminary"
        assert RESEARCH_USE_NOTE in obs["note"][0]["text"]

    def test_report_references_observations(self):
        obs = build_observation_genomic("k", "c", "v")
        rep = build_diagnostic_report("k", ["advisory"], [obs])
        assert rep["resourceType"] == "DiagnosticReport"
        assert rep["result"][0]["reference"] == f"Observation/{obs['id']}"
        assert rep["conclusionCode"][0]["text"].startswith("ADVISORY")


class TestDiskCache:
    def test_roundtrip_and_atomicity(self, tmp_path):
        cache = DiskCache(tmp_path / "cache", "esm")
        assert cache.get("MYH7|403") is None
        cache.set("MYH7|403", {"llr": -2.31})
        assert cache.has("MYH7|403")
        assert cache.get("MYH7|403") == {"llr": -2.31}
        cache.evict("MYH7|403")
        assert not cache.has("MYH7|403")

    def test_count(self, tmp_path):
        cache = DiskCache(tmp_path / "cache")
        for i in range(4):
            cache.set(f"k{i}", i)
        assert cache.count() == 4
