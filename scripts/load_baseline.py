"""C9 — Load/perf baseline for the orchestrator mesh (single-node).

Boots the orchestrator (port 8281, token auth ON, rate limiting OFF for the
harness — the thing under test is the pipeline, not the limiter) as a real
uvicorn process, then drives it with an async httpx client:

  * /v1/pipeline/run with golden-variant batches (size 10) at concurrency
    {1, 4, 16} — the headline p50/p95/p99 latency + throughput numbers
  * /v1/pipeline/report (single variant, HTML pack) at concurrency 4

Exports eval/exports/load_baseline.json with host metadata and an explicit
budget verdict. The budget is recorded so a pytest drift-guard can pin it
(services drift -> fail, forcing a re-baselined decision, not silent rot).

Usage:
    python scripts/load_baseline.py [--levels 1,4,16] [--batch 10] [--per-level 40]
"""

from __future__ import annotations

import argparse
import asyncio
import itertools
import json
import os
import platform
import subprocess
import sys
import time
from pathlib import Path

import httpx

REPO = Path(__file__).resolve().parent.parent
PORT = 8281
TOKEN = "loadtest-token"
BASE = f"http://127.0.0.1:{PORT}"
GOLDEN = REPO / "eval/golden_sets/golden50.json"
OUT = REPO / "eval/exports/load_baseline.json"
BUDGET_MS = 500  # p95 for batch-10 pipeline/run at c=1, warm caches; ~50x
# headroom over the measured steady state — catches cold-path regressions.


def start_server() -> subprocess.Popen:
    env = dict(os.environ)
    env.update(
        CGX_API_TOKEN=TOKEN,
        CGX_RATE_LIMIT="off",  # load harness: limiter off, auth stays ON
        CGX_OFFLINE="1",
        CGX_AUDIT_PATH="/tmp/cgx_loadtest_audit.jsonl",
        PYTHONPATH=str(REPO / "packages" / "cgen-core")
        + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else ""),
    )
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "orchestrator.main:app",
            "--port",
            str(PORT),
            "--app-dir",
            "services/orchestrator",
            "--log-level",
            "warning",
        ],
        cwd=REPO,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return proc


async def wait_ready(proc: subprocess.Popen) -> bool:
    deadline = time.monotonic() + 60
    async with httpx.AsyncClient() as client:
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                return False
            try:
                r = await client.get(f"{BASE}/healthz", timeout=2.0)
                if r.status_code == 200:
                    return True
            except httpx.HTTPError:
                pass
            await asyncio.sleep(0.5)
    return False


async def drive_level(
    client: httpx.AsyncClient, level: int, payloads: list[dict], endpoint: str, duration_s: float
) -> dict:
    """Run at `level` concurrent workers for `duration_s` wall time.

    Deadline-driven: total wall time is bounded no matter how slow requests
    are (per-request timeout 60 s), so a cold or pathological path can never
    wedge the harness.
    """
    lat: list[float] = []
    errors = 0
    t0 = time.monotonic()
    it = itertools.cycle(payloads)

    async def one(payload: dict) -> None:
        nonlocal errors
        t = time.monotonic()
        try:
            r = await client.post(endpoint, json=payload, timeout=60.0)
            if r.status_code != 200:
                errors += 1
        except httpx.HTTPError:
            errors += 1
        lat.append((time.monotonic() - t) * 1000.0)

    async def worker() -> None:
        while time.monotonic() - t0 < duration_s:
            await one(next(it))

    await asyncio.gather(*(worker() for _ in range(level)))
    wall = time.monotonic() - t0
    lat.sort()

    def pct(q: float) -> float:
        if not lat:
            return float("nan")
        i = min(len(lat) - 1, int(q * len(lat)))
        return lat[i]

    return {
        "concurrency": level,
        "n_requests": len(lat),
        "n_errors": errors,
        "wall_s": round(wall, 2),
        "throughput_rps": round(len(lat) / wall, 2) if wall else None,
        "latency_ms": {
            "p50": round(pct(0.50), 1),
            "p95": round(pct(0.95), 1),
            "p99": round(pct(0.99), 1),
            "max": round(lat[-1], 1) if lat else None,
        },
    }


