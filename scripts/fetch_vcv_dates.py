#!/usr/bin/env python3
"""VCV-level date acquisition + refined time-split (Paper A blocker, A3 gate).

The ClinVar VCV monthly XML release carries per-variation registration dates
as VariationArchive attributes (DateCreated, DateLastUpdated,
MostRecentSubmission) — the first-submission truth the coarse
LastEvaluated-year split lacked. One deterministic, hash-pinnable file
replaces per-VCV API scraping (rate-limited, non-reproducible).

Pinned source: ClinVarVCVRelease_2026-09.xml.gz (completed month; the
rotating 00-latest alias is deliberately avoided). Official NCBI .md5 is
verified on every download.

Usage:
  python scripts/fetch_vcv_dates.py download   # resumable 5.8GB fetch + md5
  python scripts/fetch_vcv_dates.py parse      # stream-extract panel VCV dates
  python scripts/fetch_vcv_dates.py split      # refined split + migration report
  python scripts/fetch_vcv_dates.py clean      # drop the 5.8GB gz post-parse
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import subprocess
import sys
from datetime import date
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "scripts"))
sys.path.insert(0, str(REPO_ROOT / "packages" / "cgen-core"))

from cgen_core.time_split import (  # noqa: E402
    DEFAULT_CUTOFF,
    build_split,
    build_split_v2,
    parse_archive_tag,
    vid_date_fields,
)
from restore_manifest_data import (  # noqa: E402
    VCV_XML_MD5,
    VCV_XML_REL,
    VCV_XML_URL,
    fetch_resumable,
)

URL, MD5 = VCV_XML_URL, VCV_XML_MD5
GZ = Path(VCV_XML_REL)
DATES_TSV = Path("data/clinvar/vcv_dates.tsv")
PANEL_TSV = Path("data/clinvar/clinvar_panel_variants.tsv")
SPLIT_JSON = Path("eval/reports/time_split_refined.json")

FIELDS = [
    "variation_id",
    "accession",
    "version",
    "record_type",
    "n_submissions",
    "date_created",
    "date_last_updated",
    "most_recent_submission",
]


def md5_of(path: Path, chunk: int = 1 << 20) -> str:
    h = hashlib.md5()  # noqa: S324 — integrity vs the official NCBI checksum
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(chunk), b""):
            h.update(block)
    return h.hexdigest()


def cmd_download() -> int:
    dest = REPO_ROOT / GZ
    print(f"resumable download: {URL}")
    status, sha_ok = fetch_resumable(URL, dest)
    got_md5 = md5_of(dest)
    sha256 = hashlib.sha256(dest.read_bytes()).hexdigest()
    if got_md5 != MD5:
        print(f"MD5 MISMATCH: got {got_md5}, official {MD5} — do not use this file")
        return 1
    print(f"official NCBI md5 VERIFIED ({MD5})")
    print(f"sha256 (for data/manifest.json): {sha256}")
    print(f"status={status} pinned-sha-match={sha_ok}")
    return 0


def panel_vids() -> set[str]:
    with (REPO_ROOT / PANEL_TSV).open(encoding="utf-8") as fh:
        return {
            str(r.get("VariationID", "")).strip()
            for r in csv.DictReader(fh, delimiter="\t")
            if r.get("VariationID", "").strip()
        }


def cmd_parse() -> int:
    """gzip -dc | grep prefilter -> quote-aware tag parse -> panel-filter TSV.

    The 5.8GB gz decompresses to tens of GB; we never materialize it. grep
    forwards only VariationArchive opening-tag lines; the regex layer
    (cgen_core.time_split.parse_archive_tag) is quote-aware because
    VariationName legally contains '>' (fixture-tested).
    """
    gz = REPO_ROOT / GZ
    if not gz.exists():
        print(f"missing {gz} — run `download` first", file=sys.stderr)
        return 1
    want = panel_vids()
    out = REPO_ROOT / DATES_TSV
    out.parent.mkdir(parents=True, exist_ok=True)
    n_total = n_kept = 0
    with out.open("w", encoding="utf-8", newline="") as sink:
        w = csv.DictWriter(sink, fieldnames=FIELDS, delimiter="\t")
        w.writeheader()
        # grep -F: byte-exact prefix filter, no regex cost on the hot path
        gzcat = subprocess.Popen(["gzip", "-dc", str(gz)], stdout=subprocess.PIPE)
        assert gzcat.stdout is not None
        prefilter = subprocess.Popen(
            ["grep", "-F", "<VariationArchive "],
            stdin=gzcat.stdout,
            stdout=subprocess.PIPE,
        )
        assert prefilter.stdout is not None
        gzcat.stdout.close()
        for raw in prefilter.stdout:  # type: ignore[union-attr]
            line = raw.decode("utf-8", "replace")
            n_total += 1
            attrs = parse_archive_tag(line)
            if not attrs:
                continue
            fields = vid_date_fields(attrs)
            if fields["variation_id"] in want:
                w.writerow(fields)
                n_kept += 1
        prefilter.stdout.close()  # type: ignore[union-attr]
        rc_gz = gzcat.wait()
        rc_grep = prefilter.wait()
    if rc_gz != 0 or rc_grep not in (0, 1):
        print(f"pipeline failed: gzip rc={rc_gz}, grep rc={rc_grep}", file=sys.stderr)
        return 1
    print(f"scanned {n_total} VariationArchive tags; kept {n_kept} panel VCVs -> {DATES_TSV}")
    print(f"panel VCV set size: {len(want)} (unmatched are merged/deleted upstream -> unresolved)")
    return 0


def cmd_split(cutoff: date) -> int:
    """Join panel TSV + VCV dates -> refined split + coarse migration report."""
    with (REPO_ROOT / DATES_TSV).open(encoding="utf-8") as fh:
        dates_by_vid = {r["variation_id"]: r for r in csv.DictReader(fh, delimiter="\t")}
    with (REPO_ROOT / PANEL_TSV).open(encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh, delimiter="\t"))
    # v1 (record-touch rule, row-level) — sensitivity bound, kept honest
    res_v1 = build_split(rows, dates_by_vid, cutoff)
    # v2 (label-date rule, variant-level) — PRIMARY (see PAPER_A.md)
    res_v2 = build_split_v2(rows, dates_by_vid, cutoff)

    payload = {
        "primary_rule": (
            "v2 variant-level: max(RCV LastEvaluated) <= cutoff -> train; "
            "> cutoff -> test, stratified by VCV DateCreated into "
            "test_new (unknown to ClinVar at cutoff) vs test_reclassified"
        ),
        "primary_rationale": (
            "the label we train on must provably predate the cutoff; record-level "
            "metadata churn (new submission, metadata) does not change the label — "
            "verified by spot-check (MYH7 E403K: label 2016, record touched 2026)"
        ),
        "sensitivity_rule": (
            "v1 strict: VCV DateLastUpdated <= cutoff -> train (any record touch "
            "post-cutoff exiles the row) — upper bound of strictness"
        ),
        "cutoff": res_v2.cutoff,
        "source": {
            "url": URL,
            "md5_official": MD5,
            "panel_tsv": str(PANEL_TSV),
            "dates_tsv": str(DATES_TSV),
        },
        "primary_v2": res_v2.to_json(),
        "sensitivity_v1_row_level": res_v1.to_json(),
    }
    out = REPO_ROOT / SPLIT_JSON
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    v2 = payload["primary_v2"]
    print(f"PRIMARY v2 variants {v2['n_variants']} | buckets {v2['buckets']}")
    print(f"  two-star {v2['two_star']} | coarse-agreement {v2['coarse_agreement']}")
    v1 = payload["sensitivity_v1_row_level"]
    print(f"SENSITIVITY v1 rows {v1['n_rows']} | refined {v1['refined']} | coarse {v1['coarse']}")
    print(f"written: {out}")
    return 0


def cmd_clean() -> int:
    gz = REPO_ROOT / GZ
    if not gz.exists():
        print("nothing to clean")
        return 0
    gz.unlink()
    (gz.with_suffix(gz.suffix + ".resume.json")).unlink(missing_ok=True)
    print(f"removed {gz} (dates TSV + manifest pin retain reproducibility)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("download", help="resumable fetch + official md5 verify")
    sub.add_parser("parse", help="stream-extract panel VCV dates -> TSV")
    sp = sub.add_parser("split", help="refined split + migration report")
    sp.add_argument(
        "--cutoff", default=DEFAULT_CUTOFF.isoformat(), help="ISO date, default 2023-12-31"
    )
    sub.add_parser("clean", help="delete the 5.8GB gz after parse")
    args = ap.parse_args()
    if args.cmd == "download":
        return cmd_download()
    if args.cmd == "parse":
        return cmd_parse()
    if args.cmd == "split":
        y, m, d = (int(x) for x in args.cutoff.split("-"))
        return cmd_split(date(y, m, d))
    return cmd_clean()


if __name__ == "__main__":
    raise SystemExit(main())
