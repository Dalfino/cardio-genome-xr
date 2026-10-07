"""Drift-guard for the C9 load/perf baseline artifact.

Pins the RECORDED baseline (eval/exports/load_baseline.json) so a regression
in the artifact schema or a budget failure is a test failure, forcing an
explicit re-baselining decision instead of silent rot. This is NOT a live
performance test — perf numbers are host-dependent and belong to the
recorded artifact + its provenance.
"""

import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
BASELINE = REPO / "eval/exports/load_baseline.json"


def test_load_baseline_artifact_exists_and_is_wellformed():
    assert BASELINE.exists(), (
        "eval/exports/load_baseline.json missing — run scripts/load_baseline.py"
    )
    d = json.loads(BASELINE.read_text(encoding="utf-8"))
    assert d["task"].startswith("C9")
    assert d["host"]["cpu_count"] >= 1
    assert d["server"]["workers"] == 1
    assert d["server"]["auth"] == "required (bearer token on)"
    assert d["cold_path"]["warmup_all_50_variants_s"] > 0
    assert d["cold_path"]["first_request_ms"] > 0
    levels = {r["concurrency"]: r for r in d["pipeline_run"]}
    assert set(levels) >= {1, 4, 16}, "baseline must cover c=1/4/16"
    for lv in d["pipeline_run"]:
        lat = lv["latency_ms"]
        assert 0 < lat["p50"] <= lat["p95"] <= lat["p99"] <= lat["max"]
        assert lv["n_requests"] > 0
        assert lv["throughput_rps"] > 0


def test_load_baseline_budget_verdict_is_pass():
    d = json.loads(BASELINE.read_text(encoding="utf-8"))
    b = d["budget"]
    assert b["verdict"] == "PASS", (
        f"load budget FAILED: {b['measured_ms']} ms > {b['budget_ms']} ms — "
        "re-baseline explicitly (edit BUDGET_MS with justification) or fix the "
        "regression; do not delete this test"
    )
    assert b["measured_ms"] <= b["budget_ms"]


def test_load_baseline_records_perfect_error_budget():
    """The recorded baseline run must have completed without request errors."""
    d = json.loads(BASELINE.read_text(encoding="utf-8"))
    for lv in d["pipeline_run"] + [d["pipeline_report_single_html"]]:
        assert lv["n_errors"] == 0, (
            f"level c={lv['concurrency']} recorded {lv['n_errors']} errors — "
            "a clean baseline is required for the drift-guard to be meaningful"
        )
