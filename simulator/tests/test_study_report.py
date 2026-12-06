"""scripts/run_hosting_capacity_study.py --report-dir: report.csv and report.html for any network."""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

import pyarrow.parquet as pq

import _bdgd_fixtures as fx
from gridsense_sim.bdgd import BuildOptions, build_lv_network, read_tables, save_network
from gridsense_sim.networks import NETWORKS, unregister_network

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import run_hosting_capacity_study as study  # noqa: E402

OPT = BuildOptions(mv_kv=13.8, lv_kv=0.38, load_factor=0.5, vk_percent=4.5)
FAST = ["--methods", "deterministic", "--tolerance", "0.05", "--load-scale", "0.25"]


def _run(tmp_path: Path, extra: list[str]) -> tuple[Path, Path]:
    out, rep = tmp_path / "bronze", tmp_path / "report"
    study.main([*extra, *FAST, "--output-dir", str(out), "--report-dir", str(rep)])
    return rep / "report.csv", rep / "report.html"


def _binding(out_dir: Path) -> str:
    (part,) = sorted((out_dir / "bronze").rglob("*.parquet"))
    return json.loads(pq.read_table(part).to_pylist()[0]["raw_value"])["binding_constraint"]


def test_report_for_a_builtin_network_has_the_binding_constraint(tmp_path) -> None:
    csv_path, html_path = _run(tmp_path, ["--network", "cigre_lv"])
    binding = _binding(tmp_path)
    assert binding and "@" in binding
    rows = list(csv.DictReader(csv_path.open(encoding="utf-8")))
    assert len(rows) == 1 and rows[0]["network"] == "cigre_lv" and rows[0]["method"] == "deterministic"
    assert rows[0]["binding_constraint"] == binding
    assert rows[0]["status"] == "ok" and float(rows[0]["lambda_max"]) > 0
    assert rows[0]["criterion_framework"] == "en50160_envelope" and rows[0]["load_scale"] == "0.25"
    page = html_path.read_text(encoding="utf-8")
    assert binding in page and "Assumptions" in page and "en50160_envelope" in page


def test_report_for_a_bdgd_network_file(tmp_path) -> None:
    net, rep = build_lv_network(read_tables(fx.write(tmp_path / "bdgd")), "T1", OPT)
    path = tmp_path / "net" / "br_report_test.json"
    save_network(net, rep, path, source_label="synthetic test export")
    try:
        csv_path, html_path = _run(tmp_path, ["--network", "br_report_test", "--network-file", str(path)])
        binding = _binding(tmp_path)
    finally:
        unregister_network("br_report_test")
        study.SUPPORTED_NETWORKS.pop("br_report_test", None)
    assert "br_report_test" not in NETWORKS
    rows = list(csv.DictReader(csv_path.open(encoding="utf-8")))
    assert rows[0]["network"] == "br_report_test" and binding
    assert rows[0]["binding_constraint"] == binding
    assert rows[0]["network_source"].startswith("file:")      # the file's SHA-256 is part of the assumptions
    page = html_path.read_text(encoding="utf-8")
    assert binding in page and rows[0]["network_source"] in page


def test_report_files_are_deterministic_and_html_is_escaped(tmp_path) -> None:
    payload = {"status": "ok", "lambda_max": 1.0, "total_pv_mw": 0.5, "bounded": True,
               "binding_constraint": "x<script>@bus_1", "conditions": {"framework": "f"}, "params": {}}
    rec = {"network": "n", "method": "deterministic", "run_id": "a", "run_timestamp": "t1",
           "raw_value": json.dumps(payload)}
    study.write_report([rec], tmp_path / "a")
    study.write_report([{**rec, "run_id": "b", "run_timestamp": "t2"}], tmp_path / "b")
    for name in ("report.csv", "report.html"):
        assert (tmp_path / "a" / name).read_bytes() == (tmp_path / "b" / name).read_bytes()
    page = (tmp_path / "a" / "report.html").read_text(encoding="utf-8")
    assert "x&lt;script&gt;@bus_1" in page and "<script>" not in page


def test_report_says_when_no_limit_was_reached_and_when_a_method_failed(tmp_path) -> None:
    ok = {"status": "ok", "lambda_max": 2.0, "bounded": False, "binding_constraint": None,
          "conditions": {}, "params": {}}
    bad = {"status": "baseline_infeasible", "error": "undervoltage@bus_35", "bounded": False,
           "binding_constraint": None, "conditions": {}, "params": {}}
    recs = [{"network": "n", "method": m, "raw_value": json.dumps(p)}
            for m, p in (("deterministic", ok), ("stochastic", bad))]
    csv_path, _ = study.write_report(recs, tmp_path)
    rows = list(csv.DictReader(csv_path.open(encoding="utf-8")))
    assert rows[0]["binding_constraint"].startswith("none reached")
    assert rows[1]["status"] == "baseline_infeasible" and rows[1]["binding_constraint"] == ""
    assert "no result" in rows[1]["binding_constraint_note"] and "bus_35" in rows[1]["error"]


def test_no_report_without_the_option(tmp_path) -> None:
    study.main(["--network", "cigre_lv", *FAST, "--output-dir", str(tmp_path / "bronze")])
    assert not (tmp_path / "report").exists()

