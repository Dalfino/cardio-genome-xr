"""Frequency sources — swappable by design (LICENSE_AUDIT: gnomAD stays replaceable).

The frequency-annotator NEVER imports gnomAD-specific code in its evidence
logic; it consumes the FrequencySource protocol. Swapping gnomAD for a
licensed local snapshot (or a future partner API) is one config change:
  CGX_FREQ_SOURCE = null | local | gnomad-api

Sources:
- NullSource      offline default; honest "absent" with reason.
- LocalTsvSource  precomputed per-variant TSV (gnomAD-derived slices,
                  reproducible + hashed in the manifest; Option 3 of the
                  acquisition strategy in scripts/download_gnomad.py).
- GnomadApiSource live gnomAD v4 GraphQL queries (rate-limit aware, cached).

All lookups go through the DiskCache so a fetched allele frequency is never
re-queried (audit trail stays complete via the service-level audit log).
"""

from __future__ import annotations

import json
import urllib.request
from pathlib import Path

GNOMAD_API = "https://gnomad.broadinstitute.org/api"
GNOMAD_DATASET = "gnomad_r4"


class FrequencyRecord(dict):
    """{'af_total': float|None, 'af_pop': {...}, 'ac': int|None, 'an': int|None,
    'coverage_mean': float|None, 'source': str, 'version': str, 'note': str}"""


class NullSource:
    name = "null"
    version = "offline"

    def lookup(self, gene: str, hgvs_c: str) -> FrequencyRecord | None:
        return FrequencyRecord(
            af_total=None,
            af_pop={},
            ac=None,
            an=None,
            coverage_mean=None,
            source=self.name,
            version=self.version,
            note="offline mode (CGX_OFFLINE=1) or no source configured; "
            "absence of data is NOT evidence of absence (PM2 not assertable)",
        )


class LocalTsvSource:
    """TSV columns (tab-separated, header required):
    gene  hgvs_c  af_total  af_afr  af_amr  af_asj  af_eas  af_nfe  af_sas
    """

    name = "local-tsv"
    version = "1"

    def __init__(self, tsv_path: Path) -> None:
        self.rows: dict[tuple[str, str], dict] = {}
        if tsv_path and tsv_path.exists():
            with tsv_path.open(encoding="utf-8") as fh:
                header = fh.readline().rstrip("\n").split("\t")
                for line in fh:
                    fields = line.rstrip("\n").split("\t")
                    if len(fields) < len(header):
                        continue
                    row = dict(zip(header, fields))
                    key = (row["gene"].upper(), row["hgvs_c"])
                    self.rows[key] = row

    def lookup(self, gene: str, hgvs_c: str) -> FrequencyRecord | None:
        row = self.rows.get((gene.upper(), hgvs_c))
        if row is None:
            return None
        to_f = lambda v: float(v) if v not in ("", ".", "NA") else None  # noqa: E731
        return FrequencyRecord(
            af_total=to_f(row.get("af_total", "")),
            af_pop={
                k[3:]: to_f(row.get(k, ""))
                for k in ("af_afr", "af_amr", "af_asj", "af_eas", "af_nfe", "af_sas")
                if to_f(row.get(k, "")) is not None
            },
            ac=None,
            an=None,
            coverage_mean=to_f(row.get("coverage_mean", "")),
            source=self.name,
            version=self.version,
            note="precomputed slice (see data/gnomad/ manifest)",
        )


_GNOMAD_QUERY = """
query Hgvse($hgvs: String!, $dataset: DatasetId!) {
  hgvseSearch(hgvs: $hgvs, dataset: $dataset) {
    variantId
    ac an
    ac_hom an_hom
    ... on GnomadVariantDetails {
      populations {
        id
        ac an
      }
    }
  }
}
"""


class GnomadApiSource:
    """Live gnomAD GraphQL queries keyed by transcript-level HGVS (c.)."""

    name = "gnomad-api"
    version = "v4"

    def __init__(self, endpoint: str = GNOMAD_API, timeout: int = 25) -> None:
        self.endpoint = endpoint
        self.timeout = timeout

    def lookup(self, gene: str, hgvs_c: str) -> FrequencyRecord | None:
        body = json.dumps(
            {
                "query": _GNOMAD_QUERY.strip(),
                "variables": {"hgvs": hgvs_c, "dataset": GNOMAD_DATASET},
            }
        ).encode("utf-8")
        req = urllib.request.Request(
            self.endpoint,
            data=body,
            headers={"Content-Type": "application/json", "User-Agent": "cardio-genome-xr/0.1"},
        )
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        if payload.get("errors"):
            return FrequencyRecord(
                af_total=None,
                af_pop={},
                ac=None,
                an=None,
                coverage_mean=None,
                source=self.name,
                version=self.version,
                note=f"API errors: {payload['errors'][:2]}",
            )
        hits = payload.get("data", {}).get("hgvseSearch") or []
        if not hits:
            return FrequencyRecord(
                af_total=None,
                af_pop={},
                ac=None,
                an=None,
                coverage_mean=None,
                source=self.name,
                version=self.version,
                note="no matching variant in gnomAD (treated as absent for PM2 "
                "assessment ONLY with coverage caveat)",
            )
        v = hits[0]
        ac, an = int(v.get("ac") or 0), int(v.get("an") or 0)
        af = (ac / an) if an else None
        pops = {}
        for p in v.get("populations") or []:
            p_an = int(p.get("an") or 0)
            if p_an:
                pops[p["id"]] = round(int(p.get("ac") or 0) / p_an, 8)
        return FrequencyRecord(
            af_total=round(af, 8) if af is not None else None,
            af_pop=pops,
            ac=ac,
            an=an,
            coverage_mean=None,
            source=self.name,
            version=self.version,
            note=f"variant {v.get('variantId')}",
        )


def build_source(settings) -> FrequencyRecord | NullSource | LocalTsvSource | GnomadApiSource:
    import os

    spec = os.environ.get("CGX_FREQ_SOURCE", "null").strip().lower()
    if settings.offline:
        return NullSource()
    if spec == "null":
        return NullSource()
    if spec == "local":
        tsv = Path(settings.gnomad_dir) / "frequency_panel.tsv"
        return LocalTsvSource(tsv if not tsv.is_absolute() else tsv)
    if spec == "gnomad-api":
        return GnomadApiSource()
    raise RuntimeError(f"unknown CGX_FREQ_SOURCE: {spec!r} (null | local | gnomad-api)")
