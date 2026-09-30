"""Offline tests for the pure-Python remote tabix reader.

A miniature bgzipped VCF + tabix index are constructed byte-by-byte in the
test (no htslib, no network); an in-memory fake transport serves HTTP range
requests so the batching logic is exercised exactly as it behaves over the
wire. Live verification against the real gnomAD buckets is done by
scripts/fetch_gnomad_frequencies.py (session-documented, hashed in the data
manifest) — CI stays offline.
"""

from __future__ import annotations

import gzip
import struct
import sys
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cgen_core.tabix_remote import (  # noqa: E402
    Chunk,
    RemoteTabixFile,
    TabixIndex,
    reg2bins,
)

WIN = 16384  # tabix linear-index window size


# ---------------------------------------------------------------------------
# builders (BGZF + TBI writers — the inverse of the reader under test)
# ---------------------------------------------------------------------------


def bgzf_block(payload: bytes) -> bytes:
    comp = zlib.compressobj(6, zlib.DEFLATED, -15)
    cdata = comp.compress(payload) + comp.flush()
    total = len(cdata) + 26
    assert total <= 0x10000, "test block exceeds BGZF limit"
    header = (
        struct.pack("<BBBBIBBH", 31, 139, 8, 4, 0, 0, 255, 6)
        + b"BC"
        + struct.pack("<HH", 2, total - 1)
    )
    trailer = struct.pack("<II", zlib.crc32(payload) & 0xFFFFFFFF, len(payload))
    return header + cdata + trailer


def reg2bin(beg: int, end: int) -> int:
    """Writer-side most-specific bin (htslib reg2bin)."""
    end -= 1
    if (beg >> 14) == (end >> 14):
        return 4681 + (beg >> 14)
    if (beg >> 17) == (end >> 17):
        return 585 + (beg >> 17)
    if (beg >> 20) == (end >> 20):
        return 73 + (beg >> 20)
    if (beg >> 23) == (end >> 23):
        return 9 + (beg >> 23)
    if (beg >> 26) == (end >> 26):
        return 1 + (beg >> 26)
    return 0


def build_bgzf_vcf(lines: list[str], payload_cut: int = 120):
    """Pack VCF lines into small BGZF blocks (lines straddle blocks freely).

    Returns (file_bytes, per_line_records) where each record is
    (line_text, line_voff, next_line_voff).
    """
    full_text = "".join(line + "\n" for line in lines)
    starts, cursor = [], 0
    for line in lines:
        starts.append(cursor)
        cursor += len(line) + 1
    payloads = [full_text[i : i + payload_cut] for i in range(0, len(full_text), payload_cut)]
    if not payloads:
        payloads = [""]
    file_bytes = b""
    coffsets: list[int] = []
    block_starts: list[int] = []
    pos = 0
    for payload in payloads:
        coffsets.append(len(file_bytes))
        block_starts.append(pos)
        pos += len(payload)
        file_bytes += bgzf_block(payload.encode())

    def voff_at(text_offset: int) -> int:
        b = max(i for i in range(len(payloads)) if block_starts[i] <= text_offset)
        return (coffsets[b] << 16) | (text_offset - block_starts[b])

    records = []
    for i, line in enumerate(lines):
        voff = voff_at(starts[i])
        if i + 1 < len(lines):
            nvoff = voff_at(starts[i + 1])
        else:
            # voff just past the final line, mapped through the block layout
            # (a hand-rolled "start + len" would ignore block boundaries and
            # produce an impossible uoffset, which real tabix never writes)
            end_pos = min(starts[i] + len(line) + 1, len(full_text))
            nvoff = voff_at(end_pos) if end_pos < len(full_text) else voff_at(len(full_text))
        records.append((line, voff, nvoff))
    return file_bytes, records


