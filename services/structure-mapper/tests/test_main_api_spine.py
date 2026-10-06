"""structure-mapper service API — hermetic spine tests (CI-runnable).

Covers the happy paths the honest-absent tests cannot (no gitignored spine
in CI): sequence/genes endpoints, the full features endpoint on a real
mini structure, and the experimental-PDB-fragment fallback with its
honest-semantics guards (pLDDT null, B-factor surfaced as experimental).

Fixture philosophy mirrors services/orchestrator/tests/conftest.py: a
synthetic but real-format mini spine injected via CGX_* env vars with a
module reload, restored on teardown.
"""

from __future__ import annotations

import importlib
import json

import pytest
from fastapi.testclient import TestClient

ONE_TO_THREE = {
    "A": "ALA",
    "R": "ARG",
    "N": "ASN",
    "D": "ASP",
    "C": "CYS",
    "Q": "GLN",
    "E": "GLU",
    "G": "GLY",
    "H": "HIS",
    "I": "ILE",
    "L": "LEU",
    "K": "LYS",
    "M": "MET",
    "F": "PHE",
    "P": "PRO",
    "S": "SER",
    "T": "THR",
    "W": "TRP",
    "Y": "TYR",
    "V": "VAL",
}

# 80-aa synthetic sequence (positions are what matter, not biology)
MYH7_SEQ = "MSTAQKGLRWVEIFNHPYDSCTMRKQAEGHVLIPWTFYNDCSGKALRETMDSKPGVFCWEINHPLTQRSMGAVLIDECKM"
assert len(MYH7_SEQ) == 80

# TNNI3 fragment: UniProt-renumbered 100..210, experimental B-factors
TNNI3_FRAG_SEQ = (
    "GKVLDIRKTKGNGHRTLKFNRRQSSINDTKGTLKAQVLERHSESLKSKIVKGTEDLDEVFLSKRERWHKVELEDHAFNLARDSVRAF"[:111]
)


def _pdb_text(sequence: str, first_resid: int = 1, bfactor: float = 90.0) -> str:
    lines = []
    for i, aa in enumerate(sequence):
        resid = first_resid + i
        x = (i % 17) * 3.9
        y = ((i * 7) % 23) * 3.7
        z = ((i * 13) % 19) * 4.1
        lines.append(
            f"ATOM  {i + 1:5d} {'CA':>4} {ONE_TO_THREE[aa]:>3} "
            f"{'A'}{resid:4d}{' '}   {x:8.3f}{y:8.3f}{z:8.3f}"
            f"{1.0:6.2f}{bfactor:6.2f}          {'C':>2}"
        )
    return "\n".join(lines) + "\n"


MINI_TSV = """\
VariationID\tName\tGeneSymbol\tClinicalSignificance
990001\tNM_000257.4(MYH7):c.28C>T (p.Arg10Cys)\tMYH7\tPathogenic
990002\tNM_000257.4(MYH7):c.59G>A (p.Val20Met)\tMYH7\tPathogenic
990003\tNM_000257.4(MYH7):c.89C>T (p.Ala30Val)\tMYH7\tBenign
990004\tNM_000257.4(MYH7):c.119G>A (p.Gly40Ser)\tMYH7\tBenign
990005\tNM_000363.5(TNNI3):c.448C>T (p.Arg150Cys)\tTNNI3\tPathogenic
990006\tNM_000363.5(TNNI3):c.478G>A (p.Gly160Ser)\tTNNI3\tBenign
"""

ENV_KEYS = (
    "CGX_AFDB_DIR",
    "CGX_CLINVAR_DIR",
    "CGX_ENRICHMENT_PATH",
    "CGX_CACHE_ROOT",
    "CGX_AUDIT_PATH",
)


@pytest.fixture()
def spine(tmp_path, monkeypatch):
    root = tmp_path
    afdb = root / "afdb"
    afdb.mkdir()
    # MYH7: AFDB-style model. TNNI3: accession known, deliberately no AFDB
    # file (it exercises the fragment fallback), supplied via tmp fragments.
    (afdb / "MYH7_P12883.pdb").write_text(_pdb_text(MYH7_SEQ))
    cvdir = root / "clinvar"
    cvdir.mkdir()
    (cvdir / "clinvar_panel_variants.tsv").write_text(MINI_TSV)
    (root / "panel_enrichment.json").write_text(
        json.dumps(
            {
                "genes": {
                    "MYH7": {"uniprot": "P12883"},
                    "TNNI3": {"uniprot": "P19429"},
                }
            }
        )
    )
    frags = root / "pdb_fragments"
    frags.mkdir()
    (frags / "fragments_index.json").write_text(
        json.dumps(
            {
                "entries": {
                    "1TST": {
                        "gene": "TNNI3",
                        "uniprot_start": 100,
                        "uniprot_end": 210,
                        "method": "X-RAY DIFFRACTION",
                        "resolution_angstrom": 1.8,
                        "mapping_source": "sifts",
                    }
                }
            }
        )
    )
    (frags / "TNNI3_P19429_1TST.pdb").write_text(
        _pdb_text(TNNI3_FRAG_SEQ, first_resid=100, bfactor=30.0)
    )

    monkeypatch.setenv("CGX_AFDB_DIR", str(afdb))
    monkeypatch.setenv("CGX_CLINVAR_DIR", str(cvdir))
    monkeypatch.setenv("CGX_ENRICHMENT_PATH", str(root / "panel_enrichment.json"))
    monkeypatch.setenv("CGX_CACHE_ROOT", str(root / "cache"))
    monkeypatch.setenv("CGX_AUDIT_PATH", str(root / "audit.jsonl"))

    import structure_mapper.main as m

    m = importlib.reload(m)
    monkeypatch.setattr(m, "FRAGMENTS_DIR", frags)
    m._load_structure.cache_clear()
    m._corpora.cache_clear()
    yield m
    m._load_structure.cache_clear()
    m._corpora.cache_clear()
    for key in ENV_KEYS:
        monkeypatch.delenv(key, raising=False)
    importlib.reload(m)  # restore default-env module state


