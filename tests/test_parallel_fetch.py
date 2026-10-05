"""parallel_fetch — region math + progress sidecar (offline, network-free)."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from parallel_fetch import Progress, region_bounds  # noqa: E402


def test_region_bounds_cover_and_partition():
    bounds = region_bounds(1000, 4)
    starts = [b[0] for b in bounds]
    ends = [b[1] for b in bounds]
    assert starts[0] == 0 and ends[-1] == 1000
    # contiguous, non-overlapping
    for i in range(len(bounds) - 1):
        assert ends[i] == starts[i + 1]
    # last region absorbs the remainder
    assert sum(e - s for s, e in bounds) == 1000


def test_region_bounds_uneven_split():
    bounds = region_bounds(10, 3)
    assert bounds[0] == (0, 3)
    assert bounds[1] == (3, 6)
    assert bounds[2] == (6, 10)  # remainder absorbed


def test_progress_roundtrip(tmp_path):
    sidecar = tmp_path / "f.regions.json"
    p = Progress(sidecar, total=100, n_regions=3, identity={"etag": "abc", "last_modified": None})
    p.add(0, 10)
    p.add(2, 5)
    p.flush()
    q = Progress.load(
        sidecar,
        total=100,
        n_regions=3,
        identity={"etag": "abc", "last_modified": None},
    )
    assert q.done == [10, 0, 5]
    assert not q.complete()
    # regression: every region having SOME bytes is not completion
    q.add(1, 1)
    q.add(2, 1)
    assert q.done == [10, 1, 6]
    assert not q.complete(), "truthiness bug: nonzero != complete"
    q.add(0, 24)
    q.add(1, 33)
    q.add(2, 28)
    assert q.complete()
    q.flush()
    assert json.loads(sidecar.read_text())["done"] == [34, 34, 34]


def test_progress_load_resets_on_stream_count_change(tmp_path):
    sidecar = tmp_path / "f.regions.json"
    sidecar.write_text(json.dumps({"total": 100, "identity": {}, "done": [50, 50]}))
    q = Progress.load(sidecar, total=100, n_regions=4, identity={})
    assert q.done == [0, 0, 0, 0]  # layout changed -> counters reset (idempotent refetch)


def test_progress_load_missing_file(tmp_path):
    q = Progress.load(tmp_path / "absent.json", total=10, n_regions=2, identity={})
    assert q.done == [0, 0]
