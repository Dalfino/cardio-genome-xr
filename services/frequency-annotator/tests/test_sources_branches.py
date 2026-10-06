"""frequency-annotator branch tests: source dispatch + gnomAD API parsing.

GnomadApiSource.lookup is unit-tested with a mocked socket (never hits the
network): the three payload shapes (API error, no hits, real hit with
population sub-fields) are pinned so the parser cannot drift silently.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT / "packages" / "cgen-core"))
sys.path.insert(0, str(REPO_ROOT / "services" / "frequency-annotator"))

from cgen_core.config import Settings  # noqa: E402
from frequency_annotator.sources import (  # noqa: E402
    GnomadApiSource,
    LocalTsvSource,
    NullSource,
    build_source,
)


class _FakeResp:
    def __init__(self, payload: dict) -> None:
        self._body = json.dumps(payload).encode("utf-8")

    def read(self) -> bytes:
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _mock_gnomad(monkeypatch, payload: dict) -> GnomadApiSource:
    captured: dict = {}

    def fake_urlopen(req, timeout=None):
        captured["url"] = req.full_url
        captured["body"] = json.loads(req.data.decode("utf-8"))
        return _FakeResp(payload)

    import urllib.request

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    src = GnomadApiSource()
    src._captured = captured  # type: ignore[attr-defined]
    return src


def test_gnomad_api_error_payload_is_honest(monkeypatch):
    src = _mock_gnomad(monkeypatch, {"errors": [{"message": "boom"}]})
    rec = src.lookup("MYH7", "NM_000257.4:c.1208G>A")
    assert rec["af_total"] is None
    assert "API errors" in rec["note"]
    assert rec["source"] == "gnomad-api"


def test_gnomad_api_no_hits_is_absent_with_caveat(monkeypatch):
    src = _mock_gnomad(monkeypatch, {"data": {"hgvseSearch": []}})
    rec = src.lookup("MYH7", "NM_000257.4:c.1208G>A")
    assert rec["af_total"] is None
    assert "no matching variant" in rec["note"]
    assert "coverage caveat" in rec["note"]


def test_gnomad_api_hit_parses_af_and_populations(monkeypatch):
    src = _mock_gnomad(
        monkeypatch,
        {
            "data": {
                "hgvseSearch": [
                    {
                        "variantId": "14-23429278-C-T",
                        "ac": 3,
                        "an": 100,
                        "populations": [
                            {"id": "nfe", "ac": 2, "an": 50},
                            {"id": "afr", "ac": 0, "an": 40},
                        ],
                    }
                ]
            }
        },
    )
    rec = src.lookup("MYH7", "NM_000257.4:c.1208G>A")
    assert rec["af_total"] == 0.03
    # zero-AF populations are INCLUDED as 0.0 (absent ac, present an)
    assert rec["af_pop"] == {"nfe": 0.04, "afr": 0.0}
    assert rec["ac"] == 3 and rec["an"] == 100
    assert rec["note"] == "variant 14-23429278-C-T"
    # request shape: GraphQL POST with the hgvs + dataset variables
    assert src._captured["body"]["variables"]["hgvs"] == "NM_000257.4:c.1208G>A"


def test_build_source_dispatch(monkeypatch, tmp_path):
    online = Settings(offline=False)
    monkeypatch.delenv("CGX_FREQ_SOURCE", raising=False)
    assert isinstance(build_source(online), NullSource)  # default spec
    monkeypatch.setenv("CGX_FREQ_SOURCE", "local")
    assert isinstance(build_source(online), LocalTsvSource)
    monkeypatch.setenv("CGX_FREQ_SOURCE", "gnomad-api")
    assert isinstance(build_source(online), GnomadApiSource)
    monkeypatch.setenv("CGX_FREQ_SOURCE", "bogus")
    with pytest.raises(RuntimeError, match="unknown CGX_FREQ_SOURCE"):
        build_source(online)
    # offline always wins, regardless of spec
    monkeypatch.setenv("CGX_FREQ_SOURCE", "gnomad-api")
    assert isinstance(build_source(Settings(offline=True)), NullSource)


MINI_TSV = """\
gene\thgvs_c\taf_total\taf_nfe\taf_afr\taf_amr\taf_asj\taf_eas\taf_sas\tcoverage_mean
MYH7\tNM_000257.4:c.1208G>A\t0.0000007\t0.0000009\t0\t.\t.\t.\t.\t32.5
TNNI3\tNM_000363.5:c.575G>A\t.\t.\t.\t.\t.\t.\t.\t.
"""


def test_local_tsv_lookup_hit_miss_and_null_handling(tmp_path):
    tsv = tmp_path / "frequency_panel.tsv"
    tsv.write_text(MINI_TSV)
    src = LocalTsvSource(tsv)
    hit = src.lookup("myh7", "NM_000257.4:c.1208G>A")  # gene case-insensitive
    assert hit["af_total"] == 7e-07
    assert hit["af_pop"] == {"nfe": 9e-07, "afr": 0.0}
    assert hit["coverage_mean"] == 32.5
    # absent-vs-unaavailable honesty: '.' values parse to None, not 0.0
    miss_hit = src.lookup("TNNI3", "NM_000363.5:c.575G>A")
    assert miss_hit["af_total"] is None and miss_hit["af_pop"] == {}
    assert src.lookup("TNNI3", "NM_000363.5:c.1A>T") is None
