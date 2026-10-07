"""Fetch AlphaMissense aa-substitution scores for the panel's MANE transcripts.

Streams the public DeepMind GCS object (single ~3 GB gzip) ONCE, hashes the
compressed bytes as they flow through, decompresses on the fly, and keeps only
rows whose ENS_transcript (version-stripped) belongs to the panel MANE Select
set. The full 3 GB object is never stored on disk.

Source:  https://storage.googleapis.com/dm_alphamissense/AlphaMissense_aa_substitutions.tsv.gz
License: cc-by-nc-sa 4.0 (AlphaMissense supplement; non-commercial). Use in
         this repo is EVAL-ONLY (external baseline comparison) — no
         redistribution of derived clinical products.

Usage:
    python scripts/fetch_alphamissense.py [--out-dir data/alphamissense]

Outputs:
    data/alphamissense/panel_aa_substitutions.tsv.gz    (filtered rows)
    data/alphamissense/panel_aa_substitutions.meta.json (provenance)
"""

from __future__ import annotations

import argparse
import datetime as dt
import gzip
import hashlib
import io
import json
import urllib.request
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
URL = "https://storage.googleapis.com/dm_alphamissense/AlphaMissense_aa_substitutions.tsv.gz"
CHUNK = 1 << 20  # 1 MiB
PROGRESS_EVERY = 5_000_000


def panel_ensts() -> dict[str, str]:
    """gene -> version-stripped MANE ENST from the committed panel enrichment."""
    data = json.loads(
        (REPO_ROOT / "data/gene_panel/panel_enrichment.json").read_text(encoding="utf-8")
    )
    out: dict[str, str] = {}
    for gene, info in data["genes"].items():
        enst = info.get("mane_ensembl_transcript")
        if enst:
            out[gene] = enst.split(".")[0]
    return out


class _Feeder(io.RawIOBase):
    """Adapter that lets gzip.GzipFile pull from a growable byte queue."""

    def __init__(self) -> None:
        self.buf = bytearray()

    def readable(self) -> bool:  # noqa: D102
        return True

    def feed(self, data: bytes) -> None:
        self.buf += data

    def read(self, size: int = -1) -> bytes:  # noqa: D102
        if size is None or size < 0:
            out = bytes(self.buf)
            self.buf.clear()
            return out
        out = bytes(self.buf[:size])
        del self.buf[:size]
        return out


def run(out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    tsv_path = out_dir / "panel_aa_substitutions.tsv.gz"
    meta_path = out_dir / "panel_aa_substitutions.meta.json"

    enst_by_gene = panel_ensts()
    enst_set = set(enst_by_gene.values())
    enst_to_gene = {v: k for k, v in enst_by_gene.items()}
    print(f"panel MANE transcripts: {len(enst_set)}")

    sha = hashlib.sha256()
    comp_bytes = 0
    kept_rows = 0
    total_rows = 0
    kept_by_gene: dict[str, int] = {}
    kept_transcripts: dict[str, int] = {}
    header_seen = False
    col: dict[str, int] = {}

    feeder = _Feeder()
    req = urllib.request.Request(URL, headers={"User-Agent": "cgx/0.5 (eval-only)"})
    with (
        urllib.request.urlopen(req, timeout=120) as resp,
        gzip.GzipFile(fileobj=feeder) as gz,
        open(tsv_path, "wb") as out,
    ):
        for chunk in iter(lambda: resp.read(CHUNK), b""):
            sha.update(chunk)
            comp_bytes += len(chunk)
            feeder.feed(chunk)
            while True:
                try:
                    line = gz.readline()
                except (EOFError, OSError):
                    break
                if not line:
                    break
                total_rows += 1
                if not header_seen:
                    text = line.decode("utf-8", "replace").lstrip("#").rstrip("\r\n")
                    col = {n: i for i, n in enumerate(text.split("\t"))}
                    out.write(b"#" + line.lstrip(b"#"))
                    header_seen = True
                    continue
                parts = line.rstrip(b"\r\n").split(b"\t")
                ti = col.get("ENS_transcript", -1)
                if ti < 0 or ti >= len(parts):
                    continue
                enst = parts[ti].decode("ascii", "replace").split(".")[0]
                if enst in enst_set:
                    out.write(line)
                    kept_rows += 1
                    gene = enst_to_gene[enst]
                    kept_by_gene[gene] = kept_by_gene.get(gene, 0) + 1
                    kept_transcripts[enst] = kept_transcripts.get(enst, 0) + 1
                if total_rows % PROGRESS_EVERY == 0:
                    print(
                        f"  scanned {total_rows:,} rows, kept {kept_rows:,} "
                        f"({comp_bytes / 1e9:.2f} GB compressed)",
                        flush=True,
                    )

    out_sha = hashlib.sha256(tsv_path.read_bytes()).hexdigest()
    meta = {
        "source_url": URL,
        "fetched_utc": dt.datetime.now(dt.UTC).isoformat(),
        "source_sha256_compressed": sha.hexdigest(),
        "source_bytes_compressed": comp_bytes,
        "source_rows_scanned": total_rows,
        "kept_rows": kept_rows,
        "kept_transcripts": len(kept_transcripts),
        "panel_transcripts_expected": len(enst_set),
        "kept_by_gene": dict(sorted(kept_by_gene.items(), key=lambda kv: -kv[1])),
        "output_sha256": out_sha,
        "license": "cc-by-nc-sa 4.0 — eval-only use in this repo",
        "usage_note": "external baseline (C11) comparison only; not a serving feature",
    }
    meta_path.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    print(
        f"DONE: scanned {total_rows:,} rows, kept {kept_rows:,} for "
        f"{len(kept_transcripts)}/{len(enst_set)} transcripts -> {tsv_path}"
    )
    print(f"source sha256(compressed)={sha.hexdigest()}")
    print(f"output sha256={out_sha}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", default="data/alphamissense")
    args = ap.parse_args()
    run(REPO_ROOT / args.out_dir)


if __name__ == "__main__":
    main()
