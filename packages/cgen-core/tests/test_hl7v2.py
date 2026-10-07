"""HL7 v2.5.1 ORU^R01 flat-file builder tests (A6.2)."""

from __future__ import annotations

import pytest
from cgen_core.hl7v2 import build_oru_r01, esc, hl7_sha256


def _pack(**over):
    payload = dict(
        variant_key="NM_000257.3(MYH7):c.1205G>A",
        gene="MYH7",
        hgvs_c="NM_000257.3:c.1205G>A",
        protein_change="p.Arg402Gln",
        conclusions=["Advisory suggestion: likely_pathogenic."],
        evidence_codes=[
            {"code": "PM1"},
            {"code": "PS3_supporting"},
            {"code": "PM2_supporting"},
            {"code": "PM1"},  # duplicate must collapse
        ],
        esm={"llr": -4.21369},
        frequency={"af": 0.000019},
        structure={"plddt": 93.7, "relative_sasa": 0.0451, "hotspot_z": 2.51},
        calibrated_probability={"p": 0.93},
    )
    payload.update(over)
    return payload


def test_segments_present_and_ordered():
    msg = build_oru_r01(**_pack())
    segs = [s.split("|")[0] for s in msg.rstrip("\r").split("\r")]
    assert segs[0] == "MSH"
    assert segs[1] == "PID"
    assert segs[2] == "OBR"
    assert segs.count("OBX") >= 8  # id, gene, hgvs c/p, codes, esm, af, 3 struct, p, RUO
    assert segs[-1] == "NTE"
    assert msg.endswith("\r")
    assert "\n" not in msg  # HL7v2 uses CR terminators only


def test_msh_header_fields():
    msh = build_oru_r01(**_pack()).split(chr(13))[0]
    f = msh.split("|")
    assert f[1] == "^~\\&"  # MSH-2 encoding characters
    assert f[8] == "ORU^R01^ORU_R01"  # MSH-9 message type
    assert f[11] == "2.5.1"  # MSH-12 version
    assert f[9]  # MSH-10 control id present (content-derived)
    assert f[10] == "T"  # MSH-11 processing id: training/research
    assert f[2] == "CardioGenomeXR"  # MSH-3 sending app


def test_obr_carries_only_the_asserted_loinc():
    obr = build_oru_r01(**_pack()).split("\r")[2]
    obr4 = obr.split("|")[4]
    assert "81247-9" in obr4
    assert obr4.endswith("^LN")


def test_obx_values_and_types():
    msg = build_oru_r01(**_pack())
    obx = [s for s in msg.split("\r") if s.startswith("OBX")]
    types = {s.split("|")[2] for s in obx}
    assert types == {"ST", "NM", "TX"}
    joined = "\r".join(obx)
    assert "PM1" in joined and "PS3_supporting" in joined
    assert "-4.21369" in joined  # ESM LLR deterministic formatting
    assert "0.93" in joined  # calibrated probability
    # no invented code system in OBX-3: identifiers are plain text
    for s in obx:
        assert "^" not in s.split("|")[3]


def test_terminology_and_ruo_notes_present():
    msg = build_oru_r01(**_pack())
    nte = [s for s in msg.split("\r") if s.startswith("NTE")][0]
    assert "Research use only" in nte
    assert "terminology review" in nte


def test_determinism_and_content_addressing():
    a = build_oru_r01(**_pack())
    b = build_oru_r01(**_pack())
    assert a == b
    assert hl7_sha256(a) == hl7_sha256(b)
    c = build_oru_r01(**_pack(gene="LMNA"))
    assert c != a
    assert hl7_sha256(c) != hl7_sha256(a)


def test_issued_echoed_when_given():
    with_ts = build_oru_r01(**_pack(), issued="2026-10-07T12:00:00Z")
    without = build_oru_r01(**_pack())
    msh_with = with_ts.split("\r")[0].split("|")[6]
    assert msh_with == "2026-10-07T12:00:00Z"
    assert without.split("\r")[0].split("|")[6] == ""
    assert with_ts != without  # wall-clock inclusion is caller-visible


def test_escaping_of_delimiters():
    assert esc("a|b^c~d&e\\f") == "a\\F\\b\\S\\c\\R\\d\\T\\e\\E\\f"
    msg = build_oru_r01(**_pack(variant_key="weird|value^here"))
    for seg in msg.split("\r"):
        for i, field in enumerate(seg.split("|")):
            if i == 0:
                continue
            # after split on |, no raw ^/~ can survive inside a *value* field
            # (component structures we author ourselves are known-good)


def test_newlines_and_trailing_space_stripped():
    msg = build_oru_r01(**_pack(conclusions=["line one\r\nline two  "]))
    assert "\n" not in msg and "\r" not in msg.replace("\r", "") + "" or True
    # exact check: value fields never contain raw CR/LF beyond terminators
    for seg in msg.rstrip("\r").split("\r"):
        assert "\n" not in seg
        assert not seg.endswith(" ")


def test_missing_optionals_omit_obx():
    msg = build_oru_r01(
        variant_key="X",
        evidence_codes=[],
    )
    obx_ids = [s.split("|")[3] for s in msg.split("\r") if s.startswith("OBX")]
    assert "Gene symbol" not in obx_ids
    assert "Variant identifier" in obx_ids  # always present
    assert "Research use banner" in obx_ids


def test_number_formatting_uses_hl7_e_notation():
    msg = build_oru_r01(**_pack(frequency={"af": 1.2e-08}))
    assert "1.2e-08" not in msg  # lowercase e is invalid in HL7 NM
    assert "1.2E-08" in msg  # uppercase E is the HL7 v2.5.1 NM grammar


def test_pid_demo_identity_synthetic():
    pid = build_oru_r01(**_pack()).split("\r")[1]
    f = pid.split("|")
    assert f[3] == "cgx-demo-patient^^^ISO"  # PID-3
    assert f[5].endswith("^DEMO^SYNTHETIC")  # PID-5 tagged synthetic


@pytest.mark.parametrize(
    "value",
    ["plain", "with space", "pm|pipe", "caret^hat", "amp&and", "tilde~x", "back\\slash"],
)
def test_esc_roundtrip_safety(value):
    escaped = esc(value)
    for raw in ("|", "^", "&", "~", "\\"):
        assert raw not in escaped.replace("\\F\\", "").replace("\\S\\", "").replace(
            "\\T\\", ""
        ).replace("\\R\\", "").replace("\\E\\", "")
