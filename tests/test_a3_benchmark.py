"""a3_benchmark.py end-to-end smoke test with SYNTHETIC data.

Validates the full benchmark path (join -> fit -> metrics -> bootstrap ->
ORs -> kill-criteria -> deployed weights) on a tiny synthetic cohort BEFORE
the real Kaggle scores exist, so the real run is debugged. The synthetic
signal is injected to produce a clean positive result; the test only checks
MECHANICS (numbers computed, shapes right, determinism), never real data.
"""

from __future__ import annotations

import importlib.util
import json
import random
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "scripts" / "a3_benchmark.py"

spec = importlib.util.spec_from_file_location("a3_benchmark", SCRIPT)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


def _synthetic(tmp_path: Path, n: int = 300, seed: int = 7):
    """Deterministic synthetic cohort: signal in both esm_llr and hotspot."""
    rng = random.Random(seed)
    genes = ["GENE1", "GENE2", "TTN", "GENE3"]
    rows = []
    for i in range(n):
        gene = genes[i % len(genes)]
        bucket = ["train", "train", "test_reclassified", "test_new"][i % 4]
        label = "PLP" if rng.random() < 0.5 else "BLB"
        y = 1 if label == "PLP" else 0
        # signal: PLP tends to low LLR (damaging) and high hotspot_z
        esm = rng.gauss(-2.0 if y else 2.0, 2.0)
        hot = rng.gauss(1.2 if y else -1.2, 1.0)
        plddt = rng.gauss(85.0, 10.0)
        sasa = rng.uniform(0.05, 0.9)
        has_struct = gene != "TTN" or rng.random() < 0.3  # TTN partially missing
        pos = 10 + (i % 500)
        rows.append(
            {
                "gene": gene,
                "bucket": bucket,
                "label": label,
                "esm": esm,
                "hot": hot if has_struct else None,
                "plddt": plddt if has_struct else None,
                "sasa": sasa if has_struct else None,
                "pos": pos,
            }
        )
    scores_path = tmp_path / "esm2_cohort_scores.jsonl"
    feats_path = tmp_path / "cohort_structure_features.jsonl"
    with scores_path.open("w") as fh:
        for i, r in enumerate(rows):
            fh.write(
                json.dumps(
                    {
                        "protein": f"{r['gene']}|real",
                        "position": r["pos"],
                        "wt": "A",
                        "mt": "V",
                        "llr": round(r["esm"], 4),
                        "variant_id": f"VCV{i:06d}",
                        "bucket": r["bucket"],
                        "label": r["label"],
                        "two_star": i % 10 == 0,
                    }
                )
                + "\n"
            )
    with feats_path.open("w") as fh:
        for i, r in enumerate(rows):
            fh.write(
                json.dumps(
                    {
                        "vcv": f"VCV{i:06d}",
                        "pos_uniprot": r["pos"],
                        "gene": r["gene"],
                        "bucket": r["bucket"],
                        "label": r["label"],
                        "two_star": False,
                        "plddt": r["plddt"],
                        "relative_sasa": r["sasa"],
                        "hotspot_z": r["hot"],
                        "structure_available": r["hot"] is not None,
                    }
                )
                + "\n"
            )
    return scores_path, feats_path, rows


def _run(tmp_path: Path, skip_weights: bool = False):
    scores, feats, _ = _synthetic(tmp_path)
    mod.SCORES = scores
    mod.FEATURES = feats
    mod.OUT = tmp_path / "a3_benchmark.json"
    mod.WEIGHTS = tmp_path / "calibration/weights.json"
    argv = sys.argv
    sys.argv = ["a3_benchmark"] + (["--skip-weights"] if skip_weights else [])
    try:
        rc = mod.main()
    finally:
        sys.argv = argv
    assert rc == 0
    return json.loads(mod.OUT.read_text())


