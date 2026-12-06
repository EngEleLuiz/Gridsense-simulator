"""Rejection and edge paths of the dataset core: ProfileSet invariants, regularize, cache downloads."""

from __future__ import annotations

import io
import urllib.error

import numpy as np
import pandas as pd
import pytest
from gridsense_sim.datasets import DataCache, DataNotAvailableError, ProfileKind, ProfileSet
from gridsense_sim.datasets.base import Site
from gridsense_sim.datasets.cache import ChecksumMismatchError
from gridsense_sim.datasets.quality import QualityIssue, QualityReport, _jsonable, regularize

SITE = Site("t", -27.6, -48.6, -3.0, None)
STEP = pd.Timedelta("1h")


def _frame(index) -> pd.DataFrame:
    return pd.DataFrame({"a": np.arange(len(index), dtype=float)}, index=index)


def _make(index, columns=True) -> ProfileSet:
    df = _frame(index) if columns else pd.DataFrame(index=index)
    return ProfileSet("t", ProfileKind.LOAD_KW, df, STEP, SITE)


def test_profile_set_invariants_each_have_a_clear_message() -> None:
    utc = pd.date_range("2024-01-01", periods=4, freq="1h", tz="UTC")
    with pytest.raises(ValueError, match="tz-aware"):
        _make(pd.date_range("2024-01-01", periods=4, freq="1h"))
    with pytest.raises(ValueError, match="must be in UTC"):
        _make(utc.tz_convert("America/Sao_Paulo"))
    with pytest.raises(ValueError, match="duplicate timestamps"):
        _make(utc[[0, 1, 1, 2]])
    with pytest.raises(ValueError, match="must be increasing"):
        _make(utc[[0, 2, 1, 3]])
    with pytest.raises(ValueError, match="not a regular"):
        _make(utc[[0, 1, 3]])
    with pytest.raises(ValueError, match="no series"):
        _make(utc, columns=False)


def test_select_returns_a_subset_and_rejects_unknown_series() -> None:
    utc = pd.date_range("2024-01-01", periods=4, freq="1h", tz="UTC")
    df = pd.DataFrame({"a": 1.0, "b": 2.0}, index=utc)
    ps = ProfileSet("t", ProfileKind.LOAD_KW, df, STEP, SITE)
    assert list(ps.select(["b"]).data.columns) == ["b"]
    assert ps.end == utc[-1] + STEP
    with pytest.raises(KeyError, match="unknown series"):
        ps.select(["zzz"])


def test_quality_issue_severity_and_json_helpers() -> None:
    with pytest.raises(ValueError, match="severity must be"):
        QualityIssue("x", "catastrophic", "nope")
    out = _jsonable({"n": np.int64(3), "x": np.float64("nan"), "t": pd.Timestamp("2024-01-01", tz="UTC"),
                     "l": (np.float64(1.23456789),)})
    assert out["n"] == 3 and out["x"] is None and out["l"] == [1.234568] and out["t"].startswith("2024-01-01")
    rep = QualityReport("t")
    rep.add("w", "warning", "detail", 2)
    rep.stats["k"] = 1
    assert "(n=2)" in rep.summary() and "stat    k = 1" in rep.summary()


def test_regularize_reports_duplicates_off_grid_and_missing_steps() -> None:
    idx = pd.DatetimeIndex(["2024-01-01 00:00", "2024-01-01 01:00", "2024-01-01 01:00",
                            "2024-01-01 02:30", "2024-01-01 04:00"], tz="UTC")
    df = pd.DataFrame({"a": [1.0, 2.0, 4.0, 9.0, 5.0]}, index=idx)
    rep = QualityReport("t")
    out = regularize(df, STEP, rep)
    codes = {i.code: i for i in rep.issues}
    assert codes["duplicate_timestamps"].severity == "warning"  # 2.0 vs 4.0 conflict
    assert "off_grid_timestamps" in codes and codes["missing_timestamps"].count == 2
    assert len(out) == 5 and out.loc["2024-01-01 01:00", "a"] == pytest.approx(3.0)
    same = pd.DataFrame({"a": [1.0, 1.0]}, index=idx[[0, 0]])
    rep2 = QualityReport("t")
    regularize(same, STEP, rep2)
    assert rep2.issues[0].severity == "info"


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_fetch_checksum_and_http_error_policy(tmp_path, monkeypatch) -> None:
    cache = DataCache(root=tmp_path, offline=False, retries=3, backoff_s=0)
    calls = []

    def urlopen(req, timeout=None):
        calls.append(req.full_url)
        if "missing" in req.full_url:
            raise urllib.error.HTTPError(req.full_url, 404, "not found", {}, None)
        if "flaky" in req.full_url and len(calls) < 3:
            raise urllib.error.URLError("temporary")
        return _Resp(b"payload")

    monkeypatch.setattr("urllib.request.urlopen", urlopen)
    with pytest.raises(DataNotAvailableError, match="HTTP Error 404"):
        cache.fetch("d", "m.bin", ["http://x/missing"])
    assert len(calls) == 1  # a 404 is a client error: no retry
    calls.clear()
    src = cache.fetch("d", "f.bin", ["http://x/flaky"])
    assert len(calls) == 3 and src.size_bytes == len(b"payload")  # two URLErrors, then success
    with pytest.raises(ChecksumMismatchError, match="expected"):
        cache.fetch("d", "f.bin", ["http://x/flaky"], expected_sha256="0" * 64)
    assert cache.fetch("d", "f.bin", ["http://x/flaky"], expected_sha256=src.sha256).sha256 == src.sha256
