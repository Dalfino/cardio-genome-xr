#!/usr/bin/env bash
# Local filter of the AlphaMissense aa-substitutions snapshot (UniProt-keyed
# format: uniprot_id, protein_variant, am_pathogenicity, am_class) to the
# panel's UniProt accessions (C11). zcat + GNU grep -F (Aho-Corasick) for
# speed; exact-match post-filter in python drops isoform rows (ACC-2 etc.).
set -euo pipefail
cd "$(dirname "$0")/.."

SRC="data/cache/alphamissense/AlphaMissense_aa_substitutions.tsv.gz"
OUT="data/alphamissense/panel_aa_substitutions.tsv.gz"
META="data/alphamissense/panel_aa_substitutions.meta.json"
ACCS="data/cache/alphamissense/uniprot_accs.txt"

mkdir -p data/alphamissense data/cache/alphamissense

# 1. panel UniProt accessions (audited primary accessions)
python - <<'PY'
import json
from pathlib import Path
d = json.loads(Path("data/gene_panel/panel_enrichment.json").read_text())
accs = sorted({i["uniprot"] for i in d["genes"].values() if i.get("uniprot")})
Path("data/cache/alphamissense/uniprot_accs.txt").write_text("\n".join(accs) + "\n")
print(f"uniprot accessions: {len(accs)}")
PY

echo "pass 0: header block (3 comment lines + column header) ..."
set +o pipefail   # head closes the pipe early -> zcat SIGPIPEs by design
HDR=$(zcat "$SRC" | head -4)
set -o pipefail

echo "pass 1: source hash + kept rows (substring prefilter) ..."
zcat "$SRC" | tee >(sha256sum | cut -d' ' -f1 > /tmp/am_decomp.sha) \
                | grep -F -f "$ACCS" > /tmp/am_kept.tsv || true
DECOMP_SHA=$(cat /tmp/am_decomp.sha)
KEPT=$(wc -l < /tmp/am_kept.tsv)
echo "prefiltered rows: $KEPT"

echo "pass 2: total source rows ..."
TOTAL=$(zcat "$SRC" | wc -l)

echo "pass 3: write filtered gzip (header block + rows) ..."
{ echo "$HDR"; cat /tmp/am_kept.tsv; } | gzip -9 > "$OUT"

python - "$TOTAL" "$KEPT" "$DECOMP_SHA" <<'PY'
import datetime as dt, gzip, hashlib, json, sys
from collections import Counter
from pathlib import Path

total, prefiltered, decomp_sha = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3]
src = Path("data/cache/alphamissense/AlphaMissense_aa_substitutions.tsv.gz")
out = Path("data/alphamissense/panel_aa_substitutions.tsv.gz")

d = json.loads(Path("data/gene_panel/panel_enrichment.json").read_text())
acc2gene = {i["uniprot"]: g for g, i in d["genes"].items() if i.get("uniprot")}
accs = set(acc2gene)

by_gene = Counter(); exact = 0; isoform_dropped = 0
header = None
kept_rows = 0
with gzip.open(out, "rt") as fh:
    for line in fh:
        if line.startswith("#"):
            continue
        if header is None:
            header = line.rstrip("\n").split("\t")
            continue
        p = line.rstrip("\n").split("\t")
        acc = p[0] if p else ""
        if acc in accs:
            exact += 1
            by_gene[acc2gene[acc]] += 1
            kept_rows += 1
        else:
            isoform_dropped += 1

meta = {
    "source_url": "https://storage.googleapis.com/dm_alphamissense/AlphaMissense_aa_substitutions.tsv.gz",
    "format": "uniprot_id, protein_variant, am_pathogenicity, am_class",
    "fetched_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
    "source_sha256_compressed": hashlib.sha256(src.read_bytes()).hexdigest(),
    "source_bytes_compressed": src.stat().st_size,
    "source_sha256_decompressed": decomp_sha,
    "source_rows_scanned": total,
    "prefiltered_rows": prefiltered,
    "kept_rows": kept_rows,
    "isoform_or_substring_rows_dropped": isoform_dropped,
    "kept_accessions": len(by_gene),
    "panel_accessions_expected": len(accs),
    "kept_by_gene": dict(by_gene.most_common()),
    "output_sha256": hashlib.sha256(out.read_bytes()).hexdigest(),
    "license": "cc-by-nc-sa 4.0 — eval-only use in this repo",
    "usage_note": "external baseline (C11) comparison only; not a serving feature",
}
Path("data/alphamissense/panel_aa_substitutions.meta.json").write_text(
    json.dumps(meta, indent=2) + "\n")
print(f"canonical rows kept: {kept_rows} for {len(by_gene)}/{len(accs)} accessions")
print(f"isoform/substring rows dropped: {isoform_dropped}")
print(f"output sha256: {meta['output_sha256'][:16]}")
PY
rm -f /tmp/am_kept.tsv /tmp/am_decomp.sha
echo "DONE -> $OUT"
