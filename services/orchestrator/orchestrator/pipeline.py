"""Orchestrator (service 8280) — one-call end-to-end evidence pipeline.

Wires the eight evidence services IN-PROCESS for the offline path (no HTTP
hops), reusing the exact gate-script logic as the single source of truth:

    variant-ingest      parse_hgvs (strict grammar)
    gene-panel          transcript->gene index, panel inheritance context
    splice-scorer       classify_splice_position (coordinate rules)
    structure-mapper    AFDB / experimental-fragment features + coordinate
                        truth (residue-verified, seqmap rescue)
    esm-scorer          real Kaggle-pass scores first; stub ALWAYS labeled
    frequency-annotator cached golden slices; live gnomAD v4.1 (online+coords)
    acmg-aggregator     rules.evaluate + codes.classify (rule suggestions)
    report-builder      deterministic HTML evidence pack

Honesty contract (inherited from the gate scripts — no weakening):
- No fabricated values, ever; absent data yields honest-null fields.
- Stub ESM rows are ALWAYS labeled is_stub=true (kill-switch tier guard).
- Suggestions are rule-based; calibrated probabilities land only after the
  whole-panel ESM pass (Phase A3). Nothing approximates a probability here.

Determinism: identical input list -> identical pipeline JSON (the pipeline
layer adds no timestamps; the API layer adds request metadata only).
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]

_EXTRA_PATHS = (
    REPO_ROOT / "packages" / "cgen-core",
    REPO_ROOT / "services" / "esm-scorer",
    REPO_ROOT / "services" / "structure-mapper",
    REPO_ROOT / "services" / "splice-scorer",
    REPO_ROOT / "services" / "variant-ingest",
    REPO_ROOT / "services" / "acmg-aggregator",
    REPO_ROOT / "services" / "report-builder",
    REPO_ROOT / "scripts",
)
for _p in _EXTRA_PATHS:
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))
os.environ.setdefault("CGX_OFFLINE", "1")

# Single-source-of-truth reuse: gate scripts own the feature/evidence logic.
from acmg_aggregator.calibration import features_from_bundle  # noqa: E402
from acmg_aggregator.codes import classify  # noqa: E402
from acmg_aggregator.rules import evaluate  # noqa: E402
from build_evidence_table import clinvar_label  # noqa: E402
from build_feature_table import (  # noqa: E402
    StructureSource,
    clinvar_protein_join,
    load_panel_structures,
    parse_protein_change,
)  # noqa: E402
from cgen_core.caching import DiskCache  # noqa: E402
from cgen_core.config import Settings  # noqa: E402
from cgen_core.fhir import build_bundle_document  # noqa: E402
from cgen_core.hl7v2 import build_oru_r01, hl7_sha256  # noqa: E402
from esm_scorer.scoring import (  # noqa: E402
    DeterministicStubBackend,
    ScoreCache,
    ValidationError,
    score_variant,
)
from report_builder.render import (  # noqa: E402
    RUO_BANNER,
    render_evidence_report,
    report_sha256,
)
from splice_scorer.rules import UnparseablePosition, classify_splice_position  # noqa: E402
from structure_mapper.features import hotspot_score, plddt_map, relative_sasa  # noqa: E402
from structure_mapper.hotspots import build_gene_corpora  # noqa: E402
from variant_ingest.panel_index import build_transcript_index  # noqa: E402
from variant_ingest.parser import parse_hgvs  # noqa: E402

_OFFLINE = os.environ.get("CGX_OFFLINE", "0") == "1"


class Orchestrator:
    """Process-wide pipeline state, lazily loaded once, safe to reuse."""

    def __init__(self, repo_root: Path | None = None):
        self.repo = repo_root or REPO_ROOT
        self.settings = Settings.from_env()
        self._loaded = False
        self._geom_cache: dict[int, tuple] = {}
        self._frag_cache: dict[tuple, tuple] = {}
        self.src: StructureSource | None = None
        self.structures: dict[str, object] = {}
        self.corpora: dict = {}
        self.protein_join: dict[str, str | None] = {}
        self.acc_by_gene: dict[str, str | None] = {}
        self.real_esm: dict[tuple, dict] = {}
        self.freq_by_id: dict[str, dict] = {}
        self.inheritance_by_gene: dict[str, str | None] = {}
        self.tx_index: dict[str, str] = {}
        self.esm_cache = None
        self.stub = DeterministicStubBackend()
        self._tx_readers: dict = {}

    # -- state ---------------------------------------------------------------

    def _ensure_loaded(self) -> None:
        if self._loaded:
            return
        s = self.settings
        self.src = StructureSource(s)
        enrichment = json.loads((self.repo / s.enrichment_path).read_text(encoding="utf-8"))
        self.acc_by_gene = {
            g: (rec or {}).get("uniprot") for g, rec in enrichment.get("genes", {}).items()
        }
        # accession-verified preload (refuses poisoned filename/accession pairs)
        self.structures = load_panel_structures(self.repo / s.afdb_dir, self.acc_by_gene)
        self.corpora = build_gene_corpora(self.repo / s.clinvar_dir / "clinvar_panel_variants.tsv")
        self.protein_join = clinvar_protein_join(
            self.repo / s.clinvar_dir / "clinvar_panel_variants.tsv"
        )
        panel = json.loads(
            (self.repo / "data/gene_panel/panel_v1.json").read_text(encoding="utf-8")
        )
        self.inheritance_by_gene = {
            g["symbol"]: (g.get("inheritance") or [None])[0]
            if isinstance(g.get("inheritance"), list)
            else g.get("inheritance")
            for g in panel["genes"]
        }
        for jsonl in sorted((self.repo / "eval/exports").glob("esm2_scores*.jsonl")):
            for line in jsonl.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                try:
                    val = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if val.get("is_stub") is False and val.get("llr") is not None:
                    self.real_esm[(val["protein"], val["position"], val["wt"], val["mt"])] = val
        # merged exomes+genomes cache (v2) when present; v1 (exomes-only)
        # kept as fallback — same ids, different block layout.
        freq_v2 = self.repo / "eval/reports/golden_frequencies_v2.json"
        freq_v1 = self.repo / "eval/reports/golden_frequencies.json"
        if freq_v2.exists():
            doc = json.loads(freq_v2.read_text(encoding="utf-8"))
            self.freq_by_id = {r["id"]: self._v2_frequency_entry(r) for r in doc.get("rows", [])}
        elif freq_v1.exists():
            doc = json.loads(freq_v1.read_text(encoding="utf-8"))
            self.freq_by_id = {r["id"]: r.get("gnomad") or {} for r in doc.get("rows", [])}
        try:
            self.tx_index = build_transcript_index(s)
        except Exception:  # noqa: BLE001 — index is best-effort context
            self.tx_index = {}
        self.esm_cache = ScoreCache(DiskCache(self.repo / s.cache_root, "esm-scores"))
        self._loaded = True

    # -- frequency ------------------------------------------------------------

    @staticmethod
    def _v2_frequency_entry(row: dict) -> dict:
        """Adapt a golden_frequencies_v2 row to the serving cache shape.

        The merged block is the source of truth; exomes/genomes blocks ride
        along as provenance (the serving dict's `genomes`/`joint_af` keys
        existed as nulls since v1 — filled for real now).
        """
        merged = row.get("merged") or {}
        if not merged.get("found"):
            return {"found": False, "source": "gnomad v4.1 merged exomes+genomes"}
        return {
            "found": True,
            "af": merged.get("af"),
            "ac": merged.get("ac"),
            "an": merged.get("an"),
            "af_pop": merged.get("af_pop") or {},
            "grpmax": None,
            "genomes": {
                "found": (row.get("genomes") or {}).get("found"),
                "af": (row.get("genomes") or {}).get("af"),
                "an": (row.get("genomes") or {}).get("an"),
            },
            "exomes": {
                "found": (row.get("exomes") or {}).get("found"),
                "af": (row.get("exomes") or {}).get("af"),
                "an": (row.get("exomes") or {}).get("an"),
            },
            "joint_af": merged.get("af"),
            "source": "gnomad v4.1 merged exomes+genomes (site-level AC/AN union)",
        }

    def live_gnomad(self, coords: dict) -> dict:
        """Query a gnomAD v4.1 exomes slice for explicit GRCh38 coordinates.

        Mirrors scripts/fetch_gnomad_frequencies.py matching (strand-agnostic
        REF/ALT). Online-only: refused in offline mode with an honest note.
        """
        if _OFFLINE:
            return {
                "found": None,
                "note": "offline mode: live gnomAD refused; PM2/BS1 need coverage",
            }
        from cgen_core.tabix_remote import RemoteTabixFile
        from fetch_gnomad_frequencies import (  # noqa: E402
            GNOMAD_BASE,
            comp,
            normalize_contig,
            parse_info,
        )

        contig = normalize_contig(coords["chrom"])
        tx = self._tx_readers.get(contig)
        if tx is None:
            tx = RemoteTabixFile(
                f"{GNOMAD_BASE}/gnomad.exomes.v4.1.sites.{contig}.vcf.bgz",
                cache_dir=self.repo / "data/cache/tabix",
                sleep=0.1,
            )
            self._tx_readers[contig] = tx
        span = max(len(coords["ref"]), 1)
        got = tx.fetch(contig, int(coords["pos"]), int(coords["pos"]) + span + 1)
        matched = None
        for line in got:
            f = line.split("\t")
            if len(f) < 8:
                continue
            if int(f[1]) != int(coords["pos"]) or f[3].upper() != coords["ref"].upper():
                continue
            alts = f[4].upper().split(",")
            if coords["alt"].upper() in alts:
                matched = (f, False)
                break
            if comp(coords["alt"].upper()) in alts:
                matched = (f, True)
                break
        if matched is None:
            return {
                "found": False,
                "reason": "no REF/ALT match in gnomAD v4.1 exomes slice",
                "query": {k: coords[k] for k in ("chrom", "pos", "ref", "alt")},
            }
        f, _complemented = matched
        info = parse_info(f[7])
        af_pops = {}
        for key, val in info.items():
            if key.startswith("AF_") and val not in ("", "."):
                try:
                    af_pops[key[3:]] = float(val)
                except ValueError:
                    pass
        return {
            "found": True,
            "rsid": f[2] if f[2] != "." else None,
            "ac": int(info["AC"]) if info.get("AC", "").isdigit() else None,
            "an": int(info["AN"]) if info.get("AN", "").isdigit() else None,
            "af": float(info["AF"]) if info.get("AF") not in (None, "", ".") else None,
            "af_pop": af_pops or None,
            "source": "gnomad v4.1 exomes (GCS live slice)",
        }

    def _frequency_for(self, v: dict) -> dict:
        cached = self.freq_by_id.get(v.get("id") or "")
        if cached:
            return {
                "af_total": cached.get("af"),
                "ac": cached.get("ac"),
                "an": cached.get("an"),
                "grpmax": cached.get("grpmax"),
                "af_pop": cached.get("af_pop") or {},
                "found": cached.get("found"),
                "genomes": cached.get("genomes"),
                "joint_af": cached.get("joint_af"),
                "source": cached.get("source") or "gnomad v4.1 exomes (GCS slice)",
                "via": "cached golden fetch",
            }
        coords = v.get("coords")
        if isinstance(coords, dict) and all(
            coords.get(k) is not None for k in ("chrom", "pos", "ref", "alt")
        ):
            return self.live_gnomad(coords)
        return {
            "af_total": None,
            "note": "no cached slice and no GRCh38 coords supplied; "
            "PM2 not assertable without coverage confirmation",
        }

    # -- per-variant feature row (mirrors build_feature_table.py steps 1-6) ---

    def _geometry(self, st):
        """Memoized (plddt_map, relative_sasa) per structure object.

        Both are whole-structure computations over thousands of residues;
        recomputing them per request dominated warm latency (C9 finding).
        Keyed by id(st): structures load once per process, so this is a
        bounded cache (one entry per loaded structure).
        """
        cached = self._geom_cache.get(id(st))
        if cached is None:
            cached = (plddt_map(st), relative_sasa(st))
            self._geom_cache[id(st)] = cached
        return cached

    def feature_row(self, v: dict) -> dict:
        self._ensure_loaded()
        row = {
            "id": v.get("id") or v.get("hgvs") or "unknown",
            "hgvs": v.get("hgvs"),
            "gene": v.get("gene") or v.get("expected_gene"),
            "condition": v.get("condition"),
        }
        # 1) parse (strict grammar)
        try:
            parsed = parse_hgvs(v["hgvs"])
            row["parsed"] = True
            row["change"] = parsed["change"]
        except (ValueError, KeyError) as exc:
            row["parsed"] = False
            row["error"] = str(exc)
            return row

        # 1b) gene resolution via panel transcript index if missing
        # (index keys are versionless: NM_000257, not NM_000257.4)
        if not row["gene"]:
            row["gene"] = self.tx_index.get(parsed.get("transcript") or "")
            if row["gene"]:
                row["gene_via"] = "panel transcript index"

        # 2) splice class (always computable)
        try:
            sp = classify_splice_position(parsed["change"])
            row["splice"] = {k: sp[k] for k in ("splice_class", "rule_evidence")}
        except UnparseablePosition as exc:
            row["splice"] = {"error": str(exc)}

        # 3) protein change (seed p. notation or ClinVar TSV join for CV- ids)
        protein = v.get("protein")
        if not protein and str(row["id"]).startswith("CV-"):
            protein = self.protein_join.get(str(row["id"]).replace("CV-", ""))
        p = parse_protein_change(protein)
        row["protein_change"] = (
            p if p["missense"] else {"missense": False, "reason": p.get("reason")}
        )

        gene, acc = row["gene"], self.acc_by_gene.get(row["gene"] or "")
        st = self.structures.get(gene or "")
        experimental_meta = None
        if st is None and p["missense"]:
            # C9 finding: experimental-fragment fallback re-parsed (and
            # re-ran whole-structure geometry) on EVERY request — a 66 s
            # tail for FBN1-sized fragments. Memoize per (gene, acc, pos);
            # values are identical, computed once. Bounded, oldest-first.
            fkey = (gene or "", acc, p["position"])
            if fkey in self._frag_cache:
                st, experimental_meta = self._frag_cache[fkey]
            else:
                st, experimental_meta = self.src.load_fragment_for(gene or "", acc, p["position"])
                if len(self._frag_cache) >= 64:
                    self._frag_cache.pop(next(iter(self._frag_cache)))
                self._frag_cache[fkey] = (st, experimental_meta)
        if st is None:
            row["structure_available"] = False
            if p["missense"] and acc is None:
                row["structure_note"] = "no uniprot accession for gene"

        # 4) structure features with coordinate truth (residue VERIFIED)
        if p["missense"] and st is not None:
            claimed_pos, wt_aa = p["position"], p["wt"]
            resolved, provenance = self.src.resolve_position(gene or "", claimed_pos, wt_aa, st)
            row["coordinate_provenance"] = provenance
            if resolved is None:
                row["structure_available"] = True
                row["position_or_residue_mismatch"] = True
                row["mismatch_detail"] = {
                    "claimed_position_mane": claimed_pos,
                    "claimed_wt": wt_aa,
                    "reason": provenance.get("reason"),
                }
            else:
                aa_map = dict(zip(st.ca_resid, st.ca_aa))
                if resolved not in aa_map:
                    row["structure_available"] = True
                    row["structure_position_in_model"] = False
                    row["position_or_residue_mismatch"] = True
                else:
                    plddt, rel = self._geometry(st)
                    corpus = self.corpora.get(gene or "", {})
                    sfeat = {
                        "position_uniprot": resolved,
                        "position_mane": claimed_pos,
                        "aa": aa_map[resolved],
                        "plddt": None if experimental_meta else plddt[resolved],
                        "relative_sasa": rel.get(resolved),
                        "hotspot": hotspot_score(
                            st,
                            resolved,
                            corpus.get("pathogenic", []),
                            corpus.get("benign", []),
                        ),
                    }
                    if experimental_meta:
                        sfeat["b_factor"] = plddt[resolved]
                        sfeat["experimental"] = experimental_meta
                    row["structure_available"] = True
                    row["structure"] = sfeat
        elif st is not None:
            row["structure_available"] = True

        # 5) ESM score (missense only): real Kaggle pass first, stub labeled
        if p["missense"]:
            if st is not None and experimental_meta is None:
                seq = st.sequence()
            else:
                seq = self.src.uniprot_seq.get(acc or "") or (
                    st.sequence() if st is not None else None
                )
            if st is not None and row.get("coordinate_provenance", {}).get("verified") in (
                "direct",
                "seqmap_rescue",
            ):
                score_pos = row["structure"]["position_uniprot"]
            else:
                score_pos = p["position"]
            real = self.real_esm.get((f"{gene}|real", score_pos, p["wt"], p["mt"]))
            if real is not None:
                row["esm"] = {
                    "llr": real["llr"],
                    "is_stub": False,
                    "backend": real["backend"],
                    "model_version": real["model_version"],
                    "source": "kaggle-t4-pass",
                    "position_uniprot": score_pos,
                }
            elif seq:
                try:
                    rec = score_variant(
                        self.stub,
                        seq,
                        score_pos,
                        p["wt"],
                        p["mt"],
                        protein=f"{gene}|stub",
                        cache=self.esm_cache,
                    )
                    row["esm"] = {
                        "llr": rec["llr"],
                        "is_stub": rec["is_stub"],
                        "backend": rec["backend"],
                        "model_version": rec["model_version"],
                        "position_uniprot": score_pos,
                    }
                except ValidationError as exc:
                    row["esm"] = {"error": str(exc), "is_stub": None}
                    row["position_or_residue_mismatch"] = True
            else:
                row["esm"] = {
                    "error": "no sequence available; awaiting next ESM pass",
                    "is_stub": None,
                }

        # 6) frequency: cached slice, live coords, or honest absent note
        row["frequency"] = self._frequency_for(v)
        return row

    # -- evidence (mirrors build_evidence_table.py) ----------------------------

    def bundle_from_row(self, row: dict) -> dict:
        splice_row = row.get("splice") or {}
        structure_row = row.get("structure") or {}
        hotspot = structure_row.get("hotspot") or {}
        return {
            "gene": row.get("gene"),
            "hgvs_c": row.get("hgvs"),
            "inheritance": self.inheritance_by_gene.get(row.get("gene") or ""),
            "frequency": row.get("frequency") or {},
            "splice": {
                "class": splice_row.get("splice_class"),
                "rule_evidence": splice_row.get("rule_evidence"),
            },
            "esm": row.get("esm") if isinstance(row.get("esm"), dict) else {},
            "structure": {
                "position_uniprot": structure_row.get("position_uniprot"),
                "aa": structure_row.get("aa"),
                "plddt_at_position": structure_row.get("plddt"),
                "hotspot_z": hotspot.get("score"),
                "hotspot_leave_one_out": (hotspot.get("corpus") or {}).get("leave_one_out"),
                "relative_sasa": structure_row.get("relative_sasa"),
                "experimental": structure_row.get("experimental"),
            },
        }

    def evidence_for_row(self, row: dict) -> dict | None:
        """Codes + suggestion for a parsed row; None when unparseable."""
        if not row.get("parsed"):
            return None
        bundle = self.bundle_from_row(row)
        evidence = evaluate(bundle)
        verdict = classify(evidence)
        return {
            "codes": [e.code for e in evidence],
            "evidence": [
                {
                    "code": e.code,
                    "strength": e.strength.value,
                    "rationale": e.rationale,
                    "source": e.source,
                }
                for e in evidence
            ],
            "suggestion": verdict["suggestion"],
            "conflicts": verdict["conflicts"],
            "basis": verdict.get("basis"),
            "features_used": {
                k: v for k, v in features_from_bundle(bundle).items() if v is not None
            },
            "clinvar_reference": clinvar_label(row),
        }

    # -- report ----------------------------------------------------------------

    def report_for(self, row: dict) -> dict:
        ev = self.evidence_for_row(row) or {}
        esm = row.get("esm") if isinstance(row.get("esm"), dict) else {}
        structure = row.get("structure") or {}
        bundle = {
            "variant_id": row.get("id"),
            "gene": row.get("gene"),
            "hgvs_c": row.get("hgvs"),
            "condition": row.get("condition"),
            "evidence": ev.get("evidence") or [],
            "classification_suggestion": {
                "suggestion": ev.get("suggestion", "uncertain_significance"),
                "conflicts": ev.get("conflicts"),
                "basis": ev.get("basis"),
            },
            "esm": esm,
            "structure": structure,
            "splice": row.get("splice") or {},
            "frequency": row.get("frequency") or {},
            "calibrated_probability": None,
        }
        html = render_evidence_report(bundle)
        fhir_bundle = build_bundle_document(
            variant_key=bundle.get("hgvs_c") or bundle.get("gene") or "unknown",
            gene=bundle.get("gene"),
            hgvs_c=bundle.get("hgvs_c"),
            evidence_codes=bundle.get("evidence") or [],
            esm=bundle.get("esm") or {},
            frequency=bundle.get("frequency") or {},
            structure=bundle.get("structure") or {},
            calibrated_probability=bundle.get("calibrated_probability"),
            conclusions=[
                "Advisory suggestion: "
                + (bundle.get("classification_suggestion") or {}).get(
                    "suggestion", "uncertain_significance"
                )
                + ".",
                RUO_BANNER,
            ],
            html=html,
            html_sha256=report_sha256(html),
            # no `issued` -> byte-deterministic (the demo gate diffs these)
        )
        hl7_message = build_oru_r01(
            variant_key=bundle.get("hgvs_c") or bundle.get("gene") or "unknown",
            gene=bundle.get("gene"),
            hgvs_c=bundle.get("hgvs_c"),
            evidence_codes=bundle.get("evidence") or [],
            esm=bundle.get("esm") or {},
            frequency=bundle.get("frequency") or {},
            structure=bundle.get("structure") or {},
            calibrated_probability=bundle.get("calibrated_probability"),
            conclusions=[
                "Advisory suggestion: "
                + (bundle.get("classification_suggestion") or {}).get(
                    "suggestion", "uncertain_significance"
                )
                + ".",
                RUO_BANNER,
            ],
            # no `issued` -> byte-deterministic (A6.2, same demo-gate rule)
        )
        return {
            "variant_id": row.get("id"),
            "sha256": report_sha256(html),
            "deterministic": True,
            "ruo_banner": RUO_BANNER,
            "html": html,
            "fhir_bundle": fhir_bundle,
            "hl7v2": {
                "message": hl7_message,
                "sha256": hl7_sha256(hl7_message),
                "deterministic": True,
            },
        }

    # -- top-level run ----------------------------------------------------------

    def run(
        self,
        variants: list[dict],
        *,
        reports: bool = False,
        max_reports: int = 25,
    ) -> dict:
        self._ensure_loaded()
        rows, code_counts, suggestion_counts = [], {}, {}
        n_parsed = 0
        for v in variants:
            row = self.feature_row(v)
            ev = self.evidence_for_row(row)
            if row.get("parsed"):
                n_parsed += 1
            if ev:
                row["codes"] = ev["codes"]
                row["evidence"] = ev["evidence"]
                row["suggestion"] = ev["suggestion"]
                row["conflicts"] = ev["conflicts"]
                row["clinvar_reference"] = ev["clinvar_reference"]
                for c in ev["codes"]:
                    code_counts[c] = code_counts.get(c, 0) + 1
                suggestion_counts[ev["suggestion"]] = suggestion_counts.get(ev["suggestion"], 0) + 1
            else:
                row["codes"] = []
            rows.append(row)
        out = {
            "suite": "orchestrator_e2e",
            "n_variants": len(rows),
            "n_parsed": n_parsed,
            "n_with_evidence": sum(1 for r in rows if r.get("codes")),
            "code_counts": dict(sorted(code_counts.items(), key=lambda kv: -kv[1])),
            "suggestion_counts": suggestion_counts,
            "advisory_note": (
                "rule-based suggestions; calibrated probabilities pending the "
                "whole-panel ESM pass (Phase A3). RESEARCH USE ONLY — "
                "advisory evidence, never a diagnosis."
            ),
            "rows": rows,
        }
        if reports:
            out["reports"] = [self.report_for(r) for r in rows[:max_reports]]
        return out


_SINGLETON: Orchestrator | None = None


def get_orchestrator() -> Orchestrator:
    global _SINGLETON
    if _SINGLETON is None:
        _SINGLETON = Orchestrator()
    return _SINGLETON
