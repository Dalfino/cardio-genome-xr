"""Environment-driven configuration. All settings use the CGX_ prefix."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _env(key: str, default: str = "") -> str:
    return os.environ.get(key, default)


@dataclass(frozen=True)
class Settings:
    """Frozen settings snapshot; services build one at startup."""

    log_level: str = "INFO"
    offline: bool = False
    audit_path: Path = Path("logs/audit.jsonl")
    panel_path: Path = Path("data/gene_panel/panel_v1.json")
    enrichment_path: Path = Path("data/gene_panel/panel_enrichment.json")
    golden_set_path: Path = Path("eval/golden_sets/seed_variants.json")
    manifest_path: Path = Path("data/manifest.json")
    cache_root: Path = Path("data/cache")
    afdb_dir: Path = Path("data/afdb")
    clinvar_dir: Path = Path("data/clinvar")
    gnomad_dir: Path = Path("data/gnomad")
    model_registry_path: Path = Path("data/model_registry.json")
    api_token: str | None = None
    auth_mode: str = "required"  # CGX_AUTH_MODE: required (fail-closed) | off
    rate_limit: str = "120/60"  # CGX_RATE_LIMIT: <limit>/<window-s> or 'off'
    rate_limit_store: str = "memory"  # CGX_RATE_LIMIT_STORE: memory | sqlite
    rate_limit_store_path: Path = Path(".cgx/ratelimit.sqlite")
    extra: dict[str, str] = field(default_factory=dict)

    @classmethod
    def from_env(cls) -> Settings:
        token = _env("CGX_API_TOKEN").strip()
        return cls(
            log_level=_env("CGX_LOG_LEVEL", "INFO").upper(),
            offline=_env("CGX_OFFLINE", "0") == "1",
            audit_path=Path(_env("CGX_AUDIT_PATH", "logs/audit.jsonl")),
            panel_path=Path(_env("CGX_PANEL_PATH", "data/gene_panel/panel_v1.json")),
            enrichment_path=Path(
                _env("CGX_ENRICHMENT_PATH", "data/gene_panel/panel_enrichment.json")
            ),
            golden_set_path=Path(
                _env("CGX_GOLDEN_SET_PATH", "eval/golden_sets/seed_variants.json")
            ),
            manifest_path=Path(_env("CGX_MANIFEST_PATH", "data/manifest.json")),
            cache_root=Path(_env("CGX_CACHE_ROOT", "data/cache")),
            afdb_dir=Path(_env("CGX_AFDB_DIR", "data/afdb")),
            clinvar_dir=Path(_env("CGX_CLINVAR_DIR", "data/clinvar")),
            gnomad_dir=Path(_env("CGX_GNOMAD_DIR", "data/gnomad")),
            model_registry_path=Path(_env("CGX_MODEL_REGISTRY", "data/model_registry.json")),
            api_token=token if token else None,
            auth_mode=_env("CGX_AUTH_MODE", "required").strip().lower() or "required",
            rate_limit=_env("CGX_RATE_LIMIT", "120/60").strip() or "120/60",
            rate_limit_store=_env("CGX_RATE_LIMIT_STORE", "memory").strip().lower() or "memory",
            rate_limit_store_path=Path(_env("CGX_RATE_LIMIT_STORE_PATH", ".cgx/ratelimit.sqlite")),
        )


settings = Settings.from_env()
