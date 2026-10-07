"""A5.4 fail-closed auth — unit tests for the shared auth dependency + boot policy.

The hermetic suite runs with CGX_AUTH_MODE=off (root conftest); these tests
construct Settings directly to exercise the REAL production configurations:
required-mode enforcement, the fail-closed boot refusal, and the honest
off-mode labeling.
"""

from __future__ import annotations

import pytest
from cgen_core.auth import enforce_auth_boot, make_auth_dependency
from cgen_core.config import Settings
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient


def make_app(settings: Settings) -> FastAPI:
    """Minimal app wired exactly like every service wires require_bearer."""
    app = FastAPI()
    require_bearer = make_auth_dependency(settings)

    @app.get("/v1/data")
    def data(subject: dict = Depends(require_bearer)) -> dict:
        return subject

    @app.get("/healthz")
    def healthz() -> dict:
        return {"status": "ok", "auth": settings.auth_mode}

    return app


def test_default_mode_is_required():
    """The fail-closed default claim, pinned: unset env => required."""
    assert Settings().auth_mode == "required"


def test_boot_required_without_token_refuses_to_start():
    settings = Settings(auth_mode="required", api_token=None)
    with pytest.raises(RuntimeError, match="CGX_API_TOKEN"):
        enforce_auth_boot(settings, "unit-svc")


def test_boot_required_with_token_passes():
    settings = Settings(auth_mode="required", api_token="s3cret")
    enforce_auth_boot(settings, "unit-svc")  # no raise


def test_boot_off_mode_passes_without_token():
    settings = Settings(auth_mode="off", api_token=None)
    enforce_auth_boot(settings, "unit-svc")  # no raise


def test_boot_unknown_mode_rejected():
    settings = Settings(auth_mode="yolo", api_token="s3cret")
    with pytest.raises(RuntimeError, match="unknown CGX_AUTH_MODE"):
        enforce_auth_boot(settings, "unit-svc")


def test_required_missing_token_401():
    app = make_app(Settings(auth_mode="required", api_token="s3cret"))
    client = TestClient(app)
    resp = client.get("/v1/data")
    assert resp.status_code == 401
    assert resp.headers["WWW-Authenticate"] == "Bearer"
    assert resp.json()["detail"] == "missing bearer token"


def test_required_wrong_token_401():
    app = make_app(Settings(auth_mode="required", api_token="s3cret"))
    client = TestClient(app)
    resp = client.get("/v1/data", headers={"Authorization": "Bearer wrong"})
    assert resp.status_code == 401
    assert resp.json()["detail"] == "invalid token"


def test_required_correct_token_passes():
    app = make_app(Settings(auth_mode="required", api_token="s3cret"))
    client = TestClient(app)
    resp = client.get("/v1/data", headers={"Authorization": "Bearer s3cret"})
    assert resp.status_code == 200
    body = resp.json()
    assert body == {"subject": "token-holder", "auth": "bearer"}


def test_off_mode_is_honestly_labeled():
    app = make_app(Settings(auth_mode="off", api_token=None))
    client = TestClient(app)
    resp = client.get("/v1/data")
    assert resp.status_code == 200
    assert resp.json() == {"subject": "anonymous", "auth": "off"}


def test_healthz_reports_mode_without_requiring_token():
    """Probes stay open in required mode but disclose the auth posture."""
    app = make_app(Settings(auth_mode="required", api_token="s3cret"))
    client = TestClient(app)
    resp = client.get("/healthz")
    assert resp.status_code == 200
    assert resp.json()["auth"] == "required"
