"""Minimal PDB parser for AlphaFold DB structures (no external deps).

AlphaFold DB conventions we rely on:
- one model, all heavy atoms, no hydrogens;
- residue numbering is 1:1 with UniProt positions;
- pLDDT is stored in the B-factor (columns 61-66) of every atom line.
"""

from __future__ import annotations

from dataclasses import dataclass, field

THREE_TO_ONE = {
    "ALA": "A",
    "ARG": "R",
    "ASN": "N",
    "ASP": "D",
    "CYS": "C",
    "GLN": "Q",
    "GLU": "E",
    "GLY": "G",
    "HIS": "H",
    "ILE": "I",
    "LEU": "L",
    "LYS": "K",
    "MET": "M",
    "PHE": "F",
    "PRO": "P",
    "SER": "S",
    "THR": "T",
    "TRP": "W",
    "TYR": "Y",
    "VAL": "V",
}

# Chothia-style van der Waals radii per element (Angstrom)
VDW_RADII = {"C": 1.70, "N": 1.55, "O": 1.52, "S": 1.80, "P": 1.80}
DEFAULT_RADIUS = 1.70


@dataclass
class Structure:
    gene: str
    uniprot: str
    ca_resid: list[int] = field(default_factory=list)  # 1-based UniProt position
    ca_aa: list[str] = field(default_factory=list)  # one-letter code
    ca_coord: list[tuple[float, float, float]] = field(default_factory=list)
    ca_plddt: list[float] = field(default_factory=list)
    atom_resid: list[int] = field(default_factory=list)  # all heavy atoms
    atom_element: list[str] = field(default_factory=list)
    atom_coord: list[tuple[float, float, float]] = field(default_factory=list)

    @property
    def length(self) -> int:
        return len(self.ca_resid)

    def sequence(self) -> str:
        return "".join(self.ca_aa)

    def mean_plddt(self) -> float:
        return sum(self.ca_plddt) / len(self.ca_plddt) if self.ca_plddt else 0.0


def parse_pdb_text(text: str, gene: str = "", uniprot: str = "") -> Structure:
    st = Structure(gene=gene, uniprot=uniprot)
    seen_ca: set[int] = set()
    for line in text.splitlines():
        if not line.startswith(("ATOM  ", "HETATM")):
            continue
        try:
            resname = line[17:20].strip()
            resid = int(line[22:26])
            x, y, z = float(line[30:38]), float(line[38:46]), float(line[46:54])
            element = line[76:78].strip() or resname[0]
            bfactor = float(line[60:66])
        except (ValueError, IndexError):
            continue
        aa = THREE_TO_ONE.get(resname)
        if aa is None:
            continue
        st.atom_resid.append(resid)
        st.atom_element.append(element)
        st.atom_coord.append((x, y, z))
        if line[12:16].strip() == "CA" and resid not in seen_ca:
            seen_ca.add(resid)
            st.ca_resid.append(resid)
            st.ca_aa.append(aa)
            st.ca_coord.append((x, y, z))
            st.ca_plddt.append(bfactor)
    return st


def parse_pdb_file(path, gene: str = "", uniprot: str = "") -> Structure:
    from pathlib import Path

    p = Path(path)
    return parse_pdb_text(p.read_text(encoding="utf-8"), gene=gene, uniprot=uniprot)
