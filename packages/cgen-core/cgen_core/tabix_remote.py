"""Pure-Python remote tabix reader — no htslib, no binary deps.

Reads regions from bgzipped + tabix-indexed files over HTTP(S) range requests
(e.g. the gnomAD v4.1 public buckets on GCS/S3). Fetches only the ``.tbi``
index and the BGZF blocks covering the query region — never the whole file —
so a single-variant lookup costs a few KB of transfer once the index is
cached locally.

Design goals (why this exists): the repository must stay free of system
dependencies (CI, Kaggle, Codespaces, fresh clones all behave identically),
and gnomAD's browser API is rate-limited behind a WAF that blocks datacenter
egress, while the public object-storage buckets are not.

Spec references (samtools/htslib):
- .tbi: BGZF-compressed ``TBI\\x01`` magic, n_ref, format, col_seq, col_beg,
  col_end, meta, skip, l_nm, NUL-separated names, then per reference:
  n_bin { bin(u32), n_chunk(i32), (beg(u64), end(u64)) * n }, n_intv,
  u64 * n_intv (linear index). All little-endian.
- Virtual offset = (uncompressed block offset << 16) | offset inside block.
- Binning: standard UCSC scheme (reg2bins, 14..29 shifts).
- A line belongs to a chunk iff its start virtual offset is in [beg, end).

The reader is read-only and side-effect free apart from an optional local
index cache (``cache_dir``), which stores the raw ``.tbi`` bytes for reuse
and provenance hashing.
"""

from __future__ import annotations

import gzip
import hashlib
import struct
import time
import urllib.request
import zlib
from dataclasses import dataclass, field
from pathlib import Path

TBI_MAGIC = b"TBI\x01"
_LIDX_SHIFT = 14  # linear-index window size: 16 kb
_MAX_BGZF_BLOCK = 0x10000  # 64 KiB, the BGZF hard limit
_UA = "cardio-genome-xr/0.1 (+github.com/Dalfino/cardio-genome-xr)"


def reg2bins(beg: int, end: int) -> set[int]:
    """UCSC binning scheme — every bin that may contain [beg, end).

    Mirrors hts_inline.c reg2bins (0-based half-open coordinates).
    """
    if beg >= end:  # degenerate; keep the universal bin
        return {0}
    end -= 1
    bins = {0}
    for k in range(1 + (beg >> 26), 1 + (end >> 26) + 1):
        bins.add(k)
    for k in range(9 + (beg >> 23), 9 + (end >> 23) + 1):
        bins.add(k)
    for k in range(73 + (beg >> 20), 73 + (end >> 20) + 1):
        bins.add(k)
    for k in range(585 + (beg >> 17), 585 + (end >> 17) + 1):
        bins.add(k)
    for k in range(4681 + (beg >> 14), 4681 + (end >> 14) + 1):
        bins.add(k)
    return bins


@dataclass
class Chunk:
    beg: int  # virtual offset, inclusive
    end: int  # virtual offset, exclusive (start of the first line beyond)


@dataclass
class _RefIndex:
    bins: dict[int, list[Chunk]] = field(default_factory=dict)
    linear: list[int] = field(default_factory=list)


class TabixIndex:
    """Parsed (decompressed) tabix index."""

    def __init__(self, names: list[str], refs: list[_RefIndex]) -> None:
        self.names = names
        self.refs = refs

    @classmethod
    def from_bytes(cls, raw: bytes) -> TabixIndex:
        if len(raw) < 40 or raw[:4] != TBI_MAGIC:
            raise ValueError("not a tabix index (bad magic)")
        n_ref = struct.unpack_from("<i", raw, 4)[0]
        # format, col_seq, col_beg, col_end, meta, skip, l_nm
        l_nm = struct.unpack_from("<i", raw, 32)[0]
        off = 36
        names = raw[off : off + l_nm].split(b"\x00")
        if names and names[-1] == b"":
            names = names[:-1]
        names = [n.decode("utf-8", "replace") for n in names]
        off += l_nm
        refs: list[_RefIndex] = []
        for _ in range(n_ref):
            n_bin = struct.unpack_from("<i", raw, off)[0]
            off += 4
            ridx = _RefIndex()
            for _ in range(n_bin):
                bin_id, n_chunk = struct.unpack_from("<Ii", raw, off)
                off += 8
                chunks = []
                for _ in range(max(n_chunk, 0)):
                    cb, ce = struct.unpack_from("<QQ", raw, off)
                    off += 16
                    chunks.append(Chunk(cb, ce))
                ridx.bins[bin_id] = chunks
            n_intv = struct.unpack_from("<i", raw, off)[0]
            off += 4
            ridx.linear = list(struct.unpack_from(f"<{max(n_intv, 0)}Q", raw, off))
            if n_intv > 0:
                off += 8 * n_intv
            refs.append(ridx)
        if len(names) != len(refs):
            raise ValueError("tbi names/refs mismatch")
        return cls(names, refs)

    def contig_index(self, name: str) -> int:
        try:
            return self.names.index(name)
        except ValueError as exc:
            raise KeyError(
                f"contig {name!r} not in index ({len(self.names)} contigs, "
                f"first few: {self.names[:5]})"
            ) from exc

    def query(self, ref: int, beg: int, end: int) -> list[Chunk]:
        """Merged, min_off-filtered chunks possibly containing [beg, end)."""
        if not (0 <= ref < len(self.refs)):
            return []
        ridx = self.refs[ref]
        window = beg >> _LIDX_SHIFT
        if window >= len(ridx.linear):
            # Region starts beyond the last 16 kb window any indexed line
            # reaches — no line can overlap it.
            return []
        min_off = ridx.linear[window]
        wanted = reg2bins(beg, end)
        chunks: list[Chunk] = []
        for bin_id, bin_chunks in ridx.bins.items():
            if bin_id not in wanted:
                continue
            for c in bin_chunks:
                if c.end > min_off:
                    chunks.append(Chunk(max(c.beg, min_off), c.end))
        if not chunks:
            return []
        chunks.sort(key=lambda c: (c.beg, c.end))
        merged = [chunks[0]]
        for c in chunks[1:]:
            tail = merged[-1]
            if c.beg <= tail.end:
                tail.end = max(tail.end, c.end)
            else:
                merged.append(c)
        return merged


