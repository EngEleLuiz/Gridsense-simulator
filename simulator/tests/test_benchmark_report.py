"""scripts/benchmark_power_flow.py writes a flat report that documentation can cite (A2)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import benchmark_power_flow as bench
import check_traceability as ct

REPORT = {
    "created_utc": "2026-12-05T10:00:00+00:00",
    "settings": {"networks": ["cigre_lv"], "batch_sizes": [64, 1008]},
    "provenance": {"git_commit": "a" * 40},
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


def test_flat_rows_have_one_row_per_study_with_the_device_that_ran() -> None:
    rows = bench.flat_rows(REPORT, 1008)
    by_crit = {(r["network"], r["criterion"]): r for r in rows}
    assert set(by_crit) == {("cigre_lv", "per_power_flow_cpu_float64_batch1008"),
                            ("cigre_lv", "end_to_end_prodist_week_pandapower"),
                            ("cigre_lv", "end_to_end_prodist_week_torch")}      # batch 64 and unsupported: no row
    pf = by_crit[("cigre_lv", "per_power_flow_cpu_float64_batch1008")]
    assert pf["max_abs_dv_pu"] == 2.6e-09 and pf["device"] == "cpu" and pf["git_commit"] == "a" * 40
    assert pf["protocol_applicable"] is False and pf["timing_is_result"] is False
    assert by_crit[("cigre_lv", "end_to_end_prodist_week_torch")]["device"] == "cpu"
    assert by_crit[("cigre_lv", "end_to_end_prodist_week_pandapower")]["lambda_max"] == 2.0168


def test_the_written_report_is_cited_by_a_validation_tag(tmp_path, capsys) -> None:
    path = bench.write_validation_report(REPORT, 1008, tmp_path / "validation")
    assert path.name.startswith("benchmark-") and path.suffix == ".json" and b"\r\n" not in path.read_bytes()
    assert json.loads(path.read_text(encoding="utf-8"))["rows"]
    tag = "{{trace source=validation file=%s network=cigre_lv criterion=%s field=%s}}"
    doc = tmp_path / "doc.md"
    doc.write_text(
        f"dV 2.6e-09 {tag % (path.name, 'per_power_flow_cpu_float64_batch1008', 'max_abs_dv_pu')}, "
        f"capacities 2.0168 {tag % (path.name, 'end_to_end_prodist_week_pandapower', 'lambda_max')} and "
        f"2.0156 {tag % (path.name, 'end_to_end_prodist_week_torch', 'lambda_max')}.\n", encoding="utf-8")
    assert ct.main(["--results", str(path.parent), "--docs", str(doc), "--protocol-dir", str(tmp_path)]) == 0
    assert "3 cited number(s), 0 problem(s)." in capsys.readouterr().out
    doc.write_text(doc.read_text(encoding="utf-8").replace("2.0156", "2.0157"), encoding="utf-8")
    assert ct.main(["--results", str(path.parent), "--docs", str(doc), "--protocol-dir", str(tmp_path)]) == 1
