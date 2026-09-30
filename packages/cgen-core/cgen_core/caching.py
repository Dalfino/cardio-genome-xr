"""Tiny content-addressed disk cache (used by scorers from Phase A2).

Design goals: no server dependency, one file per key, sha256 addressing,
atomic writes. Not a distributed cache — it exists so an interrupted Kaggle
session never re-runs a finished ESM-2 pass.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from pathlib import Path


class DiskCache:
    def __init__(self, root: str | Path, namespace: str = "default") -> None:
        self.root = Path(root) / namespace
        self.root.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _key(key: str) -> str:
        return hashlib.sha256(key.encode("utf-8")).hexdigest()

    def set(self, key: str, value: dict | list | str | float) -> None:
        path = self.root / f"{self._key(key)}.json"
        payload = json.dumps({"key": key, "value": value}, sort_keys=True)
        fd, tmp = tempfile.mkstemp(dir=self.root, suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(payload)
            os.replace(tmp, path)  # atomic on POSIX
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)

    def get(self, key: str) -> dict | list | str | float | None:
        path = self.root / f"{self._key(key)}.json"
        if not path.exists():
            return None
        return json.loads(path.read_text(encoding="utf-8"))["value"]

    def has(self, key: str) -> bool:
        return (self.root / f"{self._key(key)}.json").exists()

    def evict(self, key: str) -> None:
        (self.root / f"{self._key(key)}.json").unlink(missing_ok=True)

    def count(self) -> int:
        return sum(1 for p in self.root.glob("*.json"))
