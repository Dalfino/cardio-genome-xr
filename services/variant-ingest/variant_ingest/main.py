"""variant-ingest — HGVS/VCF ingestion + normalization service (port 8201).

Normalization strategy (honest, offline-first):
- Parsing + internal normalization is fully offline (strict grammars).
- Transcript->gene resolution uses the panel MANE index (needs
  `make fetch-mane`); unknown transcripts resolve to gene_symbol=null.
- Optional cross-check against the VariantValidator REST API when online;
  skipped when CGX_OFFLINE=1 or on any network/parse error (recorded in
  validation_status — never a hard dependency).
- Full left-alignment + HGVS normalization via VariantValidator/Mutalyzer is
  a Phase A1/A2 follow-up; the API hook is here, the offline result is labeled
  accordingly.
"""

from __future__ import annotations

from cgen_core.audit import AuditLogger
from cgen_core.auth import enforce_auth_boot, make_auth_dependency
from cgen_core.config import Settings
from cgen_core.ratelimit import wire_security
from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel, Field

from .parser import parse_hgvs, parse_vcf_row

SERVICE = "variant-ingest"
settings = Settings.from_env()
require_bearer = make_auth_dependency(settings)
enforce_auth_boot(settings, SERVICE)

VV_URL = "https://rest.variantvalidator.org/VariantValidator/variantvalidator/{genome}/{hgvs}/mane"


class HgvsRequest(BaseModel):
    hgvs: str = Field(min_length=3, max_length=120, examples=["NM_000257.4:c.1208G>A"])


class VcfRequest(BaseModel):
    rows: list[str] = Field(min_length=1, max_length=100, examples=[["14\t234013384\t.\tG\tA"]])


app = FastAPI(
    title="CardioGenome XR — variant-ingest",
    version="0.1.0",
    description="HGVS/VCF ingestion, parsing, and normalization (research use only).",
)
audit = AuditLogger(settings.audit_path, SERVICE)
wire_security(app, settings)

# Transcript index is loaded lazily from the shared panel file (same repo;
# service-to-service HTTP orchestration arrives with `orchestrator` in A4).
_TX_INDEX: dict[str, str] | None = None


def _panel_transcript_index() -> dict[str, str]:
    global _TX_INDEX
    if _TX_INDEX is None:
        from .panel_index import build_transcript_index  # local helper

        _TX_INDEX = build_transcript_index(settings)
    return _TX_INDEX


async def _variantvalidator_check(hgvs: str) -> dict:
    """Optional online cross-check. Never raises; never required."""
    if settings.offline:
        return {"validation_status": "skipped_offline", "source": None}
    try:
        import httpx

        async with httpx.AsyncClient(timeout=10.0) as client:
            vv_hgvs = hgvs.replace(">", "%3E")
            resp = await client.get(VV_URL.format(genome="hgvs", hgvs=vv_hgvs))
            if resp.status_code == 200:
                payload = resp.json()
                return {
                    "validation_status": "validated",
                    "source": "variantvalidator",
                    "observed": str(payload)[:400],
                }
            return {
                "validation_status": f"api_http_{resp.status_code}",
                "source": "variantvalidator",
            }
    except Exception as exc:  # network/parse errors are recorded, not fatal
        return {
            "validation_status": "unavailable",
            "source": "variantvalidator",
            "error": type(exc).__name__,
        }


def _resolve_gene(parsed: dict) -> str | None:
    transcript = parsed.get("transcript")
    if not transcript:
        return None
    return _panel_transcript_index().get(transcript.split(".")[0])


@app.get("/healthz", tags=["meta"])
def healthz() -> dict:
    return {"status": "ok", "service": SERVICE, "auth": settings.auth_mode}


@app.get("/readyz", tags=["meta"])
def readyz() -> dict:
    try:
        n = len(_panel_transcript_index())
        return {"ready": True, "mane_index_size": n}
    except Exception as exc:
        return {"ready": False, "reason": f"panel index unavailable: {exc}"}


@app.post("/v1/ingest/hgvs", tags=["ingest"])
async def ingest_hgvs(req: HgvsRequest, subject: dict = Depends(require_bearer)) -> dict:
    try:
        parsed = parse_hgvs(req.hgvs)
    except ValueError as exc:
        audit.log(
            "ingest_hgvs", resource=req.hgvs[:60], outcome="rejected", detail={"error": str(exc)}
        )
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    record = {
        "input": req.hgvs,
        "format": "hgvs",
        "parsed": parsed,
        "gene_symbol": _resolve_gene(parsed),
        "on_icc_panel": _resolve_gene(parsed) is not None,
        "normalization": "parsed_offline",  # upgraded when VV returns
    }
    check = await _variantvalidator_check(req.hgvs)
    record.update(check)
    if check["validation_status"] == "validated":
        record["normalization"] = "crosschecked_variantvalidator"
    audit.log(
        "ingest_hgvs",
        resource=req.hgvs[:60],
        detail={"gene": record["gene_symbol"], "type": parsed["variant_type"]},
    )
    return record


@app.post("/v1/ingest/vcf", tags=["ingest"])
async def ingest_vcf(req: VcfRequest, subject: dict = Depends(require_bearer)) -> dict:
    records, rejected = [], []
    for row in req.rows:
        try:
            rec = parse_vcf_row(row)
            rec.update({"format": "vcf", "normalization": "parsed_offline"})
            records.append(rec)
        except ValueError as exc:
            rejected.append({"row": row[:80], "error": str(exc)})
    audit.log(
        "ingest_vcf",
        outcome="ok" if not rejected else "partial",
        detail={"accepted": len(records), "rejected": len(rejected)},
    )
    return {"accepted": records, "rejected": rejected}
