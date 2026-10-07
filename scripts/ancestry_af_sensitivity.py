"""C10 (ancestry half) — AF-availability ancestry sensitivity of the
frequency-evidence codes, on a deterministic sample of the frozen benchmark.

PROXY DESIGN (must travel with every number): true ancestry-stratified
performance requires ancestry-labeled cohorts, which public data does not
have. What IS computable honestly: for a stratified sample of the frozen
benchmark variants, fetch gnomAD v4.1 exomes per-subpopulation AFs (nfe,
amr, afr, eas, sas, mid, asj, remaining) and measure how often the
AF-threshold ACMG codes (BA1/BS1/PM2_supporting) would FLIP if classification
used a subpopulation AF instead of the global (ancestry-mixed) AF — i.e.,
how ancestry-sensitive the frequency evidence itself is.

Serving semantics matched to services/acmg-aggregator/acmg_aggregator/rules.py:
  BA1  AF > 0.05 (stand-alone benign)
  BS1  AF > 1e-3 (dominant inheritance threshold)
  PM2  rare/absent globally (AF < 1e-3) is the PM2_supporting regime

Outputs eval/exports/ancestry_af_sensitivity.json (post-hoc, labeled).

Usage:
    python scripts/ancestry_af_sensitivity.py [--n 300] [--sleep 0.1]
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))
sys.path.insert(0, str(REPO / "packages" / "cgen-core"))

from cgen_core.tabix_remote import RemoteTabixFile  # noqa: E402
from fetch_gnomad_frequencies import (  # noqa: E402
    GNOMAD_BASE,
    POPS,
    clinvar_spdi_coords,
    comp,
    normalize_contig,
    parse_info,
)

SCORES = REPO / "eval/exports/esm2_cohort_scores.jsonl"
OUT = REPO / "eval/exports/ancestry_af_sensitivity.json"
SEED = 20260101
BA1_AF = 0.05
BS1_AF = 1e-3
PM2_RARE = 1e-3


def load_sample(n: int) -> list[dict]:
    rows = [json.loads(x) for x in SCORES.read_text(encoding="utf-8").splitlines()]
    by_bucket: dict[str, list[dict]] = {}
    for r in rows:
        by_bucket.setdefault(r.get("bucket") or "?", []).append(r)
    rng = random.Random(SEED)
    sample: list[dict] = []
    total = len(rows)
    for bucket in sorted(by_bucket):
        pool = sorted(by_bucket[bucket], key=lambda r: r["vcv"])
        k = max(1, round(n * len(pool) / total))
        sample.extend(rng.sample(pool, min(k, len(pool))))
    return sample


def fetch_gnomad(rec: dict, readers: dict[str, RemoteTabixFile]) -> dict | None:
    contig = normalize_contig(rec["chrom"])
    if contig not in readers:
        readers[contig] = RemoteTabixFile(
            f"{GNOMAD_BASE}/gnomad.exomes.v4.1.sites.{contig}.vcf.bgz",
            cache_dir=REPO / "data/cache/tabix",
            sleep=0.1,
        )
    tx = readers[contig]
    span = max(len(rec["ref"]), 1)
    got = tx.fetch(contig, rec["pos"], rec["pos"] + span + 1)
    for line in got:
        f = line.split("\t")
        if len(f) < 8:
            continue
        if int(f[1]) != rec["pos"] or f[3].upper() != rec["ref"]:
            continue
        alts = f[4].upper().split(",")
        if rec["alt"] not in alts and comp(rec["alt"]) not in alts:
            continue
        info = parse_info(f[7])
        af_pops = {}
        for pop in POPS:
            v = info.get(f"AF_{pop}")
            try:
                if v not in (None, "", "."):
                    af_pops[pop] = float(v)
            except ValueError:
                pass
        try:
            af = float(info["AF"]) if info.get("AF") not in (None, "", ".") else None
        except ValueError:
            af = None
        return {"af": af, "af_pop": af_pops, "an": info.get("AN")}
    return None


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=300)
    ap.add_argument("--sleep", type=float, default=0.1)
    args = ap.parse_args()

    sample = load_sample(args.n)
    by_bucket: dict[str, int] = {}
    for r in sample:
        by_bucket[r["bucket"]] = by_bucket.get(r["bucket"], 0) + 1
    print(f"sample: {len(sample)} variants {by_bucket} (seed {SEED})")

    vids = [int(r["vcv"].lstrip("VCV0")) for r in sample]
    coords = clinvar_spdi_coords(
        vids, REPO / "data/variant_coords/clinvar_cache"
    )
    n_res = sum(1 for v in vids if coords.get(v))
    print(f"coords resolved: {n_res}/{len(vids)} (NCBI eutils SPDI, cached)")

    # checkpoint/resume: the sandbox kills long runs; each contig index
    # download is expensive the first time and cached under data/cache/tabix
    ckpt = REPO / "data/cache/ancestry_checkpoint.json"
    done: dict[str, dict] = {}
    if ckpt.exists():
        done = {e["vcv"]: e for e in json.loads(ckpt.read_text(encoding="utf-8"))}
        print(f"resuming: {len(done)} variants already queried")

    readers: dict[str, RemoteTabixFile] = {}
    results = []
    n_found = 0
    t0 = time.monotonic()
    for i, r in enumerate(sample):
        if r["vcv"] in done:
            e = done[r["vcv"]]
            results.append(e)
            if e["status"] == "found":
                n_found += 1
            continue
        vid = int(r["vcv"].lstrip("VCV0"))
        rec = coords.get(vid)
        entry = {
            "vcv": r["vcv"],
            "gene": r["protein"].split("|")[0],
            "label": r["label"],
            "bucket": r["bucket"],
            "two_star": r.get("two_star", False),
        }
        if rec is None:
            entry["status"] = "coords_unresolved"
            results.append(entry)
            continue
        g = fetch_gnomad(rec, readers)
        if g is None:
            entry["status"] = "gnomad_absent"
            results.append(entry)
        else:
            n_found += 1
            entry["status"] = "found"
            entry["af_global"] = g["af"]
            entry["af_pop"] = g["af_pop"]
        results.append(entry)
        done[r["vcv"]] = entry
        if (i + 1) % 10 == 0:
            el = time.monotonic() - t0
            print(f"  {i + 1}/{len(sample)} queried ({el:.0f}s, {n_found} found)", flush=True)
            ckpt.parent.mkdir(parents=True, exist_ok=True)
            ckpt.write_text(json.dumps(list(done.values()), indent=1), encoding="utf-8")
        time.sleep(args.sleep)
    ckpt.parent.mkdir(parents=True, exist_ok=True)
    ckpt.write_text(json.dumps(list(done.values()), indent=1), encoding="utf-8")

    # ---- sensitivity arithmetic -------------------------------------------
    flips_ba1, flips_bs1, flips_pm2 = [], [], []
    coverage: dict[str, int] = {}
    for e in results:
        if e["status"] != "found":
            continue
        pops = e.get("af_pop") or {}
        for p in POPS:
            if p in pops:
                coverage[p] = coverage.get(p, 0) + 1
        g_af = e.get("af_global")
        if g_af is None:
            continue
        mx = max(pops.values()) if pops else None
        arg = max(pops, key=pops.get) if pops else None
        e["max_subpop_af"] = mx
        e["max_subpop"] = arg
        if mx is not None:
            if g_af <= BA1_AF < mx:
                flips_ba1.append(e["vcv"])
                e["ba1_flip"] = True
            if g_af <= BS1_AF < mx:
                flips_bs1.append(e["vcv"])
                e["bs1_flip"] = True
            if g_af < PM2_RARE and any(v >= PM2_RARE for v in pops.values()):
                flips_pm2.append(e["vcv"])
                e["pm2_flip"] = True

    n_af = sum(1 for e in results if e["status"] == "found" and e.get("af_global") is not None)
    export = {
        "task": "C10 ancestry half — AF-availability ancestry sensitivity (proxy)",
        "post_hoc": True,
        "design": (
            "True ancestry-stratified AUROC needs ancestry-labeled cohorts "
            "(external). This measures the next-best honest thing: how often "
            "the AF-threshold ACMG codes (BA1/BS1/PM2_supporting) would flip "
            "if a subpopulation AF were used instead of the global AF."
        ),
        "sample": {
            "seed": SEED,
            "n_drawn": len(sample),
            "by_bucket": by_bucket,
            "source": "eval/exports/esm2_cohort_scores.jsonl (frozen benchmark)",
        },
        "thresholds": {"BA1_AF": BA1_AF, "BS1_AF_dom": BS1_AF, "PM2_rare": PM2_RARE},
        "coverage": {
            "coords_resolved": n_res,
            "gnomad_found": n_found,
            "with_global_af": n_af,
            "subpop_af_available": coverage,
        },
        "flips": {
            "BA1_global_to_subpop": len(flips_ba1),
            "BS1_global_to_subpop": len(flips_bs1),
            "PM2_rare_globally_common_in_a_subpop": len(flips_pm2),
            "ba1_vcvs": flips_ba1,
            "bs1_vcvs": flips_bs1,
            "pm2_vcvs": flips_pm2[:50],
        },
        "variants": results,
        "caveats": [
            "AF-availability proxy — NOT ancestry-stratified discrimination.",
            "Exomes-only (AN approx 1.46M); official gnomAD AF merges genomes.",
            "gnomAD research-only licensing: no clinical use (deployment blocker A4.1).",
            "Subpopulation AFs are gnomAD continental labels, not individual ancestry.",
            "Post-hoc, labeled; the frozen benchmark and its verdict are untouched.",
        ],
        "source": {
            "bucket_base": GNOMAD_BASE,
            "pops": POPS,
        },
    }
    OUT.write_text(json.dumps(export, indent=2) + "\n", encoding="utf-8")
    print(f"found {n_found}/{len(sample)} in gnomAD; with AF {n_af}")
    print(f"BA1 flips: {len(flips_ba1)} | BS1 flips: {len(flips_bs1)} | "
          f"PM2 flips: {len(flips_pm2)}")
    print(f"subpop AF coverage: {coverage}")
    print(f"-> {OUT}")


if __name__ == "__main__":
    main()
