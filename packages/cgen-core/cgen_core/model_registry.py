"""Model/asset registry: pin every external model or dataset by version+hash.

Rule: any pipeline artifact that can drift (model weights, dataset snapshots)
gets pinned here BEFORE first use, with a sha256. CI reads this registry;
mismatches fail the build. (ESM-2, AlphaFold DB, gnomAD pins land in A2.)
"""

from __future__ import annotations

import json
import time
from pathlib import Path


class ModelRegistry:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._entries: dict[str, dict] = {}
        if self.path.exists():
            self._entries = json.loads(self.path.read_text(encoding="utf-8"))

    def register(self, name: str, version: str, source: str, sha256: str, notes: str = "") -> dict:
        if name in self._entries:
            raise ValueError(f"already registered: {name} (unregister first)")
        entry = {
            "name": name,
            "version": version,
            "source": source,
            "sha256": sha256,
            "registered": time.strftime("%Y-%m-%d"),
            "notes": notes,
        }
        self._entries[name] = entry
        return entry

    def unregister(self, name: str) -> None:
        self._entries.pop(name, None)

    def pin(self, name: str, version: str) -> None:
        if name not in self._entries:
            raise KeyError(f"unknown asset: {name}")
        self._entries[name]["pinned_version"] = version

    def get(self, name: str) -> dict:
        return dict(self._entries[name])

    def as_dict(self) -> dict:
        return {k: dict(v) for k, v in self._entries.items()}

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self._entries, indent=2, sort_keys=True), encoding="utf-8")
