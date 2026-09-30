"""Transcript->gene index shared by variant-ingest (loads panel + overlay)."""

from __future__ import annotations

import json
from pathlib import Path

from cgen_core.config import Settings


def build_transcript_index(settings: Settings) -> dict[str, str]:
    """MANE accession (version-stripped) -> gene symbol, from panel files."""
    # <root>/services/variant-ingest/app/gene_panel_index.py -> repo root is parents[3]
    repo_root = Path(__file__).resolve().parents[3]

    def resolve(p: str) -> Path:
        path = Path(p)
        return path if path.is_absolute() else repo_root / path

    panel_path = resolve(settings.panel_path)
    if not panel_path.exists():
        raise FileNotFoundError(f"panel file missing: {panel_path}")
    panel = json.loads(panel_path.read_text(encoding="utf-8"))

    index: dict[str, str] = {}
    enrich_path = resolve(settings.enrichment_path)
    enrichment = {}
    if enrich_path.exists():
        enrichment = json.loads(enrich_path.read_text(encoding="utf-8")).get("genes", {})

    for gene in panel["genes"]:
        extra = enrichment.get(gene["symbol"], {})
        mane = extra.get("mane_transcript")
        if mane:
            index[mane.split(".")[0]] = gene["symbol"]
    return index
