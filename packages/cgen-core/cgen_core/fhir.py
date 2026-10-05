"""FHIR R4 builders (Genomics-flavored, research-use).

v1 (kept for back-compat): structurally valid DiagnosticReport +
Observation skeletons with research-use disclaimers.

v2 (Phase A4, 2026-10-05): a full FHIR R4 **collection Bundle** per variant
report — Patient (synthetic demo identity) + variant Observation with
evidence components (ACMG codes, ESM-2 LLR, gnomAD AF, calibrated
probability when fitted) + DiagnosticReport (LOINC 81247-9, HTML pack
embedded base64) + DocumentReference + Device + Provenance.

Terminology honesty: the ONLY asserted code system is LOINC 81247-9
(Master HL7 genetic variant report) for the DiagnosticReport. Variant-level
Observation codes are text-only; deepening to variant-level LOINC / HPO /
SNOMED-CT condition coding is queued for terminology review (see
docs/DEPLOYMENT_READINESS.md) — we never invent codes.
"""

from __future__ import annotations

import base64
import hashlib
import time
import uuid

LOINC_SYSTEM = "http://loinc.org"
LOINC_MASTER_VARIANT_REPORT = "81247-9"
FHIR_BASE = "https://cardio-genome-xr.local/fhir"
CGX_VERSION = "0.4.0"

RESEARCH_USE_NOTE = (
    "Research use only. Advisory evidence pack for credentialed clinicians; "
    "not for clinical decision-making."
)

# Terminology review queue (documented, never silently asserted)
TERMINOLOGY_NOTE = (
    "Variant-level coding is text-only pending terminology review "
    "(LOINC/HPO/MONDO alignment); only the report-level LOINC 81247-9 is "
    "asserted."
)


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime())


def build_observation_genomic(
    variant_key: str,
    code_text: str,
    value_string: str,
    status: str = "preliminary",
) -> dict:
    return {
        "resourceType": "Observation",
        "id": f"obs-{uuid.uuid4().hex[:12]}",
        "status": status,
        "code": {"text": code_text},
        "valueString": value_string,
        "note": [{"text": RESEARCH_USE_NOTE}],
        "extension": [
            {
                "url": "https://cardio-genome-xr.local/fhir/StructureDefinition/variant-key",
                "valueString": variant_key,
            }
        ],
    }


def build_diagnostic_report(
    variant_key: str,
    conclusions: list[str],
    observations: list[dict] | None = None,
    status: str = "preliminary",
) -> dict:
    return {
        "resourceType": "DiagnosticReport",
        "id": f"dr-{uuid.uuid4().hex[:12]}",
        "status": status,
        "code": {"text": "Inherited cardiac condition variant evidence pack"},
        "effectiveDateTime": _now(),
        "issued": _now(),
        "conclusion": " ".join(conclusions).strip() or "No conclusions drawn.",
        "conclusionCode": [{"text": "ADVISORY — research use only; human expert signs off."}],
        "result": [{"reference": f"Observation/{o['id']}"} for o in observations or []],
        "presentedForm": [
            {
                "contentType": "application/json",
                "title": "evidence-pack",
                "data": None,  # base64 payload attached by report-builder (A4)
            }
        ],
    }


# ---------------------------------------------------------------------------
# v2 — deterministic bundle builders (Phase A4)
# ---------------------------------------------------------------------------


def _stable_id(prefix: str, *parts: str) -> str:
    """Deterministic resource id from content (byte-deterministic bundles)."""
    digest = hashlib.sha256("|".join(str(p or "") for p in parts).encode("utf-8"))
    return f"{prefix}-{digest.hexdigest()[:12]}"


def build_demo_patient(patient_id: str = "cgx-demo-patient") -> dict:
    """Synthetic, fixed demo identity. NEVER real PII."""
    return {
        "resourceType": "Patient",
        "id": patient_id,
        "meta": {
            "tag": [
                {
                    "system": FHIR_BASE + "/CodeSystem/usage",
                    "code": "synthetic-demo",
                    "display": "Synthetic demo record — never real PII",
                },
                {
                    "system": FHIR_BASE + "/CodeSystem/usage",
                    "code": "research-use-only",
                    "display": RESEARCH_USE_NOTE,
                },
            ]
        },
        "name": [{"use": "official", "family": "DEMO", "given": ["Synthetic"]}],
        "gender": "unknown",
    }


