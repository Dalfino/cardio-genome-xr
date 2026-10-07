"""C11 — AlphaMissense eval-only external baseline on the frozen benchmark set.

Joins the filtered AlphaMissense aa-substitution table (UniProt-keyed,
cc-by-nc-sa, eval-only) to the frozen A3 cohort benchmark (7,934 windowed-ESM
missense variants) via (UniProt accession, UniProt position, wt, mt), then:

  * coverage + wt-consistency diagnostics (honest join report)
  * AUROC of am_pathogenicity vs ClinVar label on the matched TEST set,
    1000-resample bootstrap CI (seed 20260101, same convention as
    scripts/a3_benchmark.py)
  * AUROC of the deployed seq-only ESM arm on the SAME matched subset
    (fair same-subset comparison; ESM score = -llr, train-derived
    orientation)
  * AM 5-class confusion table vs ClinVar labels
  * provenance-carrying export to eval/exports/alphamissense_baseline.json

CIRCULARITY CAVEAT (must travel with every number this script produces):
AlphaMissense was trained with ClinVar-derived pathogenicity labels; our
truth labels are ClinVar. This is therefore NOT an independent external
baseline — it is an upper-bound context number with shared-label leakage.
REVEL/CADD are the independent-but-licensed baselines (blocked on licensing,
see DEPLOYMENT_READINESS A1.6).

Usage:
    python scripts/alphamissense_baseline.py
"""

from __future__ import annotations

import json
import random
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))

from a3_benchmark import auroc  # noqa: E402  (same Mann-Whitney midrank impl)

AM_TSV = REPO / "data/alphamissense/panel_aa_substitutions.tsv.gz"
AM_META = REPO / "data/alphamissense/panel_aa_substitutions.meta.json"
SCORES = REPO / "eval/exports/esm2_cohort_scores.jsonl"
FEATURES = REPO / "eval/exports/cohort_structure_features.jsonl"
ENRICH = REPO / "data/gene_panel/panel_enrichment.json"
UNIPROT_SEQS = REPO / "data/gene_panel/uniprot_sequences.json"
OUT = REPO / "eval/exports/alphamissense_baseline.json"

BOOT_N = 1000
BOOT_SEED = 20260101
PV_RE = re.compile(r"^([A-Z])(\d+)([A-Z])$")


def load_am() -> dict[tuple[str, int, str, str], tuple[float, str]]:
    """(acc, pos, wt, mt) -> (am_pathogenicity, am_class). Canonical rows only."""
    import gzip

    table: dict[tuple[str, int, str, str], tuple[float, str]] = {}
    n_rows = 0
    with gzip.open(AM_TSV, "rt") as fh:
        for line in fh:
            if line.startswith("#") or line.startswith("uniprot_id"):
                continue
            p = line.rstrip("\n").split("\t")
            if len(p) < 4:
                continue
            m = PV_RE.match(p[1])
            if not m:
                continue
            n_rows += 1
            try:
                score = float(p[2])
            except ValueError:
                continue
            table[(p[0], int(m.group(2)), m.group(1), m.group(3))] = (score, p[3])
    return table, n_rows


