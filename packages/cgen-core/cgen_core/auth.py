"""Bearer-token auth dependency.

v1: optional shared token via CGX_API_TOKEN. If unset, auth is disabled and
endpoints report that honestly. JWT (issue/rotate/consumer scopes) arrives
with the orchestrator in Phase A4 — see docs/regulatory threat model.
"""

from __future__ import annotations

import secrets

from fastapi import HTTPException, Request

from .config import Settings


def make_auth_dependency(settings: Settings):
    """Returns a FastAPI dependency enforcing bearer auth when configured."""

    async def require_bearer(request: Request) -> dict:
        if settings.api_token is None:
            return {"subject": "anonymous", "auth": "disabled"}
        header = request.headers.get("authorization", "")
        scheme, _, token = header.partition(" ")
        if scheme.lower() != "bearer" or not token:
            raise HTTPException(status_code=401, detail="missing bearer token")
        if not secrets.compare_digest(token.strip(), settings.api_token):
            raise HTTPException(status_code=401, detail="invalid token")
        return {"subject": "token-holder", "auth": "bearer"}

    return require_bearer
