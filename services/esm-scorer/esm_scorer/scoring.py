"""esm-scorer — ESM-2 zero-shot variant effect (masked-marginal LLR), port 8203.

Backend contract: a backend turns (sequence, 1-based position) into log-probs
over the 20 amino acids at that position (one masked forward pass). The scorer
then computes LLR = log P(mutant) - log P(wild-type) for the requested pair.

Two backends ship:
- HfEsmBackend            real ESM-2 via transformers/torch (GPU box or Kaggle T4).
- DeterministicStubBackend offline, sha256-seeded, ALWAYS labeled is_stub=true.
  Stub scores are plumbing tests only — they must never enter a benchmark
  table (the eval gate asserts this labeling).

Scores are cached per (backend, model version, protein, position, wt, mt) in the
content-addressed DiskCache so an interrupted Kaggle session never re-runs a
finished pass (brief 3.2: "cache forever").
"""

from __future__ import annotations

import hashlib
import math
from typing import Protocol

from cgen_core.caching import DiskCache

AA20 = frozenset("ACDEFGHIKLMNPQRSTVWY")


class ValidationError(ValueError):
    """Raised when a requested variant is inconsistent with the sequence."""


def validate_variant(sequence: str, position: int, wt: str, mt: str) -> str:
    """Normalize + validate a missense request. Returns the uppercase sequence."""
    seq = (sequence or "").upper().replace(" ", "").replace("\n", "")
    if position < 1 or position > len(seq):
        raise ValidationError(f"position {position} outside sequence (len={len(seq)})")
    w, m = wt.upper(), mt.upper()
    if len(w) != 1 or len(m) != 1 or w not in AA20 or m not in AA20:
        raise ValidationError(f"residues must be single amino acids, got wt={wt!r} mt={mt!r}")
    if w == m:
        raise ValidationError("wild-type and mutant residues are identical")
    observed = seq[position - 1]
    if observed != w:
        raise ValidationError(
            f"sequence has {observed} at position {position}, variant claims wt={w}"
        )
    return seq


def sha8(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:8]


class EsmBackend(Protocol):
    name: str
    model_version: str
    is_stub: bool

    def logprobs_at(self, sequence: str, position: int) -> dict[str, float]:
        """Log-probabilities over amino acids at `position` (1-based)."""
        ...


class DeterministicStubBackend:
    """Offline backend: sha256-seeded pseudo-logprobs, fully deterministic.

    Exists so the service, cache, API and pipeline tests run without torch.
    Every score it produces carries is_stub=true; benchmarks refuse them.
    """

    name = "deterministic-stub"
    model_version = "stub-v1"
    is_stub = True

    def logprobs_at(self, sequence: str, position: int) -> dict[str, float]:
        seed = hashlib.sha256(f"{self.model_version}|{sequence}|{position}".encode()).digest()
        # 20 pseudo-logits in [-6, 0), softmax-normalized -> honest-looking but fake
        logits = {aa: -6.0 * (seed[i] / 255.0) for i, aa in enumerate(sorted(AA20))}
        mx = max(logits.values())
        exp = {aa: math.exp(v - mx) for aa, v in logits.items()}
        z = sum(exp.values())
        return {aa: math.log(e / z) for aa, e in exp.items()}


