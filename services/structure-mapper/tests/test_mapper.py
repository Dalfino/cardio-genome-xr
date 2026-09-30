"""structure-mapper tests — fully offline, synthetic mini-PDB fixtures."""

import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT / "packages" / "cgen-core"))
sys.path.insert(0, str(REPO_ROOT / "services" / "structure-mapper"))

import numpy as np  # noqa: E402
from structure_mapper import main as svc  # noqa: E402
from structure_mapper.features import (  # noqa: E402
    hotspot_score,
    min_distance_to_positions,
    relative_sasa,
    shrake_rupley_sasa,
)
from structure_mapper.hotspots import (  # noqa: E402
    build_gene_corpora,
    parse_missense_position,
    significance_class,
)
from structure_mapper.pdb import parse_pdb_text  # noqa: E402


def pdb_line(serial, resname, resid, x, y, z, bfactor, atom="CA", element="C"):
    """Exact PDB fixed-column layout: name 13-16, resname 18-20, chain 22,
    resSeq 23-26, x/y/z 31-54, occ 55-60, B 61-66, element 77-78."""
    return (
        f"ATOM  {serial:5d} {atom:>4s} {resname:>3s} A{resid:4d}    "
        f"{x:8.3f}{y:8.3f}{z:8.3f}  1.00{bfactor:6.2f}          {element:>2s}"
    )


def mini_pdb() -> str:
    """10-residue extended chain, 3.8 A apart along x; CA + N atoms each."""
    lines = []
    serial = 1
    for i in range(1, 11):
        x = i * 3.8
        lines.append(pdb_line(serial, "GLY", i, x, 0.0, 0.0, 90.0 - i, atom="CA", element="C"))
        serial += 1
        lines.append(pdb_line(serial, "GLY", i, x + 1.5, 1.0, 0.0, 90.0 - i, atom="N", element="N"))
        serial += 1
    return "\n".join(lines) + "\n"


class TestPdbParser:
    def test_parse_counts_and_plddt(self):
        st = parse_pdb_text(mini_pdb(), gene="TEST", uniprot="T0000")
        assert st.length == 10
        assert st.ca_resid == list(range(1, 11))
        assert st.ca_aa[0] == "G"
        assert st.ca_plddt[0] == 89.0
        assert len(st.atom_coord) == 20  # 10 CA + 10 C
        assert st.sequence() == "G" * 10

    def test_malformed_lines_skipped(self):
        text = mini_pdb() + "ATOM  garbage that will not parse at all ever\n"
        st = parse_pdb_text(text)
        assert st.length == 10  # bad line ignored, good data intact


class TestSasa:
    def test_sasa_positive_and_bounded(self):
        st = parse_pdb_text(mini_pdb())
        coords = np.asarray(st.atom_coord, dtype=float)
        sasa = shrake_rupley_sasa(coords, st.atom_element)
        assert (sasa > 0).all()
        # each atom's SASA cannot exceed its full sphere area
        radii = np.array([1.7 if e == "C" else 1.7 for e in st.atom_element])
        assert (sasa <= 4 * np.pi * (radii + 1.4) ** 2 + 1e-6).all()

    def test_buried_atom_less_exposed_than_isolated(self):
        # isolated atom: full sphere; buried: center atom + 6 around it
        center = np.zeros((1, 3))
        iso = shrake_rupley_sasa(center, ["C"])[0]
        ring = np.array(
            [[0, 0, 0]]
            + [[3.0, 0, 0], [-3.0, 0, 0], [0, 3.0, 0], [0, -3.0, 0], [0, 0, 3.0], [0, 0, -3.0]]
        )
        bur = shrake_rupley_sasa(ring, ["C"] * 7)[0]
        assert bur < iso

    def test_relative_sasa_keys_and_range(self):
        st = parse_pdb_text(mini_pdb())
        rel = relative_sasa(st)
        assert set(rel) == set(range(1, 11))
        for v in rel.values():
            assert (
                v is None or 0.0 <= v <= 1.5
            )  # G max 84.7; sums can slightly exceed 1 for odd packing


