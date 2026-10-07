"""orchestrator service (port 8280) — end-to-end evidence pipeline API.

POST /v1/pipeline/run   -> full feature rows + ACMG evidence codes for a
                           variant list (in-process wiring of all services)
POST /v1/pipeline/report -> deterministic HTML evidence pack for ONE variant
GET  /healthz /readyz
GET  /v1/pipeline/plan   -> static stage description (for audits/demos)

Offline-honest by default (CGX_OFFLINE=1): live gnomAD is refused with an
explicit note unless coordinates are supplied AND the process is online.
Every response carries the advisory banner; nothing here is a diagnosis.
"""

from __future__ import annotations

import sys
from pathlib import Path

_SERVICE_ROOT = Path(__file__).resolve().parents[1]
if str(_SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(_SERVICE_ROOT))

from cgen_core import __version__ as cgen_version  # noqa: E402
from cgen_core.audit import AuditLogger  # noqa: E402
from cgen_core.auth import enforce_auth_boot, make_auth_dependency  # noqa: E402
from cgen_core.config import Settings  # noqa: E402
from cgen_core.ratelimit import wire_security  # noqa: E402
from fastapi import Depends, FastAPI  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402

from .pipeline import get_orchestrator  # noqa: E402

SERVICE = "orchestrator"
settings = Settings.from_env()
require_bearer = make_auth_dependency(settings)
enforce_auth_boot(settings, SERVICE)

app = FastAPI(
    title="CardioGenome XR — orchestrator",
    version="0.1.0",
    description=(
        "One-call end-to-end evidence pipeline over the eight evidence "
        "services. RESEARCH USE ONLY — advisory evidence, never a diagnosis."
    ),
)
audit = AuditLogger(settings.audit_path, SERVICE)
wire_security(app, settings)

STAGES = [
    {"n": 1, "service": "variant-ingest", "what": "strict HGVS grammar parse"},
    {"n": 2, "service": "gene-panel", "what": "transcript->gene index, inheritance context"},
    {"n": 3, "service": "splice-scorer", "what": "coordinate splice classification"},
    {"n": 4, "service": "structure-mapper", "what": "AFDB/fragment features + coordinate truth"},
    {"n": 5, "service": "esm-scorer", "what": "real Kaggle-pass LLRs; stub always labeled"},
    {
        "n": 6,
        "service": "frequency-annotator",
        "what": "cached gnomAD slices / live (online+coords)",
    },
    {"n": 7, "service": "acmg-aggregator", "what": "ACMG/AMP rules -> evidence codes + suggestion"},
    {"n": 8, "service": "report-builder", "what": "deterministic HTML evidence pack"},
]


class VariantIn(BaseModel):
    id: str | None = None
    hgvs: str
    gene: str | None = None
    protein: str | None = Field(default=None, description="p. notation, e.g. p.Arg403Gln")
    condition: str | None = None
    coords: dict | None = Field(
        default=None,
        description="optional GRCh38 coords {chrom,pos,ref,alt} for live gnomAD",
    )


class RunRequest(BaseModel):
    variants: list[VariantIn]
    reports: bool = False
    max_reports: int = 25


@app.get("/healthz", tags=["meta"])
def healthz() -> dict:
    return {"status": "ok", "service": SERVICE, "auth": settings.auth_mode}


@app.get("/readyz", tags=["meta"])
def readyz() -> dict:
    orch = get_orchestrator()
    orch._ensure_loaded()
    return {
        "ready": True,
        "structures": len(orch.structures),
        "genes_with_corpora": sum(
            1 for c in orch.corpora.values() if c.get("pathogenic") and c.get("benign")
        ),
        "real_esm_scores": len(orch.real_esm),
        "cached_frequency_ids": len(orch.freq_by_id),
    }


@app.get("/v1/pipeline/plan", tags=["pipeline"])
def plan(subject: dict = Depends(require_bearer)) -> dict:
    return {"stages": STAGES, "advisory": True}


@app.post("/v1/pipeline/run", tags=["pipeline"])
def run(req: RunRequest, subject: dict = Depends(require_bearer)) -> dict:
    orch = get_orchestrator()
    out = orch.run(
        [v.model_dump() for v in req.variants],
        reports=req.reports,
        max_reports=req.max_reports,
    )
    audit.log(
        "pipeline_run",
        subject=subject.get("subject", "anonymous"),
        resource=f"{len(req.variants)} variants",
        outcome="ok",
        detail={
            "parsed": out["n_parsed"],
            "with_evidence": out["n_with_evidence"],
            "reports": bool(req.reports),
            # incident-scoping surface (C20): what exactly flowed through
            "variants": [v.hgvs for v in req.variants][:500],
            "engine_version": cgen_version,
        },
    )
    return out


@app.post("/v1/pipeline/report", tags=["pipeline"])
def report(v: VariantIn, subject: dict = Depends(require_bearer)) -> dict:
    orch = get_orchestrator()
    row = orch.feature_row(v.model_dump())
    out = orch.report_for(row)
    audit.log(
        "pipeline_report",
        subject=subject.get("subject", "anonymous"),
        resource=v.hgvs,
        outcome="ok",
        detail={
            "sha256": out["sha256"][:16],
            "codes": len(row.get("codes") or []),
            "engine_version": cgen_version,
        },
    )
    return out