class HfEsmBackend:  # pragma: no cover — GPU-host code (torch+transformers)
    """Real ESM-2 masked-marginal backend (transformers + torch, lazy import).

    Excluded from coverage honestly: it only runs on a GPU host (Kaggle T4
    for esm2_t36_3B) and is validated by the recorded Kaggle passes — see
    scripts/kaggle/run-records/ (pass log + byte-exact pushed kernel) and
    eval/exports/esm2_*.jsonl. The offline plumbing (cache, validation,
    stub labeling, API) is fully covered by the test suite.
    """

    def __init__(self, model_id: str = "facebook/esm2_t33_650M_UR50D") -> None:
        try:
            import torch  # noqa: F401
            from transformers import AutoModelForMaskedLM, AutoTokenizer
        except ImportError as exc:  # pragma: no cover - depends on host env
            raise RuntimeError(
                "HfEsmBackend needs torch+transformers (pip install torch transformers). "
                "Use the stub backend for offline plumbing tests."
            ) from exc
        import torch

        self.torch = torch
        self.model_id = model_id
        self.tokenizer = AutoTokenizer.from_pretrained(model_id)
        dtype = torch.float16 if torch.cuda.is_available() else torch.float32
        self.model = AutoModelForMaskedLM.from_pretrained(model_id, torch_dtype=dtype)
        if torch.cuda.is_available():
            self.model = self.model.cuda()
        self.model.eval()
        self.name = f"hf-{model_id.split('/')[-1]}"
        self.model_version = getattr(
            self.model.config, "_name_or_path", model_id
        )  # exact revision pinned by the Kaggle pass report
        self.is_stub = False
        self.device = "cuda" if torch.cuda.is_available() else "cpu"

    def logprobs_at(self, sequence: str, position: int) -> dict[str, float]:
        import torch
        from torch.nn import functional as F

        seq = sequence.upper()
        mask_pos = position  # tokenizer adds BOS; residue i -> token i+1
        tokens = self.tokenizer(seq, return_tensors="pt", add_special_tokens=True)
        input_ids = tokens["input_ids"].to(self.device)
        attention = tokens["attention_mask"].to(self.device)
        input_ids[0, mask_pos] = self.tokenizer.mask_token_id
        with torch.no_grad():
            logits = self.model(input_ids=input_ids, attention_mask=attention).logits
        logprobs = F.log_softmax(logits[0, mask_pos].float(), dim=-1)
        out = {}
        for i in range(len(seq)):
            aa = seq[i]
            tok = self.tokenizer.convert_tokens_to_ids(aa)
            if tok is None or tok < 0:
                continue
            out.setdefault(aa, logprobs[tok].item())
        return out


class ScoreCache:
    """DiskCache wrapper with the canonical esm-scorer key."""

    def __init__(self, cache: DiskCache) -> None:
        self.cache = cache

    @staticmethod
    def key(
        backend: EsmBackend, protein: str, sequence: str, position: int, wt: str, mt: str
    ) -> str:
        return "|".join(
            [
                backend.name,
                backend.model_version,
                protein or sha8(sequence),
                str(position),
                wt.upper(),
                mt.upper(),
            ]
        )

    def get(
        self, backend: EsmBackend, protein: str, sequence: str, position: int, wt: str, mt: str
    ):
        return self.cache.get(self.key(backend, protein, sequence, position, wt, mt))

    def set(
        self,
        backend: EsmBackend,
        protein: str,
        sequence: str,
        position: int,
        wt: str,
        mt: str,
        value: dict,
    ):
        self.cache.set(self.key(backend, protein, sequence, position, wt, mt), value)


def score_variant(
    backend: EsmBackend,
    sequence: str,
    position: int,
    wt: str,
    mt: str,
    protein: str = "",
    cache: ScoreCache | None = None,
) -> dict:
    """Full scoring record for one missense variant (cached)."""
    seq = validate_variant(sequence, position, wt, mt)
    w, m = wt.upper(), mt.upper()

    if cache is not None:
        hit = cache.get(backend, protein, seq, position, w, m)
        if hit is not None:
            return {**hit, "cached": True}

    logprobs = backend.logprobs_at(seq, position)
    wt_lp = logprobs.get(w)
    mt_lp = logprobs.get(m)
    if wt_lp is None or mt_lp is None:
        raise ValidationError(
            f"backend returned no logprob for wt={w} or mt={m} at position {position}"
        )
    record = {
        "protein": protein or sha8(seq),
        "position": position,
        "wt": w,
        "mt": m,
        "wt_logprob": round(wt_lp, 6),
        "mt_logprob": round(mt_lp, 6),
        "llr": round(mt_lp - wt_lp, 6),
        "backend": backend.name,
        "model_version": backend.model_version,
        "is_stub": bool(backend.is_stub),
        "cached": False,
    }
    if cache is not None:
        cache.set(backend, protein, seq, position, w, m, record)
    return record
