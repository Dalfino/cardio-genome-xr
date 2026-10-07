"""Incident scoping: audit log -> affected-variant export + S1 notification packet.

Closes the 2026-10-07 tabletop drill finding (C20): when an incident is
declared (bad model release, corrupted data spine, upstream retraction),
the on-call engineer must answer "which variants were touched?" in minutes,
not by grepping logs by hand.

Reads one or more append-only audit JSONL files (cgen_core.audit format),
filters by time window / event / subject / outcome / resource substring, and
emits:

  --json PATH   a machine-readable scope record (events, variants, genes,
                services, subjects, window)
  --packet PATH a DRAFT S1 partner-notification packet (markdown) following
                docs/regulatory/SOP_INCIDENT_RESPONSE.md

The packet is explicitly a DRAFT: the incident commander signs off before
anything leaves the building. Auto-generated text never notifies anyone.

Usage:
    python scripts/incident_scope.py logs/audit.jsonl \
        --since 2026-10-07T00:00 --until 2026-10-07T23:59 \
        --event pipeline_run --json scope.json --packet packet.md

Exit codes: 0 = scoped (possibly empty); 2 = no events matched (nothing
    affected — that is a valid, reportable answer).
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path

GENE_RE = re.compile(r"\(([A-Z][A-Z0-9-]+)\)")  # NM_001005242.3(PKP2):c...
HGVS_RE = re.compile(r"\b(?:N[MR]_|ENST|LRG_)[0-9][^:]*:\S+")


def _parse_ts(value: str) -> dt.datetime | None:
    """Parse audit timestamps (localtime with offset, e.g. 2026-10-07T13:02:11+0800)."""
    if not value:
        return None
    try:
        return dt.datetime.strptime(value, "%Y-%m-%dT%H:%M:%S%z")
    except ValueError:
        return None


def _parse_bound(value: str | None, *, end: bool = False) -> dt.datetime | None:
    """Parse a --since/--until bound.

    Date-only values are interpreted in the HOST's local timezone (matching
    cgen_core.audit's localtime convention); datetime values carry their own
    offset. ``end=True`` extends a date-only bound to 23:59:59 local.
    """
    if not value:
        return None
    local = dt.datetime.now().astimezone().tzinfo
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        base = dt.datetime.strptime(value, "%Y-%m-%d")
        if end:
            base = base.replace(hour=23, minute=59, second=59)
        return base.replace(tzinfo=local)
    ts = _parse_ts(value)
    if ts is None and re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2})?", value):
        base = (value + ":00")[:19]
        ts = _parse_ts(f"{base}{dt.datetime.now().astimezone().strftime('%z')}")
    return ts


def _iter_records(log_path: Path):
    with log_path.open(encoding="utf-8") as fh:
        for lineno, line in enumerate(fh, 1):
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                print(f"WARNING: {log_path}:{lineno}: unparsable line skipped", file=sys.stderr)
                continue
            yield rec


def _variants_from_record(rec: dict) -> list[str]:
    """Collect variant identifiers touched by one audit record."""
    out: list[str] = []
    detail = rec.get("detail") or {}
    for v in detail.get("variants") or []:
        if isinstance(v, str):
            out.append(v)
        elif isinstance(v, dict) and v.get("hgvs"):
            out.append(v["hgvs"])
    res = rec.get("resource") or ""
    if HGVS_RE.search(res):
        out.append(res)
    return out


def gene_of(hgvs: str) -> str | None:
    m = GENE_RE.search(hgvs)
    return m.group(1) if m else None


def scope(
    log_paths: list[Path],
    since: str | None = None,
    until: str | None = None,
    event: str | None = None,
    subject: str | None = None,
    outcome: str | None = None,
    resource_substr: str | None = None,
) -> dict:
    """Filter audit records and aggregate the affected surface."""
    lo = _parse_bound(since)
    hi = _parse_bound(until, end=True)
    if lo and hi and lo > hi:
        raise SystemExit("ERROR: --since is after --until")

    events: list[dict] = []
    variants: dict[str, set[str]] = {}
    genes: set[str] = set()
    services: set[str] = set()
    subjects: set[str] = set()
    unparsed_ts = 0

    for path in log_paths:
        for rec in _iter_records(path):
            ts = _parse_ts(rec.get("ts", ""))
            if rec.get("ts") and ts is None:
                unparsed_ts += 1
            if lo is not None and (ts is None or ts < lo):
                continue
            if hi is not None and (ts is None or ts > hi):
                continue
            if event and rec.get("event") != event:
                continue
            if subject and rec.get("subject") != subject:
                continue
            if outcome and rec.get("outcome") != outcome:
                continue
            if resource_substr and resource_substr not in (rec.get("resource") or ""):
                continue
            events.append(rec)
            services.add(rec.get("service", "?"))
            if rec.get("subject"):
                subjects.add(rec["subject"])
            for v in _variants_from_record(rec):
                variants.setdefault(v, set()).add(rec.get("service", "?"))
                g = gene_of(v)
                if g:
                    genes.add(g)

    window_lo = min((r["ts"] for r in events if r.get("ts")), default=None)
    window_hi = max((r["ts"] for r in events if r.get("ts")), default=None)
    return {
        "n_events": len(events),
        "window": {"first": window_lo, "last": window_hi, "since": since, "until": until},
        "services": sorted(services),
        "subjects": sorted(subjects),
        "genes": sorted(genes),
        "n_variants": len(variants),
        "variants": {v: sorted(svcs) for v, svcs in sorted(variants.items())},
        "unparsed_ts_lines": unparsed_ts,
        "events": events,
    }


def render_packet(sc: dict, title: str, log_names: list[str]) -> str:
    """DRAFT S1 partner-notification packet per SOP_INCIDENT_RESPONSE."""
    lines = [
        "# DRAFT — Incident Scope Packet (AUTO-GENERATED, NOT SENT)",
        "",
        "> Generated by scripts/incident_scope.py. The incident commander reviews,",
        "> completes, and signs before any external notification (SOP_INCIDENT_RESPONSE",
        "> §S2). Auto-generated text never notifies anyone.",
        "",
        f"**Incident title (fill in):** {title}",
        f"**Generated:** {dt.datetime.now().astimezone().strftime('%Y-%m-%dT%H:%M:%S%z')}",
        f"**Log sources:** {', '.join(log_names)}",
        "",
        "## Scope summary",
        "",
        f"- Audit events in scope: **{sc['n_events']}**",
        f"- Window observed: {sc['window']['first']} → {sc['window']['last']}",
        f"- Services involved: {', '.join(sc['services']) or '—'}",
        f"- Distinct subjects (reviewers/users): {len(sc['subjects'])}",
        f"- Distinct variants touched: **{sc['n_variants']}**",
        f"- Distinct genes touched: **{len(sc['genes'])}** "
        f"({', '.join(sc['genes'][:40])}{'…' if len(sc['genes']) > 40 else ''})",
        "",
        "## Affected variants",
        "",
        "| # | Variant | Services |",
        "|---|---|---|",
    ]
    for i, (v, svcs) in enumerate(sc["variants"].items(), 1):
        lines.append(f"| {i} | `{v}` | {', '.join(svcs)} |")
    lines += [
        "",
        "## Commander checklist (SOP §S2)",
        "",
        "- [ ] Confirm incident severity (S1–S4) and declare in the incident channel",
        "- [ ] Freeze affected pipeline paths (feature flag / rollback model or data version)",
        "- [ ] Re-run affected variants against the last-known-good engine version",
        "- [ ] Cross-check this scope against report-builder output SHAs for the window",
        "- [ ] Draft partner notification (this packet is the starting point, not the letter)",
        "- [ ] Record decision + timestamps in the incident log",
        "",
        "*If n_variants is 0: no in-scope evidence flowed through the audited paths in",
        "the window. Record that negative finding too — it is actionable.*",
        "",
    ]
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("logs", nargs="+", help="audit JSONL file(s)")
    ap.add_argument("--since", help="ISO datetime or date (inclusive lower bound)")
    ap.add_argument("--until", help="ISO datetime or date (inclusive upper bound)")
    ap.add_argument("--event", help="filter: event name (e.g. pipeline_run)")
    ap.add_argument("--subject", help="filter: exact subject")
    ap.add_argument("--outcome", help="filter: exact outcome")
    ap.add_argument("--resource-substr", help="filter: substring of resource field")
    ap.add_argument("--json", dest="json_out", help="write machine-readable scope record here")
    ap.add_argument("--packet", help="write DRAFT S1 notification packet (markdown) here")
    ap.add_argument("--title", default="(untitled incident)", help="packet title line")
    args = ap.parse_args()

    paths = [Path(p) for p in args.logs]
    for p in paths:
        if not p.exists():
            raise SystemExit(f"ERROR: audit log not found: {p}")

    sc = scope(
        paths,
        since=args.since,
        until=args.until,
        event=args.event,
        subject=args.subject,
        outcome=args.outcome,
        resource_substr=args.resource_substr,
    )

    summary = (
        f"scoped {sc['n_events']} events -> {sc['n_variants']} variants / "
        f"{len(sc['genes'])} genes / services {sc['services']}"
    )
    print(summary)
    if sc["unparsed_ts_lines"]:
        print(f"WARNING: {sc['unparsed_ts_lines']} lines had unparsable timestamps (kept)")

    if args.json_out:
        Path(args.json_out).write_text(json.dumps(sc, indent=2) + "\n", encoding="utf-8")
        print(f"wrote {args.json_out}")
    if args.packet:
        Path(args.packet).write_text(
            render_packet(sc, args.title, [str(p) for p in paths]), encoding="utf-8"
        )
        print(f"wrote {args.packet}")
    return 0 if sc["n_events"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
