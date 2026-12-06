"""``gridsense-data`` command line: list, info, qc and build-series on fixture files (offline)."""

from __future__ import annotations

import argparse
import json

import _dataset_fixtures as fx
import pytest
from gridsense_sim.datasets import PRESET_SITES, cli, load_series


@pytest.fixture(autouse=True)
def _offline(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("GRIDSENSE_OFFLINE", "1")
    monkeypatch.setenv("GRIDSENSE_DATA_DIR", str(tmp_path / "raw"))


def test_site_accepts_presets_and_lat_lon_and_rejects_garbage() -> None:
    assert cli._site("natal") is PRESET_SITES["natal"]
    site = cli._site("-27.5,-48.5,-3")
    assert (site.latitude, site.longitude, site.utc_offset_hours) == (-27.5, -48.5, -3.0)
    assert cli._site("10.0,-45.0").utc_offset_hours == -3  # rounded lon/15 when no offset is given
    with pytest.raises(argparse.ArgumentTypeError, match="--site must be one of"):
        cli._site("nowhere")


def test_list_and_info_print_the_registry(capsys) -> None:
    assert cli.main(["list"]) == 0
    out = capsys.readouterr().out
    assert "ausgrid" in out and "inmet" in out
    assert cli.main(["info", "inmet"]) == 0
    assert json.loads(capsys.readouterr().out)  # valid JSON


def test_qc_prints_text_and_json_and_exit_code_follows_errors(tmp_path, capsys) -> None:
    src = fx.write_ausgrid(tmp_path / "a.csv", days=10)
    assert cli.main(["qc", "ausgrid", "--source-file", str(src)]) == 0
    text = capsys.readouterr().out
    assert text.startswith("ausgrid:") and "source " in text and "sha256=" in text
    assert cli.main(["--verbose", "qc", "ausgrid", "--source-file", str(src), "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert set(payload) == {"profile_set", "quality"} and payload["quality"]["dataset"]


def test_qc_exits_one_when_the_quality_report_has_errors(tmp_path, monkeypatch, capsys) -> None:
    ps = cli.load_dataset("ausgrid", None, str(fx.write_ausgrid(tmp_path / "a.csv", days=10)))
    ps.quality.add("forced_error", "error", "injected for the exit-code test")
    monkeypatch.setattr(cli, "load_dataset", lambda *a, **k: ps)
    assert cli.main(["qc", "ausgrid"]) == 1
    assert "ERROR" in capsys.readouterr().out


def test_build_series_writes_a_verified_series_and_prints_diagnostics(tmp_path, capsys) -> None:
    load = fx.write_ausgrid(tmp_path / "a.csv", start="2012-12-20", days=30)
    pv = fx.write_inmet_official(tmp_path / "A806.CSV", days=40)
    out = tmp_path / "series"
    rc = cli.main([
        "build-series", "--load", "ausgrid", "--load-file", str(load),
        "--pv", "inmet", "--pv-file", str(pv), "--site", "florianopolis",
        "--start", "2024-01-02", "--days", "7", "--steps-per-day", "48",
        "--seed", "7", "--no-align-weekday", "--out", str(out),
    ])
    assert rc == 0
    printed = capsys.readouterr().out
    assert printed.startswith("wrote ") and "manifest sha256" in printed and "PV capacity factor" in printed
    parquet = next(tmp_path.glob("series*.parquet"))
    assert load_series(parquet).series.n_steps == 7 * 48
