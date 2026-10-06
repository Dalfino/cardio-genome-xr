"""cohort — calibration/benchmark selection rules (offline, pure)."""

from cgen_core.cohort import aa1, parse_missense, resolve_label


def test_resolve_label_unambiguous():
    assert resolve_label({"Pathogenic"}) == "PLP"
    assert resolve_label({"Pathogenic", "Likely pathogenic"}) == "PLP"
    assert resolve_label({"Pathogenic/Likely pathogenic"}) == "PLP"
    assert resolve_label({"Benign"}) == "BLB"
    assert resolve_label({"Benign", "Likely benign"}) == "BLB"


def test_resolve_label_rejects_ambiguous_and_unknown():
    assert resolve_label({"Pathogenic", "Benign"}) is None  # conflicting
    assert resolve_label({"Uncertain significance"}) is None  # VUS
    assert resolve_label({"Pathogenic", "not provided"}) is None  # one-sided unknown
    assert resolve_label(set()) is None
    assert resolve_label({"Conflicting classifications of pathogenicity"}) is None


def test_parse_missense_real_clinvar_names():
    assert parse_missense("NM_000257.4(MYH7):c.1207G>A (p.Glu403Lys)") == ("Glu", 403, "Lys")
    assert parse_missense("NM_001134363.3(RBM20):c.1913C>T (p.Pro638Leu)") == ("Pro", 638, "Leu")
    assert parse_missense("NM_001005242.3(PKP2):c.2014-1G>C") is None  # splice, no protein


def test_parse_missense_rejects_synonymous_and_nonsense():
    assert parse_missense("NM_0(X):c.1A>G (p.Ser1Ser)") is None  # synonymous
    assert parse_missense("NM_0(X):c.1C>T (p.Arg1Ter)") is None  # nonsense


def test_aa1_roundtrip():
    assert aa1("Glu") == "E" and aa1("Lys") == "K" and aa1("Ter") == "*"
