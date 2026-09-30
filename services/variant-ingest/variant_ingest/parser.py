"""Pure offline parsers for HGVS and VCF inputs (no network, no side effects)."""

from __future__ import annotations

import re

# --- grammars (strict: parser never evaluates input, only matches) ---

_HGVS_RE = re.compile(
    r"^(?P<reference>[A-Za-z0-9_:.]+?)\s*[:：]\s*"
    r"(?P<kind>[cgmnpr])\.(?P<change>.+)$"
)
# Position token: plain (1208), intronic offset (2146-2, 123+5), 3'UTR (*99)
_POS = r"\d+(?:[+-]\d+|\*\d+)?"
_SUB_RE = re.compile(rf"^(?P<pos>{_POS})(?P<from>[ACGTUN])>(?P<to>[ACGTUN])$", re.I)
_DEL_RE = re.compile(rf"^(?P<start>{_POS})(?:_(?P<end>{_POS}))?del(?P<seq>[ACGTUN]*)$", re.I)
_DUP_RE = re.compile(rf"^(?P<start>{_POS})(?:_(?P<end>{_POS}))?dup$", re.I)
_INS_RE = re.compile(rf"^(?P<start>{_POS})_(?P<end>{_POS})ins(?P<seq>[ACGTUN]+)$", re.I)
_DELINS_RE = re.compile(rf"^(?P<start>{_POS})(?:_(?P<end>{_POS}))?delins(?P<seq>[ACGTUN]+)$", re.I)

VCF_COLUMNS = ["chrom", "pos", "id", "ref", "alt", "qual", "filter", "info"]
ALLELE_RE = re.compile(r"^[ACGTNacgtn]+$")


def classify_hgvs_change(change: str) -> str:
    """Map an HGVS change token to a variant-type label."""
    c = change.strip()
    if _SUB_RE.match(c):
        return "substitution"
    if _DELINS_RE.match(c):
        return "delins"
    if _DEL_RE.match(c):
        return "deletion"
    if _DUP_RE.match(c):
        return "duplication"
    if _INS_RE.match(c):
        return "insertion"
    return "other"


def parse_hgvs(hgvs: str) -> dict:
    """Parse an HGVS string into a structured record.

    Returns dict with: reference, kind (c/g/m/p/r/n), change, variant_type,
    transcript (when reference is an NM_/NR_/ENST accession), reference_version.
    Raises ValueError on malformed input (strict grammar, capped length).
    """
    if not isinstance(hgvs, str) or not (3 <= len(hgvs) <= 120):
        raise ValueError("hgvs string must be 3-120 characters")
    m = _HGVS_RE.match(hgvs.strip())
    if not m:
        raise ValueError(f"not parseable as HGVS: {hgvs!r}")
    reference, kind, change = m.group("reference"), m.group("kind").lower(), m.group("change")

    record = {
        "reference": reference,
        "reference_version": None,
        "kind": kind,
        "change": change,
        "variant_type": classify_hgvs_change(change),
    }
    acc = re.match(r"^(?P<acc>N[MR]_[\d.]+|ENST[\d.]+)$", reference)
    if acc:
        version = None
        if "." in reference:
            base, _, ver = reference.rpartition(".")
            if ver.isdigit():
                version = int(ver)
                reference = base
        record["transcript"] = reference
        record["reference_version"] = version
    if kind == "p":
        record["variant_type"] = "protein"

    # Sanity: c./n. changes must beDNA-ish tokens we recognize
    if kind in ("c", "n", "g", "m") and record["variant_type"] == "other":
        raise ValueError(f"unrecognized {kind}. change token: {change!r}")
    return record


def parse_vcf_row(row: str) -> dict:
    """Parse one VCF data line (tab- or space-separated) into a record.

    Raises ValueError on malformed rows; symbolic alt alleles are parsed but
    flagged 'symbolic'.
    """
    if not isinstance(row, str) or len(row) > 500:
        raise ValueError("vcf row too long")
    line = row.strip()
    if not line or line.startswith("#"):
        raise ValueError("empty or comment vcf row")
    parts = re.split(r"[\t ]+", line)
    if len(parts) < 5:
        raise ValueError(f"vcf row needs >=5 fields, got {len(parts)}")
    chrom, pos, vid, ref, alt = parts[:5]
    if not chrom:
        raise ValueError("missing chrom")
    if not pos.isdigit() or int(pos) < 1:
        raise ValueError(f"pos must be a positive integer: {pos!r}")
    symbolic = alt.startswith("<") or re.search(r"[\[\]]", alt) is not None
    if not symbolic:
        if not ALLELE_RE.match(ref):
            raise ValueError(f"invalid REF allele: {ref!r}")
        for allele in alt.split(","):
            if not ALLELE_RE.match(allele):
                raise ValueError(f"invalid ALT allele: {allele!r}")
    return {
        "chrom": chrom,
        "pos": int(pos),
        "id": vid if vid != "." else None,
        "ref": ref.upper(),
        "alt": alt.upper(),
        "symbolic": symbolic,
        "format": "vcf",
    }
