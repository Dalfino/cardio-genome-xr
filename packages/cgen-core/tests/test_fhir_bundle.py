"""FHIR R4 bundle builder tests (v2, Phase A4).

Pins the honesty invariants of the FHIR end-to-end path:
  * bundle structure + internal reference integrity,
  * the ONLY asserted external code system is LOINC 81247-9 on the
    DiagnosticReport (variant-level coding stays text-only — we never
    invent codes),
  * research-use notes on every clinical resource,
  * no fabricated components (absent evidence -> absent components),
  * byte-determinism when `issued` is omitted.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cgen_core.fhir import (  # noqa: E402
    LOINC_MASTER_VARIANT_REPORT,
    LOINC_SYSTEM,
    RESEARCH_USE_NOTE,
    build_bundle_document,
    build_demo_patient,
    build_device,
    build_variant_observation,
)

ARGS = dict(
    variant_key="MYH7:c.1208G>A",
    gene="MYH7",
    hgvs_c="NM_000257.4:c.1208G>A",
    protein_change="p.Arg403Gln",
    evidence_codes=[
        {
            "code": "PM1",
            "strength": "moderate",
            "rationale": "hotspot 4.66",
            "source": "structure-mapper",
        },
        {
            "code": "PS3_supporting",
            "strength": "supporting",
            "rationale": "ESM LLR -3.4",
            "source": "esm-scorer",
        },
    ],
    esm={
        "llr": -3.4,
        "is_stub": False,
        "backend": "hf-esm2_t36_3B_UR50D",
        "model_version": "facebook/esm2_t36_3B_UR50D",
    },
    frequency={"af_total": 6.8e-07, "grpmax": "nfe"},
    structure={"plddt": 85.5, "relative_sasa": 0.51},
    calibrated_probability=None,
    html="<html>pack</html>",
    html_sha256="a" * 64,
)


def _bundle() -> dict:
    return build_bundle_document(**ARGS)


class TestStructure:
    def test_entry_types(self):
        b = _bundle()
        assert b["resourceType"] == "Bundle"
        assert b["type"] == "collection"
        types = [e["resource"]["resourceType"] for e in b["entry"]]
        assert types == [
            "Patient",
            "Observation",
            "DiagnosticReport",
            "DocumentReference",
            "Device",
            "Provenance",
        ]

    def test_references_resolve_within_bundle(self):
        b = _bundle()
        by_type_id = {(e["resource"]["resourceType"], e["resource"]["id"]) for e in b["entry"]}
        dr = next(
            e["resource"] for e in b["entry"] if e["resource"]["resourceType"] == "DiagnosticReport"
        )
        # DR -> Observation
        for ref in dr["result"]:
            rt, rid = ref["reference"].split("/")
            assert (rt, rid) in by_type_id
        # DR/Observation -> Patient
        assert ("Patient", "cgx-demo-patient") in by_type_id
        # DR -> Device, Provenance -> DR + Device
        assert ("Device", "cgx-report-builder") in by_type_id
        prov = next(
            e["resource"] for e in b["entry"] if e["resource"]["resourceType"] == "Provenance"
        )
        assert prov["agent"][0]["who"]["reference"] == "Device/cgx-report-builder"
        assert prov["entity"][0]["what"]["reference"] == f"DiagnosticReport/{dr['id']}"
        # every entry has a fullUrl consistent with its resource
        for e in b["entry"]:
            r = e["resource"]
            assert e["fullUrl"].endswith(f"/{r['resourceType']}/{r['id']}")

    def test_diagnostic_report_loinc(self):
        b = _bundle()
        dr = next(
            e["resource"] for e in b["entry"] if e["resource"]["resourceType"] == "DiagnosticReport"
        )
        codings = dr["code"]["coding"]
        assert len(codings) == 1
        assert codings[0]["system"] == LOINC_SYSTEM
        assert codings[0]["code"] == LOINC_MASTER_VARIANT_REPORT

    def test_only_loinc_system_is_loinc_org(self):
        """No invented external code systems anywhere in the bundle."""
        b = _bundle()
        allowed = {LOINC_SYSTEM, "http://terminology.hl7.org/CodeSystem/observation-category"}
        raw = json.dumps(b)
        assert "loinc.org" in raw  # the one asserted system

        def walk(node):
            if isinstance(node, dict):
                for k, v in node.items():
                    if k == "system" and isinstance(v, str) and v.startswith("http"):
                        assert v in allowed or v.startswith("https://cardio-genome-xr.local"), v
                    walk(v)
            elif isinstance(node, list):
                for x in node:
                    walk(x)

        walk(b)

    def test_research_use_note_everywhere(self):
        """Every clinical resource carries the RUO marker via a valid R4
        element (note for Observation/DR/Device/Provenance; meta.tag for
        Patient; securityLabel for DocumentReference)."""
        b = _bundle()
        for e in b["entry"]:
            r = e["resource"]
            rt = r["resourceType"]
            if rt == "Patient":
                text = json.dumps(r.get("meta", {}).get("tag", []))
            elif rt == "DocumentReference":
                text = json.dumps(r.get("securityLabel", []))
            else:
                text = " ".join(n["text"] for n in r.get("note", []))
            assert "Research use only" in text, rt
        assert RESEARCH_USE_NOTE in b["meta"]["tag"][0]["display"]


class TestHonesty:
    def test_no_fabricated_components(self):
        obs = build_variant_observation(
            variant_key="X",
            evidence_codes=[],  # no codes
            esm={"is_stub": True},  # no llr
            frequency={},  # no af
        )
        assert "component" not in obs

    def test_stub_esm_never_emitted_as_real(self):
        obs = build_variant_observation(variant_key="X", esm={"llr": 1.0, "is_stub": True})
        comp = obs["component"][0]
        assert "is_stub=True" in comp["note"][0]["text"]

    def test_calibration_absent_when_unfitted(self):
        obs = build_variant_observation(variant_key="X", calibrated_probability={"p": None})
        assert not any("Calibrated" in c["code"]["text"] for c in obs.get("component", []))

    def test_synthetic_patient_never_real_pii(self):
        p = build_demo_patient()
        assert p["id"] == "cgx-demo-patient"
        assert p["name"][0]["family"] == "DEMO"


class TestDeterminism:
    def test_same_input_identical_bundle(self):
        assert json.dumps(_bundle(), sort_keys=True) == json.dumps(_bundle(), sort_keys=True)

    def test_different_variant_different_ids(self):
        other = build_bundle_document(**{**ARGS, "variant_key": "TTR:c.424G>A"})
        assert other["id"] != _bundle()["id"]

    def test_no_wall_clock_when_issued_omitted(self):
        raw = json.dumps(_bundle())
        assert "effectiveDateTime" not in raw
        assert "DateTime" not in raw

    def test_issued_included_when_passed(self):
        b = build_bundle_document(**{**ARGS, "issued": "2026-10-05T00:00:00Z"})
        dr = next(
            e["resource"] for e in b["entry"] if e["resource"]["resourceType"] == "DiagnosticReport"
        )
        assert dr["issued"] == "2026-10-05T00:00:00Z"

    def test_html_embedded_base64(self):
        import base64

        b = _bundle()
        dr = next(
            e["resource"] for e in b["entry"] if e["resource"]["resourceType"] == "DiagnosticReport"
        )
        data = dr["presentedForm"][0]["data"]
        assert base64.b64decode(data).decode("utf-8") == "<html>pack</html>"
        assert dr["presentedForm"][0]["sha256"] == "a" * 64


class TestV1BackCompat:
    def test_v1_builders_still_work(self):
        from cgen_core.fhir import build_diagnostic_report, build_observation_genomic

        obs = build_observation_genomic("k", "c", "v")
        rep = build_diagnostic_report("k", ["x"], [obs])
        assert rep["resourceType"] == "DiagnosticReport"
        assert build_device()["resourceType"] == "Device"


if __name__ == "__main__":
    sys.exit(__import__("pytest").main([__file__, "-v"]))
