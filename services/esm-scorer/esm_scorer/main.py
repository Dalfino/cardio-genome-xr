"""esm-scorer service (port 8203) — ESM-2 zero-shot variant effect.

POST /v1/esm/score   single or batch missense LLR scoring.
GET  /v1/esm/backend active backend + registry pin.

Backend selection (CGX_ESM_BACKEND): "stub" (default; offline, labeled
is_stub=true) | "hf:<model-id>" (real ESM-2; requires torch+transformers —
the Kaggle pass uses this). Registry pins live in data/model_registry.json.
"""

from __future__ import annotations

import os
from pathlib import Path

from cgen_core.audit import AuditLogger
from cgen_core.auth import enforce_auth_boot, make_auth_dependency
from cgen_core.caching import DiskCache
from cgen_core.config import Settings
from cgen_core.model_registry import ModelRegistry
from cgen_core.ratelimit import wire_security
from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel, Field

from esm_scorer.scoring import (
    DeterministicStubBackend,
    HfEsmBackend,
    ScoreCache,
    ValidationError,
    score_variant,
)

SERVICE = "esm-scorer"
settings = Settings.from_env()
require_bearer = make_auth_dependency(settings)
enforce_auth_boot(settings, SERVICE)
REPO_ROOT = Path(__file__).resolve().parents[3]


def _resolve(path: Path) -> Path:
    return path if path.is_absolute() else REPO_ROOT / path


def build_backend() -> DeterministicStubBackend | HfEsmBackend:
    spec = os.environ.get("CGX_ESM_BACKEND", "stub").strip()
    if spec == "stub":
        return DeterministicStubBackend()
    if spec.startswith("hf:"):
        return HfEsmBackend(model_id=spec[3:])
    raise RuntimeError(f"unknown CGX_ESM_BACKEND: {spec!r} (use 'stub' or 'hf:<model-id>')")


app = FastAPI(
    title="CardioGenome XR — esm-scorer",
    version="0.1.0",
    description="ESM-2 masked-marginal LLR scoring (advisory, research use only).",
)
audit = AuditLogger(settings.audit_path, SERVICE)
wire_security(app, settings)
backend = build_backend()
score_cache = ScoreCache(DiskCache(_resolve(settings.cache_root), "esm-scores"))


class VariantIn(BaseModel):
    protein: str = Field(default="", description="UniProt accession or gene symbol (optional)")
    sequence: str = Field(min_length=10, max_length=5000, description="protein sequence (UniProt)")
    position: int = Field(ge=1, description="1-based residue position")
    wt: str = Field(min_length=1, max_length=1)
    mt: str = Field(min_length=1, max_length=1)


class BatchIn(BaseModel):
    variants: list[VariantIn] = Field(min_length=1, max_length=200)


@app.get("/healthz", tags=["meta"])
def healthz() -> dict:
    return {"status": "ok", "service": SERVICE, "auth": settings.auth_mode}


@app.get("/readyz", tags=["meta"])
def readyz() -> dict:
    registry_path = _resolve(settings.model_registry_path)
    registry = ModelRegistry(registry_path) if registry_path.exists() else None
    ready = True
    detail: dict = {"backend": backend.name, "is_stub": backend.is_stub}
    if registry is not None:
        try:
            detail["registry_has_esm2"] = "esm2_t33_650M_UR50D" in registry.as_dict()
        except Exception:  # pragma: no cover
            ready = False
    detail["cache_writable"] = bool(
        _resolve(settings.cache_root).exists()
        or _resolve(settings.cache_root).mkdir(parents=True, exist_ok=True) is None
    )
    return {"ready": ready, **detail}


@app.get("/v1/esm/backend", tags=["esm"])
def backend_info(subject: dict = Depends(require_bearer)) -> dict:
    return {
        "backend": backend.name,
        "model_version": backend.model_version,
        "is_stub": backend.is_stub,
        "stub_policy": "stub scores never enter benchmark tables (eval gate enforces labeling)",
    }


@app.post("/v1/esm/score", tags=["esm"])
def score(payload: BatchIn, subject: dict = Depends(require_bearer)) -> dict:
    results, errors = [], []
    for i, v in enumerate(payload.variants):
        try:
            rec = score_variant(
                backend,
                v.sequence,
                v.position,
                v.wt,
                v.mt,
                protein=v.protein,
                cache=score_cache,
            )
            results.append(rec)
        except ValidationError as exc:
            errors.append(
                {"index": i, "protein": v.protein, "position": v.position, "error": str(exc)}
            )
    audit.log(
        "score",
        subject=subject.get("subject", "anonymous"),
        resource=f"batch:{len(payload.variants)}",
        outcome="ok" if not errors else "partial",
        detail={"scored": len(results), "errors": len(errors)},
    )
    if not results and errors:
        raise HTTPException(status_code=422, detail=errors)
    return {"scored": results, "errors": errors}
