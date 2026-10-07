"""structure-mapper service (port 8204) — AlphaFold DB structure features.

POST /v1/structure/features   per-residue pLDDT, relative SASA, 3D hotspot
                             score, (later) Pfam domain + functional-site
                             proximity for one gene / one or more positions.
GET  /v1/structure/genes      which genes have a structure on disk.
GET  /v1/structure/sequence   protein sequence read off the structure (used
                             by the pipeline instead of a UniProt round-trip).

Honesty rules: no structure on disk -> structure_available=false with an
empty feature list (never fabricated); no labeled corpus for a gene ->
hotspot=null. SASA per structure is computed once and cached (DiskCache).
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from cgen_core.audit import AuditLogger
from cgen_core.auth import enforce_auth_boot, make_auth_dependency
from cgen_core.caching import DiskCache
from cgen_core.config import Settings
from cgen_core.ratelimit import wire_security
from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel, Field

from structure_mapper.features import (
    hotspot_score,
    plddt_map,
    relative_sasa,
)
from structure_mapper.fragments import (
    covering_entry,
    load_fragment,
    position_metadata,
)
from structure_mapper.hotspots import build_gene_corpora
from structure_mapper.pdb import Structure, parse_pdb_file

SERVICE = "structure-mapper"
settings = Settings.from_env()
require_bearer = make_auth_dependency(settings)
enforce_auth_boot(settings, SERVICE)
REPO_ROOT = Path(__file__).resolve().parents[3]


def _resolve(path: Path) -> Path:
    return path if path.is_absolute() else REPO_ROOT / path


FRAGMENTS_DIR = REPO_ROOT / "data" / "pdb_fragments"


def _uniprot_for_gene(gene: str) -> str | None:
    enrich_path = _resolve(settings.enrichment_path)
    if not enrich_path.exists():
        return None
    overlay = json.loads(enrich_path.read_text(encoding="utf-8"))
    return overlay.get("genes", {}).get(gene.upper(), {}).get("uniprot")


@lru_cache(maxsize=8)
def _load_structure(gene: str) -> tuple[Structure | None, str | None]:
    acc = _uniprot_for_gene(gene)
    if not acc:
        return None, None
    pdb_path = _resolve(settings.afdb_dir) / f"{gene.upper()}_{acc}.pdb"
    if not pdb_path.exists():
        return None, acc
    return parse_pdb_file(pdb_path, gene=gene.upper(), uniprot=acc), acc


@lru_cache(maxsize=1)
def _corpora() -> dict:
    tsv = _resolve(settings.clinvar_dir) / "clinvar_panel_variants.tsv"
    return build_gene_corpora(tsv)


app = FastAPI(
    title="CardioGenome XR — structure-mapper",
    version="0.1.0",
    description="Precomputed-structure per-residue features (advisory, research use only).",
)
audit = AuditLogger(settings.audit_path, SERVICE)
wire_security(app, settings)
_cache = DiskCache(_resolve(settings.cache_root), "structure")


class FeaturesIn(BaseModel):
    gene: str = Field(min_length=1, max_length=12)
    positions: list[int] = Field(min_length=1, max_length=500)
    hotspot: bool = True


class SequenceIn(BaseModel):
    gene: str = Field(min_length=1, max_length=12)


def _sasa_for(st: Structure, gene: str) -> dict:
    cached = _cache.get(f"sasa|{st.uniprot}|{gene}")
    if cached is not None:
        return cached
    rel = relative_sasa(st)
    _cache.set(f"sasa|{st.uniprot}|{gene}", rel)
    return rel


@app.get("/healthz", tags=["meta"])
def healthz() -> dict:
    return {"status": "ok", "service": SERVICE, "auth": settings.auth_mode}


@app.get("/readyz", tags=["meta"])
def readyz() -> dict:
    afdb_dir = _resolve(settings.afdb_dir)
    structures = len(list(afdb_dir.glob("*.pdb"))) if afdb_dir.exists() else 0
    tsv = _resolve(settings.clinvar_dir) / "clinvar_panel_variants.tsv"
    frag_entries = _fragment_count()
    return {
        "ready": True,
        "structures_on_disk": structures,
        "pdb_fragments": frag_entries,
        "hotspot_corpus_available": tsv.exists(),
    }


def _fragment_count() -> int:
    idx_file = FRAGMENTS_DIR / "fragments_index.json"
    if not idx_file.exists():
        return 0
    return len(json.loads(idx_file.read_text(encoding="utf-8")).get("entries", {}))


@app.get("/v1/structure/genes", tags=["structure"])
def available_genes(subject: dict = Depends(require_bearer)) -> dict:
    afdb_dir = _resolve(settings.afdb_dir)
    genes = (
        sorted(p.name.split("_")[0] for p in afdb_dir.glob("*.pdb")) if afdb_dir.exists() else []
    )
    return {"genes": genes, "count": len(genes)}


@app.get("/v1/structure/sequence/{gene}", tags=["structure"])
def structure_sequence(gene: str, subject: dict = Depends(require_bearer)) -> dict:
    st, acc = _load_structure(gene.upper())
    if st is None:
        raise HTTPException(
            status_code=404,
            detail=f"no structure for {gene.upper()}"
            + (
                f" (uniprot {acc} resolved, PDB missing - run make download-afdb)"
                if acc
                else " (gene unknown)"
            ),
        )
    return {
        "gene": gene.upper(),
        "uniprot": st.uniprot,
        "length": st.length,
        "sequence": st.sequence(),
    }


@app.post("/v1/structure/features", tags=["structure"])
def features(payload: FeaturesIn, subject: dict = Depends(require_bearer)) -> dict:
    gene = payload.gene.upper()
    st, acc = _load_structure(gene)
    fragment_meta: dict | None = None
    experimental = False
    if st is None and acc is not None:
        # AFDB cutoff fallback: experimental PDB fragment covering the FIRST
        # requested position (deterministic pick: resolution, then PDB id).
        probe_pos = payload.positions[0]
        choice = covering_entry(FRAGMENTS_DIR, gene, probe_pos)
        if choice is not None:
            try:
                st = load_fragment(FRAGMENTS_DIR, gene, acc, choice)
                fragment_meta = position_metadata(choice.pdb_id, choice.entry, probe_pos)
                experimental = True
            except FileNotFoundError:
                st = None
    if st is None or acc is None:
        audit.log(
            "features",
            subject=subject.get("subject", "anonymous"),
            resource=gene,
            outcome="unavailable",
            detail={"positions": len(payload.positions)},
        )
        return {
            "gene": gene,
            "uniprot": acc,
            "structure_available": False,
            "features": [],
            "note": "structure not on disk (offline CI or not fetched); run make download-afdb",
        }

    plddt = plddt_map(st)
    rel_sasa = _sasa_for(st, gene)
    aa_map = dict(zip(st.ca_resid, st.ca_aa))
    corpus = _corpora().get(gene, {})
    pathogenic = corpus.get("pathogenic", [])
    benign = corpus.get("benign", [])

    out = []
    for position in payload.positions:
        if position not in plddt:
            out.append({"position": position, "in_structure": False})
            continue
        row = {
            "position": position,
            "in_structure": True,
            "aa": aa_map[position],
            "plddt": None if experimental else plddt[position],
            "relative_sasa": rel_sasa.get(position),
            "domain": None,  # Pfam lands with the UniProt feature fetch (A3 prep)
        }
        if experimental:
            row["b_factor"] = plddt[position]  # parsed B-factor, semantics above
            row["experimental"] = fragment_meta or {}
        if payload.hotspot:
            row["hotspot"] = hotspot_score(st, position, pathogenic, benign)
        out.append(row)

    audit.log(
        "features",
        subject=subject.get("subject", "anonymous"),
        resource=gene,
        outcome="ok",
        detail={
            "positions": len(payload.positions),
            "corpus_p": len(pathogenic),
            "corpus_b": len(benign),
        },
    )
    return {
        "gene": gene,
        "uniprot": acc,
        "structure_available": True,
        "structure": {
            "length": st.length,
            "mean_plddt": None if experimental else round(st.mean_plddt(), 2),
            "source": (
                f"PDB experimental ({fragment_meta['structure_source']}) "
                if experimental
                else "AlphaFold DB (CC-BY 4.0)"
            ),
            "experimental": experimental,
            "method": (fragment_meta or {}).get("method"),
            "resolution_angstrom": (fragment_meta or {}).get("resolution_angstrom"),
        },
        "hotspot_corpus": {
            "pathogenic_positions": len(pathogenic),
            "benign_positions": len(benign),
            "eligible": bool(pathogenic and benign),
        },
        "features": out,
    }