class RemoteTabixFile:
    """Region reader over a remote bgzip+tabix file (stdlib-only transport).

    Usage:
        tx = RemoteTabixFile(GNOMAD_URL)          # .tbi auto-appended
        rows = tx.fetch("chr14", 23429278, 23429278)  # 1-based inclusive
    """

    def __init__(
        self,
        url: str,
        *,
        index_url: str | None = None,
        cache_dir: str | Path | None = None,
        timeout: int = 60,
        max_retries: int = 3,
        sleep: float = 0.05,
    ) -> None:
        self.url = url.rstrip("/")
        self.index_url = (index_url or (self.url + ".tbi")).rstrip("/")
        self.timeout = timeout
        self.max_retries = max_retries
        self.sleep = sleep
        self.cache_dir = Path(cache_dir) if cache_dir else None
        self._index: TabixIndex | None = None
        self._index_sha256: str | None = None
        self._range_cache: dict[tuple[int, int], bytes] = {}
        self.stats = {"index_bytes": 0, "range_requests": 0, "range_bytes": 0}

    # -- transport ---------------------------------------------------------

    def _get(self, url: str, headers: dict[str, str] | None = None) -> bytes:
        last_err: Exception | None = None
        for attempt in range(self.max_retries):
            req = urllib.request.Request(url, headers={"User-Agent": _UA, **(headers or {})})
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    return resp.read()
            except Exception as exc:  # noqa: BLE001 — retry any transport error
                last_err = exc
                time.sleep(0.5 * (attempt + 1))
        raise OSError(f"GET failed after {self.max_retries} tries: {url} ({last_err})")

    def _range_get(self, start: int, end: int) -> bytes:
        """Inclusive byte range [start, end]; served from per-file LRU dict."""
        key = (start, end)
        if key in self._range_cache:
            return self._range_cache[key]
        data = self._get(self.url, headers={"Range": f"bytes={start}-{end}"})
        self.stats["range_requests"] += 1
        self.stats["range_bytes"] += len(data)
        self._range_cache[key] = data
        if len(self._range_cache) > 512:
            self._range_cache.pop(next(iter(self._range_cache)))
        if self.sleep:
            time.sleep(self.sleep)
        return data

    # -- index -------------------------------------------------------------

    @property
    def index_sha256(self) -> str:
        self._load_index()
        assert self._index_sha256 is not None
        return self._index_sha256

    def _cached_index_path(self) -> Path | None:
        if self.cache_dir is None:
            return None
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        digest = hashlib.sha256(self.index_url.encode()).hexdigest()[:16]
        return self.cache_dir / f"tabix-{digest}.tbi"

    def _load_index(self) -> TabixIndex:
        if self._index is not None:
            return self._index
        cache_path = self._cached_index_path()
        raw: bytes | None = None
        if cache_path is not None and cache_path.exists():
            raw = cache_path.read_bytes()
        if raw is None:
            raw = self._get(self.index_url)
            self.stats["index_bytes"] = len(raw)
            if cache_path is not None:
                cache_path.write_bytes(raw)
        self._index_sha256 = hashlib.sha256(raw).hexdigest()
        self._index = TabixIndex.from_bytes(gzip.decompress(raw))
        return self._index

    # -- bgzf --------------------------------------------------------------

    @staticmethod
    def _bgzf_block_size(buf: bytes, coffset: int) -> int | None:
        """Total byte length of the BGZF block at coffset, or None if the
        buffer ends before the header does (truncated read)."""
        if coffset + 18 > len(buf):
            return None
        if buf[coffset : coffset + 4] != b"\x1f\x8b\x08\x04":
            raise ValueError(f"not a BGZF block boundary at byte {coffset}")
        xlen = struct.unpack_from("<H", buf, coffset + 10)[0]
        if xlen < 6:
            raise ValueError(f"BGZF XLEN too small at byte {coffset}")
        extra = buf[coffset + 12 : coffset + 12 + xlen]
        i = 0
        while i + 4 <= len(extra):
            slen = struct.unpack_from("<H", extra, i + 2)[0]
            if extra[i : i + 2] == b"BC":  # BGZF block-size subfield
                if slen != 2 or i + 4 + 2 > len(extra):
                    raise ValueError(f"malformed BC subfield at byte {coffset}")
                return struct.unpack_from("<H", extra, i + 4)[0] + 1
            i += 4 + slen
        raise ValueError(f"BGZF block without BC subfield at byte {coffset}")

    def _blocks(self, buf: bytes, buf_start: int, stop_coff: int):
        """Yield (abs_coffset, block_bytes, decompressed) for blocks from
        `buf_start` (the absolute file offset of buf[0], a block boundary)
        until stop_coff (first block starting beyond it) or the end of the
        buffer. Blocks truncated by the buffer edge are not yielded — the
        batch loop refetches starting there. Contract: each fetched batch is
        >= the BGZF max block size, so every range contains at least one
        complete block.
        """
        rel = 0
        while buf_start + rel <= stop_coff:
            size = self._bgzf_block_size(buf, rel)
            if size is None or rel + size > len(buf):
                return
            block = buf[rel : rel + size]
            decompressor = zlib.decompressobj(31)
            yield buf_start + rel, block, decompressor.decompress(block)
            rel += size

    # -- public API ----------------------------------------------------------

    _FETCH_BATCH = 1 << 18  # 256 KiB of compressed bytes per ranged request

    def fetch(self, contig: str, start: int, end: int) -> list[str]:
        """Return raw VCF data lines overlapping [start, end] (1-based,
        inclusive on both ends — VCF POS semantics for substitutions).

        Lines are returned whole even when they straddle BGZF block
        boundaries; duplicates from overlapping bins/chunks are collapsed;
        output is file order.

        Efficiency: ancestor bins (bin 0 in particular) hold chunks that can
        span a whole chromosome. Three guards keep transfers tiny:
        1. every line is indexed in the leaf bin of each 16 kb window it
           touches, so leaf bins alone would find all locally-sized lines;
           ancestor bins are still consulted for giant-span records;
        2. ranged requests are issued in <=256 KiB batches aligned to block
           boundaries, advancing only while decoding still needs data;
        3. VCF lines are POS-sorted, so the first decoded line with POS > end
           ends the ENTIRE scan (every later line, in any chunk, is beyond).
        """
        if start > end or start < 1:
            raise ValueError(f"invalid region {contig}:{start}-{end}")
        idx = self._load_index()
        ref = idx.contig_index(contig)
        chunks = idx.query(ref, start - 1, end)  # 0-based half-open
        if not chunks:
            return []

        seen: dict[int, str] = {}

        def keep(text: str) -> bool:
            fields = text.split("\t")
            if len(fields) < 5:
                return False
            try:
                pos = int(fields[1])
            except ValueError:
                return False
            ref_end = pos - 1 + max(len(fields[3]), 1)
            return pos <= end and ref_end >= start

        done = False
        for chunk in chunks:
            if done:
                break
            carry, carry_voff = b"", chunk.beg
            coff = chunk.beg >> 16
            chunk_end_block = chunk.end >> 16
            while not done:
                batch_end = min(
                    coff + self._FETCH_BATCH - 1,
                    chunk_end_block + _MAX_BGZF_BLOCK + 64,
                )
                buf = self._range_get(coff, batch_end)
                next_coff = None
                for bcoff, block, data in self._blocks(buf, coff, chunk_end_block):
                    next_coff = bcoff + len(block)
                    stream = carry + data
                    base = len(carry)  # stream bytes inherited from prev block
                    parts = stream.split(b"\n")
                    new_carry = parts.pop()
                    sp = 0
                    for line in parts:
                        if sp < base:
                            voff = carry_voff  # line began in an earlier block
                        else:
                            voff = (bcoff << 16) | (sp - base)
                        if chunk.beg <= voff < chunk.end:
                            text = line.decode("utf-8", "replace")
                            seen.setdefault(voff, text)
                            fields = text.split("\t", 3)
                            try:
                                if int(fields[1]) > end:  # POS-sorted → done
                                    done = True
                                    break
                            except (ValueError, IndexError):
                                pass
                        sp += len(line) + 1
                    if done:
                        break
                    if parts:
                        # a line is now in progress at the end of this block
                        carry = new_carry
                        carry_voff = (bcoff << 16) | (len(stream) - len(new_carry) - base)
                    elif new_carry:
                        # block ended mid-line: partial began earlier, keep voff
                        carry = new_carry
                    else:
                        carry = b""
                        carry_voff = (bcoff << 16) | len(data)
                if done or next_coff is None or next_coff > chunk_end_block:
                    break  # chunk exhausted (or scan complete)
                if next_coff <= coff:  # no-progress guard; cannot happen
                    break
                coff = next_coff

        return [seen[v] for v in sorted(seen) if keep(seen[v])]
