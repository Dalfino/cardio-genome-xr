"""HL7 v2.5.1 flat-file builder (ORU^R01) — research-use.

A6.2 (2026-10-07): the classic LIMS/EHR interoperability format alongside
FHIR R4. Produces a deterministic ORU^R01 unsolicited-observation message
carrying the same evidence pack payload as the FHIR bundle:

  MSH  message header (content-derived control ID, version 2.5.1)
  PID  synthetic demo patient (NEVER real PII — same identity as FHIR)
  OBR  observation request, LOINC 81247-9 Master HL7 genetic variant report
  OBX  one observation per evidence component (variant id, gene, HGVS,
       ACMG/AMP 2015 code set, ESM-2 LLR, gnomAD AF, structure features,
       calibrated probability) + RUO banner
  NTE  research-use + terminology-honesty notes

Terminology honesty (same rule as FHIR builders): the ONLY asserted code
is LOINC 81247-9 at OBR-4. OBX-3 identifiers are text-only (ce_text
component); we never invent variant-level code systems.

Determinism: identical inputs -> byte-identical output. MSH-7
(date/time of message) is included ONLY when the caller passes ``issued``
(the demo path omits it); MSH-10 (message control ID) and OBX-4 (sub-id)
are derived from a content hash, never from randomness.

Segment terminator is a single CR (0x0D) per the HL7 v2 specification;
this is a flat file — MLLP framing (0x0B ... 0x1C 0x0D) is a transport
concern and is deliberately NOT included.
"""

from __future__ import annotations

import hashlib

LOINC_MASTER_VARIANT_REPORT = "81247-9"
SENDING_APP = "CardioGenomeXR"
SENDING_FACILITY = "cgx-research"
RECEIVING_APP = "EHR-LIMS-adapter"
RECEIVING_FACILITY = "research-partner"
VERSION_ID = "2.5.1"

RESEARCH_USE_NOTE = (
    "Research use only. Advisory evidence pack for credentialed clinicians; "
    "not for clinical decision-making."
)
TERMINOLOGY_NOTE = (
    "Variant-level coding is text-only pending terminology review; only the "
    "report-level LOINC 81247-9 is asserted."
)

_FIELD = "|"
_COMP = "^"
_SUBCOMP = "&"
_REPEAT = "~"
_ESCAPE = "\\"

_ESCAPES = {
    _FIELD: "\\F\\",
    _COMP: "\\S\\",
    _SUBCOMP: "\\T\\",
    _REPEAT: "\\R\\",
    _ESCAPE: "\\E\\",
}


def esc(value: object) -> str:
    """Escape HL7 v2 delimiter/special characters in a value.

    Also drops CR/LF (HL7 values may not contain raw segment terminators)
    and trailing whitespace (HL7 strips it as insignificant).
    """
    text = str(value if value is not None else "")
    text = text.replace("\r", " ").replace("\n", " ")
    out: list[str] = []
    for ch in text:
        out.append(_ESCAPES.get(ch, ch))
    return "".join(out).rstrip()


def _num(value: object) -> str:
    """Deterministic numeric formatting (HL7 NM: E-notation uppercase,
    no platform-dependent repr). None -> empty field."""
    if value is None:
        return ""
    try:
        out = f"{float(value):.6g}"
    except (TypeError, ValueError):
        return esc(value)
    if "e" in out:  # HL7 v2.5.1 NM grammar requires uppercase E
        out = out.replace("e", "E")
    return out


def _set_id(n: int) -> str:
    return str(n)


def _content_digest(parts: list[str]) -> str:
    return hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()[:16]


def _msh(issued: str | None, control_id: str) -> str:
    # MSH is special: MSH-1 IS the field separator and MSH-2 IS the encoding
    # characters, so the delimited field list starts at MSH-3 (sending app).
    # Fields composed by us (MSH-9 message type) carry REAL component
    # separators and must NOT be value-escaped — only MSH-7 (caller text)
    # and the control id pass through esc(); both are delimiter-free after
    # that by construction.
    head = f"MSH{_FIELD}{_COMP}{_REPEAT}{_ESCAPE}{_SUBCOMP}"
    rest = [
        SENDING_APP,  # MSH-3 sending application
        SENDING_FACILITY,  # MSH-4 sending facility
        RECEIVING_APP,  # MSH-5 receiving application
        RECEIVING_FACILITY,  # MSH-6 receiving facility
        esc(issued or ""),  # MSH-7 date/time of message (omitted in demo path)
        "",  # MSH-8 security
        f"ORU{_COMP}R01{_COMP}ORU_R01",  # MSH-9 message type (raw components)
        esc(control_id),  # MSH-10 message control ID (content-derived hex)
        "T",  # MSH-11 processing id (T = training/research)
        VERSION_ID,  # MSH-12 version id 2.5.1
    ]
    return head + _FIELD + _FIELD.join(rest)


def _pid(patient_id: str, patient_name: str) -> str:
    return _FIELD.join(
        [
            "PID",
            "1",  # PID-1 set id
            "",  # PID-2 (deprecated external id)
            f"{esc(patient_id)}{_COMP}{_COMP}{_COMP}ISO",  # PID-3 identifier list
            "",  # PID-4
            f"{esc(patient_name)}{_COMP}DEMO{_COMP}SYNTHETIC",  # PID-5 name
        ]
    )


def _obr(set_id: int, placer_id: str, issued: str | None) -> str:
    obr4 = f"Master HL7 genetic variant report{_COMP}{LOINC_MASTER_VARIANT_REPORT}{_COMP}LN"
    return _FIELD.join(
        [
            "OBR",
            _set_id(set_id),
            placer_id,  # OBR-2 placer order number (content-derived)
            "",  # OBR-3 filler order number
            obr4,  # OBR-4 universal service id (LOINC 81247-9)
            "",  # OBR-5
            issued or "",  # OBR-7 observation date/time (demo path: omitted)
            "",  # OBR-8
            "",  # OBR-9
            "cgx-report-builder",  # OBR-10 collector identifier -> device
        ]
    )


