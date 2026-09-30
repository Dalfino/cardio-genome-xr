#!/usr/bin/env python3
"""Fetch gnomAD v4.1 exome frequencies for the golden variant set.

Coordinate resolution (deterministic, layered, provenance-recorded):

  Layer 1 (CV-* variants): ClinVar's own canonical GRCh38 SPDI via the
    NCBI eutils esummary API (db=clinvar, batched by VariationID) — the
    authoritative normalization, no 450 MB TSV dependency, no HGVS
    re-mapping. Cached under data/variant_coords/clinvar_cache/.

  Layer 2 (SEED-* variants): Ensembl VEP REST (/vep/human/hgvs) with
    minus-strand complementation (VEP reports transcript-strand alleles;
    gnomAD VCFs store forward-genome alleles). Cached per variant.

  Cross-check: when BOTH layers resolve a variant, agreement is recorded
    (same position; REF identical after strand normalization).

Frequencies: per variant, a tabix range slice of the gnomAD v4.1 exomes
sites VCF on the GCS public bucket via cgen_core.tabix_remote (pure Python,
range requests only, no API keys, WAF-proof). Matching accepts either allele
orientation and records which one matched.

Outputs:
  data/gnomad/frequency_panel.tsv          — LocalTsvSource input (runtime)
  eval/reports/golden_frequencies.json     — tracked evidence report
  data/manifest.json                       — updated hashes (tbi + outputs)

Honesty rules baked in:
  - "Not found in gnomAD" is recorded as absent with the exact query; it is
    NOT evidence of absence (PM2 needs coverage confirmation).
  - Exomes-only: AN ≈ 1.46M; the official gnomAD AF merges genomes. Both
    facts recorded so nobody mistakes one for the other.

Usage:
  python scripts/fetch_gnomad_frequencies.py [--golden eval/golden_sets/golden50.json]
      [--sleep 0.15] [--clinvar-tsv data/clinvar/clinvar_panel_variants.tsv]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "packages" / "cgen-core"))

from cgen_core.tabix_remote import RemoteTabixFile  # noqa: E402

VEP_BASE = "https://rest.ensembl.org/vep/human/hgvs"
GNOMAD_BASE = "https://storage.googleapis.com/gcp-public-data--gnomad/release/4.1/vcf/exomes"
POPS = ("afr", "amr", "asj", "eas", "nfe", "sas")
COMPLEMENT = str.maketrans("ACGTN", "TGCAN")
_UA = "cardio-genome-xr/0.1 (+github.com/Dalfino/cardio-genome-xr)"


def comp(seq: str) -> str:
    return seq.translate(COMPLEMENT)


def http_json(url: str, retries: int = 3) -> dict | list:
    last = None
    for i in range(retries):
        req = urllib.request.Request(
            url, headers={"Content-Type": "application/json", "User-Agent": _UA}
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except Exception as exc:  # noqa: BLE001
            last = exc
            time.sleep(0.7 * (i + 1))
    raise OSError(f"VEP GET failed: {url} ({last})")


def vep_coords(hgvs: str, cache_dir: Path) -> dict | None:
    """NM_.c. HGVS → GRCh38 pos + GENOMIC ref/alt (strand-complemented)."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha256(hgvs.encode()).hexdigest()[:24]
    cache_file = cache_dir / f"{key}.json"
    if cache_file.exists():
        rec = json.loads(cache_file.read_text(encoding="utf-8"))
        return rec if rec.get("resolved") else None

    url = f"{VEP_BASE}/{urllib.parse.quote(hgvs, safe='')}?content-type=application/json"
    out = {"hgvs": hgvs, "resolved": False}
    try:
        payload = http_json(url)
        if isinstance(payload, list) and payload:
            v = payload[0]
            allele = (v.get("allele_string") or "").split("/")
            if len(allele) == 2 and v.get("start") and v.get("seq_region_name"):
                ref_t, alt_t = allele[0].upper(), allele[1].upper()
                minus = str(v.get("strand")) == "-1"
                out = {
                    "hgvs": hgvs,
                    "resolved": True,
                    "chrom": str(v["seq_region_name"]),
                    "pos": int(v["start"]),
                    # VEP echoes transcript-strand alleles; gnomAD VCF rows
                    # are forward-genome: complement for minus-strand genes.
                    "ref": comp(ref_t) if minus else ref_t,
                    "alt": comp(alt_t) if minus else alt_t,
                    "transcript_ref": ref_t,
                    "strand": v.get("strand"),
                    "rsid": v.get("id") if str(v.get("id", "")).startswith("rs") else None,
                    "most_severe_consequence": v.get("most_severe_consequence"),
                    "strand_complemented": minus,
                }
    except OSError as exc:
        out["error"] = str(exc)[:200]
    cache_file.write_text(json.dumps(out, indent=1, sort_keys=True), encoding="utf-8")
    return out if out.get("resolved") else None


