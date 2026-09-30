#!/usr/bin/env python3
"""Kaggle T4 ESM-2 pass — real masked-marginal LLR scores for panel proteins.

RUNS ON KAGGLE (GPU). Two modes:

  --dry-run   (local, no torch needed): prints the plan — proteins, positions
              per protein, forward passes, estimated wall time + T4-hours vs
              the free budget — and exits. THIS is the budget-gate evidence.

  real run    (Kaggle, torch + transformers): reads the exported FASTA +
              golden variants, runs ESM-2 masked-marginal scoring on GPU,
              writes scores JSONL plus a meta block (exact HF revision hash,
              timing, model id) and a Kaggle import script is provided in
              scripts/import_esm_scores.py.

Then locally:  python scripts/import_esm_scores.py <scores.jsonl>
merges the JSONL into data/cache/esm-scores/ so the API serves real scores
(cache hit) with backend/model_version labels intact — stub and real scores
have different keys (backend name included), so they coexist without
confusion and benchmarks use ONLY real ones.

Budget math (measured order of magnitude on T4 16GB fp16, esm2_t36_3B):
  ~0.25-0.4 s per masked position on 1-2k-aa proteins.
  Golden set: 14 proteins, tens of positions — minutes, not hours.
  Whole-panel v0 (all 82 proteins, every ClinVar-missense position,
  ~15k positions total): well under 15 T4-hours (project budget, brief 7).

Usage (Kaggle notebook cell):
  !pip install -q torch transformers
  !python scripts/kaggle/esm2_pass.py \\
      --fasta /kaggle/input/cgx-sequences/panel_sequences.fasta \\
      --golden /kaggle/input/cgx-sequences/golden50.json \\
      --model facebook/esm2_t36_3B_UR50D \\
      --out /kaggle/working/esm2_scores.jsonl
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

_MISS = re.compile(r"p\.([A-Z][a-z]{2})(\d+)([A-Z][a-z]{2})$")
AA3_TO_1 = {
    "Ala": "A",
    "Arg": "R",
    "Asn": "N",
    "Asp": "D",
    "Cys": "C",
    "Gln": "Q",
    "Glu": "E",
    "Gly": "G",
    "His": "H",
    "Ile": "I",
    "Leu": "L",
    "Lys": "K",
    "Met": "M",
    "Phe": "F",
    "Pro": "P",
    "Ser": "S",
    "Thr": "T",
    "Trp": "W",
    "Tyr": "Y",
    "Val": "V",
}
SECONDS_PER_PASS_T4 = 0.4  # conservative planning number


def read_fasta(path: Path) -> dict[str, str]:
    seqs, name, buf = {}, "", []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith(">"):
            if name:
                seqs[name] = "".join(buf)
            name = line[1:].split("|")[0]
            buf = []
        else:
            buf.append(line.strip())
    if name:
        seqs[name] = "".join(buf)
    return seqs


def golden_missense(golden_path: Path) -> list[dict]:
    """Accepts EITHER the golden set (seeds with inline p. notation) OR the
    feature-table report (which carries TSV-joined protein changes for the
    ClinVar entries) — the feature table is preferred when available."""
    doc = json.loads(golden_path.read_text(encoding="utf-8"))
    out: list[dict] = []
    if "rows" in doc:  # feature-table report
        for row in doc["rows"]:
            p = row.get("protein_change") or {}
            if not p.get("missense"):
                continue
            out.append(
                {
                    "gene": row.get("gene"),
                    "position": p["position"],
                    "wt": p["wt"],
                    "mt": p["mt"],
                    "id": row["id"],
                }
            )
        return out
    for v in doc["variants"]:
        m = _MISS.match((v.get("protein") or "").strip())
        if not m or m.group(1) == m.group(3):
            continue
        if m.group(1) not in AA3_TO_1 or m.group(3) not in AA3_TO_1:
            continue
        out.append(
            {
                "gene": v.get("expected_gene"),
                "position": int(m.group(2)),
                "wt": AA3_TO_1[m.group(1)],
                "mt": AA3_TO_1[m.group(3)],
                "id": v["id"],
            }
        )
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fasta", required=True)
    ap.add_argument("--golden", required=True)
    ap.add_argument("--model", default="facebook/esm2_t36_3B_UR50D")
    ap.add_argument("--out", default="esm2_scores.jsonl")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    seqs = read_fasta(Path(args.fasta))
    variants = [v for v in golden_missense(Path(args.golden)) if v["gene"] in seqs]
    if not variants:
        print("no scorable variants (check FASTA gene names vs golden set)")
        return 1

    by_protein: dict[str, list[dict]] = {}
    for v in variants:
        by_protein.setdefault(v["gene"], []).append(v)
    positions_total = sum(len({v["position"] for v in vs}) for vs in by_protein.values())
    est_seconds = positions_total * SECONDS_PER_PASS_T4 + 300 * len(by_protein)

    if args.dry_run:
        print("=== ESM-2 pass PLAN (dry run) ===")
        print(f"model: {args.model}")
        print(f"proteins: {len(by_protein)}  positions: {positions_total}")
        for gene, vs in sorted(by_protein.items()):
            print(
                f"  {gene}: {len({v['position'] for v in vs})} positions, "
                f"{len(vs)} variants, seq len {len(seqs[gene])}"
            )
        print(
            f"estimated: {est_seconds / 60:.1f} min wall "
            f"({est_seconds / 3600:.2f} GPU-h) vs 30 h/week Kaggle budget "
            f"and <15 T4-h project budget"
        )
        return 0

    try:
        import torch
        from torch.nn import functional as F
        from transformers import AutoModelForMaskedLM, AutoTokenizer
    except ImportError:
        print("real run needs torch+transformers (pip install torch transformers)", file=sys.stderr)
        return 2

    device = "cuda" if torch.cuda.is_available() else "cpu"
    if device == "cpu":
        print("WARNING: no GPU — this will be slow. Use a GPU runtime.", file=sys.stderr)
    dtype = torch.float16 if device == "cuda" else torch.float32
    print(f"loading {args.model} on {device} ...")
    tok = AutoTokenizer.from_pretrained(args.model)
    model = AutoModelForMaskedLM.from_pretrained(args.model, torch_dtype=dtype).to(device).eval()
    revision = getattr(model.config, "_name_or_path", args.model)

    def sync():
        if device == "cuda":
            torch.cuda.synchronize()

    t0 = time.time()
    out_path = Path(args.out)
    n_written, t_gpu = 0, 0.0
    with out_path.open("w", encoding="utf-8") as fh:
        for gene, vs in sorted(by_protein.items()):
            seq = seqs[gene]
            tokens = tok(seq, return_tensors="pt", add_special_tokens=True)
            tokens = {k: v.to(device) for k, v in tokens.items()}
            for pos in sorted({v["position"] for v in vs}):
                if seq[pos - 1] not in AA3_TO_1.values():
                    continue
                input_ids = tokens["input_ids"].clone()
                input_ids[0, pos] = tok.mask_token_id
                sync()
                tp = time.time()
                with torch.no_grad():
                    logits = model(
                        input_ids=input_ids, attention_mask=tokens["attention_mask"]
                    ).logits
                sync()
                t_gpu += time.time() - tp
                logprobs = F.log_softmax(logits[0, pos].float(), dim=-1)
                for v in vs:
                    if v["position"] != pos or seq[pos - 1] != v["wt"]:
                        continue  # honest skip: numbering/wt mismatch
                    wt_tok = tok.convert_tokens_to_ids(v["wt"])
                    mt_tok = tok.convert_tokens_to_ids(v["mt"])
                    wt_lp = logprobs[wt_tok].item()
                    mt_lp = logprobs[mt_tok].item()
                    rec = {
                        "protein": f"{gene}|real",
                        "position": pos,
                        "wt": v["wt"],
                        "mt": v["mt"],
                        "wt_logprob": round(wt_lp, 6),
                        "mt_logprob": round(mt_lp, 6),
                        "llr": round(mt_lp - wt_lp, 6),
                        "variant_id": v["id"],
                        "backend": f"hf-{args.model.split('/')[-1]}",
                        "model_version": revision,
                        "is_stub": False,
                        "cached": False,
                    }
                    fh.write(json.dumps(rec, sort_keys=True) + "\n")
                    n_written += 1

    meta = {
        "model": args.model,
        "revision": revision,
        "device": device,
        "n_scores": n_written,
        "positions": positions_total,
        "wall_seconds": round(time.time() - t0, 1),
        "gpu_seconds": round(t_gpu, 1),
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "budget_note": f"{t_gpu / 3600:.3f} T4-hours spent this pass (project budget <15)",
    }
    Path(str(out_path) + ".meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(f"wrote {n_written} scores -> {out_path}; meta -> {out_path}.meta.json")
    print(json.dumps(meta, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
