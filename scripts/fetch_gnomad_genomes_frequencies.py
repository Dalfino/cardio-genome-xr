#!/usr/bin/env python3
"""Fetch gnomAD v4.1 GENOMES slices and merge with exomes (golden set).

The v1 report (`scripts/fetch_gnomad_frequencies.py`) used exomes-only
(AN ~1.46M) — the official gnomAD AF merges genomes. This companion closes
that gap within free-tier constraints:

  1. Reads the v1 report for the 50 RESOLVED queries (ClinVar SPDI / VEP,
     already cached — no re-resolution).
  2. Re-fetches the exomes slice per variant and verifies the v1
     record_sha256 still matches (bucket-drift check — gnomAD re-releases
     would surface here, and are recorded, never silently absorbed).
  3. Fetches the genomes slice per variant (same tabix range machinery).
  4. Emits combined AF = (AC_ex + AC_gn) / (AN_ex + AN_gn) — the site-level
     AC/AN union, which approximates the official v4.1 joint AF (the two
     callsets have disjoint samples at site level; labeled as approximation,
     never claimed to be the official number).
  5. Rewrites data/gnomad/frequency_panel.tsv with af_total = combined
     (schema v2: extra af_exomes_total / af_genomes_total / an_* provenance
     columns; LocalTsvSource reads by header name and ignores extras).

Outputs:
  eval/reports/golden_frequencies_v2.json  — tracked merged report
  data/gnomad/frequency_panel.tsv          — runtime TSV (v2 schema)
  data/manifest.json                       — new gnomad_v4_1_merged_slices entry

Honesty rules:
  - absent in BOTH callsets stays absent (absence != evidence of absence);
  - combined AF labeled approximation (site-level union, not official joint);
  - bucket drift vs v1 records is recorded, not absorbed.

Usage:
  python scripts/fetch_gnomad_genomes_frequencies.py [--sleep 0.15]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "packages" / "cgen-core"))

from cgen_core.tabix_remote import RemoteTabixFile  # noqa: E402

EXOMES_BASE = "https://storage.googleapis.com/gcp-public-data--gnomad/release/4.1/vcf/exomes"
GENOMES_BASE = "https://storage.googleapis.com/gcp-public-data--gnomad/release/4.1/vcf/genomes"
POPS = ("afr", "amr", "asj", "eas", "nfe", "sas")
COMPLEMENT = str.maketrans("ACGTN", "TGCAN")

V1_REPORT = REPO_ROOT / "eval/reports/golden_frequencies.json"
V2_REPORT = REPO_ROOT / "eval/reports/golden_frequencies_v2.json"
TSV_PATH = REPO_ROOT / "data/gnomad/frequency_panel.tsv"


def comp(seq: str) -> str:
    return seq.translate(COMPLEMENT)


def normalize_contig(chrom: str) -> str:
    # preserve case: gnomAD v4.1 filenames use chrX/chrY/chrM (capital)
    c = str(chrom).strip()
    return c if c.lower().startswith("chr") else f"chr{c}"


def parse_info(info: str) -> dict:
    out: dict[str, str] = {}
    for kv in info.split(";"):
        if "=" in kv:
            k, v = kv.split("=", 1)
            out[k] = v
        elif kv and kv != ".":
            out[kv] = "true"
    return out


def _readers(bases: dict[str, str]) -> dict[tuple[str, str], RemoteTabixFile]:
    return {}


def fetch_record(
    readers: dict[tuple[str, str], RemoteTabixFile],
    bucket: str,
    label: str,
    contig: str,
    pos: int,
    ref: str,
    alt: str,
) -> dict:
    """One slice fetch + strand-agnostic match. Returns a summary dict."""
    key = (bucket, contig)
    if key not in readers:
        readers[key] = RemoteTabixFile(
            f"{bucket}/gnomad.{label}.v4.1.sites.{contig}.vcf.bgz",
            cache_dir=REPO_ROOT / "data/cache/tabix",
            sleep=0.1,
        )
    tx = readers[key]
    span = max(len(ref), 1)
    matched = None
    for line in tx.fetch(contig, pos, pos + span + 1):
        f = line.split("\t")
        if len(f) < 8:
            continue
        if int(f[1]) != pos or f[3].upper() != ref:
            continue
        if alt in f[4].upper().split(","):
            matched = (f, line, False)
            break
        if comp(alt) in f[4].upper().split(","):
            matched = (f, line, True)
            break
    if matched is None:
        return {"found": False}
    f, line, complemented = matched
    info = parse_info(f[7])

    def _int(key: str) -> int | None:
        v = info.get(key, "")
        return int(v) if v.isdigit() else None

    pops: dict[str, dict] = {}
    for pop in POPS:
        ac_p, an_p = _int(f"AC_{pop}"), _int(f"AN_{pop}")
        if ac_p is not None and an_p:
            pops[pop] = {"ac": ac_p, "an": an_p}
    return {
        "found": True,
        "rsid": f[2] if f[2] != "." else None,
        "ac": _int("AC"),
        "an": _int("AN"),
        "af": float(info["AF"]) if info.get("AF", "") not in ("", ".") else None,
        "grpmax": info.get("grpmax"),
        "ac_an_pop": pops,
        "complement_matched": complemented,
        "record_sha256": hashlib.sha256(line.encode()).hexdigest()[:16],
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sleep", type=float, default=0.15)
    args = ap.parse_args()

    v1 = json.loads(V1_REPORT.read_text(encoding="utf-8"))
    rows_in = v1["rows"]
    print(
        f"v1 report: {v1['n_found']} exomes-found / {v1['n_absent']} absent "
        f"/ {v1['n_variants']} total"
    )

    readers: dict[tuple[str, str], RemoteTabixFile] = {}
    rows_out: list[dict] = []
    drift: list[dict] = []
    n_ex_found = n_gn_found = n_both = n_neither = n_gn_only = 0

    for v1row in rows_in:
        g1 = v1row.get("gnomad") or {}
        q = g1.get("query")
        entry = {
            "id": v1row.get("id"),
            "hgvs": v1row.get("hgvs"),
            "gene": v1row.get("gene"),
            "condition": v1row.get("condition"),
            "query": q,
        }
        if not q:
            entry["merged"] = {"found": None, "reason": "coordinates unresolved in v1"}
            rows_out.append(entry)
            continue
        contig = normalize_contig(q["chrom"])
        pos, ref, alt = int(q["pos"]), q["ref"].upper(), q["alt"].upper()

        ex = fetch_record(readers, EXOMES_BASE, "exomes", contig, pos, ref, alt)
        gn = fetch_record(readers, GENOMES_BASE, "genomes", contig, pos, ref, alt)
        time.sleep(args.sleep)

        # integrity cross-check vs the frozen v1 evidence
        if ex["found"] and g1.get("found") and ex["record_sha256"] != g1.get("record_sha256"):
            drift.append(
                {
                    "id": v1row.get("id"),
                    "v1": g1.get("record_sha256"),
                    "now": ex["record_sha256"],
                }
            )

        ex_ok, gn_ok = ex["found"], gn["found"]
        if ex_ok:
            n_ex_found += 1
        if gn_ok:
            n_gn_found += 1
        if ex_ok and gn_ok:
            n_both += 1
        elif not ex_ok and not gn_ok:
            n_neither += 1
        elif gn_ok and not ex_ok:
            n_gn_only += 1

        if not (ex_ok or gn_ok):
            entry["merged"] = {"found": False, "reason": "absent in both exomes and genomes"}
        else:
            ac = (ex.get("ac") or 0) + (gn.get("ac") or 0)
            an = (ex.get("an") or 0) + (gn.get("an") or 0)
            af = (ac / an) if an else None
            pops_c: dict[str, float] = {}
            for pop in POPS:
                pe = (ex.get("ac_an_pop") or {}).get(pop, {"ac": 0, "an": 0})
                pg = (gn.get("ac_an_pop") or {}).get(pop, {"ac": 0, "an": 0})
                an_p = pe.get("an", 0) + pg.get("an", 0)
                if an_p:
                    pops_c[pop] = (pe.get("ac", 0) + pg.get("ac", 0)) / an_p
            entry["merged"] = {
                "found": True,
                "ac": ac,
                "an": an,
                "af": af,
                "af_pop": pops_c,
                "af_exomes": ex.get("af"),
                "af_genomes": gn.get("af"),
                "an_exomes": ex.get("an"),
                "an_genomes": gn.get("an"),
                "exomes_found": ex_ok,
                "genomes_found": gn_ok,
            }
        entry["exomes"] = ex
        entry["genomes"] = gn
        rows_out.append(entry)
        m = entry["merged"]
        af_s = format(m["af"], ".3g") if m.get("found") and m.get("af") is not None else "absent"
        print(f"  [merged] {v1row.get('id')} {v1row.get('gene')}: AF={af_s}")

    # ---- runtime TSV (schema v2) --------------------------------------------------
    TSV_PATH.parent.mkdir(parents=True, exist_ok=True)
    header = [
        "gene",
        "hgvs_c",
        "af_total",
        *[f"af_{p}" for p in POPS],
        "af_exomes_total",
        "af_genomes_total",
        "an_exomes",
        "an_genomes",
        "an_combined",
    ]
    with TSV_PATH.open("w", encoding="utf-8") as fh:
        fh.write("\t".join(header) + "\n")
        for e in rows_out:
            m = e.get("merged") or {}
            if not m.get("found"):
                continue
            pops = m.get("af_pop", {})
            fh.write(
                "\t".join(
                    [
                        e["gene"] or "",
                        e["hgvs"],
                        format(m["af"], ".8g") if m.get("af") is not None else ".",
                        *[format(pops[p], ".8g") if p in pops else "." for p in POPS],
                        format(m["af_exomes"], ".8g") if m.get("af_exomes") is not None else ".",
                        format(m["af_genomes"], ".8g") if m.get("af_genomes") is not None else ".",
                        str(m.get("an_exomes") or "."),
                        str(m.get("an_genomes") or "."),
                        str(m.get("an") or "."),
                    ]
                )
                + "\n"
            )

    label_of = {EXOMES_BASE: "exomes", GENOMES_BASE: "genomes"}
    tbi_hashes = {
        f"{label_of[bucket]}:{contig}": tx.index_sha256 for (bucket, contig), tx in readers.items()
    }

    report = {
        "suite": "golden_frequencies_v2_merged",
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "source": {
            "datasets": [
                "gnomAD v4.1 exomes sites (public GCS bucket)",
                "gnomAD v4.1 genomes sites (public GCS bucket)",
            ],
            "merged_rule": "site-level AC/AN union per variant (approximates official joint AF)",
            "license": "free for research; see docs/LICENSE_AUDIT.md",
            "reader": "cgen_core.tabix_remote (pure Python, range requests)",
            "contig_index_sha256": tbi_hashes,
            "v1_report_crosscheck": "exomes record_sha256 vs frozen v1 — drift rows below",
        },
        "honesty_notes": [
            "combined AF = (AC_ex+AC_gn)/(AN_ex+AN_gn) — site-level union, "
            "approximation of the official gnomAD v4.1 joint AF, never the official number",
            "absence in BOTH callsets is NOT evidence of absence (PM2 needs coverage)",
            "per-population combined AF uses the same AC/AN union per subpopulation",
        ],
        "n_variants": len(rows_out),
        "n_found": sum(1 for e in rows_out if (e.get("merged") or {}).get("found")),
        "n_absent": sum(1 for e in rows_out if (e.get("merged") or {}).get("found") is False),
        "n_unresolved": sum(1 for e in rows_out if (e.get("merged") or {}).get("found") is None),
        "n_exomes_found": n_ex_found,
        "n_genomes_found": n_gn_found,
        "n_found_in_both": n_both,
        "n_genomes_only": n_gn_only,
        "n_found_in_neither": n_neither,
        "bucket_drift_vs_v1": drift,
        "rows": rows_out,
    }
    V2_REPORT.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    man_path = REPO_ROOT / "data/manifest.json"
    manifest = json.loads(man_path.read_text(encoding="utf-8"))
    entries = manifest.setdefault("datasets", {})
    entries["gnomad_v4_1_merged_slices"] = {
        "description": "golden-set merged exomes+genomes frequency slices (v2, serving source)",
        "buckets": {"exomes": EXOMES_BASE, "genomes": GENOMES_BASE},
        "outputs": {
            "data/gnomad/frequency_panel.tsv": hashlib.sha256(TSV_PATH.read_bytes()).hexdigest(),
            "eval/reports/golden_frequencies_v2.json": hashlib.sha256(
                V2_REPORT.read_bytes()
            ).hexdigest(),
        },
        "retrieved": time.strftime("%Y-%m-%d"),
    }
    man_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    print(
        f"merged: {report['n_found']} found ({n_both} both + {n_gn_only} genomes-only) / "
        f"{report['n_absent']} absent in both"
    )
    if drift:
        print(f"WARNING: {len(drift)} exomes record(s) drifted vs frozen v1 — recorded in report")
    print(f"tsv (v2 schema) -> {TSV_PATH}")
    print(f"report -> {V2_REPORT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
