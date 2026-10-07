"""A5.5 per-IP rate limiting — unit tests with an injected clock (no sleeps).

The hermetic suite runs with CGX_RATE_LIMIT=off (root conftest); these tests
construct the limiter and middleware directly with tiny limits to verify the
real mechanism: allowance, 429 + Retry-After, window reset, per-key
isolation, probe exemption, and the off switch.
"""

from __future__ import annotations

import pytest
from cgen_core.config import Settings
from cgen_core.ratelimit import (
    FixedWindowLimiter,
    parse_rate_limit,
    wire_security,
)
from fastapi import FastAPI
from fastapi.testclient import TestClient


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def test_parse_spec_valid():
    assert parse_rate_limit("120/60") == (120, 60.0)
    assert parse_rate_limit("2/1.5") == (2, 1.5)


def test_parse_spec_off_and_empty():
    assert parse_rate_limit("off") is None
    assert parse_rate_limit("OFF") is None
    assert parse_rate_limit("") is None
    assert parse_rate_limit(None) is None


def test_parse_spec_rejects_garbage():
    for bad in ["abc", "120/", "/60", "0/60", "120/0", "ten/60"]:
        with pytest.raises(ValueError, match="CGX_RATE_LIMIT"):
            parse_rate_limit(bad)


def test_limiter_allows_exactly_limit_then_blocks():
    clock = FakeClock()
    lim = FixedWindowLimiter(3, 60, clock=clock)
    results = [lim.check("ip-1") for _ in range(3)]
    assert all(allowed for allowed, _, _ in results)
    assert [rem for _, rem, _ in results] == [2, 1, 0]
    allowed, remaining, retry_after = lim.check("ip-1")
    assert not allowed
    assert remaining == 0
    assert 0 < retry_after <= 60


def test_limiter_window_reset():
    clock = FakeClock()
    lim = FixedWindowLimiter(2, 60, clock=clock)
    lim.check("ip-1")
    lim.check("ip-1")
    assert not lim.check("ip-1")[0]
    clock.advance(60)
    allowed, remaining, _ = lim.check("ip-1")
    assert allowed
    assert remaining == 1


def test_limiter_keys_are_isolated():
    clock = FakeClock()
    lim = FixedWindowLimiter(1, 60, clock=clock)
    assert lim.check("ip-1")[0]
    assert not lim.check("ip-1")[0]
    assert lim.check("ip-2")[0]  # different client unaffected


def make_limited_app(rate: str) -> FastAPI:
    app = FastAPI()

    @app.get("/v1/data")
    def data() -> dict:
        return {"ok": True}

    @app.get("/healthz")
    def healthz() -> dict:
        return {"status": "ok"}

    wire_security(app, Settings(rate_limit=rate))
    return app


def test_middleware_429_with_retry_after():
    client = TestClient(make_limited_app("2/60"))
    first = client.get("/v1/data")
    second = client.get("/v1/data")
    assert first.status_code == 200
    assert first.headers["X-RateLimit-Limit"] == "2"
    assert first.headers["X-RateLimit-Remaining"] == "1"
    assert second.headers["X-RateLimit-Remaining"] == "0"
    third = client.get("/v1/data")
    assert third.status_code == 429
    assert third.headers["Retry-After"] >= "1"
    assert third.headers["X-RateLimit-Remaining"] == "0"


def test_middleware_exempt_paths():
    client = TestClient(make_limited_app("2/60"))
    for _ in range(10):
        resp = client.get("/healthz")
        assert resp.status_code == 200


def test_middleware_off_disables():
    client = TestClient(make_limited_app("off"))
    for _ in range(50):
        resp = client.get("/v1/data")
        assert resp.status_code == 200
        assert "X-RateLimit-Limit" not in resp.headers


def test_wire_security_returns_attachment_state():
    assert wire_security(FastAPI(), Settings(rate_limit="120/60")) is True
    assert wire_security(FastAPI(), Settings(rate_limit="off")) is False
