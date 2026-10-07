"""incident_scope (C20) — audit-log scoping and the DRAFT S1 packet."""

import datetime as dt
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from incident_scope import gene_of, main, render_packet, scope  # noqa: E402

# Same convention as cgen_core.audit: records carry the HOST's local offset,
# so tests are timezone-portable.
OFF = dt.datetime.now().astimezone().strftime("%z")


def rec(ts, event, service="orchestrator", subject="rev1", resource="", detail=None, outcome="ok"):
    return {
        "id": f"{ts}-{event}",
        "ts": ts,
        "service": service,
        "event": event,
        "subject": subject,
        "resource": resource,
        "outcome": outcome,
        "detail": detail or {},
    }


@pytest.fixture()
def audit_log(tmp_path):
    lines = [
        rec(
            f"2026-10-06T23:59:00{OFF}",
            "pipeline_run",
            detail={"variants": ["NM_001005242.3(PKP2):c.2014-2A>G"]},
        ),  # before window
        rec(
            f"2026-10-07T09:00:00{OFF}",
            "pipeline_run",
            detail={
                "parsed": 2,
                "with_evidence": 2,
                "variants": [
                    "NM_001613.4(ACTA2):c.47G>A",
                    "NM_001005242.3(PKP2):c.2014-2A>G",
                ],
                "engine_version": "0.5.2",
            },
        ),
        rec(
            f"2026-10-07T10:30:00{OFF}",
            "pipeline_report",
            subject="rev2",
            resource="NM_000257.3(MYH7):c.1207G>A",
            detail={"sha256": "ab12", "codes": 2},
        ),
        rec(
            f"2026-10-07T11:00:00{OFF}",
            "healthz",
            service="gene-panel",
            subject="probe",
            resource="",
            outcome="ok",
        ),
        rec(
            f"2026-10-08T00:00:00{OFF}",
            "pipeline_run",
            detail={"variants": ["NM_000260.4(MYBPC3):c.999G>T"]},
        ),  # after window -> excluded
    ]
    bad_line = "{not json at all"
    p = tmp_path / "audit.jsonl"
    p.write_text("\n".join(json.dumps(x) for x in lines) + "\n" + bad_line + "\n")
    return p


def test_scope_window_and_variants(audit_log):
    sc = scope([audit_log], since="2026-10-07", until="2026-10-07")
    assert sc["n_events"] == 3  # two pipeline events + healthz, boundary days excluded
    assert sc["n_variants"] == 3  # ACTA2, PKP2, MYH7
    assert "ACTA2" in sc["genes"] and "PKP2" in sc["genes"] and "MYH7" in sc["genes"]
    assert set(sc["services"]) == {"orchestrator", "gene-panel"}
    assert set(sc["subjects"]) == {"rev1", "rev2", "probe"}
    assert sc["window"]["first"] == f"2026-10-07T09:00:00{OFF}"
    assert sc["window"]["last"] == f"2026-10-07T11:00:00{OFF}"


def test_scope_event_filter_reports_resource_variants(audit_log):
    sc = scope([audit_log], since="2026-10-07", until="2026-10-07", event="pipeline_report")
    assert sc["n_events"] == 1
    assert list(sc["variants"]) == ["NM_000257.3(MYH7):c.1207G>A"]  # from resource field


def test_scope_resource_substring(audit_log):
    sc = scope([audit_log], resource_substr="MYH7")
    assert sc["n_events"] == 1
    assert sc["genes"] == ["MYH7"]


def test_scope_empty_is_reportable(audit_log):
    sc = scope([audit_log], since="2020-01-01", until="2020-01-02")
    assert sc["n_events"] == 0 and sc["n_variants"] == 0
    assert sc["window"]["first"] is None


def test_scope_rejects_inverted_window(audit_log):
    with pytest.raises(SystemExit):
        scope([audit_log], since="2026-10-09", until="2026-10-01")


def test_gene_of():
    assert gene_of("NM_001005242.3(PKP2):c.2014-2A>G") == "PKP2"
    assert gene_of("NM_000257.3:c.1207G>A") is None  # no gene parens


def test_packet_is_draft_and_complete(audit_log):
    sc = scope([audit_log], since="2026-10-07", until="2026-10-07", event="pipeline_run")
    packet = render_packet(sc, "model rollback test", ["logs/audit.jsonl"])
    assert "DRAFT" in packet and "NOT SENT" in packet
    assert "model rollback test" in packet
    assert "NM_001005242.3(PKP2):c.2014-2A>G" in packet
    assert "PKP2" in packet
    assert "S1" in packet  # severity ladder reference
    assert "commander" in packet.lower()


def test_cli_end_to_end(tmp_path, audit_log, capsys, monkeypatch):
    out_json = tmp_path / "scope.json"
    out_md = tmp_path / "packet.md"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "incident_scope.py",
            str(audit_log),
            "--since",
            "2026-10-07",
            "--until",
            "2026-10-07",
            "--event",
            "pipeline_run",
            "--json",
            str(out_json),
            "--packet",
            str(out_md),
            "--title",
            "bad model release",
        ],
    )
    code = main()
    assert code == 0
    payload = json.loads(out_json.read_text())
    assert payload["n_variants"] == 2
    assert payload["window"]["since"] == "2026-10-07"
    md = out_md.read_text()
    assert "bad model release" in md and "DRAFT" in md


def test_cli_exit_2_when_nothing_matched(tmp_path, audit_log, monkeypatch):
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "incident_scope.py",
            str(audit_log),
            "--since",
            "2020-01-01",
            "--until",
            "2020-01-02",
        ],
    )
    assert main() == 2
