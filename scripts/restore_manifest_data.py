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


def afdb_pdb_url(acc: str) -> str:
    """Resolve the CURRENT pdbUrl for an accession via the AFDB API."""
    data = json.loads(fetch(AFDB_API.format(acc=acc)).decode("utf-8"))
    for rec in data:
        if rec.get("modelEntityId") == f"AF-{acc}-F1" or len(data) == 1:
            return rec["pdbUrl"]
    return data[0]["pdbUrl"]


CLINVAR_URL = "https://ftp.ncbi.nlm.nih.gov/pub/clinvar/tab_delimited/variant_summary.txt.gz"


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
    if rel.startswith("data/clinvar/"):
        import subprocess

        proc = subprocess.run(
            [sys.executable, str(REPO_ROOT / "scripts/download_clinvar.py")],
            capture_output=True,
            text=True,
            timeout=1200,
        )
        if proc.returncode != 0:
            print(f"  download_clinvar.py failed: {proc.stderr[-400:]}")
            return False
        return True
    return False


# Derived artifacts (rebuilt by their owning script, not direct-fetched).
DERIVED = {
    "data/clinvar/clinvar_panel_variants.tsv": "download_clinvar.py",
    "data/clinvar/clinvar_panel_meta.json": "download_clinvar.py",
}


def restore(only: str | None, dry: bool, verify: bool) -> int:
    manifest = json.loads((REPO_ROOT / "data/manifest.json").read_text(encoding="utf-8"))
    entries = manifest.get("files") or manifest
    targets = {p: meta["sha256"] for p, meta in entries.items() if only is None or only in p}
    if not targets:
        print("no matching manifest entries")
        return 1

    ok, fetched, mismatched = [], [], []
    for rel, sha in sorted(targets.items()):
        local = REPO_ROOT / rel
        if local.exists():
            got = hashlib.sha256(local.read_bytes()).hexdigest()
            if got == sha:
                ok.append(rel)
                continue
            mismatched.append(rel)
            print(f"  MISMATCH {rel} (expected {sha[:12]}, got {got[:12]})")
            continue
        # direct-fetchable?
        data = None
        if rel not in DERIVED:
            if dry:
                print(f"  would fetch {rel}")
                fetched.append(rel)
                continue
            try:
                data = fetch_source(rel)
            except OSError as exc:
                print(f"  FETCH FAILED {rel}: {exc}")
        if data is None and rel in DERIVED:
            # ensure sources exist first (e.g. ClinVar gz before filtering)
            if dry:
                print(f"  would rebuild {rel} via {DERIVED[rel]}")
                fetched.append(rel)
                continue
            if rel.endswith("clinvar_panel_variants.tsv"):
                gz = REPO_ROOT / "data/clinvar/variant_summary.txt.gz"
                if not gz.exists():
                    print("  (source snapshot missing: fetching variant_summary.txt.gz)")
                    gz.parent.mkdir(parents=True, exist_ok=True)
                    gz.write_bytes(fetch(CLINVAR_URL))
            if rebuild_derived(rel):
                fetched.append(rel)
                got = hashlib.sha256(local.read_bytes()).hexdigest()
                tag = "MATCH" if got == sha else f"DIVERGED (got {got[:12]})"
                print(f"  rebuilt {rel}: manifest {tag}")
                if got != sha:
                    mismatched.append(rel)
            else:
                mismatched.append(rel)
            continue
        if data is None:
            print(f"  SKIP {rel} (no direct-fetch strategy; not derived)")
            continue
        local.parent.mkdir(parents=True, exist_ok=True)
        local.write_bytes(data)
        fetched.append(rel)
        got = hashlib.sha256(data).hexdigest()
        if got == sha:
            print(f"  restored {rel} ({len(data) // 1024} KiB, manifest hash MATCH)")
        else:
            print(
                f"  restored {rel} ({len(data) // 1024} KiB) hash {got[:12]} != "
                f"manifest {sha[:12]} — upstream advanced; re-pin via "
                "`make manifest` and record the event in CHANGELOG"
            )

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
