"""Append-only JSONL audit log: who / what / when / why per request."""

from __future__ import annotations

import json
import threading
import time
import uuid
from pathlib import Path


class AuditLogger:
    """Thread-safe JSONL audit logger.

    One line per auditable event. Never rewrites history; failures to write
    raise immediately (audit is a safety control, not a nice-to-have).
    """

    def __init__(self, path: str | Path, service: str) -> None:
        self.path = Path(path)
        self.service = service
        self._lock = threading.Lock()
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def log(
        self,
        event: str,
        subject: str = "anonymous",
        resource: str = "",
        outcome: str = "ok",
        detail: dict | None = None,
    ) -> dict:
        record = {
            "id": str(uuid.uuid4()),
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime()),
            "service": self.service,
            "event": event,
            "subject": subject,
            "resource": resource,
            "outcome": outcome,
            "detail": detail or {},
        }
        line = json.dumps(record, separators=(",", ":"), sort_keys=True)
        with self._lock, self.path.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")
        return record

    def tail(self, n: int = 10) -> list[dict]:
        """Read the last n records (for tests and healthz diagnostics)."""
        if not self.path.exists():
            return []
        lines = self.path.read_text(encoding="utf-8").strip().splitlines()
        return [json.loads(line) for line in lines[-n:]]