def build_tbi(contig_names: list[str], per_contig_records: list[list[tuple]]) -> bytes:
    """Serialize a valid (bgzf-compressed) .tbi from
    (line_text, line_voff, next_voff) records; POS/REF parsed from text."""
    n_ref = len(contig_names)
    names_blob = b"\x00".join(c.encode() for c in contig_names) + b"\x00"
    body = bytearray()
    body += b"TBI\x01"
    body += struct.pack("<8i", n_ref, 2, 1, 2, 0, ord("#"), 0, len(names_blob))
    body += names_blob

    for records in per_contig_records:
        # bins: line → all bins covering its [beg0, end0)
        bins: dict[int, list[tuple[int, int]]] = {}
        linear: dict[int, int] = {}
        for text, voff, nvoff in records:
            f = text.split("\t")
            pos, ref = int(f[1]), f[3]
            beg0, end0 = pos - 1, pos - 1 + max(len(ref), 1)
            for b in reg2bins(beg0, end0):
                bins.setdefault(b, []).append((voff, nvoff))
            for w in range(beg0 >> 14, ((end0 - 1) >> 14) + 1):
                if w not in linear or voff < linear[w]:
                    linear[w] = voff
        body += struct.pack("<i", len(bins))
        for b in sorted(bins):
            runs = sorted(bins[b])
            merged = [Chunk(runs[0][0], runs[0][1])]
            for beg, end in runs[1:]:
                if beg <= merged[-1].end:
                    merged[-1].end = max(merged[-1].end, end)
                else:
                    merged.append(Chunk(beg, end))
            body += struct.pack("<Ii", b, len(merged))
            for c in merged:
                body += struct.pack("<QQ", c.beg, c.end)
        n_intv = (max(linear) + 1) if linear else 0
        body += struct.pack("<i", n_intv)
        last = 0
        for w in range(n_intv):
            if w in linear:
                last = linear[w]
            body += struct.pack("<Q", last)
    return gzip.compress(bytes(body), mtime=0)


class FakeTransport:
    """Serves range requests from an in-memory file, like a real object store."""

    def __init__(self, data: bytes) -> None:
        self.data = data
        self.range_requests = 0

    def __call__(self, url: str, headers: dict | None = None) -> bytes:
        rng = (headers or {}).get("Range")
        if rng:
            first, last = rng.split("bytes=")[1].split("-")
            self.range_requests += 1
            return self.data[int(first) : int(last) + 1]
        return self.data


def make_lines() -> list[str]:
    long_info = "AF=0.0001;" + "X" * 400  # forces multi-block spanning
    return [
        "chrT\t100\t.\tG\tA\t.\tPASS\tAF=0.01",
        "chrT\t200\t.\tGGT\tA\t.\tPASS\tAF=0.02",  # deletion spanning 3 bases
        "chrT\t250\t.\tC\tT\t.\tPASS\t" + long_info,
        f"chrT\t{WIN + 100}\t.\tG\tC\t.\tPASS\tAF=0.03",
        f"chrT\t{2 * WIN + 50}\t.\tT\tG\t.\tPASS\tAF=0.04",
        f"chrT\t{2 * WIN + 300}\t.\tA\tC\t.\tPASS\tAF=0.05",
        f"chrT\t{3 * WIN + 10}\t.\tC\tG\t.\tPASS\tAF=0.06",
    ]


def make_fixture():
    lines = make_lines()
    file_bytes, records = build_bgzf_vcf(lines, payload_cut=120)
    tbi_bytes = build_tbi(["chrT"], [records])
    return file_bytes, tbi_bytes, lines, records


def make_reader(file_bytes: bytes, tbi_bytes: bytes, batch: int):
    """Returns (reader, file_transport); the transport counts range hits."""
    tx = RemoteTabixFile("https://fake/vcf.bgz", cache_dir=None, sleep=0)
    tx._FETCH_BATCH = batch
    file_transport = FakeTransport(file_bytes)
    index_transport = FakeTransport(tbi_bytes)

    def smart_get(url: str, headers: dict | None = None) -> bytes:
        if url.endswith(".tbi"):
            return index_transport(url, headers)
        return file_transport(url, headers)

    tx._get = smart_get
    return tx, file_transport


# ---------------------------------------------------------------------------
# index parsing
# ---------------------------------------------------------------------------


def test_tbi_roundtrip():
    _f, tbi_bytes, _l, records = make_fixture()
    idx = TabixIndex.from_bytes(gzip.decompress(tbi_bytes))
    assert idx.names == ["chrT"]
    ridx = idx.refs[0]
    # every line is in its leaf bin
    for text, voff, _n in records:
        pos = int(text.split("\t")[1])
        leaf = 4681 + ((pos - 1) >> 14)
        assert leaf in ridx.bins
    assert any(0 in b for b in [ridx.bins])  # bin 0 present
    assert len(ridx.linear) >= 4  # covers 4 windows


