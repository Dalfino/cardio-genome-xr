"""time_split — refined VCV-level time-split discipline (Paper A blocker)."""

from datetime import date

from cgen_core.time_split import (
    DEFAULT_CUTOFF,
    build_split,
    coarse_bucket,
    parse_archive_tag,
    parse_clinvar_date,
    parse_iso_day,
    refined_bucket,
    vid_date_fields,
)

# Real opening-tag line captured from ClinVarVCVRelease_00-latest.xml.gz
# (probed 2026-10-05; attributes verbatim).
REAL_TAG = (
    '<VariationArchive RecordType="classified" VariationID="455" '
    'VariationName="NM_000097.7(CPOX):c.489_509del (p.Cys164_Val170del)" '
    'VariationType="Deletion" Accession="VCV000000455" Version="2" '
    'NumberOfSubmissions="1" NumberOfSubmitters="1" DateLastUpdated="2022-04-25" '
    'DateCreated="2020-05-31" MostRecentSubmission="2020-05-31">'
)

# A panel-gene style record: created 2015, untouched since -> refined train.
EARLY_TAG = (
    '<VariationArchive RecordType="classified" VariationID="14087" '
    'VariationName="NM_000257.4(MYH7):c.1207G>A (p.Glu403Lys)" '
    'VariationType="single nucleotide variant" Accession="VCV000014087" '
    'Version="9" NumberOfSubmissions="14" NumberOfSubmitters="9" '
    'DateLastUpdated="2015-11-13" DateCreated="2001-05-01" '
    'MostRecentSubmission="2015-11-13">'
)

# The leakage case the refined rule exists for: classified 2015, but the
# record was re-evaluated 2024+ -> coarse(train) must migrate to refined(test).
REEVAL_TAG = EARLY_TAG.replace('VariationID="14087"', 'VariationID="999999"').replace(
    'DateLastUpdated="2015-11-13"', 'DateLastUpdated="2024-06-01"'
)


def test_parse_archive_tag_real_line():
    attrs = parse_archive_tag(REAL_TAG)
    assert attrs is not None
    assert attrs["VariationID"] == "455"
    assert attrs["Accession"] == "VCV000000455"
    assert attrs["DateCreated"] == "2020-05-31"
    assert attrs["DateLastUpdated"] == "2022-04-25"
    assert attrs["MostRecentSubmission"] == "2020-05-31"
    assert attrs["Version"] == "2"
    assert attrs["RecordType"] == "classified"


def test_parse_archive_tag_rejects_non_tags():
    assert parse_archive_tag("<ReleaseSet>") is None
    assert parse_archive_tag("some text without tags") is None
    # other elements must not match even if the substring appears
    assert parse_archive_tag('<Interpretation VariationID="1">') is None


def test_vid_date_fields_shape():
    fields = vid_date_fields(parse_archive_tag(REAL_TAG))  # type: ignore[arg-type]
    assert fields["variation_id"] == "455"
    assert fields["date_last_updated"] == "2022-04-25"
    assert set(fields) == {
        "variation_id",
        "accession",
        "version",
        "record_type",
        "n_submissions",
        "date_created",
        "date_last_updated",
        "most_recent_submission",
    }


def test_parse_iso_day():
    assert parse_iso_day("2023-12-31") == date(2023, 12, 31)
    assert parse_iso_day("2024-01-01") == date(2024, 1, 1)
    assert parse_iso_day("") is None
    assert parse_iso_day("not-a-date") is None
    assert parse_iso_day("2020-02-31") is None  # invalid day rejected, not crashed


def test_refined_bucket_boundaries():
    early = {"date_last_updated": "2023-12-31"}
    late = {"date_last_updated": "2024-01-01"}
    assert refined_bucket(early) == "train"
    assert refined_bucket(late) == "test"
    assert refined_bucket(None) == "unresolved"
    assert refined_bucket({"date_last_updated": ""}) == "unresolved"
    assert refined_bucket({"date_last_updated": "garbage"}) == "unresolved"


def test_coarse_bucket_matches_v0_semantics():
    assert coarse_bucket("2015-11-13") == "train"
    assert coarse_bucket("2024-02-01") == "test"
    assert coarse_bucket("") == "unresolved"


def test_coarse_bucket_parses_clinvar_date_format():
    # the panel TSV stores ClinVar's native format — ISO-only parsing made
    # every row coarse-unresolved and the migration matrix meaningless
    assert coarse_bucket("Dec 17, 2025") == "test"
    assert coarse_bucket("Jul 01, 2025") == "test"
    assert coarse_bucket("Nov 13, 2015") == "train"
    assert coarse_bucket("Mar 3, 2024") == "test"
    assert coarse_bucket("Dec 31, 2023") == "train"
    assert parse_clinvar_date("Feb 9, 2026") == date(2026, 2, 9)
    assert parse_clinvar_date("garbage") is None


def test_leakage_case_migrates_coarse_train_to_refined_test():
    """The headline fix: 2015 classification re-evaluated in 2024 must leave train."""
    dates = vid_date_fields(parse_archive_tag(REEVAL_TAG))  # type: ignore[arg-type]
    assert coarse_bucket("2015-11-13") == "train"  # coarse puts it in train
    assert refined_bucket(dates) == "test"  # refined moves it to test


