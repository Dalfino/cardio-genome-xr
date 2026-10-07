"""report-builder tests — determinism, honesty labels, FHIR payload."""

from __future__ import annotations

import base64
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / ".." / "packages" / "cgen-core"))

from fastapi.testclient import TestClient  # noqa: E402
from report_builder.render import render_evidence_report, report_sha256  # noqa: E402

BUNDLE = {
    "variant_id": "SEED-001",
    "gene": "MYH7",
    "hgvs_c": "NM_000257.4:c.1208G>A",
    "condition": "HCM",
    "evidence": [
        {
            "code": "PM1_supporting",
            "strength": "moderate",
            "rationale": "3D hotspot log-ratio 4.66",
            "source": "structure-mapper",
            "caveats": ("hotspot defined against ClinVar pathogenic missense",),
        }
    ],
    "classification_suggestion": {
        "suggestion": "uncertain_significance",
        "basis": "supporting codes only",
        "conflicts": [],
    },
    "esm": {
        "llr": -3.40,
        "is_stub": False,
        "backend": "hf-esm2_t36_3B_UR50D",
        "position_uniprot": 403,
    },
    "structure": {
        "plddt": 85.5,
        "relative_sasa": 0.51,
        "hotspot": {"score": 4.66},
        "position_uniprot": 403,
    },
    "splice": {"class": "exonic"},
    "frequency": {"af_total": 6.8e-07, "grpmax": "nfe", "af_pop": {"nfe": 8.9e-07}},
    "calibrated_probability": {"p": None, "note": "not fitted"},
}


class TestRenderDeterminism:
    def test_same_input_identical_bytes(self):
        a = render_evidence_report(BUNDLE)
        b = render_evidence_report(dict(BUNDLE))
        assert a == b
        assert report_sha256(a) == report_sha256(b)

    def test_no_timestamps_or_uuids_in_html(self):
        import re

        html = render_evidence_report(BUNDLE)
        assert "uuid" not in html.lower()
        assert not re.search(r"\d{4}-\d{2}-\d{2}T\d{2}:", html)

    def test_ruo_banner_present(self):
        html = render_evidence_report(BUNDLE)
        assert "RESEARCH USE ONLY" in html

    def test_signoff_block_and_draft_watermark_present(self):
        """A7.2/RC3: every pack carries the reviewer sign-off block and
        renders as DRAFT until signed (SOP_HITL_REVIEW)."""
        html = render_evidence_report(BUNDLE)
        assert "Reviewer sign-off (required before any use)" in html
        assert "DRAFT — NOT REVIEWED" in html
        assert "SOP_HITL_REVIEW.md" in html

    def test_stub_never_rendered_as_real(self):
        bundle = dict(BUNDLE)
        bundle["esm"] = {"llr": -1.0, "is_stub": True, "backend": "deterministic-stub"}
        html = render_evidence_report(bundle)
        assert "STUB" in html and 'class="real"' not in html

    def test_real_score_badged_real(self):
        html = render_evidence_report(BUNDLE)
        assert 'class="real"' in html

    def test_missing_features_rendered_as_missing(self):
        bundle = {"gene": "FBN1", "hgvs_c": "NM_000138.5:c.5966G>T"}
        html = render_evidence_report(bundle)
        assert "not scored yet" in html or "n/a" in html
        assert "no structure covers this position" in html

    def test_experimental_fragment_labels(self):
        bundle = dict(BUNDLE)
        bundle["structure"] = {
            "position_uniprot": 67,
            "b_factor": 42.0,
            "relative_sasa": 0.0,
            "hotspot": {"score": 3.17},
            "experimental": {
                "structure_source": "pdb-experimental:2M74",
                "method": "NMR",
                "resolution_angstrom": None,
                "edge_caveat": False,
            },
        }
        html = render_evidence_report(bundle)
        assert "pdb-experimental:2M74" in html
        assert "experimental, not pLDDT" in html


class TestServiceApi:
    @pytest.fixture(scope="class")
    def client(self):
        from report_builder.main import app

        return TestClient(app)

    def test_healthz(self, client):
        r = client.get("/healthz")
        assert r.status_code == 200 and r.json()["status"] == "ok"

    def test_html_endpoint(self, client):
        r = client.post("/v1/report/html", json=BUNDLE)
        assert r.status_code == 200
        body = r.json()
        assert body["deterministic"] is True
        assert len(body["sha256"]) == 64
        assert body["html"].startswith("<!doctype html>")

    def test_fhir_endpoint_payload(self, client):
        r = client.post("/v1/report/fhir", json=BUNDLE)
        assert r.status_code == 200
        body = r.json()
        dr = body["diagnostic_report"]
        assert dr["resourceType"] == "DiagnosticReport"
        form = dr["presentedForm"][0]
        assert form["contentType"].startswith("text/html")
        decoded = base64.b64decode(form["data"]).decode("utf-8")
        assert "RESEARCH USE ONLY" in decoded
        assert form["sha256"] == report_sha256(decoded)
        assert body["document_reference"]["resourceType"] == "DocumentReference"
