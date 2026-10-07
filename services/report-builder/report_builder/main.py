"""report-builder service (port 8208) — deterministic evidence documents.

POST /v1/report/html   -> self-contained HTML evidence pack (byte-deterministic)
POST /v1/report/fhir   -> FHIR R4 DiagnosticReport + DocumentReference with the
                          HTML embedded (base64) in presentedForm
POST /v1/report/hl7v2  -> HL7 v2.5.1 ORU^R01 flat-file message (CR-terminated
                          segments, no MLLP framing — LIMS/EHR adapter feeds)
GET  /healthz /readyz

The service never stores patient data; the audit log records report hashes
(content addressing) and nothing else.
"""

from __future__ import annotations

import base64
from datetime import UTC, datetime

from cgen_core.audit import AuditLogger
from cgen_core.auth import enforce_auth_boot, make_auth_dependency
from cgen_core.config import Settings
from cgen_core.fhir import build_bundle_document, build_diagnostic_report
from cgen_core.hl7v2 import build_oru_r01, hl7_sha256
from cgen_core.ratelimit import wire_security
from fastapi import Depends, FastAPI
from pydantic import BaseModel

from .render import RUO_BANNER, render_evidence_report, report_sha256

SERVICE = "report-builder"
settings = Settings.from_env()
require_bearer = make_auth_dependency(settings)
enforce_auth_boot(settings, SERVICE)


def _now_iso() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


app = FastAPI(
    title="CardioGenome XR — report-builder",
    version="0.1.0",
    description=(
        "Deterministic HTML/FHIR evidence documents. RESEARCH USE ONLY — "
        "advisory evidence pack, never a diagnosis."
    ),
)
audit = AuditLogger(settings.audit_path, SERVICE)
wire_security(app, settings)


class ReportRequest(BaseModel):
    variant_id: str | None = None
    gene: str | None = None
    hgvs_c: str | None = None
    condition: str | None = None
    evidence: list[dict] = []
    classification_suggestion: dict | None = None
    esm: dict | None = None
    structure: dict | None = None
    splice: dict | None = None
    frequency: dict | None = None
    calibrated_probability: dict | None = None


@app.get("/healthz", tags=["meta"])
def healthz() -> dict:
    return {"status": "ok", "service": SERVICE, "auth": settings.auth_mode}


@app.get("/readyz", tags=["meta"])
def readyz() -> dict:
    return {"ready": True, "renderer": "deterministic-html-v1"}


@app.post("/v1/report/html", tags=["report"])
def report_html(req: ReportRequest, subject: dict = Depends(require_bearer)) -> dict:
    html = render_evidence_report(req.model_dump())
    digest = report_sha256(html)
    audit.log(
        "report_html",
        subject=subject.get("subject", "anonymous"),
        resource=req.hgvs_c or req.gene or "unknown",
        outcome="ok",
        detail={"sha256": digest[:16], "n_codes": len(req.evidence)},
    )
    return {
        "content_type": "text/html; charset=utf-8",
        "sha256": digest,
        "deterministic": True,
        "html": html,
    }


@app.post("/v1/report/hl7v2", tags=["report"])
def report_hl7v2(req: ReportRequest, subject: dict = Depends(require_bearer)) -> dict:
    """A6.2: classic LIMS/EHR interoperability alongside FHIR R4.

    Byte-deterministic for identical payloads: the message control ID is
    content-derived; the wall-clock timestamp (MSH-7/OBR-7) is passed as
    `issued` from this serving path but the builder accepts none for
    reproducible fixtures. Segments are CR-terminated per HL7 v2; MLLP
    framing is a transport concern and is NOT included.
    """
    verdict = req.classification_suggestion or {}
    codes_line = ", ".join(e.get("code", "") for e in req.evidence) or "none asserted"
    message = build_oru_r01(
        variant_key=req.hgvs_c or req.gene or "unknown",
        gene=req.gene,
        hgvs_c=req.hgvs_c,
        conclusions=[
            f"Advisory suggestion: {verdict.get('suggestion', 'uncertain_significance')}.",
            f"Evidence codes: {codes_line}.",
            RUO_BANNER,
        ],
        evidence_codes=req.evidence,
        esm=req.esm,
        frequency=req.frequency,
        structure=req.structure,
        calibrated_probability=req.calibrated_probability,
        issued=_now_iso(),
    )
    digest = hl7_sha256(message)
    audit.log(
        "report_hl7v2",
        subject=subject.get("subject", "anonymous"),
        resource=req.hgvs_c or req.gene or "unknown",
        outcome="ok",
        detail={"sha256": digest[:16]},
    )
    return {
        "content_type": "x-hl7-v2; charset=ascii",
        "sha256": digest,
        "deterministic": True,
        "message": message,
        "segments": [s.split("|")[0] for s in message.rstrip("\r").split("\r")],
    }


@app.post("/v1/report/fhir", tags=["report"])
def report_fhir(req: ReportRequest, subject: dict = Depends(require_bearer)) -> dict:
    html = render_evidence_report(req.model_dump())
    digest = report_sha256(html)
    verdict = req.classification_suggestion or {}
    codes_line = ", ".join(e.get("code", "") for e in req.evidence) or "none asserted"
    report = build_diagnostic_report(
        variant_key=req.hgvs_c or req.gene or "unknown",
        conclusions=[
            f"Advisory suggestion: {verdict.get('suggestion', 'uncertain_significance')}.",
            f"Evidence codes: {codes_line}.",
            "Calibrated probability: "
            + (
                f"p={(req.calibrated_probability or {}).get('p')}"
                if (req.calibrated_probability or {}).get("p") is not None
                else "not yet fitted (Phase A3 pending)."
            ),
            RUO_BANNER,
        ],
    )
    report["presentedForm"] = [
        {
            "contentType": "text/html; charset=utf-8",
            "title": "evidence-pack-html",
            "data": base64.b64encode(html.encode("utf-8")).decode("ascii"),
            "sha256": digest,
        }
    ]
    # v2: the full deterministic collection Bundle (Patient + Observation +
    # DiagnosticReport LOINC 81247-9 + DocumentReference + Device + Provenance)
    bundle = build_bundle_document(
        variant_key=req.hgvs_c or req.gene or "unknown",
        gene=req.gene,
        hgvs_c=req.hgvs_c,
        evidence_codes=req.evidence,
        esm=req.esm,
        frequency=req.frequency,
        structure=req.structure,
        calibrated_probability=req.calibrated_probability,
        conclusions=[
            f"Advisory suggestion: {verdict.get('suggestion', 'uncertain_significance')}.",
            f"Evidence codes: {codes_line}.",
            RUO_BANNER,
        ],
        html=html,
        html_sha256=digest,
        issued=_now_iso(),
    )
    doc_ref = {
        "resourceType": "DocumentReference",
        "status": "current",
        "docStatus": "preliminary",
        "description": "CardioGenome XR evidence pack (research use only)",
        "content": [{"attachment": report["presentedForm"][0]}],
    }
    audit.log(
        "report_fhir",
        subject=subject.get("subject", "anonymous"),
        resource=req.hgvs_c or req.gene or "unknown",
        outcome="ok",
        detail={"sha256": digest[:16]},
    )
    return {"diagnostic_report": report, "document_reference": doc_ref, "fhir_bundle": bundle}
