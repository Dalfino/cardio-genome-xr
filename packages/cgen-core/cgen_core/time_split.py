"""Time-split discipline for Paper A — refined, VCV-level (Phase A3 blocker).

Coarse rule (v0, documented as too coarse for the benchmark): ClinVar
``LastEvaluated`` year <= 2023 -> train / >= 2024 -> test. Bulk
re-evaluations skew it: a variant classified in 2015 and merely re-looked-at
in 2024 lands in "test" even though the 2015 knowledge was available at the
cutoff — the reverse leak (post-cutoff knowledge in train) is the dangerous
one and the coarse rule could not exclude it.

Refined rule (this module): keyed on the VCV record's ``DateLastUpdated``
from the ClinVar VCV monthly XML release ( VariationArchive attributes ):

  - train        DateLastUpdated <= cutoff (default 2023-12-31). The record
                 was not touched after the cutoff, so the CURRENT
                 classification — which is the label we train on — cannot
                 encode post-cutoff knowledge.
  - test         DateLastUpdated >  cutoff. The current label reflects
                 post-cutoff re-evaluation(s) and/or first submission.
  - unresolved   No VCV date record (merged/deleted upstream). Excluded
                 honestly, never guessed.

Conservatism direction: a record touched after the cutoff for
NON-classification reasons (new benign submission, metadata) still moves to
test. Train can only be cleaner than claimed; the price is a slightly
smaller train set, which we report.

Coarse and refined buckets are computed side-by-side so the migration matrix
is itself a reported artifact (eval/reports/time_split_refined.json).
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from datetime import date

_ATTR_RE = re.compile(r'(\w+)="([^"]*)"')
# Quote-aware: VariationName legally contains '>' (e.g. "c.1207G>A"), which
# must NOT terminate the opening tag (caught by the fixture tests).
_TAG_RE = re.compile(r"""<VariationArchive\b(?:"[^"]*"|'[^']*'|[^"'>])*>""")
_DATE_FIELDS = ("DateCreated", "DateLastUpdated", "MostRecentSubmission")
_ISO = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")

DEFAULT_CUTOFF = date(2023, 12, 31)


def parse_iso_day(value: str) -> date | None:
    """'2020-05-31' -> date; anything else (incl. '') -> None."""
    m = _ISO.match(value or "")
    if not m:
        return None
    y, mo, d = (int(x) for x in m.groups())
    try:
        return date(y, mo, d)
    except ValueError:  # e.g. 2020-02-31 — ClinVar emits valid dates, be safe
        return None


def parse_archive_tag(line: str) -> dict[str, str] | None:
    """Extract attributes from a ``<VariationArchive ...>`` opening-tag line.

    Returns None for lines that are not VariationArchive opening tags (the
    streaming grep only forwards candidate lines, but stay defensive).
    """
    m = _TAG_RE.search(line)
    if not m:
        return None
    attrs = dict(_ATTR_RE.findall(m.group(0)))
    return attrs or None


def vid_date_fields(attrs: dict[str, str]) -> dict[str, str]:
    """The per-VCV fields we persist (dates + record metadata)."""
    return {
        "variation_id": attrs.get("VariationID", ""),
        "accession": attrs.get("Accession", ""),
        "version": attrs.get("Version", ""),
        "record_type": attrs.get("RecordType", ""),
        "n_submissions": attrs.get("NumberOfSubmissions", ""),
        "date_created": attrs.get("DateCreated", ""),
        "date_last_updated": attrs.get("DateLastUpdated", ""),
        "most_recent_submission": attrs.get("MostRecentSubmission", ""),
    }


def refined_bucket(vcv_dates: dict[str, str] | None, cutoff: date = DEFAULT_CUTOFF) -> str:
    """train / test / unresolved by VCV-level DateLastUpdated."""
    if not vcv_dates:
        return "unresolved"
    dlu = parse_iso_day(vcv_dates.get("date_last_updated", ""))
    if dlu is None:
        return "unresolved"
    return "train" if dlu <= cutoff else "test"


_MONTHS = {
    "jan": 1,
    "feb": 2,
    "mar": 3,
    "apr": 4,
    "may": 5,
    "jun": 6,
    "jul": 7,
    "aug": 8,
    "sep": 9,
    "oct": 10,
    "nov": 11,
    "dec": 12,
}


def parse_clinvar_date(value: str) -> date | None:
    """ISO '2023-12-31' or ClinVar 'Dec 17, 2025' / 'Jul 01, 2025' -> date."""
    v = (value or "").strip()
    if not v:
        return None
    iso = parse_iso_day(v)
    if iso is not None:
        return iso
    m = re.match(r"^([A-Za-z]{3})\s+(\d{1,2}),\s*(\d{4})$", v)
    if m:
        mon = _MONTHS.get(m.group(1).lower())
        if mon:
            try:
                return date(int(m.group(3)), mon, int(m.group(2)))
            except ValueError:
                return None
    return None


def coarse_bucket(last_evaluated: str, cutoff: date = DEFAULT_CUTOFF) -> str:
    """v0 rule (kept for the migration matrix, not for the benchmark)."""
    d = parse_clinvar_date(last_evaluated)
    if d is None:
        return "unresolved"
    return "train" if d.year <= cutoff.year else "test"