class TestSmoke:
    def test_full_run_mechanics(self, tmp_path):
        report = _run(tmp_path)
        # join + coverage shape
        assert report["coverage"]["n_joined"] == 300
        assert report["coverage"]["struct_arm_complete_case"] > 100
        # arms + metrics present
        for arm in ("sequence_only", "structure_aware"):
            m = report["arms"][arm]["metrics"]
            assert "pooled_test" in m
            assert 0.0 <= m["pooled_test"]["auroc"] <= 1.0
        # delta + bootstrap + ORs
        d = report["delta_auroc"]
        assert d["complete_case_test_n"] > 50
        assert d["ci95"][0] <= d["delta_auroc"] <= d["ci95"][1]
        assert d["bootstrap_n"] > 900
        assert set(report["odds_ratios"]) == {
            "esm_llr",
            "hotspot_z",
            "plddt",
            "relative_sasa",
        }
        # kill criteria fields
        kc = report["kill_criteria"]
        assert kc["verdict"] in ("SURVIVES", "PIVOT_CANDIDATE")
        assert isinstance(kc["delta_ge_002"], bool)
        # sensitivities ran (except the pre-registered v1 NOT_RUN)
        assert report["sensitivities"]["two_star_only"]["n"] > 0
        assert report["sensitivities"]["no_ttn"]["n"] > 0
        assert report["sensitivities"]["v1_record_touch_rule"]["status"] == "NOT_RUN"
        # deployed weights written + aggregator schema
        w = json.loads((tmp_path / "calibration/weights.json").read_text())
        assert w["type"] == "logistic-v1"
        assert w["features"] == ["esm_llr", "hotspot_z", "plddt", "splice_ordinal"]
        assert set(w["weights"]) == set(w["features"])
        assert w["isotonic"]["x"] and w["isotonic"]["y"]

    def test_determinism(self, tmp_path):
        for sub in ("a", "b"):
            (tmp_path / sub).mkdir()
        r1 = _run(tmp_path / "a")
        r2 = _run(tmp_path / "b")
        # paths differ by construction; everything else must be identical
        r1["deployed_weights"].pop("path")
        r2["deployed_weights"].pop("path")
        assert r1 == r2

    def test_skip_weights(self, tmp_path):
        report = _run(tmp_path, skip_weights=True)
        assert report["deployed_weights"] is None


class TestMath:
    def test_auroc_perfect(self):
        assert mod.auroc([0.1, 0.2, 0.8, 0.9], [0, 0, 1, 1]) == 1.0

    def test_auroc_ties(self):
        # midranks: expect 0.5 for mirrored tie pattern
        assert mod.auroc([0.5, 0.5, 0.5, 0.5], [0, 1, 0, 1]) == 0.5

    def test_auprc_perfect(self):
        assert mod.auprc([0.1, 0.2, 0.8, 0.9], [0, 0, 1, 1]) == 1.0

    def test_isotonic_known(self):
        xs, ys = mod.isotonic_fit([1.0, 2.0, 3.0], [0, 1, 0])
        # PAV pools the violating pair -> monotone non-decreasing
        assert all(ys[i] <= ys[i + 1] + 1e-12 for i in range(len(ys) - 1))

    def test_ece_perfect_calibration(self):
        # 10 per bin at p=0.5 with half positive -> ECE 0
        probs = [0.5] * 20
        labels = [0] * 10 + [1] * 10
        assert mod.ece(probs, labels) == 0.0

    def test_threshold_train_spec(self):
        t = mod.train_threshold_for_spec(
            [0.1, 0.2, 0.3, 0.4, 0.5, 0.6], [0, 0, 0, 0, 1, 1], 0.75
        )
        # threshold at or above the 3rd of 4 negatives -> spec >= 0.75
        assert mod.specificity_at([0.1, 0.2, 0.3, 0.4, 0.5, 0.6], [0, 0, 0, 0, 1, 1], t) >= 0.75


if __name__ == "__main__":
    sys.exit(__import__("pytest").main([__file__, "-v"]))
