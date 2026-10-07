"""Deterministic HTML rendering of an evidence pack (no external assets).

Rules that make this auditable:
- same input bundle -> byte-identical HTML (no timestamps, no random ids);
- every ESM number is labeled real (Kaggle pass) or STUB (plumbing only);
- every structure feature names its source (AFDB prediction vs PDB
  experimental fragment with resolution);
- absent features are rendered as explicitly missing, never omitted;
- the document footer names the provenance registries;
- every pack ships with a reviewer sign-off block and renders as DRAFT —
  NOT REVIEWED until a qualified human signs (SOP_HITL_REVIEW, RC3).
"""

from __future__ import annotations

import hashlib

RUO_BANNER = (
    "RESEARCH USE ONLY — advisory evidence pack for credentialed clinicians. "
    "Not for clinical decision-making. A qualified human signer is always "
    "required; this document is not a diagnosis."
)

_CSS = (
    "body{font-family:ui-sans-serif,system-ui,sans-serif;"
    "margin:0;color:#14212b;background:#f7fafc}\n"
    "main{max-width:60rem;margin:0 auto;padding:1.5rem}\n"
    ".banner{background:#7c2d12;color:#fff;padding:.6rem 1rem;font-weight:600;"
    "text-align:center;font-size:.85rem}\n"
    "h1{font-size:1.25rem;margin:.5rem 0}\n"
    "h2{font-size:1rem;margin:1.4rem 0 .4rem;"
    "border-bottom:2px solid #cbd5e1;padding-bottom:.2rem}\n"
    "table{width:100%;border-collapse:collapse;font-size:.8rem;background:#fff}\n"
    "th,td{border:1px solid #cbd5e1;padding:.35rem .5rem;"
    "text-align:left;vertical-align:top}\n"
    "th{background:#e2e8f0}\n"
    ".stub{background:#fef3c7;font-weight:600;padding:0 .25rem}\n"
    ".real{background:#dcfce7;font-weight:600;padding:0 .25rem}\n"
    ".miss{color:#64748b;font-style:italic}\n"
    ".footer{margin-top:1.5rem;font-size:.7rem;color:#475569;"
    "border-top:1px solid #cbd5e1;padding-top:.6rem}\n"
    ".draft{background:#b45309;color:#fff;padding:.35rem .8rem;font-weight:600;"
    "font-size:.75rem;display:inline-block;margin:.8rem 0 .2rem}\n"
    ".signoff table{margin-top:.4rem}\n"
    ".signoff .note{font-size:.72rem;color:#475569;margin:.4rem 0 0}\n"
    "code{background:#e2e8f0;padding:0 .2rem}\n"
)


