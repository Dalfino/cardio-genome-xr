"""Hermetic mini-spine fixtures for the orchestrator E2E suite (CI-runnable).

Philosophy (honest fixtures — no fabrication claims):
- Structures: synthetic AlphaFold-format PDBs whose SEQUENCES are the REAL
  committed UniProt sequences (data/gene_panel/uniprot_sequences.json), so
  coordinate truth (wt-aa at the claimed position) is real. Coordinates and
  pLDDT are synthetic plumbing values (uniform 90.0 B-factor).
- ESM score rows + the golden frequency row: copied VERBATIM (raw JSONL
  lines / dict objects) from the committed real artifacts — no invented
  scores, no invented allele frequencies.
- ClinVar panel TSV: real-format mini table. Rows mirroring real records
  keep their real VariationIDs and public facts; synthetic corpus-plumbing
  rows use obviously-synthetic 9900xx IDs.
- The strict drift-guard parity suite (test_orchestrator.py) still runs on
  the FULL real spine in the data environment; this suite keeps the serving
  path exercised on every push, including CI's data-light fresh clones.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

SVC = Path(__file__).resolve().parents[1]
REPO_ROOT = SVC.parents[1]
for p in (
    SVC,
    REPO_ROOT / "packages" / "cgen-core",
    REPO_ROOT / "services" / "esm-scorer",
    REPO_ROOT / "services" / "structure-mapper",
    REPO_ROOT / "services" / "splice-scorer",
    REPO_ROOT / "services" / "variant-ingest",
    REPO_ROOT / "services" / "acmg-aggregator",
    REPO_ROOT / "services" / "report-builder",
    REPO_ROOT / "scripts",
):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from orchestrator.pipeline import Orchestrator  # noqa: E402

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

# Genes carried by the mini spine (real symbols, real accessions).
# TPM1 is enriched but deliberately has NO mini structure: it exercises the
# honest structure-absent path plus the real-sequence stub-ESM path.
MINI_GENES = {
    "MYH7": "P12883",
    "TNNI3": "P19429",
    "TPM1": "P09493",
}
MINI_STRUCTURED_GENES = {"MYH7", "TNNI3"}

# Real committed golden variants reused here (eval/golden_sets/golden50.json).
MYH7_R403Q = {
    "id": "SEED-001",
    "hgvs": "NM_000257.4:c.1208G>A",
    "protein": "p.Arg403Gln",
    "expected_gene": "MYH7",
    "condition": "HCM",
}
TNNI3_R192H = {
    "id": "CV-12424",
    "hgvs": "NM_000363.5:c.575G>A",
    "protein": None,  # golden row carries no p. — ClinVar TSV join must fire
    "expected_gene": "TNNI3",
    "condition": "Pathogenic",
}


def _mini_pdb_text(sequence: str) -> str:
    """Synthetic AFDB-format PDB: one CA atom per residue, pLDDT 90 B-factor.

    Residues are laid out on a spread lattice so neighbor-distance math
    (SASA, hotspots) sees non-degenerate geometry. Fixed-width columns
    follow the exact slices structure_mapper.pdb.parse_pdb_text reads.
    """
    lines = []
    for i, aa in enumerate(sequence, start=1):
        x = (i % 17) * 3.9 + (i // 289) * 1.1
        y = ((i * 7) % 23) * 3.7
        z = ((i * 13) % 19) * 4.1
        lines.append(
            f"ATOM  {i:5d} {'CA':>4} {ONE_TO_THREE[aa]:>3} "
            f"{'A'}{i:4d}{' '}   {x:8.3f}{y:8.3f}{z:8.3f}"
            f"{1.0:6.2f}{90.0:6.2f}          {'C':>2}"
        )
    return "\n".join(lines) + "\n"


def _real_esm_lines() -> list[str]:
    """Raw JSONL lines (verbatim) for the two mini-spine variants."""
    want = {("MYH7|real", 403, "R", "Q"), ("TNNI3|real", 192, "R", "H")}
    out = []
    src = REPO_ROOT / "eval/exports/esm2_scores.jsonl"
    for line in src.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        key = (r.get("protein"), r.get("position"), r.get("wt"), r.get("mt"))
        if key in want:
            out.append(line)
    # >2 lines when a key repeats (seed + ClinVar row of the same variant);
    # the pipeline loader is last-wins on (protein, position, wt, mt).
    assert len(out) >= 2, f"expected >=2 real ESM rows, found {len(out)}"
    return out


def _real_freq_row() -> dict:
    """The committed real gnomAD row for SEED-001, verbatim."""
    doc = json.loads((REPO_ROOT / "eval/reports/golden_frequencies.json").read_text())
    for row in doc["rows"]:
        if row.get("id") == "SEED-001":
            return row
    raise AssertionError("SEED-001 frequency row missing from committed artifacts")


MINI_CLINVAR_TSV = """\
VariationID\tName\tGeneSymbol\tClinicalSignificance
14087\tNM_000257.4(MYH7):c.1208G>A (p.Arg403Gln)\tMYH7\tPathogenic
14089\tNM_000257.4(MYH7):c.1357C>T (p.Arg453Cys)\tMYH7\tPathogenic
14122\tNM_000257.4(MYH7):c.1322C>T (p.Thr441Met)\tMYH7\tPathogenic
12424\tNM_000363.5(TNNI3):c.575G>A (p.Arg192His)\tTNNI3\tPathogenic
990001\tNM_000257.4(MYH7):c.1987C>T (p.Arg663Cys)\tMYH7\tBenign
990002\tNM_000363.5(TNNI3):c.394C>T (p.Arg132Cys)\tTNNI3\tBenign
"""


@pytest.fixture(scope="session")
def mini_spine(tmp_path_factory) -> Path:
    """A repo-shaped mini data spine rooted in a session tmp directory."""
    root = tmp_path_factory.mktemp("mini_spine")
    seqs = json.loads((REPO_ROOT / "data/gene_panel/uniprot_sequences.json").read_text())

    # data/gene_panel — real panel shape, two genes
    panel = {
        "panel": "cardio-xr-mini-spine (test fixture)",
        "genes": [
            {
                "symbol": "MYH7",
                "name": "Myosin Heavy Chain 7",
                "categories": ["HCM", "DCM", "RCM"],
                "inheritance": ["AD"],
                "tier": 1,
                "notes": "mini-spine fixture entry (real symbol/accession)",
            },
            {
                "symbol": "TNNI3",
                "name": "Troponin I3, Cardiac Type",
                "categories": ["HCM", "RCM"],
                "inheritance": ["AD"],
                "tier": 1,
                "notes": "mini-spine fixture entry (real symbol/accession)",
            },
            {
                "symbol": "TPM1",
                "name": "Tropomyosin 1",
                "categories": ["HCM", "DCM"],
                "inheritance": ["AD"],
                "tier": 1,
                "notes": "mini-spine fixture entry; deliberately structure-absent",
            },
        ],
    }
    gp = root / "data/gene_panel"
    gp.mkdir(parents=True)
    (gp / "panel_v1.json").write_text(json.dumps(panel, indent=2))
    (gp / "panel_enrichment.json").write_text(
        json.dumps(
            {
                "genes": {
                    gene: {
                        "uniprot": acc,
                        "mane_transcript": {
                            "MYH7": "NM_000257.3",
                            "TNNI3": "NM_000363.4",
                            "TPM1": "NM_001018005.4",
                        }[gene],
                    }
                    for gene, acc in MINI_GENES.items()
                }
            },
            indent=2,
        )
    )
    assert set(json.loads((gp / "panel_enrichment.json").read_text())["genes"]) == set(MINI_GENES)

    # data/afdb — real sequences, synthetic coordinates (TPM1 intentionally
    # left out: no file, so the honest structure-absent path is exercised)
    afdb = root / "data/afdb"
    afdb.mkdir(parents=True)
    for gene in MINI_STRUCTURED_GENES:
        (afdb / f"{gene}_{MINI_GENES[gene]}.pdb").write_text(_mini_pdb_text(seqs[MINI_GENES[gene]]))

    # data/clinvar — real-format mini panel TSV
    cvdir = root / "data/clinvar"
    cvdir.mkdir(parents=True)
    (cvdir / "clinvar_panel_variants.tsv").write_text(MINI_CLINVAR_TSV)

    # eval/exports — VERBATIM real ESM rows (glob target of _ensure_loaded)
    ex = root / "eval/exports"
    ex.mkdir(parents=True)
    (ex / "esm2_scores_fixt.jsonl").write_text("\n".join(_real_esm_lines()) + "\n")

    # eval/reports — VERBATIM real golden frequency row
    rp = root / "eval/reports"
    rp.mkdir(parents=True)
    (rp / "golden_frequencies.json").write_text(json.dumps({"rows": [_real_freq_row()]}, indent=2))
    return root


@pytest.fixture()
def mini_orch(mini_spine) -> Orchestrator:
    o = Orchestrator(repo_root=mini_spine)
    o._ensure_loaded()
    return o