def _obx(
    set_id: int,
    value_type: str,
    identifier_text: str,
    value: str,
    sub_id: str,
    status: str = "P",
) -> str:
    # OBX-3 observation identifier: text-only (ce component 1), no invented
    # code system — the terminology-honesty rule.
    return _FIELD.join(
        [
            "OBX",  # segment name
            _set_id(set_id),  # OBX-1 set id
            value_type,  # OBX-2 value type (ST/NM/TX)
            esc(identifier_text),  # OBX-3 (text-only identifier)
            esc(sub_id),  # OBX-4 sub-id (content-derived, supports grouping)
            value,  # OBX-5 value (already escaped/formatted by the caller)
            "",  # OBX-6 units
            "",  # OBX-7 reference range
            "",  # OBX-8 abnormal flags
            "",  # OBX-9 probability
            "",  # OBX-10 nature of abnormal test
            status,  # OBX-11 result status: P = preliminary
            "",  # OBX-12 effective last change
            "",  # OBX-13 user-defined access checks
            "",  # OBX-14 date/time of the observation
            "",  # OBX-15 producer id
            f"cgx-report-builder{_COMP}{_COMP}{_COMP}DEVICE",  # OBX-16 responsible observer
        ]
    )


def build_oru_r01(
    *,
    variant_key: str,
    gene: str | None = None,
    hgvs_c: str | None = None,
    protein_change: str | None = None,
    conclusions: list[str] | None = None,
    evidence_codes: list[dict] | None = None,
    esm: dict | None = None,
    frequency: dict | None = None,
    structure: dict | None = None,
    calibrated_probability: dict | None = None,
    patient_id: str = "cgx-demo-patient",
    patient_name: str = "CARDIOGENOME",
    issued: str | None = None,
) -> str:
    """Build one ORU^R01 flat-file message for a variant evidence pack.

    Byte-deterministic for identical inputs; ``issued`` (optional,
    ISO-8601) is echoed into MSH-7/OBR-7 — omit it for reproducible
    fixtures.
    """
    codes = sorted({str(c.get("code", "")) for c in evidence_codes or [] if c.get("code")})
    parts = [
        variant_key,
        gene or "",
        hgvs_c or "",
        protein_change or "",
        "+".join(codes),
        _num(esm.get("llr")) if esm else "",
        _num(frequency.get("af")) if frequency else "",
        _num(structure.get("plddt")) if structure else "",
        _num(structure.get("hotspot_z")) if structure else "",
        _num(calibrated_probability.get("p")) if calibrated_probability else "",
        patient_id,
        issued or "",
    ]
    control_id = _content_digest(parts)
    placer = f"CGX{control_id[:12]}"
    sub_id = control_id

    segments: list[str] = [
        _msh(issued, control_id),
        _pid(patient_id, patient_name),
        _obr(1, placer, issued),
    ]

    set_id = 1
    segments.append(_obx(set_id, "ST", "Variant identifier", esc(variant_key), sub_id))
    set_id += 1
    if gene:
        segments.append(_obx(set_id, "ST", "Gene symbol", esc(gene), sub_id))
        set_id += 1
    if hgvs_c:
        segments.append(_obx(set_id, "ST", "HGVS coding", esc(hgvs_c), sub_id))
        set_id += 1
    if protein_change:
        segments.append(_obx(set_id, "ST", "HGVS protein", esc(protein_change), sub_id))
        set_id += 1
    if codes:
        segments.append(
            _obx(
                set_id,
                "ST",
                "ACMG/AMP 2015 evidence codes",
                esc("+".join(codes)),
                sub_id,
            )
        )
        set_id += 1
    if esm and esm.get("llr") is not None:
        segments.append(
            _obx(
                set_id,
                "NM",
                "ESM-2 3B log-likelihood ratio",
                _num(esm.get("llr")),
                sub_id,
            )
        )
        set_id += 1
    if frequency and frequency.get("af") is not None:
        segments.append(
            _obx(
                set_id,
                "NM",
                "gnomAD v4.1 exomes allele frequency",
                _num(frequency.get("af")),
                sub_id,
            )
        )
        set_id += 1
    if structure:
        for key, label in (
            ("plddt", "AlphaFold pLDDT"),
            ("relative_sasa", "Relative solvent accessibility"),
            ("hotspot_z", "3D hotspot z-score"),
        ):
            if structure.get(key) is not None:
                segments.append(_obx(set_id, "NM", label, _num(structure.get(key)), sub_id))
                set_id += 1
    if calibrated_probability and calibrated_probability.get("p") is not None:
        segments.append(
            _obx(
                set_id,
                "NM",
                "Calibrated pathogenicity probability",
                _num(calibrated_probability.get("p")),
                sub_id,
            )
        )
        set_id += 1
    segments.append(_obx(set_id, "TX", "Research use banner", esc(RESEARCH_USE_NOTE), sub_id))
    set_id += 1
    for line in conclusions or []:
        if line.strip():
            segments.append(_obx(set_id, "TX", "Advisory conclusion", esc(line), sub_id))
            set_id += 1

    segments.append(_FIELD.join(["NTE", "1", "L", esc(TERMINOLOGY_NOTE), esc(RESEARCH_USE_NOTE)]))
    # HL7 v2 segment terminator: single CR per spec.
    return "\r".join(segments) + "\r"


def hl7_sha256(message: str) -> str:
    return hashlib.sha256(message.encode("utf-8")).hexdigest()
