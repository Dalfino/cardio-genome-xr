"""gene-panel service tests."""

import json
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT / "packages" / "cgen-core"))
sys.path.insert(0, str(REPO_ROOT / "services" / "gene-panel"))

from fastapi.testclient import TestClient  # noqa: E402
from gene_panel import main as gp  # noqa: E402

client = TestClient(gp.app)


@pytest.fixture(scope="module")
def panel():
    resp = client.get("/v1/panel")
    assert resp.status_code == 200
    return resp.json()


class TestMeta:
    def test_healthz(self):
        r = client.get("/healthz")
        assert r.status_code == 200 and r.json()["status"] == "ok"

    def test_readyz(self, panel):
        r = client.get("/readyz")
        assert r.status_code == 200
        assert r.json()["ready"] is True
        assert r.json()["genes"] >= 60


class TestPanel:
    def test_panel_summary(self, panel):
        assert panel["panel_id"] == "CGX-ICC-v1"
        assert panel["gene_count"] == 82
        assert panel["category_counts"]["HCM"] >= 8
        assert panel["category_counts"]["Aortopathy"] >= 10
        assert "curated" in panel["provenance"]

    def test_list_genes_all(self, panel):
        r = client.get("/v1/panel/genes")
        assert r.status_code == 200
        assert len(r.json()) == panel["gene_count"]

    def test_filter_category(self):
        r = client.get("/v1/panel/genes", params={"category": "ARVC"})
        assert r.status_code == 200
        genes = r.json()
        assert genes and all("ARVC" in g["categories"] for g in genes)
        assert {g["symbol"] for g in genes} >= {"PKP2", "DSP", "DSG2"}

    def test_filter_tier_and_inheritance(self):
        r = client.get("/v1/panel/genes", params={"tier": 1, "inheritance": "AD"})
        assert r.status_code == 200
        assert all(g["tier"] == 1 and "AD" in g["inheritance"] for g in r.json())

    def test_get_gene_myh7(self):
        r = client.get("/v1/panel/genes/MYH7")
        assert r.status_code == 200
        g = r.json()
        assert g["symbol"] == "MYH7"
        assert "HCM" in g["categories"]
        assert g["tier"] == 1
        # enrichment fields exist (may be null before `make fetch-mane`)
        assert "mane_transcript" in g and "uniprot" in g

    def test_get_gene_case_insensitive(self):
        assert client.get("/v1/panel/genes/mybpc3").json()["symbol"] == "MYBPC3"

    def test_get_gene_404(self):
        assert client.get("/v1/panel/genes/ZZZ999").status_code == 404


class TestTranscripts:
    def test_transcript_index_endpoint(self):
        r = client.get("/v1/panel/transcripts")
        assert r.status_code == 200
        body = r.json()
        # enrichment may be absent pre-fetch: index can legitimately be empty
        assert isinstance(body["transcripts"], dict)

    def test_transcript_lookup_known_or_404(self):
        r = client.get("/v1/panel/transcripts")
        idx = r.json()["transcripts"]
        if idx:  # after make fetch-mane
            acc, symbol = next(iter(idx.items()))
            r2 = client.get(f"/v1/panel/transcripts/{acc}")
            assert r2.status_code == 200
            assert r2.json()["gene_symbol"] == symbol
        else:
            assert client.get("/v1/panel/transcripts/NM_000257.4").status_code == 404

    def test_transcript_lookup_version_insensitive(self, panel):
        r = client.get("/v1/panel/transcripts")
        idx = r.json()["transcripts"]
        if idx:
            acc = next(iter(idx))
            r2 = client.get(f"/v1/panel/transcripts/{acc}.99")
            assert r2.status_code == 200


class TestDataIntegrity:
    def test_panel_file_shape(self):
        path = REPO_ROOT / "data" / "gene_panel" / "panel_v1.json"
        data = json.loads(path.read_text())
        genes = data["genes"]
        assert data["gene_count"] == len(genes) == 82
        symbols = [g["symbol"] for g in genes]
        assert len(symbols) == len(set(symbols))
        assert all(1 <= g["tier"] <= 3 for g in genes)
        assert all(g["categories"] and g["inheritance"] for g in genes)
        for required in (
            "MYH7",
            "MYBPC3",
            "LMNA",
            "TTN",
            "SCN5A",
            "KCNQ1",
            "RYR2",
            "PKP2",
            "FBN1",
            "TGFBR2",
            "GLA",
            "PTPN11",
        ):
            assert required in symbols, f"expected gene missing: {required}"