class TestHotspot:
    def _structure_with_cluster(self):
        """20 residues along x; pathogenic cluster at 5-7; benign far at 15-17."""
        lines, serial = [], 1
        for i in range(1, 21):
            lines.append(
                pdb_line(serial, "GLY", i, i * 3.8, 0.0, 0.0, 85.0, atom="CA", element="C")
            )
            serial += 1
        return parse_pdb_text("\n".join(lines), gene="TEST", uniprot="T0000")

    def test_cluster_near_pathogenic_positive(self):
        st = self._structure_with_cluster()
        res = hotspot_score(st, 6, [5, 6, 7], [15, 16, 17])
        assert res is not None
        assert res["score"] > 0
        assert res["pathogenic_within_12a"] == 2  # 5 and 7 within 12A of 6 (3.8A spacing)

    def test_far_position_negative(self):
        st = self._structure_with_cluster()
        res = hotspot_score(st, 16, [5, 6, 7], [15, 16, 17])
        assert res is not None
        assert res["score"] < 0

    def test_missing_corpus_returns_none(self):
        st = self._structure_with_cluster()
        assert hotspot_score(st, 6, [], [15, 16]) is None
        assert hotspot_score(st, 6, [5], []) is None

    def test_leave_one_out_excludes_query_position(self):
        """A variant must not count its own ClinVar label in its own feature."""
        st = self._structure_with_cluster()
        res = hotspot_score(st, 6, [5, 6, 7], [15, 16, 17])
        assert res is not None
        # corpus 6 itself excluded from the density: only 5 and 7 remain nearby
        assert res["pathogenic_within_12a"] == 2
        assert res["corpus"]["leave_one_out"] is True
        # and if the query were the ONLY pathogenic position -> None (no corpus left)
        assert hotspot_score(st, 6, [6], [15, 16]) is None

    def test_position_not_in_structure_returns_none(self):
        st = self._structure_with_cluster()
        assert hotspot_score(st, 99, [5], [15]) is None

    def test_min_distance(self):
        st = self._structure_with_cluster()
        d = min_distance_to_positions(st, 6, [15, 16])
        assert d == pytest.approx(3.8 * 9, abs=1.0)  # residue 15 is 9 steps away


class TestHotspotCorpora:
    def test_parse_missense_position(self):
        assert parse_missense_position("NM_000257.4(MYH7):c.1208G>A (p.Arg403Gln)") == 403
        assert (
            parse_missense_position("NM_000257.4(MYH7):c.783G>A (p.Gly261Gly)") is None
        )  # synonymous
        assert (
            parse_missense_position("NM_000257.4(MYH7):c.1357_1359del (p.His452_Lys453delinsTer)")
            is None
        )

    def test_significance_class(self):
        assert significance_class("Pathogenic/Likely pathogenic") == "pathogenic"
        assert significance_class("Benign") == "benign"
        assert significance_class("Likely benign") == "benign"
        assert significance_class("Uncertain significance") is None
        assert significance_class("Pathogenic|Benign") is None  # conflicting dropped

    def test_build_gene_corpora_dedupes(self, tmp_path):
        tsv = tmp_path / "clinvar_panel_variants.tsv"
        rows = [
            "\t".join(
                [
                    "1",
                    "single nucleotide variant",
                    "NM_000257.4(MYH7):c.1208G>A (p.Arg403Gln)",
                    "MYH7",
                    "x",
                    "Pathogenic/Likely pathogenic",
                    "1",
                    "2020-01-01",
                    ".",
                    "1",
                    ".",
                    "reviewed by expert panel",
                    "germline",
                ]
            ),
            "\t".join(
                [
                    "2",
                    "single nucleotide variant",
                    "NM_000257.4(MYH7):c.1208G>A (p.Arg403Gln)",
                    "MYH7",
                    "x",
                    "Pathogenic",
                    "1",
                    "2021-01-01",
                    ".",
                    "2",
                    ".",
                    "reviewed by expert panel",
                    "germline",
                ]
            ),
            "\t".join(
                [
                    "3",
                    "single nucleotide variant",
                    "NM_000257.4(MYH7):c.2221C>T (p.Arg741Trp)",
                    "MYH7",
                    "x",
                    "Benign",
                    "0",
                    "2022-01-01",
                    ".",
                    "3",
                    ".",
                    "reviewed by expert panel",
                    "germline",
                ]
            ),
        ]
        tsv.write_text(
            "\n".join(
                [
                    "\t".join(
                        [
                            "#AlleleID",
                            "Type",
                            "Name",
                            "GeneSymbol",
                            "HGNC_ID",
                            "ClinicalSignificance",
                            "ClinSigSimple",
                            "LastEvaluated",
                            "RS# (dbSNP)",
                            "VariationID",
                            "RCVaccession",
                            "ReviewStatus",
                            "OriginSimple",
                        ]
                    )
                ]
                + rows
            )
            + "\n",
            encoding="utf-8",
        )
        corpora = build_gene_corpora(tsv)
        assert corpora["MYH7"]["pathogenic"] == [403]  # deduped
        assert corpora["MYH7"]["benign"] == [741]


class TestApi:
    def test_healthz(self):
        from fastapi.testclient import TestClient

        client = TestClient(svc.app)
        r = client.get("/healthz")
        assert r.status_code == 200 and r.json()["service"] == "structure-mapper"

    def test_readyz(self):
        from fastapi.testclient import TestClient

        client = TestClient(svc.app)
        r = client.get("/readyz")
        assert r.status_code == 200 and r.json()["ready"] is True

    def test_missing_structure_honest_404(self):
        from fastapi.testclient import TestClient

        client = TestClient(svc.app)
        r = client.get("/v1/structure/sequence/ZZZZ")
        assert r.status_code == 404

    def test_features_unavailable_gene_reports_false(self):
        from fastapi.testclient import TestClient

        client = TestClient(svc.app)
        r = client.post("/v1/structure/features", json={"gene": "ZZZZ", "positions": [10]})
        assert r.status_code == 200
        body = r.json()
        assert body["structure_available"] is False and body["features"] == []
