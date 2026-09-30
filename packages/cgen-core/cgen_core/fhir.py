"""FHIR R4 builders (Genomics-flavored, research-use).

v1 produces structurally valid DiagnosticReport + Observation skeletons with
research-use disclaimers. Full HGVS/variation coding (LOINC 81252-9 etc.)
deepens in Phase A4 when the report-builder service lands.
"""

from __future__ import annotations

import time
import uuid

RESEARCH_USE_NOTE = (
    "Research use only. Advisory evidence pack for credentialed clinicians; "
    "not for clinical decision-making."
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