def test_untouched_early_record_stays_train():
    dates = vid_date_fields(parse_archive_tag(EARLY_TAG))  # type: ignore[arg-type]
    assert refined_bucket(dates) == "train"


def test_build_split_migration_matrix():
    rows = [
        {  # coarse train, refined test (the re-evaluated case)
            "VariationID": "999999",
            "LastEvaluated": "2015-11-13",
            "GeneSymbol": "MYH7",
            "cgx_two_star": "True",
        },
        {  # coarse train, refined train
            "VariationID": "14087",
            "LastEvaluated": "2015-11-13",
            "GeneSymbol": "MYH7",
            "cgx_two_star": "True",
        },
        {  # no VCV record -> unresolved
            "VariationID": "42",
            "LastEvaluated": "2020-01-01",
            "GeneSymbol": "LMNA",
            "cgx_two_star": "False",
        },
    ]
    dates = {
        "999999": vid_date_fields(parse_archive_tag(REEVAL_TAG)),  # type: ignore[arg-type]
        "14087": vid_date_fields(parse_archive_tag(EARLY_TAG)),  # type: ignore[arg-type]
    }
    res = build_split(rows, dates)
    assert res.n_rows == 3
    assert res.refined == {"test": 1, "train": 1, "unresolved": 1}
    assert res.coarse == {"train": 3}  # all three rows pre-2024 by LastEvaluated
    assert res.migration["train"]["test"] == 1  # the leak fix, visible
    assert res.migration["train"]["train"] == 1
    assert res.migration["train"]["unresolved"] == 1
    assert res.refined_two_star == {"test": 1, "train": 1}
    assert res.per_gene_two_star_test == {"MYH7": 1}
    assert res.to_json()["cutoff"] == DEFAULT_CUTOFF.isoformat()


# ---- split v2: variant-level, label-date keyed (PRIMARY) ----

from cgen_core.time_split import build_split_v2  # noqa: E402


def test_v2_label_unchanged_record_churn_stays_train():
    """MYH7 E403K pattern: label evaluated 2016, record touched 2026.

    The v1 record-touch rule exiled it to test; the v2 label-date rule
    keeps it in train because the LABEL provably predates the cutoff.
    """
    rows = [
        {
            "VariationID": "14087",
            "LastEvaluated": "Dec 15, 2016",
            "GeneSymbol": "MYH7",
            "cgx_two_star": "False",
        }
    ]
    dates = {"14087": {"date_created": "2016-05-29", "date_last_updated": "2026-08-04"}}
    res = build_split_v2(rows, dates)
    assert res.buckets == {"train": 1}
    assert res.train_label_dates == {"2016": 1}


def test_v2_multi_rcv_max_label_date_governs():
    """One old RCV + one 2025 RCV -> variant label evidence is 2025 -> test."""
    rows = [
        {
            "VariationID": "7",
            "LastEvaluated": "Nov 13, 2015",
            "GeneSymbol": "LMNA",
            "cgx_two_star": "False",
        },
        {
            "VariationID": "7",
            "LastEvaluated": "Mar 3, 2025",
            "GeneSymbol": "LMNA",
            "cgx_two_star": "False",
        },
    ]
    res = build_split_v2(rows, {})
    assert res.buckets == {"test_reclassified": 1}  # created pre-cutoff assumed absent


def test_v2_test_stratification_new_vs_reclassified():
    """Same post-cutoff label date: created-after-cutoff -> test_new."""
    rows = [
        {
            "VariationID": "11",
            "LastEvaluated": "Feb 2, 2025",
            "GeneSymbol": "TTN",
            "cgx_two_star": "False",
        },
        {
            "VariationID": "12",
            "LastEvaluated": "Feb 2, 2025",
            "GeneSymbol": "MYBPC3",
            "cgx_two_star": "True",
        },
    ]
    dates = {
        "11": {"date_created": "2024-06-01", "date_last_updated": "2025-02-02"},
        "12": {"date_created": "2013-04-04", "date_last_updated": "2025-02-02"},
    }
    res = build_split_v2(rows, dates)
    assert res.buckets == {"test_new": 1, "test_reclassified": 1}
    assert res.two_star == {"test_reclassified": 1}


def test_v2_unresolved_when_no_parseable_dates():
    rows = [{"VariationID": "3", "LastEvaluated": "", "GeneSymbol": "X", "cgx_two_star": "False"}]
    res = build_split_v2(rows, {})
    assert res.buckets == {"unresolved": 1}


def test_v2_counts_variants_not_rows():
    rows = [
        {
            "VariationID": "9",
            "LastEvaluated": "Dec 31, 2023",
            "GeneSymbol": "GLA",
            "cgx_two_star": "False",
        },
        {
            "VariationID": "9",
            "LastEvaluated": "Dec 31, 2023",
            "GeneSymbol": "GLA",
            "cgx_two_star": "False",
        },
    ]
    res = build_split_v2(rows, {})
    assert res.n_variants == 1
    assert res.buckets == {"train": 1}
    assert res.coarse_agreement == {"agree_train": 1}