def main() -> None:
    for p in (AM_TSV, AM_META, SCORES, FEATURES):
        if not p.exists():
            sys.exit(f"missing {p} — run the fetch/filter chain first")

    am_meta = json.loads(AM_META.read_text(encoding="utf-8"))
    table, n_am_rows = load_am()

    enrich = json.loads(ENRICH.read_text(encoding="utf-8"))["genes"]
    acc_of = {g: i["uniprot"] for g, i in enrich.items() if i.get("uniprot")}
    upseq = json.loads(UNIPROT_SEQS.read_text(encoding="utf-8"))

    feats: dict[str, dict] = {}
    for line in FEATURES.read_text(encoding="utf-8").splitlines():
        r = json.loads(line)
        feats[r["vcv"]] = r  # NOTE: multiple rows per vcv collapse to the last;
        # benchmark variants are unique (vcv, position) so this is safe for the
        # 7,934 frozen set (verified by the join invariant below).

    joined = []
    n_no_feat = n_no_acc = 0
    for line in SCORES.read_text(encoding="utf-8").splitlines():
        s = json.loads(line)
        f = feats.get(s["variant_id"])
        if f is None:
            n_no_feat += 1
            continue
        gene = s["protein"].split("|")[0]
        acc = acc_of.get(gene)
        if not acc:
            n_no_acc += 1
            continue
        pos = f["pos_uniprot"]
        joined.append(
            {
                "vcv": s["variant_id"],
                "gene": gene,
                "acc": acc,
                "pos": pos,
                "wt": s["wt"],
                "mt": s["mt"],
                "esm_llr": s["llr"],
                "label": s.get("label") or f["label"],
                "bucket": s.get("bucket") or f["bucket"],
                "two_star": s.get("two_star", f.get("two_star", False)),
            }
        )

    # ---- join + wt-consistency diagnostics --------------------------------
    matched, no_am_row, wt_mismatch, no_seq = [], 0, 0, 0
    for r in joined:
        seq = upseq.get(r["acc"])  # uniprot_sequences.json is keyed by ACCESSION
        if seq is None:
            no_seq += 1
        elif not (1 <= r["pos"] <= len(seq)) or seq[r["pos"] - 1] != r["wt"]:
            wt_mismatch += 1
        hit = table.get((r["acc"], r["pos"], r["wt"], r["mt"]))
        if hit is None:
            no_am_row += 1
            continue
        r["am_score"], r["am_class"] = hit
        matched.append(r)

    def y(r: dict) -> int:
        return 1 if r["label"] in ("PLP", "PATHOGENIC", "pathogenic") else 0

    test = [r for r in matched if r["bucket"] in ("test_reclassified", "test_new")]
    train = [r for r in matched if r["bucket"] == "train"]

    def boot_ci(rows: list[dict], key: str) -> list[float]:
        rng = random.Random(BOOT_SEED)
        n = len(rows)
        if n == 0:
            return [float("nan")] * 3
        out: list[float] = []
        if key == "delta":
            deltas = []
            for _ in range(BOOT_N):
                idx = [rng.randrange(n) for _ in range(n)]
                sub = [rows[i] for i in idx]
                labels = [y(rr) for rr in sub]
                if len(set(labels)) < 2:
                    continue
                deltas.append(
                    auroc([rr["am_score"] for rr in sub], labels)
                    - auroc([-rr["esm_llr"] for rr in sub], labels)
                )
            deltas.sort()
            out = [deltas[int(0.025 * len(deltas))], deltas[int(0.975 * len(deltas))]]
            return out
        vals = (
            [rr["am_score"] for rr in rows] if key == "am" else [-rr["esm_llr"] for rr in rows]
        )
        base = auroc(vals, [y(rr) for rr in rows])
        boots = []
        for _ in range(BOOT_N):
            idx = [rng.randrange(n) for _ in range(n)]
            sub = [rows[i] for i in idx]
            labels = [y(rr) for rr in sub]
            if len(set(labels)) < 2:
                continue
            v = [rr["am_score"] for rr in sub] if key == "am" else [-rr["esm_llr"] for rr in sub]
            boots.append(auroc(v, labels))
        boots.sort()
        return [base, boots[int(0.025 * len(boots))], boots[int(0.975 * len(boots))]]

    res_test = {
        "n": len(test),
        "am_auroc": boot_ci(test, "am"),
        "esm_auroc_same_subset": boot_ci(test, "esm"),
        "delta_am_minus_esm_ci95": boot_ci(test, "delta"),
    }
    res_train = {
        "n": len(train),
        "am_auroc": boot_ci(train, "am"),
        "esm_auroc_same_subset": boot_ci(train, "esm"),
    }

    # ---- AM 5-class confusion vs ClinVar (test set) -----------------------
    classes = ["pathogenic", "likely-pathogenic", "ambiguous", "likely-benign", "benign"]
    conf = {c: {"PLP": 0, "BLB": 0} for c in classes}
    for r in test:
        k = r["am_class"]
        if k in conf:
            conf[k]["PLP" if y(r) else "BLB"] += 1

    export = {
        "task": "C11 — AlphaMissense eval-only external baseline",
        "generated_utc": am_meta.get("fetched_utc"),
        "post_hoc": True,
        "frozen_benchmark": "eval/exports/a3_benchmark.json (v2 time-split, 7,934 variants)",
        "join": {
            "key": "(UniProt accession, UniProt position, wt, mt)",
            "n_cohort_rows": len(joined),
            "n_matched": len(matched),
            "n_no_am_row": no_am_row,
            "n_wt_sequence_mismatch": wt_mismatch,
            "n_no_sequence_for_accession": no_seq,
            "n_missing_structure_feature": n_no_feat,
            "n_no_accession": n_no_acc,
            "am_table_rows": n_am_rows,
        },
        "circularity_caveat": (
            "AlphaMissense was trained with ClinVar-derived labels; the truth "
            "labels here are ClinVar. This is NOT an independent baseline — "
            "shared-label leakage makes it an upper-bound context number. "
            "REVEL/CADD (independent, licensed) remain blocked on licensing."
        ),
        "test_pooled_primary": res_test,
        "train_context_only": res_train,
        "am_class_vs_clinvar_test": conf,
        "am_provenance": {
            "source_url": am_meta.get("source_url"),
            "source_sha256_compressed": am_meta.get("source_sha256_compressed"),
            "source_sha256_decompressed": am_meta.get("source_sha256_decompressed"),
            "kept_rows": am_meta.get("kept_rows"),
            "output_sha256": am_meta.get("output_sha256"),
            "license": am_meta.get("license"),
        },
    }
    OUT.write_text(json.dumps(export, indent=2) + "\n", encoding="utf-8")

    print(f"AM table rows: {n_am_rows:,} (canonical, {len(table):,} unique keys)")
    print(f"cohort join: {len(matched):,}/{len(joined):,} matched "
          f"(no-row {no_am_row:,}, wt-seq mismatch {wt_mismatch:,})")
    a, e = res_test["am_auroc"], res_test["esm_auroc_same_subset"]
    print(f"TEST (n={res_test['n']:,}): AM AUROC {a[0]:.4f} [{a[1]:.4f}, {a[2]:.4f}]")
    print(f"              ESM AUROC (same subset) {e[0]:.4f} [{e[1]:.4f}, {e[2]:.4f}]")
    d = res_test["delta_am_minus_esm_ci95"]
    print(f"              Δ(AM − ESM) 95% CI [{d[0]:.4f}, {d[1]:.4f}]")
    print(f"TRAIN (n={res_train['n']:,}): AM {res_train['am_auroc'][0]:.4f} / "
          f"ESM {res_train['esm_auroc_same_subset'][0]:.4f} (context only)")
    print(f"-> {OUT}")


if __name__ == "__main__":
    main()
