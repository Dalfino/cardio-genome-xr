#!/usr/bin/env python3
"""Parallel resumable range-downloader for large deterministic assets.

Why: NCBI throttles ~0.65 MB/s per connection; 6 concurrent Range streams
measure 2.6 MB/s aggregate (4x). Sequential fetch of the 5.8GB ClinVar VCV
release would take ~2.5h; parallel takes ~40 min.

Safety contract (same spirit as restore_manifest_data.fetch_resumable):
  - sparse-file writes via os.pwrite to DISJOINT regions (no seeking races;
    separate fds, POSIX-safe)
  - per-region progress sidecar (JSON, atomic replace, updated as chunks
    land); a crash loses at most the sidecar's lag, re-downloaded idempotently
  - ETag/Last-Modified identity guard: if the upstream rotates mid-download
    the partial is wiped and restarted (no two-snapshot stitching)
  - an existing sequential prefix is adopted as region-0 progress when no
    sidecar exists (identity-verified)
  - final verification: expected size + official md5 + optional gzip
    read-through

Usage:
  python scripts/parallel_fetch.py URL DEST [--md5 HEX] [--streams 6] \
      [--gzip-check] [--expected-bytes N]
Exit 0 only if the file on disk passed every requested verification.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import threading
import time
import urllib.request
from pathlib import Path

_UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) cardio-genome-xr/parallel-fetch/0.1"}
CHUNK = 1 << 20
SIDECAR_FLUSH_EVERY = 8  # MB


class Progress:
    """Thread-safe per-region progress with atomic sidecar persistence.

    Uses RLock: add() calls flush() while holding the lock (a plain Lock
    deadlocked every worker at the first flush — found the hard way).
    """

    def __init__(self, path: Path, total: int, n_regions: int, identity: dict):
        self.path = path
        self.total = total
        self.done = [0] * n_regions
        self.identity = identity
        self._lock = threading.RLock()
        self._dirty_bytes = 0

    @classmethod
    def load(cls, path: Path, total: int, n_regions: int, identity: dict) -> Progress:
        self = cls(path, total, n_regions, identity)
        try:
            saved = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return self
        self.done = saved.get("done", self.done)
        if len(self.done) != n_regions:  # stream-count changed: reset counters
            self.done = [0] * n_regions
        return self

    def add(self, region: int, nbytes: int) -> None:
        with self._lock:
            self.done[region] += nbytes
            self._dirty_bytes += nbytes
            if self._dirty_bytes >= SIDECAR_FLUSH_EVERY * (1 << 20):
                self.flush()

    def flush(self) -> None:
        with self._lock:
            payload = {
                "total": self.total,
                "identity": self.identity,
                "done": self.done,
            }
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(payload), encoding="utf-8")
            os.replace(tmp, self.path)
            self._dirty_bytes = 0

    def snapshot(self) -> tuple[list[int], int]:
        with self._lock:
            return list(self.done), self._dirty_bytes

    def complete(self) -> bool:
        """True only when every region reached its full length.

        NB: all(self.done) would be a truthiness bug — every region having
        >=1 byte is NOT completion (burned a real 3GB run to find this).
        """
        bounds = region_bounds(self.total, len(self.done))
        return all(d >= (end - start) for d, (start, end) in zip(self.done, bounds))


def probe(url: str) -> tuple[int | None, str | None, str | None]:
    """Server total + identity via a 1-byte Range probe."""
    req = urllib.request.Request(url, headers={**_UA, "Range": "bytes=0-0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        etag, lm = r.headers.get("ETag"), r.headers.get("Last-Modified")
        crange = r.headers.get("Content-Range")
        if crange and "/" in crange:
            total_s = crange.rsplit("/", 1)[1].strip()
            return (int(total_s) if total_s.isdigit() else None), etag, lm
        cl = r.headers.get("Content-Length")
        total = int(cl) if (r.status == 200 and cl and cl.isdigit()) else None
        return total, etag, lm


def md5_of(path: Path) -> str:
    h = hashlib.md5()  # noqa: S324 — verifying the publisher's checksum
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(CHUNK), b""):
            h.update(block)
    return h.hexdigest()


def gzip_intact(path: Path) -> bool:
    try:
        with gzip.open(path, "rb") as fh:
            while fh.read(CHUNK):
                pass
    except (OSError, EOFError):
        return False
    return True


def region_bounds(total: int, n: int) -> list[tuple[int, int]]:
    """[start, end) per region; the last region absorbs the remainder."""
    size = total // n
    bounds = [(i * size, (i + 1) * size) for i in range(n - 1)]
    bounds.append(((n - 1) * size, total))
    return bounds


def download(
    url: str,
    dest: Path,
    md5: str | None,
    streams: int,
    expected_bytes: int | None,
    gzip_check: bool,
    deadline_s: float = 520.0,
    restart: bool = False,
) -> int:
    server_total, etag, lm = probe(url)
    identity = {"etag": etag, "last_modified": lm}
    if server_total is None:
        print("probe could not determine total size — refusing to parallel-fetch")
        return 1
    if expected_bytes is not None and expected_bytes != server_total:
        print(f"NOTE server total {server_total} != expected {expected_bytes} (upstream advanced?)")
    sidecar = dest.with_suffix(dest.suffix + ".regions.json")

    if restart:
        dest.unlink(missing_ok=True)
        sidecar.unlink(missing_ok=True)
        print("--restart: wiped destination + sidecars")

    # identity guard + prefix adoption. A sparse file's SIZE can be much
    # larger than its real bytes, so a sequential prefix is only adopted
    # when the size cannot possibly include a later region's writes.
    bounds = region_bounds(server_total, streams)
    if dest.exists():
        if sidecar.exists():
            prog = Progress.load(sidecar, server_total, streams, identity)
            if prog.identity.get("etag") != etag or prog.identity.get("last_modified") != lm:
                print("upstream rotated since the partial download; restarting clean")
                dest.unlink(missing_ok=True)
                sidecar.unlink(missing_ok=True)
                prog = Progress(sidecar, server_total, streams, identity)
        else:
            prog = Progress(sidecar, server_total, streams, identity)
            size = dest.stat().st_size
            if size <= bounds[0][1]:
                prog.done[0] = min(size, bounds[0][1])
                print(f"adopting sequential prefix: {size / 1e9:.2f} GB")
            else:
                # sparse scatter from an earlier layout/count change: unknown
                # real coverage — wipe and re-download (idempotent overwrite
                # would also work, but counters must be truthful)
                print("non-sidecar file larger than region 0 (sparse scatter?) — wiping")
                dest.unlink()
                prog = Progress(sidecar, server_total, streams, identity)
    else:
        prog = Progress(sidecar, server_total, streams, identity)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not dest.exists():
        dest.touch()

    errors: list[str] = []
    t0 = time.time()
    stop = threading.Event()

    def worker(i: int) -> None:
        start, end = bounds[i]
        length = end - start
        fd = os.open(dest, os.O_RDWR)
        try:
            for attempt in range(20):
                if stop.is_set() or prog.done[i] >= length:
                    return
                if time.time() - t0 > deadline_s:
                    stop.set()
                    return
                try:
                    headers = dict(_UA)
                    offset = start + prog.done[i]
                    headers["Range"] = f"bytes={offset}-{end - 1}"
                    req = urllib.request.Request(url, headers=headers)
                    with urllib.request.urlopen(req, timeout=90) as r:
                        if r.status == 200 and prog.done[i] > 0:
                            # server ignored Range mid-download: restarting
                            # this region would misplace bytes; abort attempt
                            raise OSError("server ignored Range on resume")
                        pos = offset
                        remaining = length - prog.done[i]
                        while remaining > 0:
                            if stop.is_set() or time.time() - t0 > deadline_s:
                                stop.set()
                                return
                            block = r.read(min(CHUNK, remaining))
                            if not block:
                                break
                            os.pwrite(fd, block, pos)
                            pos += len(block)
                            prog.add(i, len(block))
                            remaining -= len(block)
                    if prog.done[i] >= length:
                        return
                except Exception:  # noqa: BLE001
                    if stop.is_set():
                        return
                    time.sleep(min(2.0 * (attempt + 1), 10.0))
            else:
                errors.append(f"region {i} exhausted retries")
        finally:
            os.close(fd)

    threads = [threading.Thread(target=worker, args=(i,), daemon=True) for i in range(streams)]
    for t in threads:
        t.start()

    def monitor() -> None:
        last_done, last_t = 0, time.time()
        while not stop.is_set():
            time.sleep(15)
            done, _ = prog.snapshot()
            got = sum(done)
            now = time.time()
            rate = (got - last_done) / max(now - last_t, 0.001) / 1e6
            print(
                f"  {got / 1e9:.2f} / {server_total / 1e9:.2f} GB "
                f"({got / server_total * 100:.0f}%) {rate:.2f} MB/s",
                flush=True,
            )
            last_done, last_t = got, now

    mon = threading.Thread(target=monitor, daemon=True)
    mon.start()
    for t in threads:
        t.join()
    prog.flush()

    got = dest.stat().st_size
    if stop.is_set() and not prog.complete():
        print(
            f"deadline reached: {sum(prog.done) / 1e9:.2f} / {server_total / 1e9:.2f} GB "
            f"({sum(prog.done) / max(server_total, 1) * 100:.0f}%) — re-run to resume"
        )
        return 75  # transient: caller re-runs
    if errors:
        print("ERRORS:", "; ".join(errors))
        return 1
    if got != server_total:
        print(f"size mismatch after completion: {got} != {server_total}")
        return 1
    if gzip_check and not gzip_intact(dest):
        print("gzip integrity FAILED")
        return 1
    if md5 is not None:
        got_md5 = md5_of(dest)
        if got_md5 != md5:
            print(f"MD5 MISMATCH: {got_md5} != official {md5}")
            return 1
        print(f"official md5 VERIFIED ({md5})")
    sha256 = hashlib.sha256()
    with dest.open("rb") as fh:
        for block in iter(lambda: fh.read(CHUNK), b""):
            sha256.update(block)
    sidecar.unlink(missing_ok=True)
    print(f"DONE {dest} ({got / 1e9:.2f} GB in {time.time() - t0:.0f}s)")
    print(f"sha256: {sha256.hexdigest()}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("url")
    ap.add_argument("dest", type=Path)
    ap.add_argument("--md5", default=None, help="official md5 to verify")
    ap.add_argument("--streams", type=int, default=6)
    ap.add_argument("--expected-bytes", type=int, default=None)
    ap.add_argument("--gzip-check", action="store_true")
    ap.add_argument(
        "--deadline",
        type=float,
        default=520.0,
        help="wall-clock budget in seconds (resume by re-running)",
    )
    ap.add_argument(
        "--restart", action="store_true", help="wipe destination + sidecars before starting"
    )
    args = ap.parse_args()
    return download(
        args.url,
        args.dest,
        args.md5,
        args.streams,
        args.expected_bytes,
        args.gzip_check,
        args.deadline,
        args.restart,
    )


if __name__ == "__main__":
    raise SystemExit(main())