@dataclass
class SplitResult:
    """Buckets + migration vs the coarse rule + provenance-free stats."""

    cutoff: str
    n_rows: int = 0
    refined: dict[str, int] = field(default_factory=dict)
    coarse: dict[str, int] = field(default_factory=dict)
    migration: dict[str, dict[str, int]] = field(default_factory=dict)
    refined_two_star: dict[str, int] = field(default_factory=dict)
    per_gene_two_star_test: dict[str, int] = field(default_factory=dict)

    def to_json(self) -> dict:
        return asdict(self)


def build_split(
    panel_rows: list[dict[str, str]],
    dates_by_vid: dict[str, dict[str, str]],
    cutoff: date = DEFAULT_CUTOFF,
) -> SplitResult:
    """Bucket every panel row, keep the coarse-vs-refined migration matrix.

    Row-level (RCV) view, VCV-record-keyed rule (strict upper bound):
    DateLastUpdated <= cutoff -> train. Spot-checks against real records
    showed record-touch churn (new submission, metadata) without label
    change — this rule is deliberately stricter than the label-date rule
    in :func:`build_split_v2` and is reported as a sensitivity bound, not
    the primary split.

    ``panel_rows``: parsed clinvar_panel_variants.tsv rows (dicts; keys used:
    VariationID, LastEvaluated, GeneSymbol, cgx_two_star).
    ``dates_by_vid``: variation_id (str) -> parsed VCV date fields
    (see :func:`vid_date_fields`).
    """
    res = SplitResult(cutoff=cutoff.isoformat())
    for row in panel_rows:
        vid = str(row.get("VariationID", "")).strip()
        dates = dates_by_vid.get(vid)
        rb = refined_bucket(dates, cutoff)
        cb = coarse_bucket(str(row.get("LastEvaluated", "")), cutoff)
        res.n_rows += 1
        res.refined[rb] = res.refined.get(rb, 0) + 1
        res.coarse[cb] = res.coarse.get(cb, 0) + 1
        res.migration.setdefault(cb, {})
        res.migration[cb][rb] = res.migration[cb].get(rb, 0) + 1
        if str(row.get("cgx_two_star", "")).lower() in ("true", "1"):
            res.refined_two_star[rb] = res.refined_two_star.get(rb, 0) + 1
            if rb == "test":
                gene = row.get("GeneSymbol", "?")
                res.per_gene_two_star_test[gene] = res.per_gene_two_star_test.get(gene, 0) + 1
    return res


@dataclass
class SplitV2:
    """Variant-level, label-date-keyed split (PRIMARY, Paper A).

    Rule: a variant's LABEL-EVIDENCE date is the max LastEvaluated across
    its RCV rows (any post-cutoff evaluation of a contributing RCV can
    have influenced the label we would train on). train requires
    label_evidence_date <= cutoff. Test variants are stratified by VCV
    DateCreated: 'test_new' (variant unknown to ClinVar at cutoff) vs
    'test_reclassified' (existed, label re-evaluated after cutoff).
    """

    cutoff: str
    n_variants: int = 0
    buckets: dict[str, int] = field(default_factory=dict)
    two_star: dict[str, int] = field(default_factory=dict)
    train_label_dates: dict[str, int] = field(default_factory=dict)  # year -> count
    coarse_agreement: dict[str, int] = field(default_factory=dict)

    def to_json(self) -> dict:
        return asdict(self)


def build_split_v2(
    panel_rows: list[dict[str, str]],
    dates_by_vid: dict[str, dict[str, str]],
    cutoff: date = DEFAULT_CUTOFF,
) -> SplitV2:
    """Variant-level primary split with test stratification.

    Coarse-agreement tracking: for each variant, whether ALL its RCV rows
    were coarse-train (LastEvaluated year <= cutoff year). Divergence is
    expected and reported — the v0 row-level rule and this variant-level
    max-label-date rule answer different questions.
    """
    rows_by_vid: dict[str, list[dict[str, str]]] = {}
    for row in panel_rows:
        vid = str(row.get("VariationID", "")).strip()
        if vid:
            rows_by_vid.setdefault(vid, []).append(row)

    res = SplitV2(cutoff=cutoff.isoformat())
    for vid, rows in rows_by_vid.items():
        label_dates = [
            d for d in (parse_clinvar_date(r.get("LastEvaluated", "")) for r in rows) if d
        ]
        any_two_star = any(str(r.get("cgx_two_star", "")).lower() in ("true", "1") for r in rows)
        res.n_variants += 1
        all_coarse_train = bool(label_dates) and all(d <= cutoff for d in label_dates)
        if not label_dates:
            bucket = "unresolved"
        else:
            label_date = max(label_dates)
            if label_date <= cutoff:
                bucket = "train"
                year = str(label_date.year)
                res.train_label_dates[year] = res.train_label_dates.get(year, 0) + 1
            else:
                created = parse_iso_day((dates_by_vid.get(vid) or {}).get("date_created", ""))
                bucket = "test_new" if (created and created > cutoff) else "test_reclassified"
        res.buckets[bucket] = res.buckets.get(bucket, 0) + 1
        if any_two_star:
            res.two_star[bucket] = res.two_star.get(bucket, 0) + 1
        agree = (
            "agree_train"
            if (all_coarse_train and bucket == "train")
            else ("diverge" if all_coarse_train else "coarse_mixed_or_test")
        )
        res.coarse_agreement[agree] = res.coarse_agreement.get(agree, 0) + 1
    return res
