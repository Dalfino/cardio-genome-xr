"""ClinVar-derived labeled position corpora for the 3D hotspot score.

Reads the panel-filtered ClinVar TSV (scripts/download_clinvar.py output) and
extracts, per gene, the set of UniProt residue positions with missense
variants labeled Pathogenic/Likely_pathogenic vs Benign/Likely_benign.

Extraction is deliberately conservative:
- only rows whose Name carries a clean single-residue missense p. notation
  (p.Arg403Gln); truncating/indel/other syntaxes are ignored for hotspots;
- conflicting labels for the same position keep the STRICTER class
  (pathogenic wins over benign — conservative toward caution);
- two-star status is NOT required here (hotspot corpora are features, not
  gold labels; the benchmark keeps its stricter rule).
"""

from __future__ import annotations

import re
from pathlib import Path

_MISSENSE = re.compile(r"\(p\.([A-Z][a-z]{2})(\d+)([A-Z][a-z]{2})\)")
_PATH_RE = re.compile(r"Pathogenic", re.I)
_BENIGN_RE = re.compile(r"Benign", re.I)
# significance values containing both (e.g. "Pathogenic/Likely pathogenic",
# "Benign/Likely benign") are handled by checking pathogenic first.
_CONFLICT_RE = re.compile(r"Pathogenic.*Benign|Benign.*Pathogenic", re.I)


def parse_missense_position(name: str) -> int | None:
    m = _MISSENSE.search(name or "")
    if not m:
        return None
    wt, pos, mt = m.group(1), int(m.group(2)), m.group(3)
    if wt == mt:  # synonymous p.Gly12Gly — not a missense
        return None
    return pos


def significance_class(significance: str) -> str | None:
    s = (significance or "").strip()
    if not s or _CONFLICT_RE.search(s):
        return None  # conflicting — drop the row entirely
    if _PATH_RE.search(s):
        return "pathogenic"
    if _BENIGN_RE.search(s):
        return "benign"
    return None  # VUS / conflicting / unknown


def build_gene_corpora(tsv_path: Path) -> dict[str, dict[str, list[int]]]:
    """Scan the panel TSV once; return {gene: {"pathogenic": [...], "benign": [...]}}."""
    corpora: dict[str, dict[str, list[int]]] = {}
    if not tsv_path.exists():
        return corpora
    with tsv_path.open(encoding="utf-8") as fh:
        header = fh.readline().rstrip("\n").split("\t")
        idx = {name: i for i, name in enumerate(header)}
        i_gene, i_name, i_sig = idx["GeneSymbol"], idx["Name"], idx["ClinicalSignificance"]
        for line in fh:
            fields = line.rstrip("\n").split("\t")
            if len(fields) <= max(i_gene, i_name, i_sig):
                continue
            klass = significance_class(fields[i_sig])
            pos = parse_missense_position(fields[i_name])
            if klass is None or pos is None:
                continue
            gene = fields[i_gene]
            corpora.setdefault(gene, {"pathogenic": [], "benign": []})[klass].append(pos)
    # de-duplicate positions inside each corpus (one position counts once)
    for gene in corpora:
        for klass in ("pathogenic", "benign"):
            corpora[gene][klass] = sorted(set(corpora[gene][klass]))
    return corpora
