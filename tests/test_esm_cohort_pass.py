"""Tests for the ESM-2 cohort pass kernel logic (torch-free parts).

The window rule is the methodological core of the cohort pass — these tests
pin its exact semantics (centering, termini clipping, full-protein case) so
the Kaggle kernel cannot silently drift from the pre-registered protocol in
scripts/kaggle/esm2_cohort_pass.py.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "scripts" / "kaggle" / "esm2_cohort_pass.py"

spec = importlib.util.spec_from_file_location("esm2_cohort_pass", SCRIPT)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


class TestWindowFor:
    def test_short_protein_full_sequence(self):
        # protein shorter than window -> whole protein, no clipping
        assert mod.window_for(5, 100) == (0, 100)
        assert mod.window_for(100, 100) == (0, 100)
        assert mod.window_for(1, 1022) == (0, 1022)

    def test_exact_window_boundary_is_full(self):
        # len == WINDOW -> full protein (<= WINDOW means full)
        assert mod.window_for(1, mod.WINDOW) == (0, mod.WINDOW)
        assert mod.window_for(mod.WINDOW, mod.WINDOW) == (0, mod.WINDOW)

    def test_centering_interior(self):
        # long protein, variant far from both termini -> centered window
        L = 5000
        pos = 2500
        start0, wlen = mod.window_for(pos, L)
        assert wlen == mod.WINDOW
        assert start0 == pos - 1 - (mod.WINDOW - 1) // 2
        # variant sits at token index pos - start0 inside the window
        tok_idx = pos - start0
        # left context + variant + right context == wlen, and the split
        # matches the pre-registered centering (floor left, ceil right)
        left = tok_idx - 1
        right = wlen - tok_idx
        assert left == (mod.WINDOW - 1) // 2
        assert left + 1 + right == wlen
        assert right == mod.WINDOW - 1 - (mod.WINDOW - 1) // 2

    def test_n_terminus_clip(self):
        # variant near N-terminus -> window pinned at 0
        L = 5000
        pos = 10
        start0, wlen = mod.window_for(pos, L)
        assert (start0, wlen) == (0, mod.WINDOW)
        assert pos - start0 == pos  # token index == residue index

    def test_c_terminus_clip(self):
        # variant near C-terminus -> window pinned at L - WINDOW
        L = 5000
        pos = L - 3
        start0, wlen = mod.window_for(pos, L)
        assert (start0, wlen) == (L - mod.WINDOW, mod.WINDOW)

    def test_window_never_out_of_bounds(self):
        for L in (1023, 1500, 34350):
            for pos in (1, 2, L // 2, L - 1, L):
                start0, wlen = mod.window_for(pos, L)
                assert 0 <= start0 <= L - wlen
                assert start0 < pos <= start0 + wlen  # variant inside window

    def test_token_index_matches_golden_convention(self):
        # for full-length proteins the token index must equal the residue
        # position (CLS at 0) — identical to the golden-pass indexing
        for pos in (1, 149, 628, 1022):
            start0, _ = mod.window_for(pos, 1022)
            assert pos - start0 == pos


class TestLoadCohort:
    def test_fasta_header_styles(self, tmp_path: Path):
        # both GENE_UNIPROT and GENE|acc|len=N styles key on gene
        f = tmp_path / "cohort_sequences.fasta"
        f.write_text(">MYH7_P12883\nMK\n>ACTA2|P62736|len=377\nAR\n")
        seqs = mod.read_fasta(f)
        assert set(seqs) == {"MYH7", "ACTA2"}
        assert seqs["MYH7"] == "MK"

    def test_load_cohort_chunks(self, tmp_path: Path):
        d = tmp_path
        (d / "cohort_sequences.fasta").write_text(">TTR_P02766\nACDE\n")
        (d / "chunk_TTR.json").write_text(
            json.dumps(
                {
                    "gene": "TTR",
                    "variants": [
                        {
                            "variation_id": "1",
                            "vcv": "VCV1",
                            "bucket": "train",
                            "label": "PLP",
                            "pos_uniprot": 2,
                            "wt": "C",
                            "mt": "D",
                            "pos_mane": 2,
                            "two_star": False,
                        }
                    ],
                }
            )
        )
        seqs, by_gene = mod.load_cohort(d)
        assert seqs == {"TTR": "ACDE"}
        assert list(by_gene) == ["TTR"]
        assert by_gene["TTR"][0]["wt"] == "C"


class TestProtocolConstants:
    def test_window_within_token_budget(self):
        # 1022 residues + <cls> + <eos> == 1024 tokens == trained range
        assert mod.WINDOW + 2 == 1024

    def test_model_is_the_registered_primary(self):
        assert mod.MODEL_ID == "facebook/esm2_t36_3B_UR50D"


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-v"]))