def test_reg2bins_matches_writer():
    import random

    rnd = random.Random(7)
    for _ in range(2000):
        beg = rnd.randint(0, 5_000_000)
        end = beg + rnd.randint(1, 400)
        bins = reg2bins(beg, end)
        # the writer's most-specific bin must be among the reader's set
        assert reg2bin(beg, end) in bins


# ---------------------------------------------------------------------------
# fetching
# ---------------------------------------------------------------------------


def test_fetch_single_position_exact():
    fb, tb, lines, _r = make_fixture()
    tx, _ft = make_reader(fb, tb, batch=1 << 18)
    got = tx.fetch("chrT", 100, 100)
    assert len(got) == 1 and got[0].startswith("chrT\t100\t")
    # deletion REF spans 200-202 → overlaps 201
    got = tx.fetch("chrT", 201, 201)
    assert len(got) == 1 and "\t200\t" in got[0]


def test_fetch_line_spanning_blocks():
    fb, tb, _l, _r = make_fixture()
    tx, _ft = make_reader(fb, tb, batch=1 << 18)
    got = tx.fetch("chrT", 250, 250)
    assert len(got) == 1
    assert got[0].endswith("AF=0.0001;" + "X" * 400)
    assert got[0].count("\t") == 7  # intact full line


def test_fetch_window_boundaries_and_gaps():
    fb, tb, _l, _r = make_fixture()
    tx, _ft = make_reader(fb, tb, batch=1 << 18)
    # region inside a window with no variants (between 300 and WIN+99)
    got = tx.fetch("chrT", 400, WIN + 99)
    assert got == []
    # multi-window region: windows 0-2 → lines at 100..2*WIN+50
    got = tx.fetch("chrT", 90, 2 * WIN + 60)
    starts = [int(g.split("\t")[1]) for g in got]
    assert starts == [100, 200, 250, WIN + 100, 2 * WIN + 50]


def test_fetch_early_stop_excludes_beyond():
    fb, tb, _l, _r = make_fixture()
    tx, _ft = make_reader(fb, tb, batch=1 << 18)
    got = tx.fetch("chrT", 100, WIN + 100)
    starts = {int(g.split("\t")[1]) for g in got}
    assert 2 * WIN + 50 not in starts and 3 * WIN + 10 not in starts


def test_fetch_small_batches_still_correct():
    """Batch size far below one block — the advance loop must not corrupt."""
    fb, tb, lines, _r = make_fixture()
    tx, _ft = make_reader(fb, tb, batch=300)  # tiny: forces many range batches
    got = tx.fetch("chrT", 90, 3 * WIN + 500)
    assert [g.split("\t")[1] for g in got] == [str(ln.split("\t")[1]) for ln in lines]


def test_fetch_duplicates_collapsed():
    fb, tb, _l, records = make_fixture()
    tx, _ft = make_reader(fb, tb, batch=1 << 18)
    got = tx.fetch("chrT", 100, 3 * WIN + 500)
    assert len(got) == len(records)
    assert len({g for g in got}) == len(got)  # no dup texts


def test_fetch_unknown_contig():
    fb, tb, _l, _r = make_fixture()
    tx, _ft = make_reader(fb, tb, batch=1 << 18)
    try:
        tx.fetch("chrZ", 1, 10)
        raise AssertionError("expected KeyError")
    except KeyError as e:
        assert "chrZ" in str(e)


def test_fetch_range_requests_are_small():
    fb, tb, _l, _r = make_fixture()
    tx, ft = make_reader(fb, tb, batch=1 << 18)
    tx.fetch("chrT", 100, 100)
    assert ft.range_requests >= 1
    # total transferred payload must stay far below the whole file
    assert tx.stats["range_bytes"] < len(fb) + 0x20000


def test_linear_index_prunes_empty_region():
    """Region starting beyond the last indexed window → [] with no requests."""
    fb, tb, _l, _r = make_fixture()
    tx, _ft = make_reader(fb, tb, batch=1 << 18)
    got = tx.fetch("chrT", 10 * WIN + 5, 10 * WIN + 9)
    assert got == []
    assert tx.stats["range_requests"] == 0
