#!/usr/bin/env python3
"""gnomAD acquisition strategy (verified status 2026-09-29).

VERIFIED THIS SESSION:
- API (https://gnomad.broadinstitute.org/api) responds 403 Forbidden from the
  current dev sandbox (WAF/CDN blocking datacenter egress). The
  GnomadApiSource client is implemented (services/frequency-annotator) and
  must be live-verified from a residential network or Kaggle notebook
  (different egress) before its first real use.
- Public GCS bucket (https://storage.googleapis.com/gcp-public-data--gnomad/)
  is the bulk alternative: release/4.1/vcf/genomes + exomes chunks are large
  (GBs); region extraction per gene (tabix-style) on a machine with disk.

Options (unchanged, swappable via FrequencySource — binding per LICENSE_AUDIT):
Option 1 (preferred): gnomAD v4 API queries per variant/gene (rate-limits;
  verify schema live before first use — hgvseSearch shape is best-effort).
Option 2: hail/dataproc on public release tables (heavyweight; avoid).
Option 3: per-gene sites VCF slices kept on cold storage, hashed in the
  manifest, loaded through LocalTsvSource after extraction.

This script today: prints the strategy and exits 0 (no network calls), so
`make download-gnomad` documents intent instead of failing.
"""

from __future__ import annotations

STRATEGY = __doc__


def main() -> int:
    print(STRATEGY)
    print("No action taken (by design). Implement at Phase A2 kickoff.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