def _esc(s) -> str:
    return (
        str(s)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def _badge(is_real: bool | None) -> str:
    if is_real is True:
        return '<span class="real">real</span>'
    if is_real is False:
        return '<span class="stub">STUB</span>'
    return '<span class="miss">n/a</span>'


def _fmt_af(af) -> str:
    if af is None:
        return '<span class="miss">not found / not queried</span>'
    try:
        return f"{float(af):.3g}"
    except (TypeError, ValueError):
        return _esc(af)


def render_evidence_report(bundle: dict) -> str:
    """bundle: {variant meta, evidence codes, features, verdict, calibrated}."""
    gene = bundle.get("gene") or "?"
    hgvs = bundle.get("hgvs_c") or "?"
    variant_id = bundle.get("variant_id") or "-"
    verdict = bundle.get("classification_suggestion") or {}
    codes = bundle.get("evidence") or []
    esm = bundle.get("esm") or {}
    structure = bundle.get("structure") or {}
    frequency = bundle.get("frequency") or {}
    splice = bundle.get("splice") or {}
    cal = bundle.get("calibrated_probability") or {}

    rows_html = []
    if codes:
        for e in codes:
            cav = "; ".join(e.get("caveats") or [])
            rows_html.append(
                f"<tr><td><b>{_esc(e.get('code'))}</b></td>"
                f"<td>{_esc(e.get('strength'))}</td>"
                f"<td>{_esc(e.get('rationale'))}</td>"
                f"<td>{_esc(e.get('source'))}</td>"
                f"<td>{_esc(cav)}</td></tr>"
            )
    else:
        rows_html.append(
            '<tr><td colspan="5"><span class="miss">No ACMG codes asserted — '
            "insufficient evidence; classification remains VUS by default.</span></td></tr>"
        )

    freq_pop = (
        " ".join(
            f"{pop}={_fmt_af(af)}" for pop, af in sorted((frequency.get("af_pop") or {}).items())
        )
        or '<span class="miss">no population breakdown</span>'
    )

    if esm.get("llr") is not None:
        stub = esm.get("is_stub")
        is_real = None if stub is None else (stub is False)
        esm_row = (
            f"LLR {_esc(esm.get('llr'))} {_badge(is_real)}"
            f"<br><small>backend {_esc(esm.get('backend') or 'n/a')}; "
            f"position(uniprot) {_esc(esm.get('position_uniprot') or 'n/a')}</small>"
        )
    else:
        esm_row = f'<span class="miss">{_esc(esm.get("error") or "not scored yet")}</span>'

    experimental = structure.get("experimental")
    if structure.get("position_uniprot") is not None or structure.get("plddt") is not None:
        if experimental:
            src = (
                f"PDB experimental {_esc(experimental.get('structure_source'))} "
                f"({_esc(experimental.get('method'))}, "
                f"{_esc(experimental.get('resolution_angstrom') or 'n/a')} A)"
            )
            conf = f"b-factor {_esc(structure.get('b_factor'))} (experimental, not pLDDT)"
        else:
            src = "AlphaFold DB prediction"
            conf = f"pLDDT {_esc(structure.get('plddt'))}"
        hotspot = (structure.get("hotspot") or {}).get("score")
        struct_row = (
            f"{src}<br>{conf}<br>relative SASA {_esc(structure.get('relative_sasa'))}"
            f"<br>3D hotspot log-ratio {_esc(hotspot)}"
            + (
                ' <span class="stub">edge caveat: SASA inflated near fragment boundary</span>'
                if experimental and experimental.get("edge_caveat")
                else ""
            )
        )
    else:
        struct_row = (
            '<span class="miss">no structure covers this position '
            "(AFDB cutoff / no PDB fragment)</span>"
        )

    if cal.get("p") is not None:
        cal_row = (
            f"calibrated p = {_esc(cal.get('p'))} "
            f"(raw {_esc(cal.get('raw_p'))}; weights ECE {_esc(cal.get('ece'))})"
        )
    else:
        cal_row = (
            '<span class="miss">calibration not fitted yet — Phase A3 '
            "whole-panel ESM pass pending; no probability is fabricated</span>"
        )

    conflicts = ""
    if verdict.get("conflicts"):
        conflicts = " Conflicts: " + _esc(", ".join(verdict["conflicts"]))

    splice_cell = _esc(splice.get("class") or splice.get("splice_class") or "n/a")
    freq_cell = (
        f"{_fmt_af(frequency.get('af_total'))} "
        f"(grpmax {_esc(frequency.get('grpmax') or 'n/a')})"
        f"<br><small>{freq_pop}</small>"
    )

    html = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<title>CardioGenome XR evidence pack — {_esc(variant_id)} {_esc(gene)}</title>
<style>{_CSS}</style></head>
<body><div class="banner">{RUO_BANNER}</div>
<main>
<h1>Variant evidence pack — {_esc(gene)} {_esc(hgvs)}</h1>
<p><b>Variant:</b> {_esc(variant_id)} &nbsp; <b>Gene:</b> {_esc(gene)} &nbsp;
<b>Condition:</b> {_esc(bundle.get("condition") or "n/a")} &nbsp;
<b>Suggestion:</b> {_esc(verdict.get("suggestion") or "uncertain_significance")}</p>
<h2>ACMG/AMP evidence codes</h2>
<table><tr><th>Code</th><th>Strength</th><th>Rationale</th><th>Source</th><th>Caveats</th></tr>
{"".join(rows_html)}
</table>
<h2>Feature summary</h2>
<table>
<tr><th>Feature</th><th>Value</th></tr>
<tr><td>ESM-2 3B masked-marginal</td><td>{esm_row}</td></tr>
<tr><td>Structure</td><td>{struct_row}</td></tr>
<tr><td>Splice class</td><td>{splice_cell}</td></tr>
<tr><td>gnomAD v4.1 exomes AF</td><td>{freq_cell}</td></tr>
<tr><td>Calibrated probability</td><td>{cal_row}</td></tr>
</table>
<h2>Verdict basis</h2>
<p>{_esc(verdict.get("basis") or "No codes asserted; default VUS.")}{conflicts}</p>
<h2>Reviewer sign-off (required before any use)</h2>
<div class="signoff">
<span class="draft">DRAFT — NOT REVIEWED</span>
<table><tr><th>Field</th><th>Reviewer entry</th></tr>
<tr><td>Reviewer name / credentials</td><td>______________________________</td></tr>
<tr><td>Decision</td><td>[ ] agree &nbsp; [ ] upgrade &nbsp; [ ] downgrade<br>
[ ] VUS / insufficient evidence</td></tr>
<tr><td>Rationale (one line)</td><td>_______________________________________________</td></tr>
<tr><td>Date / signature</td><td>______________________________</td></tr>
</table>
<p class="note">Engine output is ADVISORY. This signature, not the engine, is the
record. Disagreement protocol and reviewer qualifications:
<code>docs/regulatory/SOP_HITL_REVIEW.md</code>. Signed packs are immutable;
corrections are new versions, never edits.</p>
</div>
<div class="footer">
Advisory only — {_esc(verdict.get("suggestion") or "uncertain_significance")}.
Feature sources pinned in <code>data/model_registry.json</code>; dataset snapshot
hashes in <code>data/manifest.json</code>. Generated deterministically from the
evidence bundle (identical input -> identical bytes).
</div>
</main></body></html>
"""
    return html


def report_sha256(html: str) -> str:
    return hashlib.sha256(html.encode("utf-8")).hexdigest()
