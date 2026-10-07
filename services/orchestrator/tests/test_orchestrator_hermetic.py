"""Hermetic orchestrator E2E suite — CI-runnable WITHOUT the gitignored spine.

Mini-spine philosophy (see conftest): real sequences / real ESM rows / real
frequency rows; synthetic geometry. The strict golden-parity drift-guard on
the FULL real spine remains in test_orchestrator.py (data environment).

Pinned values below (codes, hotspot score, llr/af values) are fixture drift
guards: they lock the mini-spine serving path, so any silent change in the
pipeline or its feature math fails loudly in CI.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from conftest import MYH7_R403Q, REPO_ROOT, TNNI3_R192H

TPM1_V95A = {
    "id": "TPM1-95",
    "hgvs": "NM_001018005.2:c.284T>C",
    "gene": "TPM1",
    "protein": "p.Val95Ala",
    "condition": "HCM",
}
PKP2_MISSense = {
    "id": "PKP2-X",
    "hgvs": "NM_000943.4:c.1018C>T",
    "gene": "PKP2",
    "protein": "p.Arg340Trp",
    "condition": "ARVC",
}


# -- feature rows ---------------------------------------------------------------


def test_myh7_r403q_full_feature_row(mini_orch):
    row = mini_orch.feature_row(dict(MYH7_R403Q))
    assert row["parsed"] is True
    assert row["gene"] == "MYH7"
    assert row["protein_change"] == {
        "missense": True,
        "wt": "R",
        "position": 403,
        "mt": "Q",
    }
    assert row["splice"]["splice_class"] is not None
    # structure: real sequence -> direct coordinate verification
    assert row["structure_available"] is True
    assert row["coordinate_provenance"] == {"verified": "direct"}
    st = row["structure"]
    assert st["position_uniprot"] == 403 and st["aa"] == "R"
    assert st["plddt"] == 90.0  # fixture B-factor
    assert st["relative_sasa"] is not None
    assert st["hotspot"]["score"] == pytest.approx(0.1397, abs=1e-3)
    # corpus machinery: 403 is in the pathogenic corpus -> leave-one-out runs
    assert "leave_one_out" in st["hotspot"].get("corpus", {})
    # ESM: the REAL committed Kaggle row, never a stub
    assert row["esm"]["llr"] == pytest.approx(-3.40332, abs=1e-5)
    assert row["esm"]["is_stub"] is False
    assert row["esm"]["source"] == "kaggle-t4-pass"
    assert row["esm"]["position_uniprot"] == 403
    # frequency: the REAL committed gnomAD row via the cached slice
    assert row["frequency"]["af_total"] == pytest.approx(6.84045e-07, rel=1e-6)
    assert row["frequency"]["via"] == "cached golden fetch"
    assert row["frequency"]["found"] is True
    # evidence: pinned fixture codes (drift guard)
    ev = mini_orch.evidence_for_row(row)
    assert ev["codes"] == ["PP3"]
    assert ev["suggestion"] == "uncertain_significance"
    assert ev["clinvar_reference"] == "hcm"


def test_tnni3_clinvar_protein_join_and_corpus(mini_orch):
    """CV-12424 carries no p. notation — the ClinVar TSV join must supply it."""
    row = mini_orch.feature_row(dict(TNNI3_R192H))
    assert row["parsed"] is True
    assert row["gene"] == "TNNI3"
    assert row["protein_change"]["missense"] is True
    assert row["protein_change"]["position"] == 192
    assert (row["protein_change"]["wt"], row["protein_change"]["mt"]) == ("R", "H")
    assert row["coordinate_provenance"] == {"verified": "direct"}
    assert row["esm"]["llr"] == pytest.approx(-9.009765, abs=1e-5)
    assert row["esm"]["is_stub"] is False
    # no cached frequency row, no coords -> honest absent note, PM2 not asserted
    assert row["frequency"]["af_total"] is None
    assert "PM2" in row["frequency"]["note"]
    ev = mini_orch.evidence_for_row(row)
    assert ev["codes"] == ["PS3_supporting"]


def test_run_deterministic_and_counts(mini_orch):
    a = mini_orch.run([MYH7_R403Q, TNNI3_R192H])
    b = mini_orch.run([MYH7_R403Q, TNNI3_R192H])
    assert json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)
    assert a["n_variants"] == 2 and a["n_parsed"] == 2 and a["n_with_evidence"] == 2
    assert a["code_counts"] == {"PP3": 1, "PS3_supporting": 1}
    assert a["suggestion_counts"] == {"uncertain_significance": 2}
    assert "RESEARCH USE ONLY" in a["advisory_note"]


def test_unparseable_hgvs_honest_null(mini_orch):
    out = mini_orch.run([{"id": "BAD-1", "hgvs": "not-an-hgvs-string"}])
    row = out["rows"][0]
    assert row["parsed"] is False
    assert row.get("error")
    assert row["codes"] == []
    assert out["n_parsed"] == 0 and out["n_with_evidence"] == 0
    assert mini_orch.evidence_for_row(row) is None


def test_gene_resolution_via_transcript_index(mini_orch):
    """No gene supplied -> resolved from the REAL panel transcript index."""
    v = dict(MYH7_R403Q)
    v.pop("expected_gene")
    v.pop("gene", None)
    row = mini_orch.feature_row(v)
    assert row["gene"] == "MYH7"
    assert row["gene_via"] == "panel transcript index"


def test_structure_absent_stub_esm_always_labeled(mini_orch):
    """TPM1: real accession + real sequence, but NO structure file ->
    honest structure-absent row and a DETERMINISTIC STUB score which MUST
    carry is_stub=True (kill-switch tier honesty guard)."""
    # wt at 95 must match the real committed TPM1 sequence (V -> Val95Ala)
    seqs = json.loads((REPO_ROOT / "data/gene_panel/uniprot_sequences.json").read_text())
    assert seqs["P09493"][94] == "V"
    row = mini_orch.feature_row(dict(TPM1_V95A))
    assert row["structure_available"] is False  # never fabricated
    assert row.get("structure_note") is None  # accession IS known, file absent
    assert row["esm"]["is_stub"] is True
    assert row["esm"]["backend"] == "deterministic-stub"
    assert row["esm"]["model_version"] == "stub-v1"
    assert isinstance(row["esm"]["llr"], float)
    assert row["esm"]["position_uniprot"] == 95
    # stub determinism (same variant -> same pseudo-score)
    row2 = mini_orch.feature_row(dict(TPM1_V95A))
    assert row2["esm"]["llr"] == row["esm"]["llr"]


def test_no_accession_honest_note_and_no_sequence(mini_orch):
    """PKP2 is absent from the mini enrichment: accession unknown ->
    structure note says so and ESM reports an honest no-sequence error."""
    row = mini_orch.feature_row(dict(PKP2_MISSense))
    assert row["structure_available"] is False
    assert row["structure_note"] == "no uniprot accession for gene"
    assert row["esm"]["is_stub"] is None
    assert "no sequence available" in row["esm"]["error"]


def test_live_gnomad_offline_refused(mini_orch):
    """Offline mode: live gnomAD is refused with an explicit note."""
    got = mini_orch.live_gnomad({"chrom": "chr14", "pos": 23429278, "ref": "C", "alt": "T"})
    assert got["found"] is None
    assert "offline" in got["note"]


# -- report + FHIR ----------------------------------------------------------------


def test_report_and_fhir_bundle(mini_orch):
    row = mini_orch.feature_row(dict(MYH7_R403Q))
    rep = mini_orch.report_for(row)
    assert re_fullmatch_sha(rep["sha256"])
    assert rep["deterministic"] is True
    assert rep["ruo_banner"].startswith("RESEARCH USE ONLY")
    assert "MYH7" in rep["html"]
    # '>' is HTML-escaped in the pack; assert the escaped HGVS rendering
    assert MYH7_R403Q["hgvs"].replace(">", "&gt;") in rep["html"]
    # NOTE: the HTML pack currently renders gene + HGVS, not the p. notation
    # (tracked as a report-content gap in docs/DEPLOYMENT_READINESS.md).
    bundle = rep["fhir_bundle"]
    assert bundle["resourceType"] == "Bundle"
    assert len(bundle["entry"]) == 6
    assert "81247-9" in json.dumps(bundle)  # LOINC genetic variant report
    assert "cgx-demo-patient" in json.dumps(bundle)
    # byte-deterministic reports (no wall-clock anywhere)
    rep2 = mini_orch.report_for(mini_orch.feature_row(dict(MYH7_R403Q)))
    assert rep2["sha256"] == rep["sha256"]
    assert json.dumps(rep2["fhir_bundle"], sort_keys=True) == json.dumps(bundle, sort_keys=True)


def re_fullmatch_sha(s: str) -> bool:
    return bool(__import__("re").fullmatch(r"[0-9a-f]{64}", s))


def test_run_reports_cap(mini_orch):
    out = mini_orch.run([MYH7_R403Q, TNNI3_R192H], reports=True, max_reports=1)
    assert len(out["reports"]) == 1
    assert out["reports"][0]["variant_id"] == "SEED-001"


# -- service API (main.py) ---------------------------------------------------------


@pytest.fixture()
def api(mini_orch, monkeypatch, tmp_path):
    monkeypatch.setenv("CGX_AUDIT_PATH", str(tmp_path / "audit.jsonl"))
    import orchestrator.main as m  # settings/audit built AFTER env is set

    monkeypatch.setattr(m, "get_orchestrator", lambda: mini_orch)
    from fastapi.testclient import TestClient

    return TestClient(m.app), m


def test_api_healthz(api):
    client, _ = api
    r = client.get("/healthz")
    assert r.status_code == 200
    body = r.json()
    # healthz discloses the auth posture honestly (A5.4); the hermetic
    # suite boots with CGX_AUTH_MODE=off via the root conftest.
    assert body["status"] == "ok"
    assert body["service"] == "orchestrator"
    assert body["auth"] == "off"


def test_api_readyz_counts(api):
    client, _ = api
    r = client.get("/readyz")
    assert r.status_code == 200
    body = r.json()
    assert body == {
        "ready": True,
        "structures": 2,
        "genes_with_corpora": 2,
        "real_esm_scores": 2,
        "cached_frequency_ids": 1,
    }


def test_api_plan_eight_stages(api):
    client, _ = api
    r = client.get("/v1/pipeline/plan")
    assert r.status_code == 200
    body = r.json()
    assert [s["n"] for s in body["stages"]] == list(range(1, 9))
    assert body["advisory"] is True


def test_api_run_writes_audit(api):
    client, m = api
    r = client.post(
        "/v1/pipeline/run",
        json={"variants": [MYH7_R403Q, TNNI3_R192H]},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["n_variants"] == 2 and body["n_parsed"] == 2
    assert body["code_counts"] == {"PP3": 1, "PS3_supporting": 1}
    # audit trail: one append-only line for the run, subject honestly anonymous
    lines = Path(m.audit.path).read_text().strip().splitlines()
    assert lines, "audit line missing"
    rec = json.loads(lines[-1])
    assert rec["event"] == "pipeline_run"
    assert rec["service"] == "orchestrator"
    assert rec["subject"] == "anonymous"  # no token configured -> honest


def test_api_report_endpoint_matches_pipeline(api, mini_orch):
    client, _ = api
    r = client.post("/v1/pipeline/report", json=MYH7_R403Q)
    assert r.status_code == 200
    body = r.json()
    direct = mini_orch.report_for(mini_orch.feature_row(dict(MYH7_R403Q)))
    assert body["sha256"] == direct["sha256"]  # API == in-process, byte-equal
    assert len(body["fhir_bundle"]["entry"]) == 6
