"""acmg-aggregator — ACMG/AMP evidence assembly + calibrated confidence (8207).

The invention of the pipeline (brief §3.2): maps pipeline features to
ACMG/AMP evidence codes with per-code rationale and provenance, applies the
2015 combination rules, and attaches calibrated pathogenicity probability
(logistic + isotonic, ECE reported) once Phase A3 weights are fitted.

Research use only. Every response is labeled advisory; the service never
stores patient data (no persistence beyond the append-only audit log).
"""

from __future__ import annotations

import os
from pathlib import Path

from cgen_core.audit import AuditLogger
from cgen_core.auth import enforce_auth_boot, make_auth_dependency
from cgen_core.config import Settings
from cgen_core.fhir import build_diagnostic_report
from cgen_core.ratelimit import wire_security
from fastapi import Depends, FastAPI
from pydantic import BaseModel, Field

from .calibration import Calibrator
from .codes import Code, classify
from .rules import evaluate

SERVICE = "acmg-aggregator"
settings = Settings.from_env()
require_bearer = make_auth_dependency(settings)
enforce_auth_boot(settings, SERVICE)

app = FastAPI(
    title="CardioGenome XR — acmg-aggregator",
    version="0.1.0",
    description=(
        "ACMG/AMP evidence assembly with calibrated confidence. "
        "RESEARCH USE ONLY — advisory suggestions, never a diagnosis."
    ),
)
audit = AuditLogger(settings.audit_path, SERVICE)
wire_security(app, settings)

_CALIB_DIR = Path(os.environ.get("CGX_CALIB_DIR", "data/calibration"))
calibrator = Calibrator(_CALIB_DIR / "weights.json")


class VariantRequest(BaseModel):
    gene: str | None = Field(default=None, examples=["MYH7"])
    hgvs_c: str | None = Field(default=None, examples=["NM_000257.4:c.1208G>A"])
    inheritance: str | None = None
    frequency: dict | None = None
    splice: dict | None = None
    esm: dict | None = None
    structure: dict | None = None


def _codes_to_json(evidence: list[Code]) -> list[dict]:
    return [
        {
            "code": e.code,
            "strength": e.strength.value,
            "rationale": e.rationale,
            "source": e.source,
            "caveats": list(e.caveats),
        }
        for e in evidence
    ]


@app.get("/healthz", tags=["meta"])
def healthz() -> dict:
    return {"status": "ok", "service": SERVICE, "auth": settings.auth_mode}


@app.get("/readyz", tags=["meta"])
def readyz() -> dict:
    return {
        "ready": True,
        "calibration_fitted": calibrator.model is not None,
        "calibration_sha256": getattr(calibrator, "sha256", None),
    }


@app.post("/v1/variant/evidence", tags=["acmg"])
def variant_evidence(req: VariantRequest, subject: dict = Depends(require_bearer)) -> dict:
    bundle = req.model_dump()
    evidence = evaluate(bundle)
    verdict = classify(evidence)
    cal = calibrator.predict(bundle)
    audit.log(
        "variant_evidence",
        resource=req.hgvs_c or req.gene or "unknown",
        outcome=verdict["suggestion"],
        detail={
            "codes": [e.code for e in evidence],
            "calibrated_p": cal.calibrated_p,
        },
    )
    return {
        "advisory": True,
        "research_use_only": True,
        "gene": req.gene,
        "hgvs_c": req.hgvs_c,
        "evidence": _codes_to_json(evidence),
        "classification_suggestion": verdict,
        "calibrated_probability": {
            "p": cal.calibrated_p,
            "raw_p": cal.raw_p,
            "ece": cal.ece,
            "note": cal.note,
        },
        "model_registry_note": "feature sources pinned in data/model_registry.json",
    }


@app.post("/v1/variant/evidence/fhir", tags=["acmg"])
def evidence_fhir(req: VariantRequest, subject: dict = Depends(require_bearer)) -> dict:
    """Evidence bundle as a FHIR R4 DiagnosticReport (genomics profile)."""
    bundle = req.model_dump()
    evidence = evaluate(bundle)
    verdict = classify(evidence)
    codes = [e.code for e in evidence]
    report = build_diagnostic_report(
        variant_key=req.hgvs_c or req.gene or "unknown",
        conclusions=[
            f"Advisory suggestion: {verdict['suggestion']} ({verdict['basis']}).",
            f"Evidence codes: {', '.join(codes) if codes else 'none asserted'}.",
            "Calibrated probability: "
            + (
                f"p={calibrator.predict(bundle).calibrated_p}"
                if calibrator.model
                else "not yet fitted (Phase A3 pending)."
            ),
            "RESEARCH USE ONLY — human expert signs off; not a diagnosis.",
        ],
    )
    audit.log(
        "evidence_fhir",
        resource=req.hgvs_c or req.gene or "unknown",
        outcome=verdict["suggestion"],
        detail={"codes": codes},
    )
    return report
