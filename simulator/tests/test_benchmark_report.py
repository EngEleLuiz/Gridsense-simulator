"""scripts/benchmark_power_flow.py writes a flat report that documentation can cite (A2)."""

from __future__ import annotations

import json
import sys
from argparse import Namespace
from pathlib import Path
from types import SimpleNamespace

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import benchmark_power_flow as bench
import check_traceability as ct

REPORT = {
    "created_utc": "2026-12-05T10:00:00+00:00",
    "settings": {"networks": ["cigre_lv"], "batch_sizes": [64, 1008]},
    "provenance": {"git_commit": "a" * 40, "git_dirty": False},
    "per_power_flow": [
        {"network": "cigre_lv", "buses": 44, "pandapower_ms_per_pf": 27.1, "batched": [
            {"device": "cpu", "dtype": "float64", "batch": 64, "us_per_pf": 9.0,
             "speedup_vs_pandapower": 3000.0, "max_abs_dv_pu": 5.0e-09},
            {"device": "cpu", "dtype": "float64", "batch": 1008, "us_per_pf": 5.8,
             "speedup_vs_pandapower": 4672.0, "max_abs_dv_pu": 2.6e-09}]},
        {"network": "odd_net", "buses": 3, "pandapower_ms_per_pf": 1.0, "unsupported": "no"},
    ],
    "end_to_end": [{"network": "cigre_lv", "readings": 1008, "runs": [
        {"backend": "pandapower", "seconds": 74.0, "lambda_max": 2.0168, "power_flows": 2845},
        {"backend": "torch/cpu", "seconds": 0.5, "lambda_max": 2.0156, "power_flows": 10761,
         "abs_diff_lambda": 0.0012}]}],
}
TAG = "{{trace source=validation file=%s network=cigre_lv criterion=%s field=%s}}"


def _cite(path: Path, text: str) -> int:
    doc = path.parent / "doc.md"
    doc.write_text(text, encoding="utf-8")
    return ct.main(["--results", str(path.parent), "--docs", str(doc), "--protocol-dir", str(path.parent)])


def test_flat_rows_have_one_row_per_study_with_the_device_that_ran() -> None:
    rows = bench.flat_rows(REPORT, 1008)
    by_crit = {(r["network"], r["criterion"]): r for r in rows}
    assert set(by_crit) == {("cigre_lv", "per_power_flow_cpu_float64_batch1008"),
                            ("cigre_lv", "end_to_end_prodist_week_pandapower"),
                            ("cigre_lv", "end_to_end_prodist_week_torch_cpu")}      # batch 64 and unsupported: no row
    pf = by_crit[("cigre_lv", "per_power_flow_cpu_float64_batch1008")]
    assert pf["max_abs_dv_pu"] == 2.6e-09 and pf["device"] == "cpu" and pf["git_commit"] == "a" * 40
    assert pf["git_dirty"] is False
    assert pf["protocol_applicable"] is False and pf["timing_is_result"] is False
    assert by_crit[("cigre_lv", "end_to_end_prodist_week_torch_cpu")]["device"] == "cpu"
    assert by_crit[("cigre_lv", "end_to_end_prodist_week_pandapower")]["lambda_max"] == 2.0168


def test_the_written_report_is_cited_by_a_validation_tag(tmp_path) -> None:
    path = bench.write_validation_report(REPORT, 1008, tmp_path / "validation")
    assert path.name.startswith("benchmark-") and path.suffix == ".json" and b"\r\n" not in path.read_bytes()
    assert json.loads(path.read_text(encoding="utf-8"))["rows"]
    ok = (f"dV 2.6e-09 {TAG % (path.name, 'per_power_flow_cpu_float64_batch1008', 'max_abs_dv_pu')}, "
          f"capacities 2.0168 {TAG % (path.name, 'end_to_end_prodist_week_pandapower', 'lambda_max')} and "
          f"2.0156 {TAG % (path.name, 'end_to_end_prodist_week_torch_cpu', 'lambda_max')}.\n")
    assert _cite(path, ok) == 0
    assert _cite(path, ok.replace("2.0156", "2.0157")) == 1


