"""Tests for experimental PDB fragment loading (structure_mapper.fragments)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "packages" / "cgen-core"))

from structure_mapper.fragments import (  # noqa: E402
    covering_entry,
    entries_for_gene,
    position_metadata,
)


@pytest.fixture
def frag_dir(tmp_path: Path) -> Path:
    """Minimal fragment index: two FBN1 entries with different resolutions."""
    idx = {
        "entries": {
            "1UZK": {
                "gene": "FBN1",
                "uniprot": "P35555",
                "chain": "A",
                "method": "X-ray",
                "resolution_angstrom": 1.35,
                "uniprot_start": 1486,
                "uniprot_end": 1647,
                "identity": 1.0,
                "mapping_source": "sifts",
            },
            "1UZJ": {
                "gene": "FBN1",
                "uniprot": "P35555",
                "chain": "A",
                "method": "X-ray",
                "resolution_angstrom": 2.25,
                "uniprot_start": 1486,
                "uniprot_end": 1647,
                "identity": 1.0,
                "mapping_source": "sifts",
            },
            "2M74": {
                "gene": "FBN1",
                "uniprot": "P35555",
                "chain": "A",
                "method": "NMR",
                "resolution_angstrom": None,
                "uniprot_start": 43,
                "uniprot_end": 178,
                "identity": 0.985,
                "mapping_source": "sifts",
            },
            "XXXX": {
                "gene": "MYH7",
                "uniprot": "P12883",
                "chain": "A",
                "method": "X-ray",
                "resolution_angstrom": 2.0,
                "uniprot_start": 1,
                "uniprot_end": 100,
                "identity": 1.0,
                "mapping_source": "sifts",
            },
        },
        "bfactor_semantics": "experimental_b_factor",
    }
    (tmp_path / "fragments_index.json").write_text(json.dumps(idx))
    return tmp_path


class TestCoveringEntry:
    def test_picks_best_resolution(self, frag_dir):
        choice = covering_entry(frag_dir, "FBN1", 1500)
        assert choice is not None and choice.pdb_id == "1UZK"

    def test_position_outside_all_entries(self, frag_dir):
        assert covering_entry(frag_dir, "FBN1", 2470) is None

    def test_nmr_ranked_after_xray(self, frag_dir):
        # 43-178 only covered by the NMR entry -> it is still chosen
        choice = covering_entry(frag_dir, "FBN1", 67)
        assert choice is not None and choice.pdb_id == "2M74"

    def test_case_insensitive_gene(self, frag_dir):
        assert entries_for_gene(frag_dir, "fbn1").keys() == {"1UZK", "1UZJ", "2M74"}


class TestPositionMetadata:
    def test_metadata_fields(self, frag_dir):
        entry = entries_for_gene(frag_dir, "FBN1")["2M74"]
        meta = position_metadata("2M74", entry, 67)
        assert meta["structure_source"] == "pdb-experimental:2M74"
        assert meta["method"] == "NMR"
        assert meta["bfactor_semantics"] == "experimental_b_factor"
        assert meta["resolution_angstrom"] is None

    def test_edge_caveat_near_boundary(self, frag_dir):
        entry = entries_for_gene(frag_dir, "FBN1")["2M74"]
        # position 43 is the first residue -> edge distance 0
        meta = position_metadata("2M74", entry, 43)
        assert meta["edge_caveat"] is True and meta["edge_distance_residues"] == 0
        # mid-fragment -> no caveat
        meta2 = position_metadata("2M74", entry, 100)
        assert meta2["edge_caveat"] is False


def test_missing_index_returns_empty(tmp_path):
    assert entries_for_gene(tmp_path, "FBN1") == {}
    assert covering_entry(tmp_path, "FBN1", 100) is None