def _client(m) -> TestClient:
    return TestClient(m.app)


# -- meta + catalog endpoints ----------------------------------------------------


def test_readyz_reports_spine(spine):
    r = _client(spine).get("/readyz")
    assert r.status_code == 200
    body = r.json()
    assert body["ready"] is True
    assert body["structures_on_disk"] == 1
    assert body["hotspot_corpus_available"] is True
    assert body["pdb_fragments"] == 1  # tmp fragments index


def test_genes_catalog(spine):
    r = _client(spine).get("/v1/structure/genes")
    assert r.status_code == 200
    assert r.json() == {"genes": ["MYH7"], "count": 1}


def test_sequence_happy_path(spine):
    r = _client(spine).get("/v1/structure/sequence/myh7")
    assert r.status_code == 200
    body = r.json()
    assert body["gene"] == "MYH7"
    assert body["uniprot"] == "P12883"
    assert body["length"] == 80
    assert body["sequence"] == MYH7_SEQ


def test_sequence_pdb_missing_404(spine):
    """TNNI3: accession resolved, AFDB file deliberately absent."""
    r = _client(spine).get("/v1/structure/sequence/TNNI3")
    assert r.status_code == 404
    assert "PDB missing" in r.json()["detail"]


def test_sequence_unknown_gene_404(spine):
    r = _client(spine).get("/v1/structure/sequence/ZZZZ")
    assert r.status_code == 404
    assert "gene unknown" in r.json()["detail"]


# -- features endpoint -------------------------------------------------------------


def test_features_happy_path_afdb(spine):
    r = _client(spine).post("/v1/structure/features", json={"gene": "myh7", "positions": [10, 999]})
    assert r.status_code == 200
    body = r.json()
    assert body["gene"] == "MYH7"
    assert body["structure_available"] is True
    assert body["structure"]["source"] == "AlphaFold DB (CC-BY 4.0)"
    assert body["structure"]["mean_plddt"] == 90.0
    assert body["hotspot_corpus"] == {
        "pathogenic_positions": 2,
        "benign_positions": 2,
        "eligible": True,
    }
    in_struct, out_of_struct = body["features"]
    assert in_struct["in_structure"] is True
    assert in_struct["position"] == 10
    assert in_struct["aa"] == MYH7_SEQ[9]
    assert in_struct["plddt"] == 90.0
    assert in_struct["relative_sasa"] is not None
    assert in_struct["hotspot"] is not None
    assert out_of_struct == {"position": 999, "in_structure": False}
    # audit: ok outcome, one line
    lines = spine.audit.path.read_text().strip().splitlines()
    rec = json.loads(lines[-1])
    assert rec["event"] == "features" and rec["outcome"] == "ok"
    assert rec["detail"]["corpus_p"] == 2 and rec["detail"]["corpus_b"] == 2


def test_features_fragment_fallback_experimental_semantics(spine):
    """TNNI3 position 150: no AFDB model -> experimental fragment, with the
    honesty contract: pLDDT stays null, B-factor surfaced as experimental."""
    r = _client(spine).post("/v1/structure/features", json={"gene": "TNNI3", "positions": [150]})
    assert r.status_code == 200
    body = r.json()
    assert body["structure_available"] is True
    assert body["structure"]["experimental"] is True
    assert body["structure"]["source"].startswith("PDB experimental")
    assert body["structure"]["method"] == "X-RAY DIFFRACTION"
    assert body["structure"]["resolution_angstrom"] == 1.8
    feat = body["features"][0]
    assert feat["in_structure"] is True
    assert feat["plddt"] is None  # never fabricated for experimental data
    assert feat["b_factor"] == 30.0
    assert feat["experimental"]["bfactor_semantics"] == "experimental_b_factor"
    assert feat["experimental"]["edge_caveat"] is False  # 50 residues from edges


def test_features_unavailable_gene(spine):
    r = _client(spine).post("/v1/structure/features", json={"gene": "ZZZZ", "positions": [10]})
    assert r.status_code == 200
    body = r.json()
    assert body["structure_available"] is False
    assert body["features"] == []
    assert "make download-afdb" in body["note"]
    lines = spine.audit.path.read_text().strip().splitlines()
    rec = json.loads(lines[-1])
    assert rec["outcome"] == "unavailable"