def test_cpu_and_cuda_rows_of_one_network_do_not_collide(tmp_path) -> None:
    report = json.loads(json.dumps(REPORT))
    report["end_to_end"][0]["runs"].append({"backend": "torch/cuda", "seconds": 0.2, "lambda_max": 2.0150,
                                            "power_flows": 10761, "abs_diff_lambda": 0.0018})
    path = bench.write_validation_report(report, 1008, tmp_path / "validation")
    text = (f"cpu 2.0156 {TAG % (path.name, 'end_to_end_prodist_week_torch_cpu', 'lambda_max')} "
            f"cuda 2.0150 {TAG % (path.name, 'end_to_end_prodist_week_torch_cuda', 'lambda_max')}.\n")
    assert _cite(path, text) == 0


def test_a_dirty_tree_report_cannot_be_cited(tmp_path, capsys) -> None:
    report = json.loads(json.dumps(REPORT))
    report["provenance"]["git_dirty"] = True
    path = bench.write_validation_report(report, 1008, tmp_path / "validation")
    text = f"dV 2.6e-09 {TAG % (path.name, 'per_power_flow_cpu_float64_batch1008', 'max_abs_dv_pu')}.\n"
    assert _cite(path, text) == 1
    assert "dirty tree" in capsys.readouterr().err


# --- the device that ran is detected, not copied from the request ----------------------------------------

class _FakeSolver:
    """Resolves any request to the CPU, as BatchedSolver does when no GPU is usable."""

    def __init__(self, model, device="auto", dtype="float64", memory_mb=1024) -> None:
        self.device = "cpu"

    def solve(self, load, pv, lam):
        return SimpleNamespace(vm=np.zeros((len(load), 2)))


def test_bench_network_records_the_device_the_solver_resolved(monkeypatch) -> None:
    net = SimpleNamespace(bus=[0, 1], load=[0])
    monkeypatch.setattr(bench, "make_network", lambda key: net)
    monkeypatch.setattr(bench, "voltage_scope_buses", lambda n, limits: [0, 1])
    monkeypatch.setattr(bench, "limits_for", lambda key: None)
    monkeypatch.setattr(bench, "proportional_to_load", lambda n: SimpleNamespace(base_mw_per_bus={0: 1.0}))
    monkeypatch.setattr(bench, "time_pandapower",
                        lambda *a: (0.001, np.zeros((3, 2)), (np.ones(3), np.ones(3), np.ones(3))))
    monkeypatch.setattr(bench, "build_model", lambda *a: SimpleNamespace(n_inj=1))
    monkeypatch.setattr(bench, "BatchedSolver", _FakeSolver)
    monkeypatch.setattr(bench, "time_batched", lambda *a: 1e-6)
    args = Namespace(pandapower_points=3, seed=0, dtypes=["float64"], batch_sizes=[8], repeats=1, memory_mb=1)
    row = bench.bench_network("cigre_lv", args, ["cuda"])           # cuda requested, the solver ran on cpu
    assert [b["device"] for b in row["batched"]] == ["cpu"]


def test_end_to_end_records_the_resolved_device(monkeypatch) -> None:
    from gridsense_sim.hosting_capacity import qsts_batched, qsts_duration, timeseries

    result = SimpleNamespace(lambda_max=2.0, power_flows=3)
    monkeypatch.setattr(timeseries, "build_synthetic_series", lambda *a, **k: None)
    monkeypatch.setattr(qsts_duration, "find_hosting_capacity_duration", lambda *a, **k: result)
    monkeypatch.setattr(qsts_batched, "find_hosting_capacity_duration_batched", lambda *a, **k: result)
    monkeypatch.setattr(bench, "make_network", lambda key: None)
    monkeypatch.setattr(bench, "resolve_device", lambda d: "cpu" if d == "auto" else d)
    e2e = bench.end_to_end("cigre_lv", Namespace(seed=0), ["auto"])
    assert [r["backend"] for r in e2e["runs"]] == ["pandapower", "torch/cpu"]       # not torch/auto


# --- OpenDSS next to pandapower and the batched solver (M4) ----------------------------------------------

