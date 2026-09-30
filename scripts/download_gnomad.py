#!/usr/bin/env python3
"""gnomAD acquisition strategy (Phase A2 dependency — documented, not yet executed).

WHY A STUB: gnomAD has no bulk per-gene download. The options below are the
honest set; we implement at Phase A2 kickoff after verifying current (Sep
2026) endpoints:

Option 1 (preferred, swappable): gnomAD v4 region/API queries per panel gene.
  Pros: small payloads per gene (~MBs), scriptable. Cons: API rate limits,
  and v4 REST coverage for region-level AF varies — verify at use.
Option 2: hail/dataproc on the public release sites table.
  Pros: exact. Cons: Google Cloud free tier friction; heavyweight for 82 genes.
Option 3: precomputed per-gene sites VCF slices kept on cold storage.
  Pros: reproducible + hashable in manifest. Cons: storage (GBs), stale risk.

LICENSE NOTE (binding, LICENSE_AUDIT): gnomAD is free for research; commercial
use needs partnership. The frequency-annotator service MUST consume an
interface (`FrequencySource`), never gnomAD directly, so the swap path stays
one config change.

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