def build_device() -> dict:
    return {
        "resourceType": "Device",
        "id": "cgx-report-builder",
        "manufacturer": "CardioGenome XR (research prototype)",
        "deviceName": [{"name": "report-builder", "type": "model-name"}],
        "version": [{"valueString": CGX_VERSION}],
        "note": [{"text": RESEARCH_USE_NOTE}],
    }


def _component(code_text: str, value: dict, note: str | None = None) -> dict:
    comp = {"code": {"text": code_text}, **value}
    if note:
        comp["note"] = [{"text": note}]
    return comp


def build_variant_observation(
    *,
    variant_key: str,
    gene: str | None = None,
    hgvs_c: str | None = None,
    protein_change: str | None = None,
    evidence_codes: list[dict] | None = None,
    esm: dict | None = None,
    frequency: dict | None = None,
    structure: dict | None = None,
    calibrated_probability: dict | None = None,
    status: str = "preliminary",
    patient_id: str = "cgx-demo-patient",
) -> dict:
    """Variant-level Observation carrying the evidence components.

    Only components with real input values are emitted — absent evidence is
    never fabricated. All coding is text-only except where noted.
    """
    oid = _stable_id("obs", "variant", variant_key)
    comps: list[dict] = []

    codes = [c.get("code", "") for c in evidence_codes or [] if c.get("code")]
    if codes:
        comps.append(
            _component(
                "ACMG/AMP 2015 evidence codes",
                {
                    "valueCodeableConcept": {
                        "coding": [
                            {
                                "system": FHIR_BASE + "/CodeSystem/acmg-2015",
                                "code": "+".join(sorted(codes)),
                            }
                        ],
                        "text": ", ".join(codes),
                    }
                },
            )
        )

    esm = esm or {}
    llr = esm.get("llr")
    if isinstance(llr, (int, float)):
        comps.append(
            _component(
                "ESM-2 3B masked-marginal log-likelihood ratio",
                {
                    "valueQuantity": {
                        "value": llr,
                        "unit": "log-likelihood ratio",
                        "system": FHIR_BASE + "/CodeSystem/xr-units",
                    }
                },
                note=(  # noqa: E501 — single-line provenance string
                    f"backend={esm.get('backend', 'unknown')} "
                    f"model_version={esm.get('model_version', 'unknown')} "
                    f"is_stub={bool(esm.get('is_stub'))}"
                ),
            )
        )

    freq = frequency or {}
    af = freq.get("af_total", freq.get("af"))
    if isinstance(af, (int, float)):
        comps.append(
            _component(
                "Population allele frequency (gnomAD v4.1 exomes; exome-only AN)",
                {
                    "valueQuantity": {
                        "value": af,
                        "unit": "allele frequency",
                        "system": FHIR_BASE + "/CodeSystem/xr-units",
                    }
                },
                note="source="
                + (freq.get("source") or "gnomad-v4.1-exomes")
                + (f"; grpmax={freq['grpmax']}" if freq.get("grpmax") else ""),
            )
        )

    if structure:
        bits = [
            f"{k}={v}"
            for k, v in sorted(structure.items())
            if isinstance(v, (bool, int, float, str))
        ][:8]
        if bits:
            comps.append(
                _component("Structure features (AFDB/fragments)", {"valueString": "; ".join(bits)})
            )

    cp = calibrated_probability or {}
    if isinstance(cp.get("p"), (int, float)):
        comps.append(
            _component(
                "Calibrated probability of pathogenicity",
                {
                    "valueQuantity": {
                        "value": cp["p"],
                        "unit": "probability",
                        "system": FHIR_BASE + "/CodeSystem/xr-units",
                    }
                },
                note=(
                    f"calibrator={cp.get('calibrator', 'unknown')} "
                    f"fitted_on={cp.get('fitted_on', 'unknown')}"
                ),
            )
        )

    obs = {
        "resourceType": "Observation",
        "id": oid,
        "status": status,
        "category": [
            {
                "coding": [
                    {
                        "system": "http://terminology.hl7.org/CodeSystem/observation-category",
                        "code": "laboratory",
                    }
                ]
            }
        ],
        "code": {"text": f"Genomic variant evidence summary — {gene or 'unknown gene'}"},
        "subject": {"reference": f"Patient/{patient_id}"},
        "note": [{"text": RESEARCH_USE_NOTE}, {"text": TERMINOLOGY_NOTE}],
        "identifier": [{"system": FHIR_BASE + "/identifier/variant-key", "value": variant_key}],
        "extension": [
            {
                "url": FHIR_BASE + "/StructureDefinition/variant-key",
                "valueString": variant_key,
            },
            {
                "url": FHIR_BASE + "/StructureDefinition/hgvs-c",
                "valueString": hgvs_c or "",
            },
        ],
    }
    if gene:
        obs["extension"].append(
            {"url": FHIR_BASE + "/StructureDefinition/gene", "valueString": gene}
        )
    if protein_change:
        obs["extension"].append(
            {
                "url": FHIR_BASE + "/StructureDefinition/protein-change",
                "valueString": protein_change,
            }
        )
    if comps:
        obs["component"] = comps
    return obs


