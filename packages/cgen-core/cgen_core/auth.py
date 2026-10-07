"""Bearer-token auth + fail-closed boot policy (A5.4, hardened 2026-10-07).

Modes (CGX_AUTH_MODE):
  required  (DEFAULT) — data endpoints demand a bearer token matching
    CGX_API_TOKEN, and a service booting without a token REFUSES to start
    (fail-closed). /healthz and /readyz stay open for probes/healthchecks
    (they expose liveness only, never data).
  off — explicit escape hatch for local eval, the hermetic CI suite, and
    tokenless dev meshes. Authenticated responses honestly report
    auth:"off"; the audit trail records subject "anonymous".

Token comparison is constant-time. Tokens come from the environment only —
never from files, git, or logs.
"""

from __future__ import annotations

import secrets

from fastapi import HTTPException, Request

from .config import Settings

_AUTH_OFF = "off"
_AUTH_REQUIRED = "required"


def enforce_auth_boot(settings: Settings, service: str = "") -> None:
    """Fail-closed boot check: `required` mode without a token refuses to start.

    Called at service import time so a misconfigured production process can
    never come up unauthenticated. The only ways past it are (a) supply a
    token, or (b) explicitly set CGX_AUTH_MODE=off — an honest, logged opt-out
    intended for local eval and the hermetic test suite.
    """
    mode = settings.auth_mode
    if mode == _AUTH_OFF:
        return
    if mode != _AUTH_REQUIRED:
        raise RuntimeError(
            f"[{service or 'service'}] unknown CGX_AUTH_MODE {mode!r} "
            "(expected 'required' or 'off') — refusing to start"
        )
    if not settings.api_token:
        raise RuntimeError(
            f"[{service or 'service'}] CGX_AUTH_MODE=required but CGX_API_TOKEN "
            "is unset — refusing to start unauthenticated. Set CGX_API_TOKEN, "
            "or explicitly opt out with CGX_AUTH_MODE=off (local eval / "
            "hermetic CI only; responses will be labeled auth:off)."
        )


def make_auth_dependency(settings: Settings):
    """Returns a FastAPI dependency enforcing bearer auth when configured."""

    async def require_bearer(request: Request) -> dict:
        if settings.auth_mode == _AUTH_OFF:
            return {"subject": "anonymous", "auth": _AUTH_OFF}
        header = request.headers.get("authorization", "")
        scheme, _, token = header.partition(" ")
        if scheme.lower() != "bearer" or not token:
            raise HTTPException(
                status_code=401,
                detail="missing bearer token",
                headers={"WWW-Authenticate": "Bearer"},
            )
        if not secrets.compare_digest(token.strip(), settings.api_token or "\0"):
            raise HTTPException(
                status_code=401,
                detail="invalid token",
                headers={"WWW-Authenticate": "Bearer"},
            )
        return {"subject": "token-holder", "auth": "bearer"}

    return require_bearer
