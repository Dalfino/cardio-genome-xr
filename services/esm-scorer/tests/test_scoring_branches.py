"""esm-scorer branch tests: backend dispatch + honest validation errors.

The real HfEsmBackend (torch path) is excluded from coverage by pragma —
GPU-host-only, validated by recorded Kaggle passes. These tests pin the
dispatch contract and the no-logprob honesty branch instead.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT / "packages" / "cgen-core"))
sys.path.insert(0, str(REPO_ROOT / "services" / "esm-scorer"))

from esm_scorer.main import build_backend  # noqa: E402
from esm_scorer.scoring import (  # noqa: E402
    DeterministicStubBackend,
    ValidationError,
    score_variant,
)


class _BackendMissingLogprob:
    """Minimal honest backend contract breach for the error-branch test."""

    name = "fake-missing-logprob"
    model_version = "test"
    is_stub = True

    def logprobs_at(self, sequence: str, position: int) -> dict[str, float]:
        return {"A": -1.0}  # wt present, mt absent


def test_score_variant_raises_when_backend_lacks_logprob():
    with pytest.raises(ValidationError, match="no logprob"):
        score_variant(
            _BackendMissingLogprob(),
            "MSTAQKGLRW",
            3,
            "T",  # wt matches sequence[2]; backend returns only "A" -> wt missing
            "A",
            protein="TEST|branch",
        )


def test_build_backend_stub_default(monkeypatch):
    monkeypatch.delenv("CGX_ESM_BACKEND", raising=False)
    backend = build_backend()
    assert isinstance(backend, DeterministicStubBackend)
    assert backend.is_stub is True


def test_build_backend_hf_requires_torch(monkeypatch):
    """hf: spec must fail fast (never silently fall back) without torch."""
    monkeypatch.setenv("CGX_ESM_BACKEND", "hf:facebook/esm2_t36_3B_UR50D")
    # Force ImportError deterministically even on hosts that have torch.
    monkeypatch.setitem(sys.modules, "torch", None)
    monkeypatch.setitem(sys.modules, "transformers", None)
    with pytest.raises(RuntimeError, match="torch"):
        build_backend()


def test_build_backend_unknown_spec_rejected(monkeypatch):
    monkeypatch.setenv("CGX_ESM_BACKEND", "quantum")
    with pytest.raises(RuntimeError, match="unknown CGX_ESM_BACKEND"):
        build_backend()
