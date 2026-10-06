"""variant-ingest branch tests: VariantValidator cross-check + endpoint edges.

The online cross-check is tested with a fake httpx module (never touches
the network): the offline-skip, unavailable-on-error and validated-200
paths are pinned, plus the normalization-upgrade endpoint behavior.
"""

from __future__ import annotations

import asyncio
import importlib
import sys
import types
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT / "packages" / "cgen-core"))
sys.path.insert(0, str(REPO_ROOT / "services" / "variant-ingest"))


def _fresh_main(monkeypatch, offline: bool, httpx_module=None, audit_path=None):
    """Reload variant_ingest.main under a controlled environment."""
    monkeypatch.setenv("CGX_OFFLINE", "1" if offline else "0")
    monkeypatch.setenv("CGX_AUDIT_PATH", str(audit_path or "logs/audit-test.jsonl"))
    if httpx_module is not None:
        monkeypatch.setitem(sys.modules, "httpx", httpx_module)
    import variant_ingest.main as m

    return importlib.reload(m)


class _Resp200:
    status_code = 200

    def json(self):
        return {"hgvs": "ok", "warnings": []}


class _Client:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def get(self, url):
        self.last_url = url
        return _Resp200()


def _fake_httpx_200():
    mod = types.ModuleType("httpx")

    def async_client(timeout=None):
        return _Client()

    mod.AsyncClient = async_client
    return mod


def test_validator_skipped_offline(monkeypatch):
    m = _fresh_main(monkeypatch, offline=True)
    out = asyncio.run(m._variantvalidator_check("NM_000257.4:c.1208G>A"))
    assert out["validation_status"] == "skipped_offline"


def test_validator_unavailable_when_httpx_missing(monkeypatch):
    # httpx=None in sys.modules -> import inside the function raises -> honest unavailable
    m = _fresh_main(monkeypatch, offline=False, httpx_module=None)
    monkeypatch.setitem(sys.modules, "httpx", None)
    out = asyncio.run(m._variantvalidator_check("NM_000257.4:c.1208G>A"))
    assert out["validation_status"] == "unavailable"
    assert "error" in out


def test_validator_validated_on_200(monkeypatch):
    m = _fresh_main(monkeypatch, offline=False, httpx_module=_fake_httpx_200())
    out = asyncio.run(m._variantvalidator_check("NM_000257.4:c.1208G>A"))
    assert out["validation_status"] == "validated"
    assert out["source"] == "variantvalidator"
    assert "observed" in out


def test_ingest_endpoint_upgrades_normalization_when_validated(monkeypatch, tmp_path):
    # Patch the REAL httpx module's AsyncClient (never replace sys.modules
    # here: starlette's TestClient imports httpx itself and needs it intact).
    import httpx as _real_httpx

    m = _fresh_main(
        monkeypatch,
        offline=False,
        audit_path=tmp_path / "audit.jsonl",
    )
    monkeypatch.setattr(_real_httpx, "AsyncClient", lambda timeout=None: _Client())
    from fastapi.testclient import TestClient

    r = TestClient(m.app).post("/v1/ingest/hgvs", json={"hgvs": "NM_000257.4:c.1208G>A"})
    assert r.status_code == 200
    body = r.json()
    assert body["parsed"]["reference"] == "NM_000257.4"
    assert body["parsed"]["change"] == "1208G>A"
    assert body["gene_symbol"] == "MYH7"
    assert body["on_icc_panel"] is True
    assert body["validation_status"] == "validated"
    assert body["normalization"] == "crosschecked_variantvalidator"


def test_ingest_endpoint_rejects_bad_hgvs(monkeypatch):
    m = _fresh_main(monkeypatch, offline=True)
    from fastapi.testclient import TestClient

    r = TestClient(m.app).post("/v1/ingest/hgvs", json={"hgvs": "not-hgvs"})
    assert r.status_code == 422
    assert "detail" in r.json()


def test_resolve_gene_without_transcript_is_none():
    import variant_ingest.main as m

    assert m._resolve_gene({"transcript": None}) is None
    assert m._resolve_gene({}) is None
