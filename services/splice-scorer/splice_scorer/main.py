"""splice-scorer service (port 8205).

POST /v1/splice/score   splice evidence for one or many HGVS c. changes.
Rules only, deterministic; SpliceAI delta arrives with the weights
integration (model_registry: spliceai). Advisory, research use only.
"""

from __future__ import annotations

from pathlib import Path

from cgen_core.audit import AuditLogger
from cgen_core.auth import enforce_auth_boot, make_auth_dependency
from cgen_core.config import Settings
from cgen_core.ratelimit import wire_security
from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel, Field

from splice_scorer.rules import UnparseablePosition, classify_splice_position

SERVICE = "splice-scorer"
settings = Settings.from_env()
require_bearer = make_auth_dependency(settings)
enforce_auth_boot(settings, SERVICE)
REPO_ROOT = Path(__file__).resolve().parents[3]

app = FastAPI(
    title="CardioGenome XR — splice-scorer",
    version="0.1.0",
    description="Coordinate-based splice-region evidence (advisory, research use only).",
)
audit = AuditLogger(settings.audit_path, SERVICE)
wire_security(app, settings)


class ChangeIn(BaseModel):
    transcript: str = Field(default="", description="optional, echo + provenance only")
    change: str = Field(min_length=2, max_length=60, examples=["2146-2del", "1208+5G>A"])


class BatchIn(BaseModel):
    variants: list[ChangeIn] = Field(min_length=1, max_length=500)


@app.get("/healthz", tags=["meta"])
def healthz() -> dict:
    return {"status": "ok", "service": SERVICE, "auth": settings.auth_mode}


@app.get("/readyz", tags=["meta"])
def readyz() -> dict:
    return {
        "ready": True,
        "engine": "coordinate-rules-v1",
        "spliceai_integrated": False,
    }


@app.post("/v1/splice/score", tags=["splice"])
def score(payload: BatchIn, subject: dict = Depends(require_bearer)) -> dict:
    results, errors = [], []
    for i, item in enumerate(payload.variants):
        try:
            rec = classify_splice_position(item.change)
            rec["transcript"] = item.transcript
            results.append(rec)
        except UnparseablePosition as exc:
            errors.append({"index": i, "change": item.change, "error": str(exc)})
    audit.log(
        "splice_score",
        subject=subject.get("subject", "anonymous"),
        resource=f"batch:{len(payload.variants)}",
        outcome="ok" if not errors else "partial",
        detail={"scored": len(results), "errors": len(errors)},
    )
    if not results and errors:
        raise HTTPException(status_code=422, detail=errors)
    return {"scored": results, "errors": errors}
