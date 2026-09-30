"""frequency-annotator tests — offline, synthetic sources, no network."""

import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT / "packages" / "cgen-core"))
sys.path.insert(0, str(REPO_ROOT / "services" / "frequency-annotator"))

from fastapi.testclient import TestClient  # noqa: E402
from frequency_annotator import main as svc  # noqa: E402
from frequency_annotator.evidence import (  # noqa: E402
    evaluate_frequency,
    max_credible_af,
)
from frequency_annotator.sources import LocalTsvSource, NullSource  # noqa: E402


def rec(af_total=None, af_pop=None):
    return {
        "af_total": af_total,
        "af_pop": af_pop or {},
        "ac": None,
        "an": None,
        "coverage_mean": None,
        "source": "test",
        "version": "1",
        "note": "",
    }


class TestMaxCredibleAf:
    def test_ad_formula(self):
        # HCM prevalence 1/500, penetrance 0.5 -> 1/500 * 0.5 / 2 = 0.0005
        assert max_credible_af(1 / 500, 0.5, "AD") == pytest.approx(0.0005)

    def test_ar_formula_larger(self):
        # recessive ceilings are far higher than dominant for same prevalence
        assert max_credible_af(1 / 2500, 0.5, "AR") > max_credible_af(1 / 2500, 0.5, "AD")

    def test_unknown_inheritance_conservative(self):
        assert max_credible_af(1 / 500, 0.5, "??") == pytest.approx(0.0005)


class TestEvidence:
    def _codes(self, result):
        return {e["code"]: e["asserted"] for e in result["evidence"]}

    def test_ba1_common_variant(self):
        r = evaluate_frequency(rec(af_total=0.08), "MYH7", categories=["HCM"])
        codes = self._codes(r)
        assert codes["BA1"] is True

    def test_ba1_from_subpopulation(self):
        # total is rare but one population is common -> BA1 fires on the max
        r = evaluate_frequency(
            rec(af_total=0.004, af_pop={"eas": 0.06}), "MYH7", categories=["HCM"]
        )
        assert self._codes(r)["BA1"] is True

    def test_bs1_exceeds_credible_ceiling(self):
        # af 0.002 > af_max 0.0005 for MYH7 AD -> BS1
        r = evaluate_frequency(rec(af_total=0.002), "MYH7", categories=["HCM"])
        assert self._codes(r)["BS1"] is True

    def test_rare_variant_gets_pm2_supporting(self):
        r = evaluate_frequency(rec(af_total=0.000001), "MYH7", categories=["HCM"])
        codes = self._codes(r)
        assert codes["PM2_supporting"] is True
        assert codes["BS1"] is False  # and below ceiling

    def test_absent_data_pm2_not_asserted(self):
        r = evaluate_frequency(None, "MYH7", categories=["HCM"])
        codes = self._codes(r)
        assert codes["PM2_supporting"] is False
        assert "coverage" in r["evidence"][-1]["detail"]

    def test_ancestry_breakdown_always_surfaced(self):
        r = evaluate_frequency(
            rec(af_total=0.001, af_pop={"eas": 0.003, "nfe": 0.0005}), "KCNQ1", categories=["LQTS"]
        )
        assert r["ancestry_breakdown"] == {"eas": 0.003, "nfe": 0.0005}

    def test_gene_prevalence_override_used(self):
        r = evaluate_frequency(rec(af_total=0.0002), "TTR", categories=["Restrictive"])
        # TTR (amyloidosis) prevalence 1/25000 -> af_max tiny -> 0.0002 is BS1
        assert self._codes(r)["BS1"] is True


class TestSources:
    def test_null_source_honest_note(self):
        s = NullSource()
        r = s.lookup("MYH7", "NM_000257.4:c.1208G>A")
        assert r is not None and r["af_total"] is None
        assert "NOT evidence of absence" in r["note"]

    def test_local_tsv_source_lookup(self, tmp_path):
        tsv = tmp_path / "frequency_panel.tsv"
        tsv.write_text(
            "gene\thgvs_c\taf_total\taf_afr\taf_amr\taf_asj\taf_eas\taf_nfe\taf_sas\n"
            "MYH7\tNM_000257.4:c.1208G>A\t0.00013\t0.0002\t.\t.\t0.00001\t0.0002\t.\n",
            encoding="utf-8",
        )
        s = LocalTsvSource(tsv)
        r = s.lookup("myh7", "NM_000257.4:c.1208G>A")  # gene case-insensitive
        assert r["af_total"] == 0.00013
        assert r["af_pop"]["eas"] == 0.00001
        assert "sas" not in r["af_pop"]  # missing values dropped, not zeroed
        assert s.lookup("MYH7", "NM_000257.4:c.9999G>A") is None


class TestApi:
    def test_healthz_readyz(self):
        c = TestClient(svc.app)
        assert c.get("/healthz").json()["service"] == "frequency-annotator"
        body = c.get("/readyz").json()
        assert body["ready"] is True and body["source"] == "null"  # offline default

    def test_annotate_offline_honest(self):
        c = TestClient(svc.app)
        r = c.post(
            "/v1/frequency/annotate",
            json={
                "gene": "MYH7",
                "hgvs_c": "NM_000257.4:c.1208G>A",
                "categories": ["HCM"],
            },
        )
        assert r.status_code == 200
        body = r.json()
        assert body["frequency"]["af_total"] is None
        assert body["evidence"][1]["code"] == "PM2_supporting"
        assert body["evidence"][1]["asserted"] is False
        assert body["parameters"]["af_max_credible"] == 0.0005

    def test_source_info_documented(self):
        c = TestClient(svc.app)
        r = c.get("/v1/frequency/source")
        assert "swap" in r.json()["swap_policy"].lower()
