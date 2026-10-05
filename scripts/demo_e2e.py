#!/usr/bin/env python3
"""One-command end-to-end demo: golden set -> evidence + HTML report pack.

Runs the orchestrator pipeline (all eight evidence services, in-process)
over the golden 50-variant set and writes:

  eval/reports/demo_e2e.json        full run summary (counts + per-variant codes)
  eval/reports/demo_evidence.html   human-readable index of every variant
  eval/reports/demo_reports/        one deterministic HTML evidence pack each

This is the "smoothness" artifact: a single offline command that proves the
whole mesh works and shows exactly what the system does and does not know.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "services" / "orchestrator"))

from orchestrator.pipeline import Orchestrator  # noqa: E402


def main() -> int:
    golden = json.loads((REPO_ROOT / "eval/golden_sets/golden50.json").read_text(encoding="utf-8"))[
        "variants"
    ]
    orch = Orchestrator(repo_root=REPO_ROOT)
    t0 = time.time()
    run = orch.run(golden, reports=True, max_reports=len(golden))
    elapsed = time.time() - t0

    out_dir = REPO_ROOT / "eval/reports"
    reports_dir = out_dir / "demo_reports"
    fhir_dir = out_dir / "demo_fhir"
    reports_dir.mkdir(parents=True, exist_ok=True)
    fhir_dir.mkdir(parents=True, exist_ok=True)

    summary = {k: v for k, v in run.items() if k != "reports"}
    # NOTE: elapsed is printed/stdout only — a wall-clock value in a tracked
    # artifact dirties the repo on every run and breaks byte-determinism.
    (out_dir / "demo_e2e.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")

    rows_html = []
    for r, rep in zip(run["rows"], run["reports"], strict=False):
        codes = ", ".join(r.get("codes") or []) or "—"
        real = r.get("esm", {}).get("is_stub") is False
        esm_llr = (r.get("esm") or {}).get("llr")
        esm_tag = "real" if real else ("STUB" if esm_llr is not None else "n/a")
        vid = (r.get("id") or "x").replace("/", "_")
        fname = f"{vid}.html"
        (reports_dir / fname).write_text(rep["html"], encoding="utf-8")
        if rep.get("fhir_bundle"):
            # byte-deterministic FHIR R4 collection bundle per variant
            (fhir_dir / f"{vid}.json").write_text(
                json.dumps(rep["fhir_bundle"], indent=1, sort_keys=True) + "\n",
                encoding="utf-8",
            )
        rows_html.append(
            f"<tr><td><a href='demo_reports/{fname}'>{r.get('id')}</a></td>"
            f"<td>{r.get('gene') or '?'}</td>"
            f"<td><code>{r.get('hgvs') or ''}</code></td>"
            f"<td>{codes}</td><td>{esm_tag}</td>"
            f"<td>{r.get('suggestion') or 'uncertain_significance'}</td>"
            "</tr>"
        )

    cc = run["code_counts"]
    banner = (
        "RESEARCH USE ONLY — advisory evidence, never a diagnosis. "
        "Calibrated probabilities pending (Phase A3)."
    )
    index_html = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<title>CardioGenome XR — end-to-end demo (golden 50)</title>
<style>
body{{font-family:ui-sans-serif,system-ui,sans-serif;margin:0;color:#14212b;
background:#f7fafc}}
.banner{{background:#7c2d12;color:#fff;padding:.6rem 1rem;font-weight:600;
text-align:center;font-size:.85rem}}
main{{max-width:70rem;margin:0 auto;padding:1.5rem}}
table{{width:100%;border-collapse:collapse;font-size:.8rem;background:#fff}}
th,td{{border:1px solid #cbd5e1;padding:.3rem .5rem;
text-align:left;vertical-align:top}}
th{{background:#e2e8f0}}
code{{background:#e2e8f0;padding:0 .2rem}}
.k{{font-size:.85rem;color:#475569}}
</style></head><body>
<div class="banner">{banner}</div>
<main><h1>End-to-end demo — golden 50-variant set</h1>
<p class="k">Ran the full eight-service pipeline offline (deterministic; wall-clock
timing is printed to the build log, not embedded in tracked artifacts).
{run["n_parsed"]}/{run["n_variants"]} parsed · {run["n_with_evidence"]} with ≥1 ACMG code ·
ESM real scores used where available (STUB rows are plumbing verification only).
Code counts: {json.dumps(cc)}.</p>
<table><tr><th>Variant</th><th>Gene</th><th>HGVS</th>
<th>ACMG codes</th><th>ESM</th><th>Suggestion</th></tr>
{chr(10).join(rows_html)}
</table>
<p class="k">Click a variant id for its deterministic evidence pack
(byte-identical on every run). FHIR R4 bundles for every variant are in
<a href="demo_fhir/">demo_fhir/</a> (Bundle type collection: Patient +
Observation + DiagnosticReport LOINC 81247-9 + DocumentReference + Device +
Provenance; research-use notes on every resource).</p>
</main></body></html>"""
    (out_dir / "demo_evidence.html").write_text(index_html, encoding="utf-8")

    print(f"demo: {run['n_variants']} variants in {elapsed:.2f}s")
    print(
        f"  parsed {run['n_parsed']}/{run['n_variants']} | with evidence {run['n_with_evidence']}"
    )
    print(f"  code counts: {json.dumps(run['code_counts'])}")
    print(f"  wrote: {out_dir / 'demo_evidence.html'}")
    print(f"  wrote: {len(list(fhir_dir.glob('*.json')))} FHIR bundles -> {fhir_dir}")
    print(f"         {out_dir / 'demo_e2e.json'}")
    print(f"         {reports_dir}/ ({len(run['reports'])} evidence packs)")
    if run["n_parsed"] != run["n_variants"]:
        print("GATE FAILED: unparsed variants in demo run", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
