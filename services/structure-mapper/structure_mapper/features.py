"""Per-residue structural features: pLDDT, relative SASA, 3D hotspot score.

All pure-numpy CPU work (brief 3.2): Shrake-Rupley SASA with a KD-tree
neighbor search, Tien et al. (2013) theoretical maxima for relative values,
and a Gaussian kernel-density pathogenic-vs-benign score in 3D around the
query residue.

Honesty rules:
- relative SASA of a residue with zero parsed atoms is reported as None;
- hotspot score is None unless BOTH labeled corpora exist for the gene
  (a lone pathogenic corpus would inflate scores silently — not acceptable).
"""

from __future__ import annotations

import math

import numpy as np
from scipy.spatial import cKDTree

# Tien et al. 2013, max solvent-accessible surface of residue in extended
# (Gly-X-Gly) conformation, A^2
TIEN_MAX_ASA = {
    "A": 129.0,
    "R": 274.5,
    "N": 195.1,
    "D": 193.1,
    "C": 166.6,
    "Q": 225.6,
    "E": 223.1,
    "G": 84.7,
    "H": 224.9,
    "I": 197.7,
    "L": 201.6,
    "K": 236.3,
    "M": 224.6,
    "F": 240.5,
    "P": 154.5,
    "S": 155.1,
    "T": 172.9,
    "W": 288.8,
    "Y": 276.5,
    "V": 174.2,
}

from .pdb import DEFAULT_RADIUS, VDW_RADII, Structure  # noqa: E402


def _sphere_points(n_points: int) -> np.ndarray:
    """Fibonacci/golden-spiral points on the unit sphere (deterministic)."""
    i = np.arange(n_points, dtype=float)
    phi = np.arccos(np.clip(1.0 - 2.0 * (i + 0.5) / n_points, -1.0, 1.0))
    theta = math.pi * (1.0 + 5.0**0.5) * i
    return np.stack([np.cos(theta) * np.sin(phi), np.sin(theta) * np.sin(phi), np.cos(phi)], axis=1)


def shrake_rupley_sasa(
    coords: np.ndarray, elements: list[str], probe: float = 1.4, n_points: int = 64
) -> np.ndarray:
    """Per-atom SASA (A^2). coords (n,3); elements n strings."""
    n = len(coords)
    if n == 0:
        return np.zeros(0)
    radii = np.array([VDW_RADII.get(e, DEFAULT_RADIUS) for e in elements])
    sp = _sphere_points(n_points)
    tree = cKDTree(coords)
    max_r = float(radii.max())
    out = np.zeros(n)
    for i in range(n):
        r_i = radii[i] + probe
        cutoff = r_i + max_r + probe
        nb = tree.query_ball_point(coords[i], cutoff)
        nb = [j for j in nb if j != i]
        if not nb:
            out[i] = 4.0 * math.pi * r_i * r_i
            continue
        points = coords[i][None, :] + r_i * sp  # (P,3)
        nb_idx = np.array(nb)
        d = np.linalg.norm(points[None, :, :] - coords[nb_idx][:, None, :], axis=2)
        blocked = (d < (radii[nb_idx] + probe)[:, None]).any(axis=0)
        out[i] = (~blocked).sum() / n_points * 4.0 * math.pi * r_i * r_i
    return out


def residue_sasa(st: Structure) -> dict[int, float]:
    """Absolute SASA per residue (summed over the residue's atoms)."""
    if not st.atom_resid:
        return {}
    coords = np.asarray(st.atom_coord, dtype=float)
    per_atom = shrake_rupley_sasa(coords, st.atom_element)
    acc: dict[int, float] = {}
    for resid, val in zip(st.atom_resid, per_atom):
        acc[resid] = acc.get(resid, 0.0) + float(val)
    return acc


def relative_sasa(st: Structure) -> dict[int, float | None]:
    """Relative SASA per residue in [0, 1+] (absolute / Tien max)."""
    absolute = residue_sasa(st)
    rel: dict[int, float | None] = {}
    for resid, aa in zip(st.ca_resid, st.ca_aa):
        total = absolute.get(resid)
        mx = TIEN_MAX_ASA.get(aa)
        rel[resid] = round(total / mx, 4) if (total is not None and mx) else None
    return rel


def plddt_map(st: Structure) -> dict[int, float]:
    return {resid: round(v, 2) for resid, v in zip(st.ca_resid, st.ca_plddt)}


def hotspot_score(
    st: Structure,
    position: int,
    pathogenic_positions: list[int],
    benign_positions: list[int],
    sigma: float = 8.0,
    count_radius: float = 12.0,
    eps: float = 0.05,
) -> dict | None:
    """Gaussian-KDE pathogenic-vs-benign density contrast at `position` (1-based).

    Returns None if either corpus is empty or the position is not in the
    structure. `score` > 0 means pathogenic variants cluster closer in 3D
    than benign ones; it is a FEATURE, not a classification.
    """
    if not pathogenic_positions or not benign_positions:
        return None
    index = {r: i for i, r in enumerate(st.ca_resid)}
    if position not in index:
        return None
    coords = np.asarray(st.ca_coord, dtype=float)
    q = coords[index[position]]

    # LEAVE-ONE-OUT: the query variant's own position is excluded from both
    # corpora. Otherwise a benchmark variant would carry its own ClinVar label
    # inside its own feature (leakage) — not acceptable.
    pathogenic = [p for p in pathogenic_positions if p != position]
    benign = [b for b in benign_positions if b != position]
    if not pathogenic or not benign:
        return None

    def density(positions: list[int]) -> tuple[float, int]:
        idxs = [index[p] for p in positions if p in index]
        if not idxs:
            return 0.0, 0
        d = np.linalg.norm(coords[idxs] - q, axis=1)
        dens = float(np.exp(-(d**2) / (2 * sigma * sigma)).sum())
        nearby = int((d <= count_radius).sum())
        return dens, nearby

    dp, p_near = density(pathogenic)
    db, b_near = density(benign)
    score = math.log((dp + eps) / (db + eps))
    return {
        "score": round(score, 4),
        "pathogenic_density": round(dp, 4),
        "benign_density": round(db, 4),
        "pathogenic_within_12a": p_near,
        "benign_within_12a": b_near,
        "sigma_a": sigma,
        "corpus": {
            "pathogenic": len(pathogenic_positions),
            "benign": len(benign_positions),
            "leave_one_out": True,
        },
    }


def min_distance_to_positions(
    st: Structure, position: int, other_positions: list[int]
) -> float | None:
    """Euclidean distance (A) from `position` to the nearest of `other_positions`."""
    index = {r: i for i, r in enumerate(st.ca_resid)}
    if position not in index or not other_positions:
        return None
    coords = np.asarray(st.ca_coord, dtype=float)
    idxs = [index[p] for p in other_positions if p in index]
    if not idxs:
        return None
    d = np.linalg.norm(coords[idxs] - coords[index[position]], axis=1)
    return round(float(d.min()), 2)
