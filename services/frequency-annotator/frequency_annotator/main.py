"""frequency-annotator service (port 8206).

POST /v1/frequency/annotate   AF lookup (swappable source) + BA1/BS1/PM2
                              evidence + ancestry breakdown.
GET  /v1/frequency/source     active source + swap policy.

Source selection: CGX_FREQ_SOURCE = null (default/offline) | local | gnomad-api.
gnomAD is consumed ONLY through the FrequencySource interface so the license
swap path (research -> partnership) stays one config change (LICENSE_AUDIT).
"""

from __future__ import annotations

from pathlib import Path

from cgen_core.audit import AuditLogger
from cgen_core.auth import enforce_auth_boot, make_auth_dependency
from cgen_core.caching import DiskCache
from cgen_core.config import Settings
from cgen_core.ratelimit import wire_security
from fastapi import Depends, FastAPI
from pydantic import BaseModel, Field

from frequency_annotator.evidence import evaluate_frequency
from frequency_annotator.sources import build_source

SERVICE = "frequency-annotator"
settings = Settings.from_env()
require_bearer = make_auth_dependency(settings)
enforce_auth_boot(settings, SERVICE)
REPO_ROOT = Path(__file__).resolve().parents[3]


def _resolve(path: Path) -> Path:
    return path if path.is_absolute() else REPO_ROOT / path


app = FastAPI(
    title="CardioGenome XR — frequency-annotator",
    version="0.1.0",
    description="Population-frequency evidence (advisory, research use only).",
)
audit = AuditLogger(settings.audit_path, SERVICE)
wire_security(app, settings)
source = build_source(settings)
_cache = DiskCache(_resolve(settings.cache_root), "frequency")


class AnnotateIn(BaseModel):
    gene: str = Field(min_length=1, max_length=12)
    hgvs_c: str = Field(min_length=5, max_length=60, examples=["NM_000257.4:c.1208G>A"])
    inheritance: str = Field(default="AD", pattern="^(AD|AR|XL)")
    penetrance: float = Field(default=0.5, gt=0, le=1)
    categories: list[str] = Field(default_factory=list)


@app.get("/healthz", tags=["meta"])
def healthz() -> dict:
    return {"status": "ok", "service": SERVICE, "auth": settings.auth_mode}


@app.get("/readyz", tags=["meta"])
def readyz() -> dict:
    return {"ready": True, "source": source.name, "source_version": source.version}


@app.get("/v1/frequency/source", tags=["frequency"])
def source_info(subject: dict = Depends(require_bearer)) -> dict:
    return {
        "source": source.name,
        "version": source.version,
        "swap_policy": "CGX_FREQ_SOURCE = null | local | gnomad-api — swapping "
        "gnomAD for a licensed snapshot is one config change; gnomAD "
        "commercial use requires partnership (LICENSE_AUDIT)",
    }


@app.post("/v1/frequency/annotate", tags=["frequency"])
def annotate(payload: AnnotateIn, subject: dict = Depends(require_bearer)) -> dict:
    cache_key = f"{source.name}|{source.version}|{payload.gene.upper()}|{payload.hgvs_c}"
    record = _cache.get(cache_key)
    if record is None:
        record = source.lookup(payload.gene, payload.hgvs_c)
        if record is not None:
            _cache.set(cache_key, record)
    result = evaluate_frequency(
        record,
        gene=payload.gene,
        categories=payload.categories,
        inheritance=payload.inheritance,
        penetrance=payload.penetrance,
    )
    result["cached"] = _cache.has(cache_key)
    audit.log(
        "annotate",
        subject=subject.get("subject", "anonymous"),
        resource=f"{payload.gene}:{payload.hgvs_c}",
        outcome="ok",
        detail={"source": source.name, "af": (record or {}).get("af_total")},
    )
    return result