def build_bundle_document(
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
    html: str | None = None,
    html_sha256: str | None = None,
    patient_id: str = "cgx-demo-patient",
    issued: str | None = None,
) -> dict:
    """The full FHIR R4 collection Bundle for one variant evidence report.

    Deterministic: ids derive from content; wall-clock (`issued`/
    `effectiveDateTime`) is ONLY included when the caller passes it — the
    demo path omits it so bundles are byte-deterministic.
    """
    patient = build_demo_patient(patient_id)
    obs = build_variant_observation(
        variant_key=variant_key,
        gene=gene,
        hgvs_c=hgvs_c,
        protein_change=protein_change,
        evidence_codes=evidence_codes,
        esm=esm,
        frequency=frequency,
        structure=structure,
        calibrated_probability=calibrated_probability,
        patient_id=patient_id,
    )
    dr_id = _stable_id("dr", "evidence", variant_key)
    dr = {
        "resourceType": "DiagnosticReport",
        "id": dr_id,
        "status": "preliminary",
        "code": {
            "coding": [
                {
                    "system": LOINC_SYSTEM,
                    "code": LOINC_MASTER_VARIANT_REPORT,
                    "display": "Master HL7 genetic variant report",
                }
            ],
            "text": "CardioGenome XR variant evidence pack (research use only)",
        },
        "subject": {"reference": f"Patient/{patient_id}"},
        "conclusion": " ".join(conclusions or []).strip() or "No conclusions drawn.",
        "conclusionCode": [{"text": "ADVISORY — research use only; human expert signs off."}],
        "result": [{"reference": f"Observation/{obs['id']}"}],
        "performer": [{"reference": "Device/cgx-report-builder"}],
        "note": [{"text": RESEARCH_USE_NOTE}, {"text": TERMINOLOGY_NOTE}],
    }
    if issued:
        dr["effectiveDateTime"] = issued
        dr["issued"] = issued
    if html is not None:
        dr["presentedForm"] = [
            {
                "contentType": "text/html; charset=utf-8",
                "title": "evidence-pack-html",
                "data": base64.b64encode(html.encode("utf-8")).decode("ascii"),
                "sha256": html_sha256 or "",
            }
        ]

    doc_ref = {
        "resourceType": "DocumentReference",
        "id": _stable_id("docref", "evidence", variant_key),
        "status": "current",
        "docStatus": "preliminary",
        "description": "CardioGenome XR evidence pack (research use only)",
        "subject": {"reference": f"Patient/{patient_id}"},
        "securityLabel": [{"text": RESEARCH_USE_NOTE}],
        "content": [{"attachment": dr.get("presentedForm", [{}])[0]}] if html is not None else [],
    }

    provenance = {
        "resourceType": "Provenance",
        "id": _stable_id("prov", "evidence", variant_key),
        "recorded": issued or "",
        "agent": [{"who": {"reference": "Device/cgx-report-builder"}}],
        "entity": [{"what": {"reference": f"DiagnosticReport/{dr_id}"}}],
        "note": [{"text": RESEARCH_USE_NOTE}],
    }

    device = build_device()
    entries = [patient, obs, dr, doc_ref, device, provenance]
    return {
        "resourceType": "Bundle",
        "id": _stable_id("bundle", "evidence", variant_key),
        "type": "collection",
        "meta": {
            "tag": [
                {
                    "system": FHIR_BASE + "/CodeSystem/usage",
                    "code": "research-use-only",
                    "display": RESEARCH_USE_NOTE,
                }
            ]
        },
        "entry": [
            {"fullUrl": f"{FHIR_BASE}/{e['resourceType']}/{e['id']}", "resource": e}
            for e in entries
        ],
    }