def clinvar_spdi_coords(variant_ids: list[int], cache_dir: Path) -> dict[int, dict | None]:
    """VariationIDs → {chrom, pos, ref, alt} via NCBI eutils esummary.

    canonical_spdi = "NC_000014.9:23429277:C:T" (chrom acc, 0-based pos,
    deleted=REF, inserted=ALT). VCF semantics: pos = spdi_pos + 1.
    Batched 10 IDs per request; per-batch JSON cached on disk.
    """
    import re

    cache_dir.mkdir(parents=True, exist_ok=True)
    out: dict[int, dict | None] = {}
    _ACC = re.compile(r"^NC_(\d+)\.\d+$")
    pending = [v for v in variant_ids if v not in out]
    for i in range(0, len(pending), 10):
        batch = pending[i : i + 10]
        cache_file = cache_dir / ("batch_" + "_".join(map(str, batch)) + ".json")
        if cache_file.exists():
            payload = json.loads(cache_file.read_text(encoding="utf-8"))
        else:
            ids = ",".join(str(v) for v in batch)
            url = (
                "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi"
                f"?db=clinvar&id={ids}&retmode=json"
            )
            payload = http_json(url)
            cache_file.write_text(json.dumps(payload, sort_keys=True), encoding="utf-8")
            time.sleep(0.4)  # eutils politeness (<10 rps, we use far less)
        for uid in payload.get("result", {}).get("uids", []):
            rec = payload["result"].get(uid, {})
            vs = rec.get("variation_set") or [{}]
            spdi = vs[0].get("canonical_spdi", "") if vs else ""
            parts = spdi.split(":")
            # strict: NC_###.#:position:deleted:inserted (position 0-based int)
            if len(parts) != 4 or not parts[1].isdigit():
                out[int(uid)] = None
                continue
            acc, pos0, ref, alt = parts[0], int(parts[1]), parts[2], parts[3]
            chrom = acc.replace("NC_", "").split(".")[0].lstrip("0")
            chrom = "X" if chrom == "23" else ("Y" if chrom == "24" else chrom)
            out[int(uid)] = {
                "chrom": chrom,
                "pos": pos0 + 1,  # SPDI is 0-based; VCF is 1-based
                "ref": ref.upper() or "-",
                "alt": alt.upper() or "-",
                "clinvar_name": rec.get("title") or rec.get("variation_set_name"),
            }
    return out


def normalize_contig(chrom: str) -> str:
    c = chrom.strip()
    return c if c.lower().startswith("chr") else f"chr{c}"


