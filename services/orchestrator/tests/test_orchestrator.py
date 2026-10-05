"""Orchestrator tests — E2E pipeline, golden parity (drift guard), honesty.

The golden-parity test is the drift guard: the orchestrator must produce
EXACTLY the same evidence codes as the gate scripts (build_feature_table +
build_evidence_table) on the full golden set. Any divergence is a bug in
either layer and must be fixed before merge — a silent drift between the
"eval path" and the "serving path" is a project kill-switch tier error.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

SVC = Path(__file__).resolve().parents[1]
REPO_ROOT = SVC.parents[1]
for p in (
    SVC,
    REPO_ROOT / "packages" / "cgen-core",
    REPO_ROOT / "services" / "esm-scorer",
    REPO_ROOT / "services" / "structure-mapper",
    REPO_ROOT / "services" / "splice-scorer",
    REPO_ROOT / "services" / "variant-ingest",
    REPO_ROOT / "services" / "acmg-aggregator",
    REPO_ROOT / "services" / "report-builder",
    REPO_ROOT / "scripts",
):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from orchestrator.pipeline import Orchestrator  # noqa: E402

GOLDEN = REPO_ROOT / "eval/golden_sets/golden50.json"
EVIDENCE = REPO_ROOT / "eval/reports/golden_evidence.json"

# The drift-guard suite needs the manifest-restorable data spine (AFDB
# structures + ClinVar panel TSV), which is deliberately gitignored and
# fetched by `make restore-data`. A fresh clone without data CANNOT run
# these tests — skip honestly with the restore instruction instead of
# failing (CI runs the data-light suite; the full gate runs in the data
# environment after restore, per docs/compute_runbook.md).
_SPINE_OK = (REPO_ROOT / "data/clinvar/clinvar_panel_variants.tsv").exists() and len(
    list((REPO_ROOT / "data/afdb").glob("*.pdb"))
) >= 13

pytestmark = pytest.mark.skipif(
    not _SPINE_OK,
    reason="data spine absent (AFDB/ClinVar) — run `make restore-data` then rerun; "
    "see docs/compute_runbook.md. CI intentionally runs the data-light suite.",
)


@pytest.fixture(scope="module")
def orch() -> Orchestrator:
    o = Orchestrator(repo_root=REPO_ROOT)
    o._ensure_loaded()
    return o


@pytest.fixture(scope="module")
def golden_variants() -> list[dict]:
    return json.loads(GOLDEN.read_text(encoding="utf-8"))["variants"]


@pytest.fixture(scope="module")
def golden_run(orch, golden_variants) -> dict:
    return orch.run(golden_variants)


# -- drift guard: orchestrator output == gate-script output ---------------------


def test_golden_parity_codes(golden_run):
    """Codes per variant must match golden_evidence.json exactly."""
    expected = {
        r["id"]: r["codes"] for r in json.loads(EVIDENCE.read_text(encoding="utf-8"))["rows"]
    }
    got = {r["id"]: r["codes"] for r in golden_run["rows"]}
    assert set(got) == set(expected), "id sets diverge"
    diffs = {i: (expected[i], got[i]) for i in expected if expected[i] != got[i]}
    assert not diffs, f"evidence code drift vs gate scripts: {diffs}"


def test_golden_parity_suggestions(golden_run):
    expected = {
        r["id"]: r["suggestion"] for r in json.loads(EVIDENCE.read_text(encoding="utf-8"))["rows"]
    }
    got = {r["id"]: r["suggestion"] for r in golden_run["rows"]}
    diffs = {i: (expected[i], got[i]) for i in expected if expected[i] != got[i]}
    assert not diffs, f"suggestion drift vs gate scripts: {diffs}"


def test_golden_counts(golden_run):
    assert golden_run["n_variants"] == 50
    assert golden_run["n_parsed"] == 50
    assert golden_run["n_with_evidence"] == 48  # gate artifact value


# -- honesty guards --------------------------------------------------------------


def test_real_esm_preferred_and_labeled(golden_run):
    rows = [r for r in golden_run["rows"] if isinstance(r.get("esm"), dict)]
    scored = [r for r in rows if r["esm"].get("llr") is not None]
    real = [r for r in scored if r["esm"].get("is_stub") is False]
    stub = [r for r in scored if r["esm"].get("is_stub") is True]
    assert real, "expected real Kaggle-pass scores to surface"
    # leakage guards: every score is explicitly labeled real-or-stub, real
    # scores always carry the pass provenance, and no unlabeled score exists
    assert all(r["esm"]["is_stub"] in (True, False) for r in scored)
    assert all(r["esm"]["source"] == "kaggle-t4-pass" for r in real)
    assert stub, "expected stub rows to exist (plumbing verification)"


def test_myh7_r403q_real_score(orch):
    row = orch.feature_row(
        {
            "id": "SEED-001",
            "hgvs": "NM_000257.4:c.1208G>A",
            "gene": "MYH7",
            "protein": "p.Arg403Gln",
        }
    )
    assert row["parsed"]
    assert row["esm"]["is_stub"] is False
    assert row["esm"]["llr"] < 0  # known-deleterious -> negative LLR
    assert row["structure"]["position_uniprot"] == 403
    assert row["frequency"]["af_total"] == pytest.approx(6.84e-07, rel=0.2)


def test_offline_frequency_honest_absent(orch):
    row = orch.feature_row({"id": "X-1", "hgvs": "NM_000257.4:c.2156_2157delinsTT", "gene": "MYH7"})
    assert row["frequency"]["af_total"] is None
    assert "note" in row["frequency"]


def test_unparseable_hgvs_honest_error(orch):
    row = orch.feature_row({"id": "X-2", "hgvs": "total garbage", "gene": "MYH7"})
    assert row["parsed"] is False
    assert row.get("error")
    ev = orch.evidence_for_row(row)
    assert ev is None


def test_gene_resolved_from_transcript_index(orch):
    row = orch.feature_row({"id": "X-3", "hgvs": "NM_000257.4:c.1208G>A"})
    assert row["gene"] == "MYH7"
    assert row.get("gene_via") == "panel transcript index"


# -- determinism ----------------------------------------------------------------


def test_determinism(orch, golden_variants):
    a = orch.run(golden_variants[:10])
    b = orch.run(golden_variants[:10])
    assert json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


# -- reports --------------------------------------------------------------------


def test_report_html_contains_truth(orch):
    row = orch.feature_row(
        {
            "id": "SEED-001",
            "hgvs": "NM_000257.4:c.1208G>A",
            "gene": "MYH7",
            "protein": "p.Arg403Gln",
        }
    )
    rep = orch.report_for(row)
    assert rep["deterministic"] is True
    assert len(rep["sha256"]) == 64
    assert "RESEARCH USE ONLY" in rep["html"]
    assert "MYH7" in rep["html"] and "PM1_supporting" in rep["html"]
    assert "real" in rep["html"]  # real ESM badge, not STUB
    assert "calibration not fitted yet" in rep["html"]  # no fake probability


# -- API layer ------------------------------------------------------------------


class TestAPI:
    @pytest.fixture(scope="class")
    def client(self):
        from fastapi.testclient import TestClient
        from orchestrator.main import app

        with TestClient(app) as c:
            yield c

    def test_healthz_readyz(self, client):
        assert client.get("/healthz").json()["status"] == "ok"
        r = client.get("/readyz").json()
        assert r["ready"] is True
        # 13 golden-gene structures are manifest-restorable; the full 82-protein
        # AFDB set is fetched by `make download-afdb` (environment-dependent)
        assert r["structures"] >= 13
        assert r["real_esm_scores"] >= 40

    def test_plan_eight_stages(self, client):
        stages = client.get("/v1/pipeline/plan").json()["stages"]
        assert len(stages) == 8
        assert stages[0]["service"] == "variant-ingest"
        assert stages[-1]["service"] == "report-builder"

    def test_run_endpoint(self, client):
        r = client.post(
            "/v1/pipeline/run",
            json={
                "variants": [
                    {
                        "id": "T-1",
                        "hgvs": "NM_000257.4:c.1208G>A",
                        "gene": "MYH7",
                        "protein": "p.Arg403Gln",
                    },
                    {"id": "T-2", "hgvs": "NM_000257.4:c.2156_2157delinsTT", "gene": "MYH7"},
                ],
                "reports": False,
            },
        )
        assert r.status_code == 200
        body = r.json()
        assert body["n_variants"] == 2
        assert body["n_parsed"] == 2
        assert body["rows"][0]["esm"]["is_stub"] is False
        assert "RESEARCH USE ONLY" in body["advisory_note"]

    def test_report_endpoint(self, client):
        r = client.post(
            "/v1/pipeline/report",
            json={
                "id": "T-1",
                "hgvs": "NM_000257.4:c.1208G>A",
                "gene": "MYH7",
                "protein": "p.Arg403Gln",
            },
        )
        assert r.status_code == 200
        body = r.json()
        assert len(body["sha256"]) == 64
        assert "RESEARCH USE ONLY" in body["ruo_banner"]
        assert "PM1_supporting" in body["html"]

    def test_run_with_reports(self, client):
        r = client.post(
            "/v1/pipeline/run",
            json={
                "variants": [
                    {
                        "id": "T-3",
                        "hgvs": "NM_000257.4:c.1208G>A",
                        "gene": "MYH7",
                        "protein": "p.Arg403Gln",
                    }
                ],
                "reports": True,
            },
        )
        assert r.status_code == 200
        assert r.json()["reports"][0]["variant_id"] == "T-3"
