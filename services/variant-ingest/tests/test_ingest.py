"""variant-ingest service tests: parsers + endpoints + seed consistency."""

import json
import os
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT / "packages" / "cgen-core"))
sys.path.insert(0, str(REPO_ROOT / "services" / "variant-ingest"))

os.environ.setdefault("CGX_OFFLINE", "1")  # CI/offline safety

from fastapi.testclient import TestClient  # noqa: E402
from variant_ingest import main as vi  # noqa: E402
from variant_ingest.panel_index import build_transcript_index  # noqa: E402
from variant_ingest.parser import parse_hgvs, parse_vcf_row  # noqa: E402

client = TestClient(vi.app)


class TestParseHgvs:
    def test_c_substitution(self):
        r = parse_hgvs("NM_000257.4:c.1208G>A")
        assert r["transcript"] == "NM_000257"
        assert r["reference_version"] == 4
        assert r["kind"] == "c"
        assert r["change"] == "1208G>A"
        assert r["variant_type"] == "substitution"

    def test_g_substitution(self):
        r = parse_hgvs("chr14:g.234013384G>A")
        assert r["kind"] == "g" and r["variant_type"] == "substitution"
        assert "transcript" not in r

    def test_deletion_duplication_insertion_delins(self):
        assert parse_hgvs("NM_000256.3:c.1504_1505delAG")["variant_type"] == "deletion"
        assert parse_hgvs("NM_000218.3:c.1022dup")["variant_type"] == "duplication"
        assert parse_hgvs("NM_170707.4:c.991_992insGTA")["variant_type"] == "insertion"
        assert parse_hgvs("NM_000238.3:c.1882_1883delinsGG")["variant_type"] == "delins"

    def test_intronic_range(self):
        r = parse_hgvs("NM_004572.4:c.2146-2A>G")
        assert r["variant_type"] == "substitution"
        assert r["change"] == "2146-2A>G"

    def test_protein_flagged(self):
        r = parse_hgvs("NP_000248.2:p.Arg403Gln")
        assert r["kind"] == "p" and r["variant_type"] == "protein"

    def test_rejects_garbage(self):
        for bad in (
            "",
            "xx",
            "not hgvs at all",
            "SELECT * FROM variants",
            "NM_000257.4:z.9???9",
            "x" * 200,
        ):
            with pytest.raises(ValueError):
                parse_hgvs(bad)

    def test_length_cap(self):
        with pytest.raises(ValueError):
            parse_hgvs("NM_000257.4:c." + "A" * 200)


class TestParseVcf:
    def test_valid_row_tab(self):
        r = parse_vcf_row("14\t234013384\trs3689\tG\tA")
        assert r == {
            "chrom": "14",
            "pos": 234013384,
            "id": "rs3689",
            "ref": "G",
            "alt": "A",
            "symbolic": False,
            "format": "vcf",
        }

    def test_valid_row_space(self):
        r = parse_vcf_row("14 234013384 . GA G")
        assert r["ref"] == "GA" and r["alt"] == "G" and r["id"] is None

    def test_multiallelic(self):
        r = parse_vcf_row("7 150643196 . CTT C,CT")
        assert r["alt"] == "C,CT" and not r["symbolic"]

    def test_symbolic_flagged(self):
        r = parse_vcf_row("2 1000 . A <DEL>")
        assert r["symbolic"] is True

    def test_rejects_bad_rows(self):
        for bad in (
            "",
            "# comment",
            "14\tX99\t.\tG\tA",
            "14\t-5\t.\tG\tA",
            "14\t123\t.\tG\t...",
            "only three fields",
        ):
            with pytest.raises(ValueError):
                parse_vcf_row(bad)


class TestEndpoints:
    def test_healthz_readyz(self):
        assert client.get("/healthz").json()["status"] == "ok"
        r = client.get("/readyz")
        assert r.status_code == 200 and "ready" in r.json()

    def test_ingest_hgvs_offline(self):
        r = client.post("/v1/ingest/hgvs", json={"hgvs": "NM_000257.4:c.1208G>A"})
        assert r.status_code == 200
        body = r.json()
        assert body["format"] == "hgvs"
        assert body["parsed"]["variant_type"] == "substitution"
        assert body["validation_status"] == "skipped_offline"
        assert body["normalization"] == "parsed_offline"

    def test_ingest_hgvs_422_on_garbage(self):
        r = client.post("/v1/ingest/hgvs", json={"hgvs": "DROP TABLE variants;"})
        assert r.status_code == 422

    def test_ingest_vcf_mixed_rows(self):
        rows = ["14\t234013384\t.\tG\tA", "bad row here", "7\t150643196\t.\tCTT\tC"]
        r = client.post("/v1/ingest/vcf", json={"rows": rows})
        assert r.status_code == 200
        body = r.json()
        assert len(body["accepted"]) == 2
        assert len(body["rejected"]) == 1
        assert body["accepted"][0]["pos"] == 234013384

    def test_gene_resolution_consistency(self):
        """If MANE enrichment is fetched, MYH7 seed transcript must resolve to MYH7."""
        idx = build_transcript_index(vi.settings)
        if "NM_000257" in idx:  # enrichment present
            assert idx["NM_000257"] == "MYH7"
            r = client.post("/v1/ingest/hgvs", json={"hgvs": "NM_000257.4:c.1208G>A"})
            assert r.json()["gene_symbol"] == "MYH7"
            assert r.json()["on_icc_panel"] is True
        else:  # pre-fetch: must degrade honestly, not guess
            r = client.post("/v1/ingest/hgvs", json={"hgvs": "NM_000257.4:c.1208G>A"})
            assert r.json()["gene_symbol"] is None
            assert r.json()["on_icc_panel"] is False


class TestGoldenSeedConsistency:
    """Seed variants must parse, and their gene claims must match the panel."""

    @pytest.fixture(scope="class")
    def seeds(self):
        path = REPO_ROOT / "eval" / "golden_sets" / "seed_variants.json"
        return json.loads(path.read_text())["variants"]

    def test_seed_file_shape(self, seeds):
        assert 8 <= len(seeds) <= 20
        for s in seeds:
            assert s["hgvs"] and s["expected_gene"] and s["condition"]
            assert s["confidence"] in ("high", "medium", "low")

    def test_seeds_parse(self, seeds):
        for s in seeds:
            parsed = parse_hgvs(s["hgvs"])  # must not raise
            assert parsed["kind"] == "c"

    def test_seed_genes_on_panel(self, seeds):
        panel = json.loads((REPO_ROOT / "data" / "gene_panel" / "panel_v1.json").read_text())
        symbols = {g["symbol"] for g in panel["genes"]}
        for s in seeds:
            assert s["expected_gene"] in symbols, f"seed gene not on panel: {s['expected_gene']}"

    def test_seed_transcripts_resolve_to_expected_genes(self, seeds):
        idx = build_transcript_index(vi.settings)
        if not idx:
            pytest.skip("enrichment overlay not fetched yet (make fetch-mane)")
        for s in seeds:
            base = s["hgvs"].split(":")[0].split(".")[0]
            resolved = idx.get(base)
            if resolved is not None:
                assert resolved == s["expected_gene"], (
                    f"{s['hgvs']}: transcript resolves to {resolved}, expected {s['expected_gene']}"
                )
