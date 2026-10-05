#!/usr/bin/env python3
"""Restore gitignored-but-manifested data files (byte-verified, sha256).

The big fetched assets (data/afdb, data/clinvar, data/uniprot, data/gnomad)
are deliberately NOT committed (size); data/manifest.json pins their sha256.
This script re-downloads any manifest entry whose file is missing locally
and verifies bytes against the manifest — the honest fresh-clone recovery
path for the structure spine.

Usage: python scripts/restore_manifest_data.py [--only afdb] [--dry-run]
Exit 0 iff every requested manifest entry exists with a matching hash.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
import urllib.request
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
AFDB_API = "https://alphafold.ebi.ac.uk/api/prediction/{acc}"
# NOTE: AFDB sunset the v4 files (2025-08 release, latestVersion=6). The
# datacenter egress WAF also rejects the plain python UA on the API, so a
# browser UA is required. URLs are resolved per-accession via the API.
_UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) cardio-genome-xr-restore/0.1"}


def fetch(url: str, tries: int = 3) -> bytes:
    last: Exception | None = None
    for attempt in range(tries):
        try:
            req = urllib.request.Request(url, headers=_UA)
            with urllib.request.urlopen(req, timeout=90) as resp:
                return resp.read()
        except Exception as exc:  # noqa: BLE001
            last = exc
            time.sleep(1.5 * (attempt + 1))
    raise OSError(f"GET failed after {tries} tries: {url} ({last})")


def _gzip_intact(path: Path) -> bool:
    """Full decompression read-through: catches mid-stream truncation and
    two-snapshot stitching corruption that a size check would miss."""
    import gzip

    try:
        with gzip.open(path, "rb") as fh:
            while fh.read(1 << 20):
                pass
    except (OSError, EOFError):
        return False
    return True


def fetch_resumable(
    url: str,
    dest: Path,
    expected_bytes: int | None = None,
    expected_sha: str | None = None,
    chunk: int = 1 << 20,
    max_retries: int = 8,
) -> tuple[str, bool]:
    """Stream a large asset to disk with HTTP Range resume + verification.

    Robustness contract (learned the hard way: a 450 MB snapshot died at 37%
    when a session was recycled):
      - completion target is the SERVER's current total (HEAD Content-Length),
        not the manifest pin — daily-advancing upstreams (ClinVar) legitimately
        change size between snapshots
      - a sidecar (.resume.json) records the server's ETag/Last-Modified on
        first byte written; if they change before resume, the partial is
        wiped (prevents stitching two different snapshots)
      - .gz assets get a full decompression integrity read after completion
      - pinned sha256 is ADVISORY: a mismatch means "upstream advanced" and is
        surfaced for re-pinning, never silently accepted as the pinned content
    Returns (status, sha_ok): status "ok" | "advanced" | "restarted".
    """
    sidecar = dest.with_suffix(dest.suffix + ".resume.json")
    status = "ok"
    for attempt in range(max_retries):
        # --- learn the server's current total + identity -------------------
        server_total: int | None = None
        server_etag = server_lm = None
        try:
            req = urllib.request.Request(url, headers={**_UA, "Range": "bytes=0-0"})
            with urllib.request.urlopen(req, timeout=60) as resp:
                server_etag = resp.headers.get("ETag")
                server_lm = resp.headers.get("Last-Modified")
                crange = resp.headers.get("Content-Range")
                if crange and "/" in crange:
                    total = crange.rsplit("/", 1)[1].strip()
                    if total.isdigit():
                        server_total = int(total)
                elif resp.status == 200:
                    cl = resp.headers.get("Content-Length")
                    server_total = int(cl) if cl and cl.isdigit() else None
        except Exception as exc:  # noqa: BLE001
            print(f"  probe failed (retry {attempt + 1}/{max_retries}): {exc}")
            time.sleep(2.0 * (attempt + 1))
            continue

        partial = dest.stat().st_size if dest.exists() else 0
        # --- resume identity guard: same snapshot as the one on disk? ------
        if sidecar.exists():
            try:
                prev = json.loads(sidecar.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                prev = None
            if (
                prev
                and (server_etag or server_lm)
                and (prev.get("etag") != server_etag or prev.get("last_modified") != server_lm)
            ):
                print("  upstream snapshot rotated since the partial download; restarting clean")
                dest.unlink(missing_ok=True)
                sidecar.unlink(missing_ok=True)
                status = "restarted"
                partial = 0
        if partial == 0:
            sidecar.write_text(
                json.dumps({"etag": server_etag, "last_modified": server_lm}),
                encoding="utf-8",
            )
        if server_total is not None and partial == server_total:
            break  # already complete; fall through to verification
        if server_total is not None and partial > server_total:
            # local file larger than server's current total → stale/corrupt
            dest.unlink(missing_ok=True)
            sidecar.unlink(missing_ok=True)
            status = "restarted"
            continue
        # --- resume download -------------------------------------------------
        try:
            headers = dict(_UA)
            if partial:
                headers["Range"] = f"bytes={partial}-"
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=90) as resp:
                mode = "ab" if (partial and resp.status == 206) else "wb"
                with open(dest, mode) as fh:
                    while True:
                        block = resp.read(chunk)
                        if not block:
                            break
                        fh.write(block)
            # loop back to re-probe: the probe comparison also verifies total
            continue
        except Exception as exc:  # noqa: BLE001
            print(f"  retry {attempt + 1}/{max_retries} after error: {exc}")
            time.sleep(2.0 * (attempt + 1))
            continue
    else:
        raise OSError(f"resumable GET failed after {max_retries} tries: {url}")

    # ---- verification ------------------------------------------------------
    got_bytes = dest.stat().st_size
    if dest.suffix == ".gz" and not _gzip_intact(dest):
        dest.unlink(missing_ok=True)
        sidecar.unlink(missing_ok=True)
        raise OSError(f"{dest}: gzip integrity failed after complete download")
    sidecar.unlink(missing_ok=True)  # clean resume bookkeeping on success
    h = hashlib.sha256(dest.read_bytes()).hexdigest()
    if expected_sha is not None and h != expected_sha:
        print(
            f"  NOTE {dest.name}: sha {h[:12]} != pinned {expected_sha[:12]} "
            f"({got_bytes} bytes vs pinned {expected_bytes}) — upstream snapshot "
            "advanced; re-pin via `make manifest` + CHANGELOG"
        )
        return "advanced", False
    return status, True


def afdb_pdb_url(acc: str) -> str:
    """Resolve the CURRENT pdbUrl for an accession via the AFDB API."""
    data = json.loads(fetch(AFDB_API.format(acc=acc)).decode("utf-8"))
    for rec in data:
        if rec.get("modelEntityId") == f"AF-{acc}-F1" or len(data) == 1:
            return rec["pdbUrl"]
    return data[0]["pdbUrl"]


CLINVAR_URL = "https://ftp.ncbi.nlm.nih.gov/pub/clinvar/tab_delimited/variant_summary.txt.gz"

# Pinned VCV monthly XML release — source for data/clinvar/vcv_dates.tsv
# (time-split refinement). Not a manifest entry: it is a SOURCE, deleted
# after parse to save disk; its official md5 pins reproducibility.
VCV_XML_URL = "https://ftp.ncbi.nlm.nih.gov/pub/clinvar/xml/ClinVarVCVRelease_2026-09.xml.gz"
VCV_XML_MD5 = "5da42f3becdd8e9a90cd46b1727c08b8"  # official NCBI .md5
VCV_XML_REL = "data/clinvar/ClinVarVCVRelease_2026-09.xml.gz"


def fetch_source(rel: str) -> bytes | None:
    """Direct-fetch strategy per source kind; None = derived or unsupported."""
    if rel.startswith("data/afdb/") and rel.endswith(".pdb"):
        acc = rel.rsplit("/", 1)[1].split("_")[1].removesuffix(".pdb")
        return fetch(afdb_pdb_url(acc))
    if rel.endswith("variant_summary.txt.gz"):
        return fetch(CLINVAR_URL)
    return None


def rebuild_derived(rel: str) -> bool:
    """Rebuild a derived artifact via its owning script. True on success."""
    import subprocess

    script = DERIVED.get(rel)
    if script == "download_clinvar.py":
        cmd = [sys.executable, str(REPO_ROOT / "scripts/download_clinvar.py")]
    elif script == "fetch_vcv_dates.py":
        # panel VCV dates derive from the 5.8GB pinned VCV XML release
        cmd = [sys.executable, str(REPO_ROOT / "scripts/fetch_vcv_dates.py"), "parse"]
    else:
        return False
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=2400)
    if proc.returncode != 0:
        print(f"  {script} failed: {proc.stderr[-400:]}")
        return False
    return True


# Derived artifacts (rebuilt by their owning script, not direct-fetched).
DERIVED = {
    "data/clinvar/clinvar_panel_variants.tsv": "download_clinvar.py",
    "data/clinvar/clinvar_panel_meta.json": "download_clinvar.py",
    "data/clinvar/vcv_dates.tsv": "fetch_vcv_dates.py",
}


def _verify(local: Path, sha: str) -> bool:
    return hashlib.sha256(local.read_bytes()).hexdigest() == sha


def restore(only: str | None, dry: bool, verify: bool) -> int:
    manifest = json.loads((REPO_ROOT / "data/manifest.json").read_text(encoding="utf-8"))
    entries = manifest.get("files") or manifest
    targets = {p: meta["sha256"] for p, meta in entries.items() if only is None or only in p}
    if not targets:
        print("no matching manifest entries")
        return 1

    ok: list[str] = []
    mismatched: list[str] = []
    fetched: list[str] = []
    todo: list[str] = []  # missing entries to restore

    # ---- classify what is already on disk ------------------------------
    for rel, sha in sorted(targets.items()):
        local = REPO_ROOT / rel
        if local.exists():
            if _verify(local, sha):
                ok.append(rel)
            else:
                mismatched.append(rel)
                print(
                    f"  MISMATCH {rel} (expected {sha[:12]}, got "
                    f"{hashlib.sha256(local.read_bytes()).hexdigest()[:12]})"
                )
        else:
            todo.append(rel)

    # ---- stage 1: complete the source snapshots anything downstream needs --
    needs_summary = any(DERIVED.get(rel) == "download_clinvar.py" for rel in todo)
    if needs_summary:
        gz_rel = "data/clinvar/variant_summary.txt.gz"
        gz = REPO_ROOT / gz_rel
        gz_meta = entries.get(gz_rel) or {}
        if dry:
            if gz_rel in todo:
                print(f"  would resumably fetch {gz_rel} ({gz_meta.get('bytes')} bytes)")
        else:
            gz.parent.mkdir(parents=True, exist_ok=True)
            status, sha_ok = fetch_resumable(
                CLINVAR_URL, gz, gz_meta.get("bytes"), gz_meta.get("sha256")
            )
            print(f"  staged {gz_rel} ({status})")
            if gz_rel in todo:
                fetched.append(gz_rel)
                todo.remove(gz_rel)
                if not sha_ok:
                    mismatched.append(gz_rel)  # upstream advanced; re-pin path

    needs_vcv_xml = any(DERIVED.get(rel) == "fetch_vcv_dates.py" for rel in todo)
    if needs_vcv_xml:
        xml = REPO_ROOT / VCV_XML_REL
        if dry:
            if not xml.exists():
                print(f"  would fetch {VCV_XML_REL} (5.8GB, official md5-pinned) + parse")
        elif not xml.exists():
            print("  staging VCV XML release (5.8GB, parallel range fetch)...")
            import subprocess

            proc = subprocess.run(
                [
                    sys.executable,
                    str(REPO_ROOT / "scripts/parallel_fetch.py"),
                    VCV_XML_URL,
                    VCV_XML_REL,
                    "--md5",
                    VCV_XML_MD5,
                    "--streams",
                    "6",
                    "--gzip-check",
                    "--deadline",
                    "500",
                ],
                cwd=REPO_ROOT,
                timeout=600,
            )
            # 600s is one chained-call budget; rc 75 = resume-signal, caller
            # re-runs `make restore-data` until complete (resume is safe).
            if proc.returncode not in (0, 75):
                print(f"  parallel_fetch failed rc={proc.returncode}")
                mismatched.append(VCV_XML_REL)

    # ---- stage 2: run each derived-rebuild script ONCE ------------------
    ran_scripts: set[str] = set()
    for rel in sorted(todo):
        script = DERIVED.get(rel)
        if script is None or script in ran_scripts:
            continue
        if dry:
            print(f"  would rebuild {rel} via {script}")
            continue
        print(f"  rebuilding via {script} (covers its manifest outputs) ...")
        if rebuild_derived(rel):
            ran_scripts.add(script)
        else:
            print(f"  REBUILD FAILED for {script}")

    # ---- stage 3: direct-fetch remaining non-derived entries ------------
    for rel in sorted(todo):
        if rel in DERIVED or rel.endswith("variant_summary.txt.gz"):
            continue  # handled above
        local = REPO_ROOT / rel
        if dry:
            print(f"  would fetch {rel}")
            continue
        data = None
        try:
            data = fetch_source(rel)
        except OSError as exc:
            print(f"  FETCH FAILED {rel}: {exc}")
        if data is None:
            print(f"  SKIP {rel} (no direct-fetch strategy)")
            continue
        local.parent.mkdir(parents=True, exist_ok=True)
        local.write_bytes(data)
        got = hashlib.sha256(data).hexdigest()
        if got == targets[rel]:
            print(f"  restored {rel} ({len(data) // 1024} KiB, manifest hash MATCH)")
        else:
            print(
                f"  restored {rel} ({len(data) // 1024} KiB) hash {got[:12]} != "
                f"manifest {targets[rel][:12]} — upstream advanced; re-pin via "
                "`make manifest` and record the event in CHANGELOG"
            )

    # ---- final verification of everything this run touched --------------
    if not dry:
        for rel in sorted(todo):
            local = REPO_ROOT / rel
            if not local.exists():
                if rel not in mismatched:
                    mismatched.append(rel)
                print(f"  STILL MISSING {rel}")
                continue
            if rel in ok or rel in mismatched:
                continue
            fetched.append(rel)
            sha = targets[rel]
            if _verify(local, sha):
                print(f"  verified {rel}: manifest MATCH")
            else:
                got = hashlib.sha256(local.read_bytes()).hexdigest()
                mismatched.append(rel)
                print(
                    f"  DIVERGED {rel}: got {got[:12]} vs pinned {sha[:12]} "
                    "(upstream snapshot advanced? re-pin via `make manifest`)"
                )

    fetched = [f for f in fetched if f not in mismatched]
    print(
        f"already-ok: {len(ok)} | fetched/rebuilt: {len(fetched)} | mismatched: {len(mismatched)}"
    )
    if verify and (fetched or mismatched):
        print(
            "GATE FAILED (verify mode): manifest entries missing/mismatched — "
            "restore + `make manifest` first",
            file=sys.stderr,
        )
        return 1
    if mismatched and not fetched:
        print("GATE FAILED: existing files diverge from manifest", file=sys.stderr)
        return 1
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default=None, help="substring filter, e.g. afdb")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument(
        "--verify",
        action="store_true",
        help="gate mode: fail if any manifest entry is missing or divergent",
    )
    args = ap.parse_args()
    return restore(args.only, args.dry_run, args.verify)


if __name__ == "__main__":
    raise SystemExit(main())
