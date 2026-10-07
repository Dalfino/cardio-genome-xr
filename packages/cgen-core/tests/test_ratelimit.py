"""A5.5 per-IP rate limiting — unit tests with an injected clock (no sleeps).

The hermetic suite runs with CGX_RATE_LIMIT=off (root conftest); these tests
construct the limiter and middleware directly with tiny limits to verify the
real mechanism: allowance, 429 + Retry-After, window reset, per-key
isolation, probe exemption, and the off switch.
"""

from __future__ import annotations

import contextlib
import tempfile
from pathlib import Path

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
    """Injected clock (deterministic tests). `advance` moves time forward."""

    def __init__(self, start: float = 1_000_000.0):
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


@contextlib.contextmanager
def tmp_sqlite_path():
    with tempfile.TemporaryDirectory() as d:
        yield Path(d) / "rl.sqlite"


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


# ---------------------------------------------------------------------------
# SqliteFixedWindowLimiter (shared store across workers, 2026-10-07)
# ---------------------------------------------------------------------------


def test_sqlite_limiter_contract_matches_memory():
    from cgen_core.ratelimit import SqliteFixedWindowLimiter

    clock = FakeClock()
    with tmp_sqlite_path() as path:
        lim = SqliteFixedWindowLimiter(3, 60.0, path=path, clock=clock)
        try:
            results = [lim.check("1.2.3.4") for _ in range(5)]
            allowed = [a for a, _, _ in results]
            assert allowed == [True, True, True, False, False]
            assert results[2][1] == 0  # remaining hits 0 exactly at the limit
            assert results[3][2] > 0  # retry_after positive within the window
            # a second key has its own window
            assert lim.check("5.6.7.8")[0] is True
        finally:
            lim.close()


def test_sqlite_window_resets_after_window_elapses():
    from cgen_core.ratelimit import SqliteFixedWindowLimiter

    clock = FakeClock()
    with tmp_sqlite_path() as path:
        lim = SqliteFixedWindowLimiter(2, 60.0, path=path, clock=clock)
        try:
            assert lim.check("k")[0] and lim.check("k")[0]
            assert lim.check("k")[0] is False
            clock.now += 61.0
            assert lim.check("k")[0] is True  # fresh window
        finally:
            lim.close()


def test_sqlite_two_instances_share_state_two_workers():
    """Two limiter objects on the same file = two processes, one budget."""
    from cgen_core.ratelimit import SqliteFixedWindowLimiter

    clock = FakeClock()
    with tmp_sqlite_path() as path:
        a = SqliteFixedWindowLimiter(5, 60.0, path=path, clock=clock)
        b = SqliteFixedWindowLimiter(5, 60.0, path=path, clock=clock)
        try:
            allowed = 0
            for i in range(10):
                worker = a if i % 2 == 0 else b
                allowed += 1 if worker.check("9.9.9.9")[0] else 0
            assert allowed == 5  # shared budget, not 2x5
        finally:
            a.close()
            b.close()


def _hammer(path: str, n: int, q) -> None:
    """Module-level worker (spawn-picklable): n hits against one shared file."""
    from cgen_core.ratelimit import SqliteFixedWindowLimiter

    lim = SqliteFixedWindowLimiter(40, 60.0, path=path)
    ok = sum(1 for _ in range(n) if lim.check("10.0.0.1")[0])
    lim.close()
    q.put(ok)


def test_sqlite_multiprocess_global_budget_enforced():
    """Real processes, one shared file: the global budget is never exceeded."""
    import multiprocessing as mp

    with tmp_sqlite_path() as path:
        ctx = mp.get_context("spawn")
        q = ctx.Queue()
        procs = [ctx.Process(target=_hammer, args=(str(path), 10, q)) for _ in range(6)]
        for p in procs:
            p.start()
        for p in procs:
            p.join(timeout=60)
        total = sum(q.get() for _ in procs)
        assert all(p.exitcode == 0 for p in procs)
        assert total == 40  # 6 workers x 10 hits, global limit 40


def test_wire_security_sqlite_backend_selected():
    from cgen_core.ratelimit import wire_security

    with tmp_sqlite_path() as path:
        app = FastAPI()
        assert (
            wire_security(
                app,
                Settings(
                    rate_limit="10/60",
                    rate_limit_store="sqlite",
                    rate_limit_store_path=path,
                ),
            )
            is True
        )
        mw = [m for m in app.user_middleware if "RateLimit" in str(m.cls)]
        assert mw, "rate-limit middleware must be attached"
        client = TestClient(app)
        codes = [client.get("/x").status_code for _ in range(12)]
        assert codes.count(429) == 2  # 10/60 -> exactly 2 rejections of 12


def test_wire_security_rejects_unknown_store():
    with pytest.raises(ValueError, match="CGX_RATE_LIMIT_STORE"):
        wire_security(FastAPI(), Settings(rate_limit="10/60", rate_limit_store="redis"))


def test_sqlite_persists_across_reclose_cycle():
    from cgen_core.ratelimit import SqliteFixedWindowLimiter

    clock = FakeClock()
    with tmp_sqlite_path() as path:
        lim = SqliteFixedWindowLimiter(2, 60.0, path=path, clock=clock)
        lim.check("k")
        lim.check("k")
        lim.close()
        lim2 = SqliteFixedWindowLimiter(2, 60.0, path=path, clock=clock)
        try:
            assert lim2.check("k")[0] is False  # window survived the restart
        finally:
            lim2.close()


def test_sqlite_limiter_not_picklable():
    import pickle

    from cgen_core.ratelimit import SqliteFixedWindowLimiter

    with tmp_sqlite_path() as path:
        lim = SqliteFixedWindowLimiter(2, 60.0, path=path, clock=FakeClock())
        try:
            with pytest.raises(TypeError):
                pickle.dumps(lim)
        finally:
            lim.close()
