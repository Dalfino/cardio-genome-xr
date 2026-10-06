"""Kaggle kernel: ESM-2 whole-cohort pass (CardioGenome XR calibration).

Wrapper pattern (same as esm2-golden-pass): locate the cgx-cohort dataset
under either mount layout, then run the pinned pass script from the dataset
itself. The pass script is the pre-registered protocol — see its docstring
and docs/research/PAPER_A.md.
"""

import glob
import os
import subprocess
import sys

CANDIDATES = [
    "/kaggle/input/datasets/aminurhakim/cgx-cohort",
    "/kaggle/input/cgx-cohort",
]
data_dir = next(
    (d for d in CANDIDATES if os.path.exists(os.path.join(d, "esm2_cohort_pass.py"))),
    None,
)
if data_dir is None:
    print("=== /kaggle/input tree ===", flush=True)
    for root, _dirs, files in os.walk("/kaggle/input"):
        for f in files:
            print(os.path.join(root, f), flush=True)
    raise SystemExit("cgx-cohort dataset not found in /kaggle/input")

print(f"using dataset at {data_dir}", flush=True)

nvidia = subprocess.run(["nvidia-smi"], capture_output=True, text=True)
print(nvidia.stdout if nvidia.returncode == 0 else "!!! NO GPU VISIBLE !!!", flush=True)
assert nvidia.returncode == 0, "no GPU attached — aborting before wasting quota"

golden = os.path.join(data_dir, "golden_features.json")
cmd = [
    sys.executable,
    os.path.join(data_dir, "esm2_cohort_pass.py"),
    "--cohort-dir", data_dir,
    "--out", "/kaggle/working/esm2_cohort_scores.jsonl",
]
if os.path.exists(golden):
    cmd += ["--golden", golden, "--out-golden", "/kaggle/working/esm2_golden_windowed.jsonl"]
else:
    print("golden_features.json absent — cohort-only pass", flush=True)

r = subprocess.run(cmd, check=False)
print("pass exit code:", r.returncode, flush=True)
sys.exit(r.returncode)
