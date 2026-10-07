"""gene-panel — ICC gene panel registry service (port 8202).

Serves the curated panel (panel_v1.json) merged with the script-fetched
enrichment overlay (panel_enrichment.json), when present. Enrichment provides
MANE transcript, Ensembl gene ID, UniProt accession; ClinGen validity joins
when that fetcher runs. Read-only by design.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from cgen_core.audit import AuditLogger
from cgen_core.auth import enforce_auth_boot, make_auth_dependency
from cgen_core.config import Settings
from cgen_core.ratelimit import wire_security
from fastapi import Depends, FastAPI, HTTPException, Query

SERVICE = "gene-panel"
settings = Settings.from_env()
require_bearer = make_auth_dependency(settings)
enforce_auth_boot(settings, SERVICE)

REPO_ROOT = Path(__file__).resolve().parents[3]


def _load_json(path: Path) -> dict | None:
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def panel_data() -> dict:
    """Curated panel + enrichment overlay (cached per process)."""
    curated_path = Path(settings.panel_path)
    if not curated_path.is_absolute():
        curated_path = REPO_ROOT / curated_path
    curated = _load_json(curated_path)
    if curated is None:
        raise RuntimeError(f"panel file missing: {curated_path}")

    enrich_path = Path(settings.enrichment_path)
    if not enrich_path.is_absolute():
        enrich_path = REPO_ROOT / enrich_path
    enrichment = _load_json(enrich_path) or {}

    genes = []
    for gene in curated["genes"]:
        entry = dict(gene)
        extra = enrichment.get("genes", {}).get(gene["symbol"], {})
        entry.update(
            {
                "mane_transcript": extra.get("mane_transcript"),
                "ensembl_gene_id": extra.get("ensembl_gene_id"),
                "uniprot": extra.get("uniprot"),
                "clingen_validity": extra.get("clingen_validity"),
            }
        )
        genes.append(entry)
    merged = dict(curated)
    merged["genes"] = genes
    merged["enrichment_present"] = bool(enrichment)
    return merged


def transcript_index() -> dict[str, str]:
    """mane_transcript (version-stripped NM_/NR_ accession) -> symbol."""
    idx = {}
    for gene in panel_data()["genes"]:
        mane = gene.get("mane_transcript")
        if mane:
            idx[mane.split(".")[0]] = gene["symbol"]
    return idx


app = FastAPI(
    title="CardioGenome XR — gene-panel",
    version="0.1.0",
    description="ICC gene panel registry v1 (advisory, research use only).",
)
audit = AuditLogger(settings.audit_path, SERVICE)
wire_security(app, settings)


@app.get("/healthz", tags=["meta"])
def healthz() -> dict:
    return {"status": "ok", "service": SERVICE, "auth": settings.auth_mode}


@app.get("/readyz", tags=["meta"])
def readyz() -> dict:
    ready = panel_data() is not None
    return {"ready": ready, "genes": panel_data()["gene_count"]}


@app.get("/v1/panel", tags=["panel"])
def panel_summary(subject: dict = Depends(require_bearer)) -> dict:
    data = panel_data()
    genes = data["genes"]
    return {
        "panel_id": data["panel_id"],
        "version": data["version"],
        "updated": data["updated"],
        "gene_count": len(genes),
        "enrichment_present": data["enrichment_present"],
        "category_counts": {
            c: sum(1 for g in genes if c in g["categories"]) for c in data["category_definitions"]
        },
        "category_definitions": data["category_definitions"],
        "evidence_tier_definitions": data["evidence_tier_definitions"],
        "provenance": {
            "curated": "manual curation, tracked in git",
            "enrichment": "script-fetched overlay (fetch_mane_transcripts.py, download_uniprot.py)",
        },
    }


@app.get("/v1/panel/genes", tags=["panel"])
def list_genes(
    category: str | None = Query(default=None, description="filter, e.g. HCM"),
    tier: int | None = Query(default=None, ge=1, le=3),
    inheritance: str | None = None,
    subject: dict = Depends(require_bearer),
) -> list[dict]:
    genes = panel_data()["genes"]
    out = []
    for g in genes:
        if category and category.upper() not in g["categories"]:
            continue
        if tier and g["tier"] != tier:
            continue
        if inheritance and inheritance.upper() not in g["inheritance"]:
            continue
        out.append(g)
    audit.log(
        "list_genes",
        resource=f"/v1/panel/genes?category={category}&tier={tier}",
        outcome="ok",
        detail={"returned": len(out)},
    )
    return out


@app.get("/v1/panel/genes/{symbol}", tags=["panel"])
def get_gene(symbol: str, subject: dict = Depends(require_bearer)) -> dict:
    sym = symbol.upper()
    for g in panel_data()["genes"]:
        if g["symbol"] == sym:
            audit.log("get_gene", resource=sym, detail={"tier": g["tier"]})
            return g
    raise HTTPException(status_code=404, detail=f"gene not on panel: {sym}")


@app.get("/v1/panel/transcripts", tags=["panel"])
def transcripts(subject: dict = Depends(require_bearer)) -> dict:
    """Transcript -> symbol index (used by variant-ingest; MANE only)."""
    idx = transcript_index()
    return {"count": len(idx), "transcripts": idx}


@app.get("/v1/panel/transcripts/{accession}", tags=["panel"])
def transcript_lookup(accession: str, subject: dict = Depends(require_bearer)) -> dict:
    base = accession.split(".")[0].upper()
    symbol = transcript_index().get(base)
    if symbol is None:
        raise HTTPException(
            status_code=404,
            detail=f"no panel gene with MANE transcript {accession} "
            "(is the enrichment overlay fetched? make fetch-mane)",
        )
    audit.log("transcript_lookup", resource=accession, detail={"gene": symbol})
    return {"transcript": base, "gene_symbol": symbol}