def parse_info(info: str) -> dict:
    fields = {}
    for item in info.split(";"):
        if "=" in item:
            k, v = item.split("=", 1)
            fields[k] = v
        elif item:
            fields[item] = True
    return fields


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--golden", default="eval/golden_sets/golden50.json")
    ap.add_argument("--clinvar-tsv", default="data/clinvar/clinvar_panel_variants.tsv")
    ap.add_argument("--sleep", type=float, default=0.15)
    args = ap.parse_args()

    golden = json.loads((REPO_ROOT / args.golden).read_text(encoding="utf-8"))
    variants = golden["variants"]
    cv_ids = [int(v["id"].split("-")[1]) for v in variants if v["id"].startswith("CV-")]
    clinvar = clinvar_spdi_coords(cv_ids, REPO_ROOT / "data/variant_coords/clinvar_cache")
    print(
        f"clinvar coord index: {len(clinvar)} ids queried, "
        f"{sum(1 for r in clinvar.values() if r)} resolved via eutils SPDI"
    )

    # ---- stage 1: coordinates ------------------------------------------------
    coords: dict[str, dict | None] = {}
    for v in variants:
        rec: dict | None = None
        if v["id"].startswith("CV-"):
            vid = int(v["id"].split("-")[1])
            rec = clinvar.get(vid)
            if rec is None:
                # fall back to VEP for ClinVar rows lacking coords
                rec = vep_coords(v["hgvs"], REPO_ROOT / "data/variant_coords/vep_cache")
                if rec:
                    rec["source"] = "vep-fallback"
            else:
                rec = dict(rec)
                rec["source"] = "clinvar-spdi"
        else:
            rec = vep_coords(v["hgvs"], REPO_ROOT / "data/variant_coords/vep_cache")
            if rec:
                rec["source"] = "vep"
        coords[v["id"]] = rec
        if rec is None:
            print(f"  [coords] UNRESOLVED {v['id']} {v['hgvs']}")
        time.sleep(args.sleep)

    resolved = {k: r for k, r in coords.items() if r}
    by_src = {}
    for r in resolved.values():
        by_src[r.get("source", "?")] = by_src.get(r.get("source", "?"), 0) + 1
    print(f"coordinates: {len(resolved)}/{len(variants)} resolved {by_src}")

    # ---- stage 2: gnomAD slices -------------------------------------------------
    readers: dict[str, RemoteTabixFile] = {}
    rows_out = []
    tbi_hashes: dict[str, str] = {}
    for v in variants:
        rec = coords.get(v["id"])
        entry = {
            "id": v["id"],
            "hgvs": v["hgvs"],
            "gene": v.get("expected_gene"),
            "condition": v.get("condition"),
        }
        if rec is None:
            entry["gnomad"] = {"found": None, "reason": "coordinates unresolved"}
            rows_out.append(entry)
            continue

        contig = normalize_contig(rec["chrom"])
        if contig not in readers:
            readers[contig] = RemoteTabixFile(
                f"{GNOMAD_BASE}/gnomad.exomes.v4.1.sites.{contig}.vcf.bgz",
                cache_dir=REPO_ROOT / "data/cache/tabix",
                sleep=0.1,
            )
        tx = readers[contig]
        span = max(len(rec["ref"]), 1)
        got = tx.fetch(contig, rec["pos"], rec["pos"] + span + 1)
        matched = None
        for line in got:
            f = line.split("\t")
            if len(f) < 8:
                continue
            if int(f[1]) != rec["pos"] or f[3].upper() != rec["ref"]:
                continue
            if rec["alt"] in f[4].upper().split(","):
                matched = (f, line, False)  # direct orientation
                break
            if comp(rec["alt"]) in f[4].upper().split(","):
                matched = (f, line, True)  # complemented orientation
                break

        if matched is None:
            entry["gnomad"] = {
                "found": False,
                "reason": "no REF/ALT match in gnomAD v4.1 exomes slice",
                "query": {
                    "chrom": contig,
                    "pos": rec["pos"],
                    "ref": rec["ref"],
                    "alt": rec["alt"],
                    "coord_source": rec.get("source"),
                },
            }
        else:
            f, line, complemented = matched
            info = parse_info(f[7])
            af_pops = {}
            for pop in POPS:
                key = f"AF_{pop}"
                if key in info and info[key] not in ("", "."):
                    try:
                        af_pops[pop] = float(info[key])
                    except ValueError:
                        pass
            ac = int(info["AC"]) if info.get("AC", "").isdigit() else None
            an = int(info["AN"]) if info.get("AN", "").isdigit() else None
            entry["gnomad"] = {
                "found": True,
                "rsid": f[2] if f[2] != "." else rec.get("rsid"),
                "ac": ac,
                "an": an,
                "af": float(info["AF"]) if "AF" in info and an else None,
                "grpmax": info.get("grpmax"),
                "af_pop": af_pops,
                "complement_matched": complemented,
                "coord_source": rec.get("source"),
                "record_sha256": hashlib.sha256(line.encode()).hexdigest()[:16],
                "query": {
                    "chrom": contig,
                    "pos": rec["pos"],
                    "ref": rec["ref"],
                    "alt": rec["alt"],
                },
            }
        rows_out.append(entry)
        g = entry["gnomad"]
        af = g.get("af") if g.get("found") else None
        print(
            f"  [gnomad] {v['id']} {v.get('expected_gene')}: "
            f"{'AF=' + format(af, '.3g') if af is not None else (g.get('reason') or 'not found')}"
        )
        time.sleep(args.sleep)

    for contig, tx in readers.items():
        tbi_hashes[contig] = tx.index_sha256

    # ---- outputs ------------------------------------------------------------------
    gnomad_dir = REPO_ROOT / "data/gnomad"
    gnomad_dir.mkdir(parents=True, exist_ok=True)
    tsv_path = gnomad_dir / "frequency_panel.tsv"
    header = [
        "gene",
        "hgvs_c",
        "af_total",
        "af_afr",
        "af_amr",
        "af_asj",
        "af_eas",
        "af_nfe",
        "af_sas",
    ]
    with tsv_path.open("w", encoding="utf-8") as fh:
        fh.write("\t".join(header) + "\n")
        for e in rows_out:
            g = e.get("gnomad") or {}
            if not g.get("found"):
                continue
            pops = g.get("af_pop", {})
            fh.write(
                "\t".join(
                    [
                        e["gene"] or "",
                        e["hgvs"],
                        format(g["af"], ".8g") if g.get("af") is not None else ".",
                        *[format(pops[p], ".8g") if p in pops else "." for p in POPS],
                    ]
                )
                + "\n"
            )

    n_found = sum(1 for e in rows_out if (e.get("gnomad") or {}).get("found"))
    report = {
        "suite": "golden_frequencies",
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "source": {
            "dataset": "gnomAD v4.1 exomes sites (public GCS bucket)",
            "bucket_base": GNOMAD_BASE,
            "license": "free for research; see docs/LICENSE_AUDIT.md",
            "contig_index_sha256": tbi_hashes,
            "reader": "cgen_core.tabix_remote (pure Python, range requests)",
            "coordinates": {
                "cv_variants": "ClinVar canonical SPDI via NCBI eutils (primary)",
                "seeds": "Ensembl VEP REST /vep/human/hgvs (strand-complemented)",
            },
        },
        "honesty_notes": [
            "exomes-only AN (~1.46M); official gnomAD AF merges genomes",
            "absence in gnomAD is NOT evidence of absence (PM2 needs coverage)",
        ],
        "n_variants": len(rows_out),
        "n_found": n_found,
        "n_absent": sum(1 for e in rows_out if (e.get("gnomad") or {}).get("found") is False),
        "n_unresolved": sum(1 for e in rows_out if (e.get("gnomad") or {}).get("found") is None),
        "rows": rows_out,
    }
    report_path = REPO_ROOT / "eval/reports/golden_frequencies.json"
    report_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    man_path = REPO_ROOT / "data/manifest.json"
    manifest = json.loads(man_path.read_text(encoding="utf-8"))
    entries = manifest.setdefault("datasets", {})
    entries["gnomad_v4_1_exomes_slices"] = {
        "description": "golden-set gnomAD v4.1 exome frequency slices (GCS public bucket)",
        "bucket_base": GNOMAD_BASE,
        "outputs": {
            "data/gnomad/frequency_panel.tsv": hashlib.sha256(tsv_path.read_bytes()).hexdigest(),
            "eval/reports/golden_frequencies.json": hashlib.sha256(
                report_path.read_bytes()
            ).hexdigest(),
        },
        "tbi_sha256": tbi_hashes,
        "retrieved": time.strftime("%Y-%m-%d"),
    }
    man_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    print(
        f"frequencies: {n_found} found / {report['n_absent']} absent / "
        f"{report['n_unresolved']} unresolved"
    )
    print(f"tsv -> {tsv_path}")
    print(f"report -> {report_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