def test_opendss_time_is_in_the_table_and_the_flat_rows() -> None:
    report = json.loads(json.dumps(REPORT))
    report["per_power_flow"][0].update({"opendss_ms_per_pf": 0.4, "opendss_max_abs_dv_pu": 2.0e-08})
    report["per_power_flow"][1]["opendss_unsupported"] = "Exactly one external grid in service is supported."
    table = bench.markdown(report["per_power_flow"], 1008)
    assert "OpenDSS ms/PF" in table
    assert "| cigre_lv | 44 | 27.1 | 0.4 | cpu |" in table
    assert "| odd_net | 3 | 1.0 | not supported |" in table
    row = next(r for r in bench.flat_rows(report, 1008) if r["criterion"] == "per_power_flow_cpu_float64_batch1008")
    assert row["opendss_ms_per_pf"] == 0.4 and row["opendss_max_abs_dv_pu"] == 2.0e-08
    plain = next(r for r in bench.flat_rows(REPORT, 1008) if r["criterion"] == "per_power_flow_cpu_float64_batch1008")
    assert "opendss_ms_per_pf" not in plain                 # reports made without OpenDSS keep their shape


def test_time_opendss_agrees_with_pandapower_on_the_same_points() -> None:
    import pytest

    pytest.importorskip("opendssdirect")
    from gridsense_sim.hosting_capacity import limits_for, proportional_to_load, voltage_scope_buses

    net = bench.make_network("cigre_lv")
    scope = voltage_scope_buses(net, limits_for("cigre_lv"))
    alloc = proportional_to_load(net)
    _, pp_vm, _ = bench.time_pandapower("cigre_lv", alloc, scope, 4, 0)
    seconds, od_vm = bench.time_opendss("cigre_lv", alloc, scope, 4, 0)
    assert seconds > 0.0 and od_vm.shape == pp_vm.shape
    assert float(np.max(np.abs(od_vm - pp_vm))) < 1e-6


def test_bench_network_reports_networks_opendss_cannot_translate(monkeypatch) -> None:
    net = SimpleNamespace(bus=[0, 1], load=[0])
    monkeypatch.setattr(bench, "make_network", lambda key: net)
    monkeypatch.setattr(bench, "voltage_scope_buses", lambda n, limits: [0, 1])
    monkeypatch.setattr(bench, "limits_for", lambda key: None)
    monkeypatch.setattr(bench, "proportional_to_load", lambda n: SimpleNamespace(base_mw_per_bus={0: 1.0}))
    monkeypatch.setattr(bench, "time_pandapower",
                        lambda *a: (0.001, np.zeros((3, 2)), (np.ones(3), np.ones(3), np.ones(3))))

    def refuse(*a):
        raise bench.od.UnsupportedForOpenDss("Exactly one external grid in service is supported.")

    monkeypatch.setattr(bench, "time_opendss", refuse)
    monkeypatch.setattr(bench, "build_model", lambda *a: SimpleNamespace(n_inj=1))
    monkeypatch.setattr(bench, "BatchedSolver", _FakeSolver)
    monkeypatch.setattr(bench, "time_batched", lambda *a: 1e-6)
    args = Namespace(pandapower_points=3, seed=0, dtypes=["float64"], batch_sizes=[8], repeats=1, memory_mb=1,
                     opendss=True)
    row = bench.bench_network("lv_schutterwald", args, ["cpu"])
    assert "external grid" in row["opendss_unsupported"] and "opendss_ms_per_pf" not in row
    assert row["batched"]                                  # the other engines are still timed


# --- median of runs, and running without PyTorch (M4 rework) ---------------------------------------------

def test_median_of_runs_takes_the_median_and_keeps_the_first_result() -> None:
    values = iter([5.0, 1.0, 3.0])
    seconds, first = bench.median_of_runs(lambda: (next(values), "vm"), 3)
    assert seconds == 3.0 and first == (5.0, "vm")
    import pytest

    with pytest.raises(ValueError, match="at least 1"):
        bench.median_of_runs(lambda: (1.0,), 0)


