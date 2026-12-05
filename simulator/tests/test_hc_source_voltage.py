"""Source (external grid) voltage as a study condition on balanced networks.

Tap control is out of scope (fixed taps). This sensitivity shows how far a
capacity depends on the voltage the feeder is operated at.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

import run_hosting_capacity_study as study  # noqa: E402


def _run(tmp_path, *extra: str) -> dict:
    import pyarrow.parquet as pq

    study.main(["--network", "cigre_lv", "--methods", "deterministic", "--framework", "prodist_m8_bt",
                "--output-dir", str(tmp_path), *extra])
    files = sorted(tmp_path.rglob("*.parquet"), key=lambda p: p.stat().st_mtime)
    return json.loads(pq.read_table(files[-1]).to_pylist()[0]["raw_value"])


def test_lower_source_voltage_leaves_more_room_for_pv(tmp_path) -> None:
    base = _run(tmp_path / "a")
    low = _run(tmp_path / "b", "--source-vm-pu", "0.98")
    same = _run(tmp_path / "c", "--source-vm-pu", str(low["params"]["source_vm_pu_network_default"][0]))
    assert base["status"] == low["status"] == "ok"
    assert "source_vm_pu" not in base["params"] and "source_vm_pu" not in base
    assert low["params"]["source_vm_pu"] == 0.98 and low["source_vm_pu"] == 0.98
    assert low["lambda_max"] > base["lambda_max"]          # overvoltage-bound: more headroom
    assert same["lambda_max"] == pytest.approx(base["lambda_max"])   # overriding with the default changes nothing


def test_every_row_records_the_networks_default_source_voltage_and_device(tmp_path) -> None:
    from gridsense_sim.networks import make_network

    expected = float(make_network("cigre_lv").ext_grid["vm_pu"].iloc[0])   # read from the network, not typed here
    base = _run(tmp_path / "a")
    low = _run(tmp_path / "b", "--source-vm-pu", "0.98")
    assert base["source_vm_pu_default"] == expected and base["device"] == "cpu"
    assert low["source_vm_pu_default"] == expected and low["source_vm_pu"] == 0.98   # override is not the default
    assert "source_vm_pu" not in base                      # unchanged: still only set when overridden


def test_source_voltage_at_the_upper_limit_is_a_recorded_infeasible_baseline(tmp_path) -> None:
    high = _run(tmp_path, "--source-vm-pu", "1.06")         # above the PRODIST adequate band (1.05)
    assert high["status"] == "baseline_infeasible" and high["bounded"] is False
    assert high["device"] == "cpu"                           # failed rows name the device too


def test_a_crashing_run_still_records_the_requested_device(tmp_path, monkeypatch) -> None:
    import pyarrow.parquet as pq

    def boom(*_a, **_k):
        raise RuntimeError("solver exploded")

    monkeypatch.setattr(study, "_run_qsts", boom)
    with pytest.raises(SystemExit):                          # an unexpected error exits 1 after writing the rows
        study.main(["--network", "cigre_lv", "--methods", "qsts", "--qsts-criterion", "prodist_m8_drp_drc",
                    "--qsts-backend", "torch", "--device", "cuda:7", "--output-dir", str(tmp_path)])
    row = json.loads(pq.read_table(next(tmp_path.rglob("*.parquet"))).to_pylist()[0]["raw_value"])
    assert row["status"] == "error" and row["device"] == "cuda:7"   # from the arguments, not a hardcoded "cpu"


def test_source_voltage_reaches_the_duration_qsts(tmp_path) -> None:
    import pyarrow.parquet as pq

    common = ["--network", "cigre_lv", "--methods", "qsts", "--qsts-criterion", "prodist_m8_drp_drc",
              "--qsts-total-steps", "168", "--qsts-steps-per-day", "24", "--qsts-peak-load", "1.0",
              "--tolerance", "0.05"]
    out = {}
    for name, extra in (("default", []), ("low", ["--source-vm-pu", "0.98"])):
        study.main([*common, *extra, "--output-dir", str(tmp_path / name)])
        out[name] = json.loads(pq.read_table(next((tmp_path / name).rglob("*.parquet"))).to_pylist()[0]["raw_value"])
    assert out["low"]["status"] == out["default"]["status"] == "ok"
    assert out["low"]["lambda_max"] > out["default"]["lambda_max"]


def test_source_voltage_is_validated() -> None:
    with pytest.raises(SystemExit):
        study.parse_args(["--network", "cigre_lv", "--source-vm-pu", "1.3"])
