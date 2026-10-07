"""Per-IP fixed-window rate limiting (A5.5, 2026-10-07).

Config: CGX_RATE_LIMIT = "<limit>/<window-seconds>", default "120/60".
"off" (or empty) disables the middleware entirely — used by the hermetic
test suite, which exercises the limiter in dedicated unit tests instead.

Scope (deliberate v1 limits, documented):
- In-process state only. Multi-worker / multi-replica deployments need a
  shared store (Redis) — an institutional deployment item, tracked in
  docs/regulatory/EXTERNAL_PATHWAY.md, not silently assumed.
- Keyed by the immediate client IP. Behind a reverse proxy all clients
  share the proxy address until X-Forwarded-For trust is configured at the
  deployment boundary.
- /healthz and /readyz are exempt: probe endpoints carry no data, and
  throttling them would make orchestrators kill healthy services.
"""

from __future__ import annotations

import re
import threading
import time

from fastapi import FastAPI
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from .config import Settings

EXEMPT_PATHS = frozenset({"/healthz", "/readyz"})

_SPEC_RE = re.compile(r"^(\d+)/(\d+(?:\.\d+)?)$")


def parse_rate_limit(spec: str | None) -> tuple[int, float] | None:
    """'120/60' -> (120, 60.0); 'off'/'' -> None (disabled); else ValueError."""
    text = (spec or "").strip().lower()
    if not text or text == "off":
        return None
    match = _SPEC_RE.match(text)
    if match is None:
        raise ValueError(
            f"bad CGX_RATE_LIMIT {spec!r} — expected '<limit>/<window-seconds>' "
            "e.g. '120/60', or 'off'"
        )
    limit, window_s = int(match.group(1)), float(match.group(2))
    if limit < 1 or window_s <= 0:
        raise ValueError(f"bad CGX_RATE_LIMIT {spec!r} — limit and window must be positive")
    return limit, window_s


class FixedWindowLimiter:
    """Thread-safe fixed-window counter per key (client IP).

    `clock` is injectable so tests are deterministic (no real sleeps).
    """

    def __init__(
        self,
        limit: int,
        window_s: float,
        *,
        clock=time.monotonic,
        max_keys: int = 100_000,
    ) -> None:
        self.limit = limit
        self.window_s = window_s
        self._clock = clock
        self._max_keys = max_keys
        self._lock = threading.Lock()
        self._used: dict[str, int] = {}
        self._window_start: dict[str, float] = {}

    def check(self, key: str) -> tuple[bool, int, float]:
        """Returns (allowed, remaining_after_this, retry_after_seconds)."""
        now = self._clock()
        with self._lock:
            start = self._window_start.get(key)
            if start is None or (now - start) >= self.window_s:
                if len(self._window_start) >= self._max_keys:
                    # Evict the oldest window entirely; bounded memory.
                    oldest = min(self._window_start, key=self._window_start.__getitem__)
                    self._window_start.pop(oldest, None)
                    self._used.pop(oldest, None)
                self._window_start[key] = now
                self._used[key] = 0
                start = now
            used = self._used.get(key, 0)
            if used >= self.limit:
                retry_after = max(self.window_s - (now - start), 0.0)
                return (False, 0, retry_after)
            self._used[key] = used + 1
            return (True, self.limit - used - 1, 0.0)


class RateLimitMiddleware(BaseHTTPMiddleware):
    def __init__(
        self,
        app,
        limit: int,
        window_s: float,
        *,
        exempt_paths: frozenset[str] = EXEMPT_PATHS,
        clock=time.monotonic,
    ) -> None:
        super().__init__(app)
        self._limiter = FixedWindowLimiter(limit, window_s, clock=clock)
        self._exempt = frozenset(exempt_paths)
        self._limit = limit

    async def dispatch(self, request: Request, call_next) -> Response:
        if request.url.path in self._exempt:
            return await call_next(request)
        client_host = request.client.host if request.client else "unknown"
        allowed, remaining, retry_after = self._limiter.check(client_host)
        if not allowed:
            wait_s = max(1, int(retry_after) + 1)
            return JSONResponse(
                {"detail": "rate limit exceeded"},
                status_code=429,
                headers={
                    "Retry-After": str(wait_s),
                    "X-RateLimit-Limit": str(self._limit),
                    "X-RateLimit-Remaining": "0",
                },
            )
        response = await call_next(request)
        response.headers["X-RateLimit-Limit"] = str(self._limit)
        response.headers["X-RateLimit-Remaining"] = str(remaining)
        return response


def wire_security(app: FastAPI, settings: Settings) -> bool:
    """Attach the default-on rate-limit middleware. Returns True if attached.

    Called by every service after app creation. Disabled only by an explicit
    CGX_RATE_LIMIT=off (hermetic test suite / load tests).
    """
    parsed = parse_rate_limit(settings.rate_limit)
    if parsed is None:
        return False
    limit, window_s = parsed
    app.add_middleware(RateLimitMiddleware, limit=limit, window_s=window_s)
    return True