def test_bench_network_reports_the_median_of_the_runs(monkeypatch) -> None:
    net = SimpleNamespace(bus=[0, 1], load=[0])
    times = iter([0.003, 0.001, 0.002])
    monkeypatch.setattr(bench, "make_network", lambda key: net)
    monkeypatch.setattr(bench, "voltage_scope_buses", lambda n, limits: [0, 1])
    monkeypatch.setattr(bench, "limits_for", lambda key: None)
    monkeypatch.setattr(bench, "proportional_to_load", lambda n: SimpleNamespace(base_mw_per_bus={0: 1.0}))
    monkeypatch.setattr(bench, "time_pandapower", lambda *a: (
        next(times), np.zeros((3, 2)), (np.ones(3), np.ones(3), np.ones(3))))
    args = Namespace(pandapower_points=3, seed=0, runs=3)
    row = bench.bench_network("cigre_lv", args, [])
    assert row["pandapower_ms_per_pf"] == 2.0 and row["runs"] == 3


def test_without_torch_the_engines_are_timed_and_the_batched_solver_is_not_measured(monkeypatch) -> None:
    net = SimpleNamespace(bus=[0, 1], load=[0])
    monkeypatch.setattr(bench, "make_network", lambda key: net)
    monkeypatch.setattr(bench, "voltage_scope_buses", lambda n, limits: [0, 1])
    monkeypatch.setattr(bench, "limits_for", lambda key: None)
    monkeypatch.setattr(bench, "proportional_to_load", lambda n: SimpleNamespace(base_mw_per_bus={0: 1.0}))
    monkeypatch.setattr(bench, "time_pandapower", lambda *a: (
        0.03, np.zeros((3, 2)), (np.ones(3), np.ones(3), np.ones(3))))
    monkeypatch.setattr(bench, "time_opendss", lambda *a: (0.001, np.zeros((3, 2))))
    monkeypatch.setattr(bench, "build_model", lambda *a: (_ for _ in ()).throw(AssertionError("needs torch")))
    args = Namespace(pandapower_points=3, seed=0, runs=1, opendss=True)
    row = bench.bench_network("cigre_lv", args, [])
    assert row["batched"] == [] and "PyTorch" in row["batched_not_measured"]
    assert row["pandapower_ms_per_pf"] == 30.0 and row["opendss_ms_per_pf"] == 1.0
    table = bench.markdown([row], 1008)
    assert "| cigre_lv | 2 | 30.0 | 1.0 | - | - | not measured |" in table
    flat = bench.flat_rows({**REPORT, "per_power_flow": [row], "end_to_end": []}, 1008)
    assert [r["criterion"] for r in flat] == ["per_power_flow_engines"]
    assert flat[0]["opendss_ms_per_pf"] == 1.0 and "batched_us_per_pf" not in flat[0]


def test_main_runs_without_torch(monkeypatch, tmp_path, capsys) -> None:
    monkeypatch.setattr(bench, "torch_available", lambda: False)
    monkeypatch.setattr(bench, "time_pandapower", lambda *a: (
        0.03, np.zeros((2, 2)), (np.ones(2), np.ones(2), np.ones(2))))
    monkeypatch.setattr(bench, "time_opendss", lambda *a: (0.001, np.zeros((2, 2))))
    monkeypatch.setattr(bench.od, "opendss_available", lambda: True)
    code = bench.main(["--networks", "cigre_lv", "--runs", "2", "--pandapower-points", "2",
                       "--output-dir", str(tmp_path / "out"), "--validation-dir", str(tmp_path / "val")])
    assert code == 0 and "not measured" in capsys.readouterr().out
    report = json.loads(next((tmp_path / "out").glob("power_flow_*.json")).read_text(encoding="utf-8"))
    assert report["devices"] == {} and report["per_power_flow"][0]["runs"] == 2
    assert report["per_power_flow"][0]["batched_not_measured"]


def test_end_to_end_without_torch_stops_with_an_install_hint(monkeypatch, capsys) -> None:
    import pytest

    monkeypatch.setattr(bench, "torch_available", lambda: False)
    with pytest.raises(SystemExit):
        bench.main(["--networks", "cigre_lv", "--end-to-end", "cigre_lv"])
    assert "simulator[gpu]" in capsys.readouterr().err