async def run(levels: list[int], batch: int, duration_s: float) -> dict:
    golden = json.loads(GOLDEN.read_text(encoding="utf-8"))["variants"]
    variants = [{"id": v["id"], "hgvs": v["hgvs"], "gene": v.get("expected_gene")} for v in golden]
    batches = [variants[i : i + batch] for i in range(0, len(variants), batch)]
    payloads = [{"variants": b, "reports": False} for b in batches]

    async with httpx.AsyncClient(
        headers={"Authorization": f"Bearer {TOKEN}"},
        timeout=180.0,
    ) as client:
        # ---- warmup: bring every gene/variant to steady state -------------
        # The pipeline is lazily loaded per gene (structure parse + feature
        # build on first touch). A useful load baseline measures the WARM
        # steady state; the cold path is recorded as the warmup cost.
        t = time.monotonic()
        cold_first_ms = None
        for i, pl in enumerate(payloads):
            t1 = time.monotonic()
            r = await client.post(f"{BASE}/v1/pipeline/run", json=pl)
            if r.status_code != 200:
                raise SystemExit(f"warmup request {i} failed: {r.status_code}")
            if cold_first_ms is None:
                cold_first_ms = round((time.monotonic() - t1) * 1000.0, 1)
        warmup_s = round(time.monotonic() - t, 2)
        print(
            f"  warmup: {len(payloads)} batches / {len(variants)} variants in "
            f"{warmup_s} s (first request {cold_first_ms} ms)",
            flush=True,
        )

        run_results = []
        for lv in levels:
            res = await drive_level(client, lv, payloads, f"{BASE}/v1/pipeline/run", duration_s)
            run_results.append(res)
            lm = res["latency_ms"]
            print(f"  pipeline/run c={lv}: {lm} rps={res['throughput_rps']}", flush=True)

        # single-variant report path (HTML pack) at c=4
        report_payloads = [{"variants": [v], "reports": True} for v in variants]
        rep = await drive_level(client, 4, report_payloads, f"{BASE}/v1/pipeline/run", duration_s)
        print(f"  pipeline/report c=4: {rep['latency_ms']} rps={rep['throughput_rps']}", flush=True)

    headline = next((r for r in run_results if r["concurrency"] == 1), run_results[0])
    return {
        "task": "C9 — orchestrator load/perf baseline (single node, 1 uvicorn worker)",
        "generated": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "host": {
            "machine": platform.machine(),
            "python": platform.python_version(),
            "cpu_count": os.cpu_count(),
        },
        "server": {
            "app": "orchestrator.main:app (in-process mesh of all 9 services)",
            "workers": 1,
            "auth": "required (bearer token on)",
            "rate_limit": "off (load harness; the limiter is unit-tested separately)",
            "offline": True,
        },
        "workload": {
            "source": "eval/golden_sets/golden50.json",
            "batch_size": batch,
            "duration_per_level_s": duration_s,
            "levels": levels,
        },
        "cold_path": {
            "first_request_ms": cold_first_ms,
            "warmup_all_50_variants_s": warmup_s,
            "note": (
                "Per-gene lazy load (structure parse + feature build). The "
                "steady-state numbers below are WARM; production should warm "
                "the panel at deploy time (documented in the runbook)."
            ),
        },
        "pipeline_run": run_results,
        "pipeline_report_single_html": rep,
        "budget": {
            "metric": "p95 ms, /v1/pipeline/run batch-10, concurrency 1, warm caches",
            "budget_ms": BUDGET_MS,
            "measured_ms": headline["latency_ms"]["p95"],
            "verdict": "PASS" if headline["latency_ms"]["p95"] <= BUDGET_MS else "FAIL",
        },
        "notes": [
            "Single-node, single-worker: the documented deployment unit.",
            "Rate limiting disabled for the harness only; auth kept ON.",
            "Warm steady-state (feature caches hot) is the primary number;",
            "the cold first-request cost is recorded separately above.",
            "Numbers are for the offline-honest pipeline (no live gnomAD).",
        ],
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--levels", default="1,4,16")
    ap.add_argument("--batch", type=int, default=10)
    ap.add_argument("--duration", type=float, default=30.0, help="wall seconds per level")
    args = ap.parse_args()
    levels = [int(x) for x in args.levels.split(",")]

    proc = start_server()
    result = None
    try:
        if not asyncio.run(wait_ready(proc)):
            raise SystemExit("server did not become healthy within 60s")
        print("server healthy; driving load ...", flush=True)
        result = asyncio.run(run(levels, args.batch, args.duration))
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=10)

    if result is not None:
        OUT.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(
        f"budget verdict: {result['budget']['verdict']} "
        f"(p95 {result['budget']['measured_ms']} ms <= {BUDGET_MS} ms)"
    )
    print(f"-> {OUT}")


if __name__ == "__main__":
    main()
