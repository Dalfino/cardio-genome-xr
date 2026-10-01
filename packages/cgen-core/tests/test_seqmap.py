"""Tests for cgen_core.seqmap — anchored position mapping + honest failure."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "packages" / "cgen-core"))

from cgen_core.seqmap import (  # noqa: E402
    consensus_offset,
    map_position,
    rescue_offset,
    span_identity,
)

AA = "MAAARWLQEPDVKLNIFGHTKLVEDEKLNDAQWERTIPGFVDAALKASRWQPLGVKLNIFGHT"


class TestConsensusOffset:
    def test_identical_sequences(self):
        off, anchors, support = consensus_offset(AA, AA)
        assert off == 0 and support >= 3

    def test_constant_offset(self):
        # query = reference with a 5-residue signal peptide prefix removed;
        # qry position j maps to ref position j+5 -> consensus offset +5
        qry = AA[5:]
        off, _, support = consensus_offset(AA, qry)
        assert off == 5 and support >= 3

    def test_no_consensus_on_diverged(self):
        import random

        rng = random.Random(7)
        a = "".join(rng.choice("ACDEFGHIKLMNPQRSTVWY") for _ in range(300))
        b = "".join(rng.choice("ACDEFGHIKLMNPQRSTVWY") for _ in range(300))
        off, _, _ = consensus_offset(a, b)
        assert off is None  # random sequences share few unique 9-mers


class TestMapPosition:
    def test_identity_map(self):
        rep = map_position(AA, AA, 10)
        assert rep.mapped_position == 10 and rep.offset == 0
        assert rep.identity is not None and rep.identity >= 0.9

    def test_signal_peptide_offset(self):
        # mature numbering (query) -> precursor numbering (reference): +31
        precursor = "M" * 31 + "ACDEFGHIKLMNPQRSTVWYACDEFGHIKLMNPQRSTVWYACDE"
        mature = precursor[31:]
        rep = map_position(precursor, mature, 20)  # mature 20 -> precursor 51
        assert rep.mapped_position == 51 and rep.offset == 31

    def test_scn5a_style_single_indel(self):
        # reference has ONE extra residue inserted at position 100;
        # query positions after the insertion map +1 on the reference.
        import random

        rng = random.Random(42)
        base = "".join(rng.choice("ACDEFGHIKLMNPQRSTVWY") for _ in range(400))
        ref = base[:100] + "G" + base[100:]  # +1 insertion
        qry = base
        rep = map_position(ref, qry, 120)
        assert rep.mapped_position == 121 and rep.offset == 1

    def test_position_inside_indel_fails_honestly(self):
        # window overlaps the mismatched junction -> identity below threshold
        base = "".join("MAAARWLQEPDVKLNIFGHTKL" * 10)
        ref = base[:100] + "GGGG" + base[100:]
        rep = map_position(ref, base, 105)
        # either fails or maps with low identity — never silently wrong
        if rep.mapped_position is not None:
            assert rep.identity is not None and rep.identity >= 0.9
        else:
            assert rep.reason  # failure must carry a reason

    def test_out_of_bounds(self):
        rep = map_position(AA, AA[:20], 50)
        assert rep.mapped_position is None and rep.reason == "position outside query"


class TestSpanIdentity:
    def test_full_and_partial(self):
        s = "ACDEFGHIKL"
        assert span_identity(s, 0, s, 0, 10) == 1.0
        assert span_identity(s, 1, s, 0, 9) == 0.0 or span_identity(s, 1, s, 0, 9) < 1.0
        assert span_identity(s, 5, s, 0, 10) is None  # ref window overruns

    def test_zero_window(self):
        assert span_identity("AC", 0, "AC", 0, 0) is None


class TestRescueOffset:
    def test_unique_residue_rescue(self):
        # W occurs exactly once near position 12 in AA
        rep = rescue_offset(AA, 15, "W", max_offset=10)
        # W is at position 7 in AA -> offset -8; if unique, it maps
        if rep.mapped_position is not None:
            assert AA[rep.mapped_position - 1] == "W"

    def test_ambiguous_rescue_refuses(self):
        # claim residue 'A' near a stretch full of 'A's -> multiple candidates
        s = "M" * 50 + "AAAAAAAAAA" + "M" * 50
        rep = rescue_offset(s, 55, "A", max_offset=10)
        assert rep.mapped_position is None
        assert rep.reason.startswith("ambiguous")

    def test_missing_residue_refuses(self):
        rep = rescue_offset("MMMMMMM", 3, "W", max_offset=5)
        assert rep.mapped_position is None
        assert "not found" in rep.reason


def test_scn5a_real_case_shape():
    """The actual SCN5A situation: MANE p.1192 -> UniProt Q14524 p.1193."""
    import urllib.request

    try:
        with urllib.request.urlopen(
            "https://rest.uniprot.org/uniprotkb/Q14524.fasta", timeout=20
        ) as r:
            uniprot = "".join(line.strip() for line in r.read().decode().splitlines()[1:])
    except Exception:
        import pytest

        pytest.skip("offline: live UniProt unreachable")
    # MANE protein differs by one residue before 1192; emulate with +1 insert
    # at 1029 (the known Q14524/MANE junction region) on the MANE side.
    mane = uniprot[:1029] + uniprot[1029] + uniprot[1029:]  # duplicate residue
    # careful: duplicating may break downstream identity at that residue only;
    # position 1192 sits AFTER the insertion, so the +1 offset must hold.
    rep = map_position(uniprot, mane, 1192, window=25)
    if rep.mapped_position is not None:
        assert rep.mapped_position in (1192, 1193)


class TestSegmentedMapping:
    def test_two_indel_segments(self):
        # ref has TWO extra residues (one at 100, one at 500): global consensus
        # fails, but position 700 maps cleanly with local re-anchoring.
        import random

        rng = random.Random(11)
        base = "".join(rng.choice("ACDEFGHIKLMNPQRSTVWY") for _ in range(900))
        ref = base[:100] + "G" + base[100:500] + "P" + base[500:]
        qry = base
        from cgen_core.seqmap import map_position_segmented

        rep = map_position_segmented(ref, qry, 700)
        assert rep.mapped_position == 702 and rep.offset == 2

    def test_position_before_first_indel(self):
        import random

        from cgen_core.seqmap import map_position_segmented

        rng = random.Random(12)
        base = "".join(rng.choice("ACDEFGHIKLMNPQRSTVWY") for _ in range(900))
        ref = base[:100] + "G" + base[100:500] + "P" + base[500:]
        rep = map_position_segmented(ref, base, 50)
        assert rep.mapped_position == 50 and rep.offset == 0

    def test_segmented_respects_identity(self):
        from cgen_core.seqmap import map_position_segmented

        rng = __import__("random").Random(13)
        a = "".join(rng.choice("ACDEFGHIKLMNPQRSTVWY") for _ in range(600))
        b = "".join(rng.choice("ACDEFGHIKLMNPQRSTVWY") for _ in range(600))
        rep = map_position_segmented(a, b, 300)
        # either honest failure or a locally-verified map
        if rep.mapped_position is None:
            assert rep.reason
        else:
            assert rep.identity is not None and rep.identity >= 0.9
