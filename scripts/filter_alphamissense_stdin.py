"""Filter AlphaMissense aa-substitutions (stdin -> filtered gzip) for the panel.

Designed to run in a shell pipeline so the ~14 GB decompressed source never
lands on disk and decompression happens in C (gzip -dc), not Python:

    curl -s URL | gzip -dc | python scripts/filter_alphamissense_stdin.py

Reads the DECOMPRESSED TSV on stdin, keeps rows whose ENS_transcript
(version-stripped) is a panel MANE Select transcript, writes them to
data/alphamissense/panel_aa_substitutions.tsv.gz plus a provenance meta
JSON. Hashes the decompressed stream as it passes through (source identity).

License: cc-by-nc-sa 4.0 — eval-only use in this repo (C11 external baseline).
"""

from __future__ import annotations

import datetime as dt
import gzip
import hashlib
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
OUT_TSV = REPO_ROOT / "data/alphamissense/panel_aa_substitutions.tsv.gz"
OUT_META = REPO_ROOT / "data/alphamissense/panel_aa_substitutions.meta.json"
SOURCE_URL = "https://storage.googleapis.com/dm_alphamissense/AlphaMissense_aa_substitutions.tsv.gz"
CHUNK = 1 << 22  # 4 MiB
PROGRESS_EVERY = 5_000_000


def panel_ensts() -> dict[str, str]:
    data = json.loads(
        (REPO_ROOT / "data/gene_panel/panel_enrichment.json").read_text(encoding="utf-8")
    )
    return {
        gene: info["mane_ensembl_transcript"].split(".")[0]
        for gene, info in data["genes"].items()
        if info.get("mane_ensembl_transcript")
    }


def main() -> int:  # noqa: PLR0915
    enst_by_gene = panel_ensts()
    enst_set = set(enst_by_gene.values())
    enst_to_gene = {v: k for k, v in enst_by_gene.items()}
    print(f"panel MANE transcripts: {len(enst_set)}", flush=True)

    sha = hashlib.sha256()
    raw_bytes = 0
    total_rows = 0
    kept_rows = 0
    kept_by_gene: dict[str, int] = {}
    kept_transcripts: dict[str, int] = {}
    header_seen = False
    col: dict[str, int] = {}

    def process(line: bytes) -> None:
        nonlocal header_seen, kept_rows, total_rows
        total_rows += 1
        if not header_seen:
            text = line.decode("utf-8", "replace").lstrip("#").rstrip("\r")
            col.update({n: i for i, n in enumerate(text.split("\t"))})
            out.write(b"#" + line.lstrip(b"#") + b"\n")
            header_seen = True
            return
        parts = line.split(b"\t")
        ti = col.get("ENS_transcript", -1)
        if ti < 0 or ti >= len(parts):
            return
        enst = parts[ti].decode("ascii", "replace").split(".")[0]
        if enst in enst_set:
            out.write(line + b"\n")
            kept_rows += 1
            gene = enst_to_gene[enst]
            kept_by_gene[gene] = kept_by_gene.get(gene, 0) + 1
            kept_transcripts[enst] = kept_transcripts.get(enst, 0) + 1
        if total_rows % PROGRESS_EVERY == 0:
            print(
                f"  scanned {total_rows:,} rows, kept {kept_rows:,} "
                f"({raw_bytes / 1e9:.2f} GB decompressed)",
                flush=True,
            )

    OUT_TSV.parent.mkdir(parents=True, exist_ok=True)
    pending = b""
    with gzip.open(OUT_TSV, "wb") as out, sys.stdin.buffer as fh:
        while True:
            chunk = fh.read(CHUNK)
            if not chunk:
                break
            sha.update(chunk)
            raw_bytes += len(chunk)
            lines = (pending + chunk).split(b"\n")
            pending = lines.pop()  # partial line carries to the next chunk
            for line in lines:
                process(line)
        if pending:
            process(pending)

    out_sha = hashlib.sha256(OUT_TSV.read_bytes()).hexdigest()
    meta = {
        "source_url": SOURCE_URL,
        "fetched_utc": dt.datetime.now(dt.UTC).isoformat(),
        "source_sha256_decompressed": sha.hexdigest(),
        "source_bytes_decompressed": raw_bytes,
        "source_rows_scanned": total_rows,
        "kept_rows": kept_rows,
        "kept_transcripts": len(kept_transcripts),
        "panel_transcripts_expected": len(enst_set),
        "kept_by_gene": dict(sorted(kept_by_gene.items(), key=lambda kv: -kv[1])),
        "output_sha256": out_sha,
        "license": "cc-by-nc-sa 4.0 — eval-only use in this repo",
        "usage_note": "external baseline (C11) comparison only; not a serving feature",
    }
    OUT_META.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    print(
        f"DONE: scanned {total_rows:,} rows, kept {kept_rows:,} for "
        f"{len(kept_transcripts)}/{len(enst_set)} transcripts",
        flush=True,
    )
    print(f"source sha256(decompressed)={sha.hexdigest()}")
    print(f"output sha256={out_sha}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
