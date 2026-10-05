#!/usr/bin/env python3
"""Kaggle T4 kernel: ESM-2 masked-marginal LLR scores for the CALIBRATION
COHORT (7,934 ClinVar PLP/BLB missense variants, 81 genes, locked v2 split).

PROTOCOL (locked 2026-10-05, BEFORE any cohort score was computed — see
docs/research/PAPER_A.md "ESM-2 scoring protocol"):

  * model: facebook/esm2_t36_3B_UR50D, fp16, eval mode, pinned to the exact
    HF revision sha at run time (sha recorded in every record + meta).
  * scoring: masked-marginal log-likelihood ratio at the variant residue
    (one forward pass per unique (gene, position); wt/mt log-probs from the
    same softmax). Identical math to the golden-set pass.
  * WINDOW RULE (the methodological fix): ESM-2 3B uses rotary position
    embeddings with a ~1022-residue trained range. The golden pass fed
    full-length sequences and silently relied on RoPE extrapolation for
    proteins >1022 aa (MYH7/SCN5A/KCNH2/MYBPC3) — out-of-distribution.
    This pass scores EVERY variant inside a local window of at most
    WINDOW=1022 residues centered on the variant (clipped at termini);
    proteins <=1022 aa are scored full-length (bit-identical protocol to
    the golden pass for those). Uniform rule for all 81 genes -> every
    score is in-distribution and cross-gene comparable.
  * ref-aa verified in-kernel (seq[pos-1] == wt) — mismatches are skipped
    and counted, never scored against the wrong residue.
  * output records carry window provenance (seq_len, window_start,
    window_len) + cohort provenance (vcv, bucket, label, two_star,
    pos_mane) so calibration consumes the JSONL directly.

Usage:
  dry-run (local, no torch):  --cohort-dir <dir> --dry-run
  real run (Kaggle GPU):      --cohort-dir <dir> --out <scores.jsonl>
                              [--golden <golden_features.json> --out-golden <f>]
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.request
from pathlib import Path

WINDOW = 1022  # max residues per forward (1024 tokens incl. <cls>/<eos>)
MODEL_ID = "facebook/esm2_t36_3B_UR50D"
SECONDS_PER_PASS_T4 = 0.30  # planning number (measured 0.25-0.4 for <=1k aa)
VALID_AA = set("ACDEFGHIKLMNPQRSTVWY")


def read_fasta(path: Path) -> dict[str, str]:
    """Keys: first header token with GENE prefix (supports GENE_UNIPROT and
    GENE|acc|len=N header styles)."""
    seqs: dict[str, str] = {}
    name, buf = "", []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith(">"):
            if name:
                seqs[name] = "".join(buf)
            name = line[1:].split("|")[0].split("_")[0].strip()
            buf = []
        else:
            buf.append(line.strip())
    if name:
        seqs[name] = "".join(buf)
    return seqs


def window_for(pos: int, seq_len: int, window: int = WINDOW) -> tuple[int, int]:
    """Return (start0, length): 0-based slice bounds of the local window.

    seq_len <= window  ->  (0, seq_len)                full protein
    otherwise          ->  centered on pos, clipped to termini,
                           length always == window.
    Token index of residue `pos` inside the window == pos - start0.
    """
    if seq_len <= window:
        return 0, seq_len
    left = (window - 1) // 2  # residues allowed to the left of pos
    start0 = pos - 1 - left
    if start0 < 0:
        start0 = 0
    elif start0 > seq_len - window:
        start0 = seq_len - window
    return start0, window


def load_cohort(cohort_dir: Path) -> tuple[dict[str, str], dict[str, list[dict]]]:
    fasta = cohort_dir / "cohort_sequences.fasta"
    seqs = read_fasta(fasta)
    by_gene: dict[str, list[dict]] = {}
    for chunk_file in sorted(cohort_dir.glob("chunk_*.json")):
        doc = json.loads(chunk_file.read_text(encoding="utf-8"))
        by_gene.setdefault(doc["gene"], []).extend(doc["variants"])
    return seqs, by_gene


def load_golden(path: Path) -> dict[str, list[dict]]:
    """Golden feature-table report -> {gene: [{id, position, wt, mt}]}."""
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    out: dict[str, list[dict]] = {}
    for row in doc.get("rows", []):
        p = row.get("protein_change") or {}
        if not p.get("missense"):
            continue
        out.setdefault(row.get("gene"), []).append(
            {
                "id": row["id"],
                "position": p["position"],
                "wt": p["wt"],
                "mt": p["mt"],
            }
        )
    return out


def pin_revision() -> str | None:
    """Resolve the current main-branch sha of MODEL_ID (pinned load)."""
    url = f"https://huggingface.co/api/models/{MODEL_ID}/revision/main"
    try:
        with urllib.request.urlopen(url, timeout=15) as r:
            return json.loads(r.read().decode())["sha"]
    except Exception as exc:  # noqa: BLE001 — honest fallback, recorded
        print(f"WARNING: could not pin revision ({exc}); loading unpinned", file=sys.stderr)
        return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--cohort-dir", required=True, help="dir with cohort_sequences.fasta + chunk_*.json"
    )
    ap.add_argument("--model", default=MODEL_ID)
    ap.add_argument("--out", default="esm2_cohort_scores.jsonl")
    ap.add_argument(
        "--golden",
        default=None,
        help="golden_features.json — rescoring the golden set under the SAME window rule",
    )
    ap.add_argument("--out-golden", default=None)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    cohort_dir = Path(args.cohort_dir)
    seqs, by_gene = load_cohort(cohort_dir)
    if not by_gene:
        print("no cohort chunks found", file=sys.stderr)
        return 1

    # --- validate + plan -------------------------------------------------
    n_var = sum(len(vs) for vs in by_gene.values())
    n_pos = sum(len({v["pos_uniprot"] for v in vs}) for vs in by_gene.values())
    wt_bad = sum(
        1
        for gene, vs in by_gene.items()
        for v in vs
        if gene not in seqs
        or v["pos_uniprot"] > len(seqs[gene])
        or seqs[gene][v["pos_uniprot"] - 1] != v["wt"]
    )
    est = n_pos * SECONDS_PER_PASS_T4 / 3600
    print("=== ESM-2 COHORT pass plan ===")
    print(f"genes: {len(by_gene)}  variants: {n_var}  unique positions: {n_pos}")
    print(f"ref-aa mismatches (will be skipped): {wt_bad}")
    long_genes = sorted(g for g, s in seqs.items() if g in by_gene and len(s) > WINDOW)
    print(f"genes needing windows (> {WINDOW} aa): {len(long_genes)} -> {', '.join(long_genes)}")
    print(f"estimated GPU time: {est:.2f} T4-h (budget: <15 T4-h project, 30 h/wk Kaggle)")
    if args.dry_run:
        for gene in sorted(by_gene):
            positions = len({v["pos_uniprot"] for v in by_gene[gene]})
            w = "full" if len(seqs[gene]) <= WINDOW else "windowed"
            print(f"  {gene}: {positions} positions, seq {len(seqs[gene])} aa [{w}]")
        return 0

    # --- model ------------------------------------------------------------
    try:
        import torch
        from torch.nn import functional as F
        from transformers import AutoModelForMaskedLM, AutoTokenizer
    except ImportError:
        print("real run needs torch+transformers", file=sys.stderr)
        return 2

    device = "cuda" if torch.cuda.is_available() else "cpu"
    dtype = torch.float16 if device == "cuda" else torch.float32
    rev_sha = pin_revision()
    print(f"loading {args.model} @ {rev_sha or 'main'} on {device} ({dtype}) ...")
    tok = AutoTokenizer.from_pretrained(args.model, revision=rev_sha)
    model = (
        AutoModelForMaskedLM.from_pretrained(args.model, revision=rev_sha, torch_dtype=dtype)
        .to(device)
        .eval()
    )
    # model_version must stay the _name_or_path convention so cache keys
    # match the serving path (HfEsmBackend); the pinned sha rides separately.
    model_version = getattr(model.config, "_name_or_path", args.model)
    backend = f"hf-{args.model.split('/')[-1]}"

    def score_gene(gene: str, variants: list[dict], fh) -> dict:
        """Score all unique positions of one gene. Returns counters."""
        seq = seqs[gene]
        counts = {"forwards": 0, "written": 0, "skipped_wt": 0, "errors": 0}
        by_pos: dict[int, list[dict]] = {}
        for v in variants:
            by_pos.setdefault(v["pos_uniprot"], []).append(v)
        for pos in sorted(by_pos):
            if pos < 1 or pos > len(seq) or seq[pos - 1] not in VALID_AA:
                counts["skipped_wt"] += len(by_pos[pos])
                continue  # honest skip: out-of-range or non-standard residue
            start0, wlen = window_for(pos, len(seq))
            sub = seq[start0 : start0 + wlen]
            tok_idx = pos - start0  # residue 1-based in window == token idx
            try:
                tokens = tok(sub, return_tensors="pt", add_special_tokens=True)
                tokens = {k: v.to(device) for k, v in tokens.items()}
                input_ids = tokens["input_ids"].clone()
                input_ids[0, tok_idx] = tok.mask_token_id
                if device == "cuda":
                    torch.cuda.synchronize()
                tp = time.time()
                with torch.no_grad():
                    logits = model(
                        input_ids=input_ids, attention_mask=tokens["attention_mask"]
                    ).logits
                if device == "cuda":
                    torch.cuda.synchronize()
                counts["gpu_s"] = counts.get("gpu_s", 0.0) + (time.time() - tp)
                counts["forwards"] += 1
                logprobs = F.log_softmax(logits[0, tok_idx].float(), dim=-1)
                for v in by_pos[pos]:
                    if v["wt"] != seq[pos - 1] or v["mt"] == v["wt"]:
                        counts["skipped_wt"] += 1
                        continue
                    wt_tok = tok.convert_tokens_to_ids(v["wt"])
                    mt_tok = tok.convert_tokens_to_ids(v["mt"])
                    rec = {
                        "protein": f"{gene}|real",
                        "position": pos,
                        "wt": v["wt"],
                        "mt": v["mt"],
                        "wt_logprob": round(logprobs[wt_tok].item(), 6),
                        "mt_logprob": round(logprobs[mt_tok].item(), 6),
                        "llr": round(logprobs[mt_tok].item() - logprobs[wt_tok].item(), 6),
                        "variant_id": v.get("vcv") or str(v.get("id") or v.get("variation_id")),
                        "backend": backend,
                        "model_version": model_version,
                        "hf_revision_sha": rev_sha,
                        "is_stub": False,
                        "cached": False,
                        "seq_len": len(seq),
                        "window_start": start0 + 1,  # 1-based inclusive
                        "window_len": wlen,
                        "window_rule": f"centered-{WINDOW}-or-full",
                    }
                    for extra in ("vcv", "variation_id", "bucket", "label", "two_star", "pos_mane"):
                        if extra in v:
                            rec[extra] = v[extra]
                    fh.write(json.dumps(rec, sort_keys=True) + "\n")
                    counts["written"] += 1
                fh.flush()
            except Exception as exc:  # noqa: BLE001 — record and survive
                counts["errors"] += len(by_pos[pos])
                print(f"ERROR gene={gene} pos={pos}: {exc}", file=sys.stderr, flush=True)
        return counts

    t0 = time.time()
    out_path = Path(args.out)
    totals = {"forwards": 0, "written": 0, "skipped_wt": 0, "errors": 0, "gpu_s": 0.0}
    with out_path.open("w", encoding="utf-8") as fh:
        for gene in sorted(by_gene):
            tc = score_gene(gene, by_gene[gene], fh)
            for k in totals:
                totals[k] += tc.get(k, 0)
            print(
                f"[{time.strftime('%H:%M:%S')}] {gene}: wrote {tc['written']} "
                f"({tc['forwards']} fwd, {tc['skipped_wt']} wt-skip, {tc['errors']} err) "
                f"— running total {totals['written']}",
                flush=True,
            )

    # optional: golden set rescored under the SAME window rule
    golden_totals = None
    if args.golden:
        gdir = Path(args.golden)
        golden = load_golden(gdir)
        golden_variants = {
            g: [
                {
                    "pos_uniprot": v["position"],
                    "wt": v["wt"],
                    "mt": v["mt"],
                    "id": v["id"],
                    "variation_id": v["id"],
                    "gene": g,
                }
                for v in vs
                if g in seqs
            ]
            for g, vs in golden.items()
        }
        golden_variants = {g: vs for g, vs in golden_variants.items() if vs}
        out_golden = Path(args.out_golden or (str(out_path) + ".golden.jsonl"))
        golden_totals = {"forwards": 0, "written": 0, "skipped_wt": 0, "errors": 0, "gpu_s": 0.0}
        with out_golden.open("w", encoding="utf-8") as fh:
            for gene in sorted(golden_variants):
                tc = score_gene(gene, golden_variants[gene], fh)
                for k in golden_totals:
                    golden_totals[k] += tc.get(k, 0)
        print(
            f"golden rescore under window rule: {golden_totals['written']} scores -> {out_golden}"
        )

    meta = {
        "model": args.model,
        "hf_revision_sha": rev_sha,
        "device": device,
        "window_rule": f"centered-{WINDOW}-or-full (proteins <= {WINDOW} aa scored full-length)",
        "cohort_criteria": "see eval/exports/esm_cohort/manifest.json (locked v2 split)",
        "n_variants": n_var,
        "n_unique_positions": n_pos,
        "n_scores": totals["written"],
        "skipped_wt_mismatch": totals["skipped_wt"],
        "errors": totals["errors"],
        "wall_seconds": round(time.time() - t0, 1),
        "gpu_seconds": round(totals.get("gpu_s", 0.0), 1),
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "budget_note": (
            f"{totals.get('gpu_s', 0.0) / 3600:.3f} T4-hours spent this pass "
            "(project budget <15)"
        ),
    }
    if golden_totals:
        meta["golden_rescore"] = golden_totals
    meta_path = Path(str(out_path) + ".meta.json")
    meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(json.dumps(meta, indent=2))
    return 0 if totals["written"] > 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
