#!/usr/bin/env python3
"""C14 — OSF deposit helper (Option B of docs/OSF_DEPOSIT_GUIDE.md).

Creates an OSF project titled/described per the guide, uploads the four
whitelisted registration files, and (best-effort) sets the project wiki
home page to the pre-registration document.

Design rules:
- Token ONLY from the OSF_TOKEN environment variable (never argv, never
  written to disk, never logged) — same policy as the GitHub PAT.
- --dry-run prints the exact calls without a token.
- Every step is individually verified; a non-fatal failure prints a clear
  message and the script continues with what it can do (the web UI
  fallback in the guide finishes the formal registration on the created
  project).

Exit codes: 0 ok (or dry-run), 2 = token invalid/missing, 3 = project
creation failed (nothing uploaded), 4 = partial upload failure.
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
API = "https://api.osf.io/v2"
FILES_API = "https://files.osf.io/v1"

TITLE = (
    "CardioVarBench: pre-registration (retrospective) — structure-aware vs "
    "sequence-only pathogenicity discrimination on an 82-gene "
    "inherited-cardiomyopathy panel"
)
DESCRIPTION = (
    "Retrospective registration of an analysis plan locked in-git before "
    "unblinding (lock evidence: commit chain 87404a6 -> df91cea -> e02cb08, "
    "2026-10-05). Primary contrast: structure-aware (ESM-2 3B + AlphaFold "
    "pLDDT/SASA/hotspot) vs sequence-only (ESM-2 3B LLR) logistic arms on a "
    "ClinVar time-split (train <=2023-12-31). Pre-registered verdict rule: "
    "claim advanced only if delta-AUROC >= 0.02 with 95% bootstrap CI "
    "excluding 0. Frozen result: delta-AUROC +0.0173 CI [0.0011, 0.0345] -> "
    "PIVOT_CANDIDATE (structure-aware claim not advanced). Includes "
    "calibration (ECE 0.040), sensitivity analyses, and labeled post-hoc "
    "items."
)
TAGS = [
    "variant pathogenicity",
    "protein language models",
    "ESM-2",
    "ClinVar",
    "pre-registration",
    "benchmark",
    "cardiomyopathy",
    "AlphaFold",
]
# Whitelist — gnomAD/AlphaMissense-derived files must NOT be uploaded.
UPLOAD_FILES = [
    "docs/research/PREREGISTRATION.md",
    "eval/exports/a3_benchmark.json",
    "eval/reports/time_split_refined.json",
    "eval/exports/calibration_deploy.json",
]
FROZEN_RECORD = REPO / "eval/exports/preregistration_frozen.json"


def _req(
    method: str,
    url: str,
    token: str | None = None,
    payload: dict | None = None,
    raw: bytes | None = None,
    headers: dict | None = None,
) -> tuple[int, dict | bytes]:
    """One HTTP call. Returns (status, parsed_json_or_bytes)."""
    hdrs = {"Accept": "application/vnd.api+json"}
    if token:
        hdrs["Authorization"] = f"Bearer {token}"
    data = None
    if payload is not None:
        hdrs["Content-Type"] = "application/vnd.api+json"
        data = json.dumps(payload).encode()
    elif raw is not None:
        hdrs["Content-Type"] = "application/octet-stream"
        data = raw
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            body = resp.read()
            status = resp.status
    except urllib.error.HTTPError as e:
        body = e.read()
        status = e.code
    try:
        return status, json.loads(body) if body else {}
    except json.JSONDecodeError:
        return status, body


def _json(body: dict | bytes) -> dict:
    return body if isinstance(body, dict) else {}


def _err(body: dict | bytes) -> str:
    j = _json(body)
    if not j:
        return str(body)[:300]
    errs = j.get("errors") or []
    return (
        "; ".join(f"{e.get('source', {}).get('pointer', '')}: {e.get('detail', e)}" for e in errs)[
            :600
        ]
        or str(j)[:300]
    )


def main() -> int:
    dry = "--dry-run" in sys.argv
    token = os.environ.get("OSF_TOKEN")

    print("== C14 OSF deposit helper ==")
    print(f"1. POST {API}/users/me/            (verify token)")
    print(f"2. POST {API}/nodes/               (create project '{TITLE[:60]}…')")
    print(
        f"3. POST {FILES_API}/resources/{{guid}}/providers/osfstorage/ (x{len(UPLOAD_FILES)} files)"
    )
    print("4. POST wiki home (best-effort) = PREREGISTRATION.md")
    print("5. write osf_registration_url into eval/exports/preregistration_frozen.json")
    if dry:
        print("\n[dry-run] files that would be uploaded:")
        for f in UPLOAD_FILES:
            p = REPO / f
            print(f"  - {f} ({p.stat().st_size if p.exists() else 'MISSING'} bytes)")
        print("[dry-run] no network calls made. Re-run without --dry-run with OSF_TOKEN set.")
        return 0

    if not token:
        print("ERROR: OSF_TOKEN not set (export OSF_TOKEN=… or use the web UI, Option A).")
        return 2

    # 1) verify token
    status, body = _req("GET", f"{API}/users/me/", token=token)
    if status != 200:
        print(f"ERROR: token verification failed ({status}): {_err(body)}")
        return 2
    me = _json(body).get("data", {}).get("attributes", {}).get("given_name", "user")
    print(f"[ok] token verified ({me})")

    # 2) create project (idempotence: reuse a project with our title if listed)
    status, body = _req(
        "GET",
        f"{API}/users/me/nodes/?filter[title]={TITLE.split('—')[0].strip()[:40]}",
        token=token,
    )
    existing = None
    if status == 200:
        for item in _json(body).get("data", []):
            if item.get("attributes", {}).get("title") == TITLE:
                existing = item
                break
    if existing:
        guid = existing["id"]
        print(f"[ok] reusing existing project {guid}")
    else:
        payload = {
            "data": {
                "type": "nodes",
                "attributes": {
                    "title": TITLE,
                    "category": "project",
                    "description": DESCRIPTION[:490],
                },
            }
        }
        status, body = _req("POST", f"{API}/nodes/", token=token, payload=payload)
        if status != 201:
            print(f"ERROR: project creation failed ({status}): {_err(body)}")
            return 3
        guid = _json(body)["data"]["id"]
        print(f"[ok] project created: https://osf.io/{guid}/")
    project_url = f"https://osf.io/{guid}/"

    # tags (best-effort)
    _req(
        "POST",
        f"{API}/nodes/{guid}/tags/",
        token=token,
        payload={"data": {"type": "tags", "attributes": {"name": TAGS}}},
    )

    # 3) upload files (two-step: create upload pointer, then PUT bytes)
    uploaded, failures = [], []
    for rel in UPLOAD_FILES:
        p = REPO / rel
        if not p.exists():
            failures.append((rel, "file missing locally"))
            continue
        name = rel.split("/")[-1]
        status, body = _req(
            "POST",
            f"{FILES_API}/resources/{guid}/providers/osfstorage/?kind=file&name={urllib.request.quote(name)}",
            token=token,
        )
        j = _json(body)
        put_url = ((j.get("data") or {}).get("attributes") or (j.get("attributes") or {})).get(
            "upload"
        ) or j.get("upload")
        # some API versions nest differently — try common shapes
        if not put_url and isinstance(j.get("data"), dict):
            put_url = (j["data"].get("attributes") or {}).get("upload")
        if not put_url:
            failures.append((rel, f"pointer failed ({status}): {_err(body)}"))
            continue
        status2, body2 = _req("PUT", put_url, token=token, raw=p.read_bytes())
        if status2 in (200, 201, 204):
            uploaded.append(rel)
            print(f"[ok] uploaded {rel}")
        else:
            failures.append((rel, f"bytes failed ({status2}): {_err(body2)}"))

    # 4) wiki home (best-effort; wiki API shape varies — failure is OK)
    wiki_md = (REPO / UPLOAD_FILES[0]).read_text()
    _st, _b = _req(
        "POST",
        f"{API}/nodes/{guid}/wiki/",
        token=token,
        payload={
            "data": {
                "type": "wikis",
                "attributes": {"name": "Home", "kind": "home", "content": wiki_md[:95_000]},
            }
        },
    )
    print(f"[{'ok' if _st in (200, 201) else 'warn'}] wiki home status {_st}")

    # 5) record
    rec = json.loads(FROZEN_RECORD.read_text())
    rec["osf_project_url"] = project_url
    rec["uploaded_files"] = uploaded
    if failures:
        rec["upload_failures"] = [f"{r}: {m}" for r, m in failures]
    FROZEN_RECORD.write_text(json.dumps(rec, indent=1) + "\n")
    print(f"\nProject: {project_url}")
    print("Next (60 s in the web UI): open the project -> Registrations ->")
    print("New registration -> pick template -> the 4 files are already there -> submit.")
    if failures:
        print(f"NOTE: {len(failures)} upload failure(s):")
        for r, m in failures:
            print(f"  - {r}: {m}")
        return 4
    return 0


if __name__ == "__main__":
    sys.exit(main())
