"""Analysis layer: loading results, statistics with their limits, tables and figures."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import analyze_protocol  # noqa: E402
from gridsense_sim.analysis import (  # noqa: E402
    BOOTSTRAP_METHOD,
    block_bootstrap_quantile,
    bootstrap_quantile_ci,
    convergence_curve,
    competition_ranks,
    default_sizes,
    kendall_tau_b,
    load_results,
    paired_summary,
    relative_effect,
    resolution_bias,
    weekly_summary,
)

COMMIT = "a" * 40


# ------------------------------------------------------------------ statistics
def test_relative_effect_and_the_search_resolution() -> None:
    e = relative_effect(1.36, 1.30, 0.01)
    assert e.relative == pytest.approx(0.06 / 1.30) and e.distinguishable
    assert not relative_effect(1.305, 1.30, 0.01).distinguishable          # inside one bracket: a tie
    assert relative_effect(1.305, 1.30, 0.001).distinguishable
    assert relative_effect(1.0, 1.02, 0.01, 0.05).resolution == 0.05      # the coarser search decides
    with pytest.raises(ValueError):
        relative_effect(float("inf"), 1.0)
    with pytest.raises(ValueError):
        relative_effect(1.0, 0.0)


def test_weekly_summary_reports_how_much_the_minimum_hangs_on_one_week() -> None:
    s = weekly_summary([2.0, 1.5, 3.0, 1.2, 2.5], n_censored=2)
    assert s.minimum == 1.2 and s.second_lowest == 1.5 and s.critical_week == 3
    assert s.gap_to_second == pytest.approx(0.3) and s.relative_gap == pytest.approx(0.25)
    assert s.n_weeks == 5 and s.n_censored == 2
    one = weekly_summary([1.7])
    assert one.second_lowest is None and one.gap_to_second is None
    with pytest.raises(ValueError):
        weekly_summary([])
    with pytest.raises(ValueError):
        weekly_summary([1.0, float("inf")])


def test_block_bootstrap_is_reproducible_and_refuses_the_minimum() -> None:
    x = np.random.default_rng(1).normal(2.0, 0.3, 51)
    a = block_bootstrap_quantile(x, 0.10, seed=7)
    assert a == block_bootstrap_quantile(x, 0.10, seed=7)
    assert a["low"] <= a["point"] <= a["high"] and a["n"] == 51
    wide = block_bootstrap_quantile(x, 0.10, seed=7, confidence=0.99)
    assert wide["low"] <= a["low"] and wide["high"] >= a["high"]
    for bad_q in (0.0, 1.0):
        with pytest.raises(ValueError, match="minimum"):
            block_bootstrap_quantile(x, bad_q)
    with pytest.raises(ValueError):
        block_bootstrap_quantile(x[:5], 0.1)
    with pytest.raises(ValueError):
        block_bootstrap_quantile(x, 0.1, block=40)
    assert block_bootstrap_quantile(np.full(20, 1.5), 0.5)["low"] == 1.5      # no spread, no interval


def test_paired_summary_counts_ties_and_states_the_attainable_p() -> None:
    a = {"n1": 1.20, "n2": 2.00, "n3": 3.005, "n4": 0.90, "only_a": 9.0}
    b = {"n1": 1.00, "n2": 1.50, "n3": 3.000, "n4": 1.00, "only_b": 9.0}
    s = paired_summary(a, b, 0.01)
    assert s.n == 4 and s.n_ties == 1 and s.n_positive == 2 and s.n_negative == 1
    assert s.relative["n1"] == pytest.approx(0.2) and s.min_relative == pytest.approx(-0.1)
    assert s.smallest_attainable_p == pytest.approx(2 / 2 ** 3)           # three non-tied pairs
    assert s.wilcoxon_p is not None and s.wilcoxon_p >= s.smallest_attainable_p
    seven = paired_summary({f"n{i}": 1.1 + i for i in range(7)}, {f"n{i}": 1.0 + i for i in range(7)})
    assert seven.wilcoxon_p == pytest.approx(2 / 2 ** 7)
    with pytest.raises(ValueError):
        paired_summary({"x": 1.0}, {"y": 1.0})


def test_resolution_bias_is_relative_to_the_criterion_reading() -> None:
    b = resolution_bias({10: 1.00, 15: 1.02, 60: 1.20, 30: 1.005}, reference_minutes=10)
    assert list(b) == [15, 30, 60]
    assert b[60].relative == pytest.approx(0.20) and b[15].distinguishable and not b[30].distinguishable
    with pytest.raises(ValueError):
        resolution_bias({15: 1.0}, reference_minutes=10)


# ------------------------------------------------------------------ loading and tables
def _row(label: str, method: str, network: str, payload: dict, stamp: str = "2026-01-01", dirty: bool = False) -> dict:
    base = {"status": "ok", "bounded": True, "resolved": True,
            "params": {"run_label": label, "tolerance": 0.01, **payload.pop("params", {})},
            "provenance": {"git_commit": COMMIT, "git_dirty": dirty}}
    return {"network": network, "method": method, "run_id": label, "run_timestamp": stamp,
            "raw_value": json.dumps({**base, **payload})}


def _write(directory: Path, rows: list[dict]) -> None:
    import pyarrow as pa
    import pyarrow.parquet as pq

    directory.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.Table.from_pylist(rows), directory / "part.parquet")


def _weeks(values: list[float]) -> list[dict]:
    return [{"index": i, "start_step": i * 672, "lambda_max": v, "bounded": True} for i, v in enumerate(values)]


@pytest.fixture()
def study(tmp_path) -> tuple[Path, Path, dict, dict]:
    base_dir, sens_dir = tmp_path / "protocol-t", tmp_path / "protocol-ts"
    rows, runs = [], []

    def run(group: str, name: str) -> None:
        runs.append({"group": group, "name": name, "args": [], "estimate_min": 1})

    weeks = {"netA": [2.4, 2.1, 2.6, 2.05, 2.8, 2.5, 2.3, 2.2, 2.9, 2.7], "netB": [1.6, 1.4, 1.8, 1.5]}
    for net, (prodist, en) in {"netA": (1.20, 1.60), "netB": (2.00, 2.005)}.items():
        for fw, value, binding in (("prodist_m8_bt", prodist, "overvoltage@bus_3 (1.0501 pu)"),
                                   ("en50160_envelope", en, "trafo_loading@trafo_0 (100.1%)")):
            run("A_deterministic_panel", f"A-{net}-{fw}")
            rows.append(_row(f"protocol-t/A-{net}-{fw}", "deterministic", net,
                             {"lambda_max": value, "binding_constraint": binding if net == "netA"
                              else "overvoltage@bus_1 (1.05 pu)", "conditions": {"framework": fw}}))
        tau0 = min(weeks[net]) - 0.1
        run("D_simbench_annual", f"D-{net}-tau0")
        rows += [
            _row(f"protocol-t/D-{net}-tau0", "deterministic", net,
                 {"lambda_max": tau0 + 0.2, "conditions": {"framework": "prodist_m8_bt"}}),
            _row(f"protocol-t/D-{net}-tau0", "stochastic", net,
                 {"lambda_max": tau0 - 0.3, "hc_lambda_ci_low": tau0 - 0.5, "hc_lambda_ci_high": tau0 - 0.1,
                  "alpha": 0.1, "n_scenarios": 60, "conditions": {"framework": "prodist_m8_bt"},
                  "adoption_model": {"adoption_fraction": [0.3, 1.0]}}),
            _row(f"protocol-t/D-{net}-tau0", "qsts", net,
                 {"lambda_max": tau0, "criterion": "prodist_m8_zero_tolerance",
                  "windows": _weeks([w - 0.1 for w in weeks[net]]), "criterion_spec": {"to_verify": True},
                  "resolution_matches_criterion": False}),
        ]
        run("D_simbench_annual", f"D-{net}-drp-drc")
        rows.append(_row(f"protocol-t/D-{net}-drp-drc", "qsts", net,
                         {"lambda_max": min(weeks[net]), "criterion": "prodist_m8_drp_drc",
                          "binding_constraint": "upper_voltage_precarious", "windows": _weeks(weeks[net]),
                          "criterion_spec": {"to_verify": True}, "resolution_matches_criterion": False}))
        run("E_sensitivity_simbench", f"E-{net}-drp-drc-hourly")
        rows.append(_row(f"protocol-t/E-{net}-drp-drc-hourly", "qsts", net,
                         {"lambda_max": min(weeks[net]) * 1.05, "criterion": "prodist_m8_drp_drc",
                          "windows": _weeks([w * 1.05 for w in weeks[net]]),
                          "params": {"series_block_average_min": 60}}))
    # a stale row (older timestamp), a failed run, a censored run and a dirty run
    rows.append(_row("protocol-t/A-netA-prodist_m8_bt", "deterministic", "netA",
                     {"lambda_max": 9.99, "conditions": {"framework": "prodist_m8_bt"}}, stamp="2025-01-01"))
    for name, payload, dirty in (("X-failed", {"status": "baseline_infeasible", "bounded": False}, False),
                                 ("X-censored", {"lambda_max": 1048576.0, "bounded": False}, False),
                                 ("X-dirty", {"lambda_max": 1.0}, True)):
        run("X_other", name)
        rows.append(_row(f"protocol-t/{name}", "deterministic", "netA",
                         {**payload, "conditions": {"framework": "prodist_m8_bt"}}, dirty=dirty))
    _write(base_dir, rows)
    protocol = {"id": "protocol-t", "fixed_parameters": {"tolerance": 0.01}, "runs": runs}

    ref = {"protocol": "protocol-t", "run": "A-netA-prodist_m8_bt", "method": "deterministic"}
    sens_runs, sens_rows = [], []
    for pf, value in ((0.95, 1.32), (0.92, 1.38)):
        name = f"G-netA-pf{pf}"
        sens_runs.append({"group": "G_power_factor", "name": name, "args": [], "estimate_min": 1,
                          "factor": {"name": "pv_power_factor", "value": pf, "base_value": 1.0}, "baseline": ref})
        sens_rows.append(_row(f"protocol-ts/{name}", "deterministic", "netA",
                              {"lambda_max": value, "conditions": {"framework": "prodist_m8_bt",
                                                                   "pv_power_factor": pf}}))
    sens_runs.append({"group": "H_source_voltage", "name": "H-netA-src1.00", "args": [], "estimate_min": 1,
                      "factor": {"name": "source_vm_pu", "value": 1.0, "base_value": "network default"},
                      "baseline": ref})
    sens_rows.append(_row("protocol-ts/H-netA-src1.00", "deterministic", "netA",
                          {"lambda_max": 1.204, "source_vm_pu": 1.0, "conditions": {"framework": "prodist_m8_bt"}}))
    sens_runs.append({"group": "H_source_voltage", "name": "H-netA-missing", "args": [], "estimate_min": 1,
                      "factor": {"name": "source_vm_pu", "value": 1.04, "base_value": "network default"},
                      "baseline": ref})
    sens_runs.append({"group": "I_resolution", "name": "I-reference", "args": [], "estimate_min": 1,
                      "factor": {"name": "block_average_min", "value": 10, "base_value": 10}, "baseline": None})
    _write(sens_dir, sens_rows)
    return base_dir, sens_dir, protocol, {"id": "protocol-ts", "runs": sens_runs}


def test_load_results_keeps_the_latest_row_and_flags_what_cannot_be_cited(study) -> None:
    base_dir, _, _, _ = study
    rec = load_results(base_dir)
    assert rec[("A-netA-prodist_m8_bt", "deterministic")].lambda_max == 1.20        # not the stale 9.99
    drp = rec[("D-netA-drp-drc", "qsts")]
    assert drp.criterion == "prodist_m8_drp_drc" and len(drp.weekly_lambdas) == 10 and drp.criterion_to_verify
    assert drp.citable and drp.resolution_matches_criterion is False
    assert rec[("E-netA-drp-drc-hourly", "qsts")].block_average_min == 60
    assert rec[("D-netA-tau0", "stochastic")].adoption_fraction == (0.3, 1.0)
    assert not rec[("X-failed", "deterministic")].citable
    assert not rec[("X-censored", "deterministic")].citable
    assert not rec[("X-dirty", "deterministic")].citable
    assert rec[("X-dirty", "deterministic")].to_dict()["citable"] is False


def test_analysis_sections(study) -> None:
    base_dir, sens_dir, protocol, sens_protocol = study
    a, _ = analyze_protocol.analyze(base_dir, protocol, 0.01, 0, sens_dir, sens_protocol)
    inv = a["inventory"]
    assert {r["run"]: r["reason"] for r in inv["not_citable"]} == {
        "X-failed": "status baseline_infeasible",
        "X-censored": "censored (no violation up to the search cap)",
        "X-dirty": "produced on a dirty git tree"}
    assert inv["commits"] == [COMMIT] and len(a["source_files"]) == 1

    panel = {r["network"]: r for r in a["panel"]}
    assert panel["netA"]["binding_changes"] is True and panel["netB"]["binding_changes"] is False
    assert panel["netA"]["effect"]["relative"] == pytest.approx(0.4 / 1.2)
    assert panel["netB"]["contrast_vs_primary"].startswith("~")                     # 0.005 < resolution

    methods = {r["network"]: r for r in a["methods"]}
    assert methods["netA"]["qsts_drp_drc"] == 2.05 and methods["netA"]["qsts_tau0"] == pytest.approx(1.95)
    assert methods["netA"]["duration_gain_effect"]["distinguishable"]
    assert "criterion to_verify" in methods["netA"]["caveats"]

    weekly = {r["run"]: r for r in a["weekly"]}
    assert weekly["D-netA-drp-drc"]["minimum"] == 2.05 and weekly["D-netA-drp-drc"]["p10_ci"] is not None
    assert weekly["D-netB-drp-drc"]["p10_ci"] is None                               # 4 weeks: no bootstrap
    assert [w["run"] for w in a["weekly_series"]] == sorted(w["run"] for w in a["weekly_series"])
    assert not any("hourly" in w["run"] for w in a["weekly_series"])

    h = {x["id"]: x for x in a["hypotheses"]}
    assert h["H1"]["n_supporting"] == 2 and h["H3"]["n_supporting"] == 2 and h["H4"]["n_supporting"] == 2
    assert h["H2"]["status"] == "evaluated" and h["H5"]["n_supporting"] == 1 and h["H5"]["n_against"] == 1

    sens = {r["run"]: r for r in a["sensitivity"]}
    assert sens["G-netA-pf0.92"]["effect"]["relative"] == pytest.approx(0.15)
    assert sens["H-netA-src1.00"]["effect_cell"].startswith("~")
    assert sens["H-netA-missing"]["status"] == "missing" and sens["H-netA-missing"]["effect"] is None
    assert "I-reference" not in sens                                                # the reference has no baseline


def test_hypotheses_report_what_has_not_been_run(tmp_path) -> None:
    _write(tmp_path / "empty", [_row("p/A-x-prodist_m8_bt", "deterministic", "x",
                                     {"lambda_max": 1.0, "conditions": {"framework": "prodist_m8_bt"}})])
    protocol = {"id": "p", "runs": [{"group": "A_deterministic_panel", "name": "A-x-prodist_m8_bt"}]}
    a, _ = analyze_protocol.analyze(tmp_path / "empty", protocol, 0.01, 0)
    assert {x["id"]: x["status"] for x in a["hypotheses"]} == {
        "H1": "not run", "H2": "not run", "H3": "not run", "H4": "not run", "H5": "not run"}
    assert "sensitivity" not in a


def test_cli_writes_tables_csv_json_and_figures(study, tmp_path, capsys) -> None:
    base_dir, sens_dir, protocol, sens_protocol = study
    pfile, sfile = tmp_path / "p.json", tmp_path / "s.json"
    pfile.write_text(json.dumps(protocol), encoding="utf-8")
    sfile.write_text(json.dumps(sens_protocol), encoding="utf-8")
    out = tmp_path / "report"
    args = [str(base_dir), "--protocol", str(pfile), "--sensitivity", str(sens_dir),
            "--sensitivity-protocol", str(sfile), "--out", str(out)]
    assert analyze_protocol.main(args) == 0
    assert "not citable" in capsys.readouterr().out
    md = (out / "tables.md").read_text(encoding="utf-8")
    for heading in ("Rows that must not be cited", "Deterministic panel", "Methods on the same data",
                    "Weekly capacities", "Hypothesis checks", "Sensitivities"):
        assert heading in md
    assert "criterion to_verify" in md and "resolution differs" in md
    assert (out / "results.csv").read_text(encoding="utf-8").count("\n") == len(load_results(base_dir)) + 1
    first = json.loads((out / "analysis.json").read_text(encoding="utf-8"))
    assert analyze_protocol.main(args) == 0                                         # deterministic output
    assert json.loads((out / "analysis.json").read_text(encoding="utf-8")) == first

    pytest.importorskip("matplotlib")
    assert analyze_protocol.main([*args, "--figures"]) == 0
    written = json.loads((out / "analysis.json").read_text(encoding="utf-8"))["figures"]
    assert written == ["fig_panel", "fig_methods", "fig_weekly", "fig_sensitivity"]
    for name in written:
        assert (out / f"{name}.pdf").stat().st_size > 1000 and (out / f"{name}.png").stat().st_size > 1000


def test_cli_rejects_missing_inputs(tmp_path) -> None:
    with pytest.raises(SystemExit):
        analyze_protocol.main([str(tmp_path / "nope")])
    (tmp_path / "d").mkdir()
    with pytest.raises(SystemExit):
        analyze_protocol.main([str(tmp_path / "d"), "--protocol", str(tmp_path / "missing.json")])


# ------------------------------------------------------------------ statistical reporting (A6)
def test_bootstrap_interval_covers_the_true_quantile_at_about_the_stated_level() -> None:
    rng = np.random.default_rng(2024)
    true_median, true_p10 = 0.0, -1.2815515655446004                                # N(0, 1)
    hit_median = hit_p10 = 0
    reps = 200
    for i in range(reps):
        x = rng.normal(size=100)
        m = bootstrap_quantile_ci(x, 0.5, n_boot=300, seed=i)
        p = bootstrap_quantile_ci(x, 0.1, n_boot=300, seed=i)
        hit_median += m["low"] <= true_median <= m["high"]
        hit_p10 += p["low"] <= true_p10 <= p["high"]
    assert 0.88 <= hit_median / reps <= 0.995                                        # nominal 0.95
    assert 0.82 <= hit_p10 / reps <= 0.995                                           # tail quantile: a little low


def test_bootstrap_interval_is_reproducible_and_states_how_it_was_made() -> None:
    x = np.random.default_rng(1).normal(size=50)
    a, b = bootstrap_quantile_ci(x, 0.1, n_boot=500, seed=9), bootstrap_quantile_ci(x, 0.1, n_boot=500, seed=9)
    assert a == b and a != bootstrap_quantile_ci(x, 0.1, n_boot=500, seed=10)
    assert a["n"] == 50 and a["n_boot"] == 500 and a["seed"] == 9 and a["method"] == BOOTSTRAP_METHOD
    assert a["low"] <= a["point"] <= a["high"] and a["width"] == pytest.approx(a["high"] - a["low"])
    with_inf = np.append(x, [np.inf] * 20)                                           # censored scenarios stay +inf
    assert np.isfinite(bootstrap_quantile_ci(with_inf, 0.1, n_boot=200)["low"])
    with pytest.raises(ValueError, match="at least 8"):
        bootstrap_quantile_ci(x[:7], 0.1)
    with pytest.raises(ValueError, match="NaN"):
        bootstrap_quantile_ci(np.append(x, np.nan), 0.1)
    with pytest.raises(ValueError):
        bootstrap_quantile_ci(x, 1.0)


@pytest.mark.parametrize("seed", [0, 1, 2, 3, 4, 5])
def test_convergence_width_shrinks_as_scenarios_are_added(seed) -> None:
    x = np.random.default_rng(100 + seed).normal(size=400)
    # a factor-4 grid: the width falls like 1 / sqrt(n) in expectation, and adjacent small sizes can tie by chance
    sizes = [20, 80, 400]
    curve = convergence_curve(x, 0.1, sizes=sizes, n_boot=300, seed=seed, n_repeats=20)
    assert [c["n"] for c in curve] == sizes
    widths = [c["width"] for c in curve]
    assert all(a > b for a, b in zip(widths, widths[1:]))                            # monotone
    assert widths[0] / widths[-1] > 2.0                                              # about sqrt(20), not a ripple
    assert curve[-1]["n_repeats"] == 1 and curve[0]["n_repeats"] == 20 and curve[0]["n_total"] == 400
    assert curve == convergence_curve(x, 0.1, sizes=sizes, n_boot=300, seed=seed, n_repeats=20)
    assert default_sizes(400) == [8, 10, 15, 20, 30, 40, 60, 80, 100, 150, 200, 300, 400]
    with pytest.raises(ValueError, match="sizes"):
        convergence_curve(x, sizes=[20, 500])


def test_floor_flags_at_the_boundaries() -> None:
    f = analyze_protocol.floor_flags
    assert f(29, False) == ["SMALL_N", "BELOW_100"] and f(30, False) == ["BELOW_100"]
    assert f(99, False) == ["BELOW_100"] and f(100, False) == []
    assert f(499, False) == [] and f(499, True) == ["HEADLINE_BELOW_500"] and f(500, True) == []
    assert f(40, True) == ["BELOW_100", "HEADLINE_BELOW_500"] and f(None, True) == ["N_UNKNOWN"]


def test_headline_runs_follow_the_readme_table_and_skip_provisional_rows() -> None:
    text = ("intro\n**Current numbers** (x):\n| a | 1 {{trace protocol=protocol-v2 run=A-x method=deterministic "
            "field=lambda_max}} |\n| b | 2 {{trace protocol=protocol-v4 run=L-x method=stochastic field=lambda_max}} |\n\n"
            "**Provisional rows (not headline): EN.**\n| c | 3 {{trace protocol=protocol-v4 run=K-x method=det "
            "field=lambda_max}} |\n")
    assert analyze_protocol.headline_runs(text) == {("protocol-v2", "A-x"), ("protocol-v4", "L-x")}
    assert analyze_protocol.headline_runs("no table here") == set()


def test_check_n_failures_list_every_group_that_cannot_support_a_conclusion() -> None:
    units = [
        {"group": "L", "run": "L1", "headline": True, "kind": "scenarios", "n": 40, "n_unit": "scenarios"},
        {"group": "S", "run": "S1", "headline": False, "kind": "scenarios", "n": 12, "n_unit": "scenarios"},
        {"group": "OK", "run": "O1", "headline": False, "kind": "scenarios", "n": 100, "n_unit": "scenarios"},
        {"group": "D", "run": "D1", "headline": True, "kind": "deterministic", "n": 1, "n_unit": "solve"},
    ]
    for u in units:
        u["flags"] = [] if u["kind"] == "deterministic" else analyze_protocol.floor_flags(u["n"], u["headline"])
    groups = analyze_protocol.group_floors(units)
    fails = analyze_protocol.check_n_failures(groups, [])
    assert [x.split(":")[0] for x in fails] == ["FAIL L", "FAIL S"]                  # OK and the deterministic one pass
    assert "headline group, n = 40" in fails[0] and "< 500" in fails[0]
    by = {g["group"]: g for g in groups}
    assert by["S"]["caveat"].startswith("CAVEAT n = 12 scenarios (< 30)") and by["L"]["caveat"] is None
    assert by["D"]["flags"] == [] and "exempt" in by["D"]["note"]
    # the guard itself: a group below 30 whose caveat was dropped is a failure even if nothing else is
    by["S"]["caveat"] = None
    assert any("without a caveat string" in x for x in analyze_protocol.check_n_failures([by["S"]], []))
    assert analyze_protocol.check_n_failures([], [{"id": "H9", "n": 5, "n_unit": "networks", "caveat": None}])


def _stochastic_dir(tmp_path: Path, n: int, name: str) -> tuple[Path, Path, Path]:
    rng = np.random.default_rng(5)
    lambdas = [float(v) for v in np.round(rng.uniform(0.3, 1.2, size=n), 4)]
    directory = tmp_path / name
    _write(directory, [_row("p/L-x", "stochastic", "netX",
                            {"lambda_max": 0.45, "alpha": 0.1, "n_scenarios": n, "scenario_lambdas": lambdas,
                             "hc_lambda_ci_low": 0.3, "hc_lambda_ci_high": 0.6, "params": {"seed": 42},
                             "conditions": {"framework": "prodist_m8_bt"}})])
    protocol = tmp_path / f"{name}.json"
    protocol.write_text(json.dumps({"id": "p", "runs": [{"group": "L_stoch", "name": "L-x"}]}), encoding="utf-8")
    readme = tmp_path / f"{name}.md"
    readme.write_text("**Current numbers**\n| 0.45 {{trace protocol=p run=L-x method=stochastic field=lambda_max}} |\n",
                      encoding="utf-8")
    return directory, protocol, readme


def test_check_n_cli_boundaries_and_report_content(tmp_path, capsys) -> None:
    for n, expected in ((500, 0), (499, 1)):
        directory, protocol, readme = _stochastic_dir(tmp_path, n, f"s{n}")
        out = tmp_path / f"out{n}"
        args = [str(directory), "--protocol", str(protocol), "--readme", str(readme),
                "--out", str(out), "--n-boot", "200"]
        assert analyze_protocol.main(args) == 0                                      # without the flag, never fails
        capsys.readouterr()
        assert analyze_protocol.main([*args, "--check-n"]) == expected
        text = capsys.readouterr().out
        if expected == 0:
            assert "check-n: OK" in text
        else:
            assert "FAIL L_stoch" in text and "headline group, n = 499" in text and "n = 499 scenarios < 100" not in text
        sr = json.loads((out / "analysis.json").read_text(encoding="utf-8"))["statistical_reporting"]
        (unit,) = sr["units"]
        assert unit["n"] == n and unit["run_seed"] == 42 and unit["headline"] is True
        boot = unit["bootstrap"]                                                     # row states method, resamples, seed
        assert boot["method"] == BOOTSTRAP_METHOD and boot["n_boot"] == 200 and boot["seed"] == 0
        assert unit["stored_interval"]["method"].startswith("distribution-free")
        assert (out / "convergence.csv").read_text(encoding="utf-8").splitlines()[0].startswith("run,method,")
        assert sr["convergence"][-1]["n"] == n and sr["convergence"][-1]["n_total"] == n
        md = (out / "tables.md").read_text(encoding="utf-8")
        assert "Statistical reporting" in md and "200 resamples, seed 0" in md and "Convergence" in md


def test_small_groups_carry_the_caveat_and_fail_the_check(study, tmp_path, capsys) -> None:
    base_dir, sens_dir, protocol, sens_protocol = study
    a, _ = analyze_protocol.analyze(base_dir, protocol, 0.01, 0, sens_dir, sens_protocol, n_boot=200)
    sr = a["statistical_reporting"]
    units = {(u["run"], u["statistic"]): u for u in sr["units"]}
    sto = units[("D-netA-tau0", "p10 of scenario capacities")]
    assert sto["n"] == 60 and sto["flags"] == ["BELOW_100"] and sto["bootstrap"] is None
    assert "not stored" in sto["bootstrap_unavailable"] and sto["stored_interval"] is not None
    wk = units[("D-netA-drp-drc", "p10 of weekly capacities")]
    assert wk["n"] == 10 and wk["n_unit"] == "weeks" and wk["bootstrap"]["n_boot"] == 2000   # the weekly table's own
    assert wk["flags"] == ["SMALL_N", "BELOW_100"] and wk["caveat"].startswith("CAVEAT n = 10 weeks")
    assert units[("D-netB-drp-drc", "p10 of weekly capacities")]["bootstrap"] is None      # 4 weeks
    assert units[("A-netA-prodist_m8_bt", "capacity")]["kind"] == "deterministic"
    h = {x["id"]: x for x in sr["hypotheses"]}
    assert h["H1"]["n"] == 2 and h["H1"]["caveat"].startswith("CAVEAT n = 2 networks")
    groups = {g["group"]: g for g in sr["groups"]}
    assert groups["A_deterministic_panel"]["flags"] == [] and groups["D_simbench_annual"]["n"] == 4
    assert all(g["caveat"] for g in sr["groups"] if "SMALL_N" in g["flags"])
    assert sr["check_n_failures"] and all(x.startswith("FAIL ") for x in sr["check_n_failures"])
    assert "CAVEAT n = 2 networks" in analyze_protocol.render_markdown(a)             # next to the hypothesis table
    pfile = tmp_path / "p.json"
    pfile.write_text(json.dumps(protocol), encoding="utf-8")
    code = analyze_protocol.main([str(base_dir), "--protocol", str(pfile), "--out", str(tmp_path / "r"),
                                  "--check-n"])
    assert code == 1 and "check-n: FAIL" in capsys.readouterr().out


def test_weekly_and_scenario_bootstrap_rows_state_their_seed() -> None:
    weeks = [2.4, 2.1, 2.6, 2.05, 2.8, 2.5, 2.3, 2.2, 2.9, 2.7]
    rec = {("W", "qsts"): analyze_protocol.ResultRecord(
        run="W", protocol="p", method="qsts", network="n", status="ok", criterion="prodist_m8_drp_drc",
        lambda_max=2.05, bounded=True, resolved=True, total_pv_mw=1.0, binding=None, tolerance=0.01,
        weekly_lambdas=tuple(weeks))}
    weekly = analyze_protocol.weekly_table(rec, 7)
    units = analyze_protocol.statistical_units(rec, {"W": "G"}, weekly, 7, 200, set(), 0.01)
    p10 = next(u for u in units if u["statistic"] == "p10 of weekly capacities")
    assert p10["bootstrap"]["seed"] == 7 and p10["bootstrap"]["n_boot"] == 2000 and p10["bootstrap"]["method"]


def test_check_n_cannot_pass_without_a_headline_set_or_a_sampled_group(tmp_path, capsys) -> None:
    directory, protocol, readme = _stochastic_dir(tmp_path, 600, "ok600")
    out = tmp_path / "o"
    base = [str(directory), "--protocol", str(protocol), "--out", str(out), "--n-boot", "200"]
    assert analyze_protocol.main([*base, "--readme", str(readme), "--check-n"]) == 0   # control: passes
    capsys.readouterr()
    empty = tmp_path / "empty.md"
    empty.write_text("# no table of current numbers here\n", encoding="utf-8")
    assert analyze_protocol.main([*base, "--readme", str(empty), "--check-n"]) == 1
    assert "headline set is empty" in capsys.readouterr().out
    drifted = tmp_path / "drifted.md"                                                  # tag format changed
    drifted.write_text("**Current numbers**\n| 0.45 {{trace p L-x stochastic}} |\n", encoding="utf-8")
    assert analyze_protocol.main([*base, "--readme", str(drifted), "--check-n"]) == 1
    assert "headline set is empty" in capsys.readouterr().out
    assert analyze_protocol.main([*base, "--readme", str(empty)]) == 0                 # without the flag: unchanged

    only_det = tmp_path / "det"
    _write(only_det, [_row("p/A-x", "deterministic", "netX", {"lambda_max": 1.0,
                                                               "conditions": {"framework": "prodist_m8_bt"}})])
    pfile = tmp_path / "det.json"
    pfile.write_text(json.dumps({"id": "p", "runs": [{"group": "A_det", "name": "A-x"}]}), encoding="utf-8")
    args = [str(only_det), "--protocol", str(pfile), "--readme", str(readme), "--out", str(tmp_path / "o2")]
    assert analyze_protocol.main(args) == 0
    assert analyze_protocol.main([*args, "--check-n"]) == 1
    assert "no sampled group" in capsys.readouterr().out
    (tmp_path / "none").mkdir()
    assert analyze_protocol.main([str(tmp_path / "none"), "--readme", str(readme), "--out", str(tmp_path / "o3"),
                                  "--check-n"]) == 1                                   # empty results directory
    assert "no sampled group" in capsys.readouterr().out


def test_convergence_rows_label_the_interval_method_of_each_source() -> None:
    weeks = tuple(np.round(np.random.default_rng(3).uniform(1.5, 3.0, size=12), 3))
    rec = {("W", "qsts"): analyze_protocol.ResultRecord(
        run="W", protocol="p", method="qsts", network="n", status="ok", criterion="prodist_m8_drp_drc",
        lambda_max=1.6, bounded=True, resolved=True, total_pv_mw=1.0, binding=None, tolerance=0.01,
        weekly_lambdas=weeks)}
    rows = analyze_protocol.convergence_rows(rec, 1, 200)
    assert rows and {r["interval_method"] for r in rows} == {analyze_protocol.WEEKLY_CONVERGENCE_METHOD}
    assert "weeks" in rows[0]["interval_method"] and "autocorrelated" in rows[0]["interval_method"]
    assert rows[0]["interval_method"] != BOOTSTRAP_METHOD and rows[0]["n_counts"] == "weeks"
    sto = {("S", "stochastic"): analyze_protocol.ResultRecord(
        run="S", protocol="p", method="stochastic", network="n", status="ok", criterion=None, lambda_max=0.4,
        bounded=True, resolved=True, total_pv_mw=1.0, binding=None, tolerance=0.01, alpha=0.1,
        extra={"scenario_lambdas": [float(v) for v in np.linspace(0.3, 1.2, 30)]})}
    assert {r["interval_method"] for r in analyze_protocol.convergence_rows(sto, 1, 200)} == {BOOTSTRAP_METHOD}


# ------------------------------------------------------------------ ranking stability (A5)
def _level(group: str, value, caps: dict[str, tuple[float | None, float | None]], factor: str = "pv_power_factor",
           method: str = "deterministic") -> list[dict]:
    """Sensitivity rows of one level: network -> (capacity at the level, capacity at the base level)."""
    return [{"group": group, "run": f"{group}-{net}-{value}", "network": net, "method": method,
             "factor": factor, "value": value, "base_value": 1.0, "lambda": lam, "lambda_baseline": base}
            for net, (lam, base) in caps.items()]


def test_kendall_tau_b_identical_swapped_and_tied_rankings() -> None:
    base = {"a": 4.0, "b": 3.0, "c": 2.0, "d": 1.0, "e": 0.5}
    same = kendall_tau_b(base, {k: v * 1.1 for k, v in base.items()})
    assert same["tau"] == pytest.approx(1.0) and same["n"] == 5 and "tau-b" in same["variant"]
    swapped = kendall_tau_b(base, {**base, "b": 2.0 - 0.1, "c": 3.0})                # b and c exchange places
    assert swapped["tau"] == pytest.approx((9 - 1) / 10)                             # 9 concordant, 1 discordant
    reverse = kendall_tau_b(base, {"a": 1, "b": 2, "c": 3, "d": 4, "e": 5})
    assert reverse["tau"] == pytest.approx(-1.0)
    tied = kendall_tau_b({"a": 1.0, "b": 2.0, "c": 3.0, "d": 4.0}, {"a": 1.0, "b": 2.0, "c": 2.0, "d": 4.0})
    assert tied["tau"] == pytest.approx(5 / np.sqrt(6 * 5)) and tied["tied_pairs_b"] == 1 and tied["tied_pairs_a"] == 0
    assert kendall_tau_b({"a": 1.0}, {"a": 2.0})["tau"] is None                      # n = 1: undefined
    assert kendall_tau_b({"a": 1.0, "b": 1.0}, {"a": 1.0, "b": 2.0})["tau"] is None  # constant ranking
    assert kendall_tau_b({"a": 1.0, "b": 2.0, "z": 3.0}, {"a": 1.0, "b": 2.0})["networks"] == ["a", "b"]
    assert competition_ranks({"a": 3.0, "b": 3.0, "c": 1.0}) == {"a": 1, "b": 1, "c": 3}


def test_ranking_stability_reports_tau_changed_ranks_ties_and_missing_networks() -> None:
    base = {"a": 4.0, "b": 3.0, "c": 2.0, "d": 1.0}
    rows = (_level("G", 0.95, {k: (v * 1.2, v) for k, v in base.items()})               # same order
            + _level("G", 0.92, {"a": (4.0, 4.0), "b": (1.9, 3.0), "c": (2.5, 2.0), "d": (1.0, 1.0)})   # b, c swap
            + _level("G", 0.90, {"a": (4.0, 4.0), "b": (3.0, 3.0), "c": (3.0, 2.0), "d": (None, 1.0)}))  # tie, missing d
    rs = analyze_protocol.ranking_stability(rows, threshold=0.9, source="--rank-tau-threshold")
    lv = {r["value"]: r for r in rs["levels"]}
    assert lv[0.95]["tau"] == pytest.approx(1.0) and lv[0.95]["changed_rank"] == {} and lv[0.95]["verdict"] == "stable"
    assert lv[0.92]["tau"] == pytest.approx((5 - 1) / 6) and lv[0.92]["verdict"] == "not stable"
    assert lv[0.92]["changed_rank"] == {"b": [2, 3], "c": [3, 2]} and lv[0.92]["n"] == 4
    assert lv[0.90]["n"] == 3 and lv[0.90]["missing"] == ["d"] and lv[0.90]["tied_pairs_level"] == 1
    assert lv[0.90]["tau"] == pytest.approx(2 / np.sqrt(3 * 2))                         # tau-b: one tie in the level
    assert lv[0.90]["changed_rank"] == {"c": [3, 2]}
    for r in rs["levels"]:                                                              # n < 30 always carries the caveat
        assert r["caveat"].startswith("CAVEAT n = ") and "indicative only" in r["caveat"]
    (f,) = rs["factors"]
    assert f["n_levels"] == 3 and f["verdict"] == "not stable" and f["min_tau"] == pytest.approx(4 / 6)
    assert rs["threshold"] == 0.9 and rs["threshold_source"] == "--rank-tau-threshold"


def test_ranking_stability_without_a_threshold_gives_no_verdict() -> None:
    rows = _level("G", 0.95, {"a": (2.0, 2.0), "b": (1.0, 1.0), "c": (3.0, 3.0)})
    rs = analyze_protocol.ranking_stability(rows, threshold=None)
    assert rs["threshold"] is None and rs["rule"] == "stability rule not frozen"
    assert {r["verdict"] for r in rs["levels"]} == {"stability rule not frozen"}
    assert rs["factors"][0]["verdict"] == "stability rule not frozen"
    assert rs["levels"][0]["tau"] == pytest.approx(1.0)                                 # tau is still reported
    md = analyze_protocol.render_ranking_stability(rs)
    assert any("stability rule not frozen" in line for line in md)
    # one network: tau undefined, caveat says so, and a threshold gives "undefined", not a verdict
    one = analyze_protocol.ranking_stability(_level("I", 30, {"a": (1.0, 1.1)}, factor="block_average_min"), 0.8)
    assert one["levels"][0]["tau"] is None and one["levels"][0]["verdict"] == "undefined"
    assert "undefined" in one["levels"][0]["caveat"] and one["levels"][0]["n"] == 1


def test_rank_tau_threshold_is_read_from_the_hypotheses_file_or_the_argument(tmp_path, study, capsys) -> None:
    none = tmp_path / "none.md"
    none.write_text("The ranking changes in any sweep: qualified.\n", encoding="utf-8")
    assert analyze_protocol.read_rank_tau_threshold(none) is None
    assert analyze_protocol.read_rank_tau_threshold(tmp_path / "missing.md") is None
    frozen = tmp_path / "frozen.md"
    frozen.write_text("Rule (frozen):\n`rank_tau_threshold: 0.75`\n", encoding="utf-8")
    assert analyze_protocol.read_rank_tau_threshold(frozen) == 0.75
    twice = tmp_path / "twice.md"
    twice.write_text("rank_tau_threshold: 0.5\nrank_tau_threshold = 0.9\n", encoding="utf-8")
    with pytest.raises(ValueError, match="more than one"):
        analyze_protocol.read_rank_tau_threshold(twice)
    typo = tmp_path / "typo.md"
    typo.write_text("rank_tau_threshold: 7\n", encoding="utf-8")                    # 0.7 mistyped
    with pytest.raises(ValueError, match=r"outside \[-1, 1\]"):
        analyze_protocol.read_rank_tau_threshold(typo)
    typo.write_text("rank_tau_threshold: -1.5\n", encoding="utf-8")
    with pytest.raises(ValueError, match="outside"):
        analyze_protocol.read_rank_tau_threshold(typo)
    typo.write_text("rank_tau_threshold: 1\n", encoding="utf-8")                    # the bounds themselves are allowed
    assert analyze_protocol.read_rank_tau_threshold(typo) == 1.0

    base_dir, sens_dir, protocol, sens_protocol = study
    pfile, sfile = tmp_path / "p.json", tmp_path / "s.json"
    pfile.write_text(json.dumps(protocol), encoding="utf-8")
    sfile.write_text(json.dumps(sens_protocol), encoding="utf-8")
    args = [str(base_dir), "--protocol", str(pfile), "--sensitivity", str(sens_dir), "--sensitivity-protocol",
            str(sfile)]
    out = tmp_path / "r1"
    assert analyze_protocol.main([*args, "--out", str(out), "--hypotheses", str(none)]) == 0       # exit code unchanged
    rs = json.loads((out / "analysis.json").read_text(encoding="utf-8"))["ranking_stability"]
    assert rs["threshold"] is None and all(r["verdict"] == "stability rule not frozen" for r in rs["levels"])
    assert "## Ranking stability" in (out / "tables.md").read_text(encoding="utf-8")
    out = tmp_path / "r2"
    assert analyze_protocol.main([*args, "--out", str(out), "--hypotheses", str(frozen)]) == 0
    rs = json.loads((out / "analysis.json").read_text(encoding="utf-8"))["ranking_stability"]
    assert rs["threshold"] == 0.75 and rs["threshold_source"] == "frozen.md"
    out = tmp_path / "r3"
    assert analyze_protocol.main([*args, "--out", str(out), "--hypotheses", str(frozen),
                                  "--rank-tau-threshold", "0.5"]) == 0                              # argument wins
    rs = json.loads((out / "analysis.json").read_text(encoding="utf-8"))["ranking_stability"]
    assert rs["threshold"] == 0.5 and rs["threshold_source"] == "--rank-tau-threshold"
    with pytest.raises(SystemExit):
        analyze_protocol.main([*args, "--out", str(tmp_path / "r4"), "--rank-tau-threshold", "1.5"])
    a, _ = analyze_protocol.analyze(base_dir, protocol, 0.01, 0)                                      # no sensitivity
    assert "ranking_stability" not in a


# ------------------------------------------------------------------ H-BR evaluator (protocol v6, synthetic rows)
THERMAL, VOLTAGE = "trafo_loading@trafo_0 (100.2%)", "overvoltage@bus_3 (1.0502 pu)"
BR_FEEDERS = ("F1", "F2", "F3")                       # rated 75, 112.5 and 300 kVA
BR_RATING = {"F1": 75.0, "F2": 112.5, "F3": 300.0}
BR_SWEEP_LEVELS = {"U": ("120", "140"), "V": ("0.1", "0.3"), "W": ("0.98", "1.04"), "X": ("0.92",)}
BR_SWEEP_NAME = {"U": "U-{f}-prodist-{lv}", "V": "V-{f}-prodist-x{lv}", "W": "W-{f}-prodist-{lv}",
                 "X": "X-{f}-prodist-{lv}"}


def _br_protocol(secondary_kv=(0.22, 0.22, 0.38), expanded: bool = False) -> dict:
    protocol = {
        "id": "protocol-v6", "fixed_parameters": {"tolerance": 0.01, "stochastic_alpha": 0.1},
        "feeders": {"count": 3, "list": [{"label": f, "transformer_id": f"T{f}", "lv_kv": kv}
                                         for f, kv in zip(BR_FEEDERS, secondary_kv)]},
        "groups": [{"group": "Q_br_voltage_base", "hypothesis": "H-BR1"},
                   {"group": "R_br_qsts_duration", "hypothesis": "H-BR2", "runner_gap": "no per-consumer series"},
                   {"group": "S_br_binding_constraint", "hypothesis": "H-BR3"},
                   {"group": "T_br_allocation", "hypothesis": "H-BR4"},
                   {"group": "U_br_trafo_limit", "hypothesis": "H-BR5"}],
        "untested": [{"hypothesis": "H-BR6", "reason": "needs an unbalanced build"}],
    }
    if expanded:
        protocol["runs"] = [{"name": BR_SWEEP_NAME[g].format(f=f, lv=lv), "group": f"{g}_x"}
                            for g, levels in BR_SWEEP_LEVELS.items() for lv in levels for f in BR_FEEDERS]
    return protocol


def _br_rows(drop: tuple[str, ...] = (), override: dict | None = None, ratings: dict | None = None,
             skip_feeders: tuple[str, ...] = (), skip_sweeps: tuple[str, ...] = (),
             tau: tuple[float, float] = (2.0, 2.2)) -> list[dict]:
    """A complete, consistent set of v6 rows: F1 is thermally bound and the smallest, F3 voltage bound and the
    largest, the stochastic row is 30 % lower with its interval below the deterministic capacity, and every sweep
    scales all capacities by the same factor (levels move, rankings do not). ``override`` maps ``run|method`` to
    payload fields; ``drop`` removes runs by name."""
    override = override or {}
    ratings = BR_RATING if ratings is None else ratings
    cap = {"F1": 1.0, "F2": 1.5, "F3": 2.0}
    rows: list[dict] = []

    def add(run: str, method: str, f: str, lam: float, binding: str | None = VOLTAGE, **payload) -> None:
        if run in drop:
            return
        body = {"lambda_max": lam, "binding_constraint": binding, "conditions": {"framework": "prodist_m8_bt"},
                **payload, **override.get(f"{run}|{method}", {})}
        params = {"transformer_rating_kva": ratings[f]} if ratings.get(f) is not None else {}
        rows.append(_row(f"protocol-v6/{run}", method, f"bdgd_{run}", {**body, "params": params}))

    for f in BR_FEEDERS:
        if f in skip_feeders:
            continue
        add(f"S-{f}-prodist", "deterministic", f, cap[f], THERMAL if f == "F1" else VOLTAGE)
        add(f"T-{f}-prodist-det", "deterministic", f, cap[f], VOLTAGE)
        for name in ("stoch", "adopt0.1-0.4", "adopt0.7-1.0", "n200"):
            add(f"T-{f}-prodist-{name}", "stochastic", f, cap[f] * 0.7, None, alpha=0.1,
                hc_lambda_ci_low=cap[f] * 0.5, hc_lambda_ci_high=cap[f] * 0.9)
        for g, levels in BR_SWEEP_LEVELS.items():
            for k, lv in enumerate(levels):
                if g not in skip_sweeps:
                    add(BR_SWEEP_NAME[g].format(f=f, lv=lv), "deterministic", f, cap[f] * (1.1 + 0.1 * k))
    add("Q-F3-m8-phase-neutral", "deterministic", "F3", tau[0])
    add("Q-F3-m8-line-line", "deterministic", "F3", tau[1])
    return rows


def _br(tmp_path, rows: list[dict], protocol: dict | None = None, tol: float = 0.01) -> dict:
    _write(tmp_path / "protocol-v6", rows)
    records = load_results(tmp_path / "protocol-v6")
    ratings = analyze_protocol.load_transformer_ratings(tmp_path / "protocol-v6")
    result = analyze_protocol.hypotheses_br(records, protocol or _br_protocol(), tol, ratings)
    return {h["id"]: h for h in result["hypotheses"]} | {"_all": result}


def test_hbr_complete_consistent_runs_support_h1_h3_h4_h5_and_leave_h6_untested(tmp_path) -> None:
    h = _br(tmp_path, _br_rows())
    assert {k: v["decision"] for k, v in h.items() if k != "_all"} == {
        "H-BR1": "supported", "H-BR2": "no result", "H-BR3": "supported", "H-BR4": "supported",
        "H-BR5": "supported", "H-BR6": "untested"}


def test_hbr1_mixed_127_220_and_220_380_feeders_judge_only_the_380_220_one(tmp_path) -> None:
    rows = _br_rows()
    # stray group Q rows of a 127/220 V feeder are ignored: they would be a tie, which would sink the decision
    rows += [_row("protocol-v6/Q-F1-m8-phase-neutral", "deterministic", "bdgd_a",
                  {"lambda_max": 1.0, "binding_constraint": VOLTAGE}),
             _row("protocol-v6/Q-F1-m8-line-line", "deterministic", "bdgd_b",
                  {"lambda_max": 1.0, "binding_constraint": VOLTAGE})]
    h1 = _br(tmp_path, rows)["H-BR1"]
    by = {r["feeder"]: r for r in h1["feeders"]}
    assert h1["decision"] == "supported"
    assert by["F1"]["status"] == by["F2"]["status"] == "not_applicable" and by["F1"]["secondary"] == "127/220 V"
    assert by["F3"]["secondary"] == "380/220 V" and by["F3"]["status"] == "supports"
    assert by["F3"]["difference"] == pytest.approx(-0.2) and by["F3"]["sign"] == "negative"   # phase-neutral lower


def test_hbr1_every_380_220_feeder_must_differ_by_more_than_the_resolution(tmp_path) -> None:
    protocol = _br_protocol((0.38, 0.38, 0.38))
    rows = _br_rows()
    for f, pn, ll in (("F1", 1.2, 1.0), ("F2", 1.505, 1.5)):                    # F1 +0.2; F2 a tie (0.005 < 0.01)
        rows += [_row(f"protocol-v6/Q-{f}-m8-phase-neutral", "deterministic", "n", {"lambda_max": pn}),
                 _row(f"protocol-v6/Q-{f}-m8-line-line", "deterministic", "n", {"lambda_max": ll})]
    h1 = _br(tmp_path, rows, protocol)["H-BR1"]
    by = {r["feeder"]: r for r in h1["feeders"]}
    assert by["F1"]["status"] == "supports" and by["F1"]["sign"] == "positive"
    assert by["F2"]["status"] == "against" and by["F2"]["exceeds_resolution"] is False
    assert by["F3"]["status"] == "supports"
    assert h1["decision"] == "not supported"


def test_hbr1_a_missing_arm_or_a_censored_run_is_no_result_never_a_verdict(tmp_path) -> None:
    h1 = _br(tmp_path / "a", _br_rows(drop=("Q-F3-m8-line-line",)))["H-BR1"]
    assert h1["decision"] == "no result" and "Q-F3-m8-line-line" in h1["feeders"][2]["reason"]
    censored = {"Q-F3-m8-line-line|deterministic": {"bounded": False, "lambda_max": None}}
    h1 = _br(tmp_path / "b", _br_rows(override=censored))["H-BR1"]
    assert h1["decision"] == "no result" and "censored" in h1["feeders"][2]["reason"]


def test_hbr1_a_feeder_with_an_unrecorded_secondary_and_no_group_q_run_is_indeterminate(tmp_path) -> None:
    protocol = _br_protocol()
    protocol["feeders"]["list"][0]["lv_kv"] = "<OWNER: secondary kV>"
    h1 = _br(tmp_path, _br_rows(), protocol)["H-BR1"]
    assert h1["decision"] == "indeterminate" and "not recorded" in h1["feeders"][0]["reason"]


def test_hbr3_smallest_thermal_and_largest_voltage_supports_and_reads_the_rating_from_the_row(tmp_path) -> None:
    h3 = _br(tmp_path, _br_rows())["H-BR3"]
    assert h3["decision"] == "supported" and (h3["smallest"], h3["largest"]) == ("F1", "F3")
    assert [(r["feeder"], r["rating_kva"], r["constraint"]) for r in h3["feeders"]] == [
        ("F1", 75.0, "thermal"), ("F2", 112.5, "voltage"), ("F3", 300.0, "voltage")]


@pytest.mark.parametrize("flip,why", [
    ({"S-F1-prodist|deterministic": {"binding_constraint": VOLTAGE}}, "smallest transformer voltage bound"),
    ({"S-F3-prodist|deterministic": {"binding_constraint": THERMAL}}, "largest transformer thermally bound"),
])
def test_hbr3_either_end_failing_is_not_supported_and_lists_every_feeder(tmp_path, flip, why) -> None:
    h3 = _br(tmp_path, _br_rows(override=flip))["H-BR3"]
    assert h3["decision"] == "not supported", why
    assert [r["feeder"] for r in h3["feeders"]] == ["F1", "F2", "F3"]
    assert all(r["rating_kva"] and r["constraint"] for r in h3["feeders"])


def test_hbr3_the_ordering_follows_the_rating_not_the_feeder_name(tmp_path) -> None:
    ratings = {"F1": 300.0, "F2": 112.5, "F3": 75.0}                               # F3 is now the smallest
    h3 = _br(tmp_path, _br_rows(ratings=ratings))["H-BR3"]
    assert (h3["smallest"], h3["largest"]) == ("F3", "F1")
    assert h3["decision"] == "not supported"                                        # F3 is voltage bound, F1 thermal


def test_hbr3_missing_rating_or_run_is_no_result(tmp_path) -> None:
    h3 = _br(tmp_path / "a", _br_rows(ratings={"F1": 75.0, "F2": None, "F3": 300.0}))["H-BR3"]
    assert h3["decision"] == "no result" and "transformer_rating_kva" in h3["reason"]
    h3 = _br(tmp_path / "b", _br_rows(drop=("S-F2-prodist",)))["H-BR3"]
    assert h3["decision"] == "no result"


def test_hbr3_ties_two_feeders_and_undefined_constraints_are_indeterminate_not_chosen(tmp_path) -> None:
    tie = _br(tmp_path / "a", _br_rows(ratings={"F1": 75.0, "F2": 75.0, "F3": 300.0}))["H-BR3"]
    assert tie["decision"] == "indeterminate" and "shared" in tie["reason"]
    protocol = _br_protocol()
    protocol["feeders"]["list"].pop(1)                                              # a protocol with two feeders
    two = _br(tmp_path / "b", _br_rows(skip_feeders=("F2",)), protocol)["H-BR3"]
    assert two["decision"] == "indeterminate" and "2 feeder" in two["reason"]
    odd = {"S-F1-prodist|deterministic": {"binding_constraint": "power_flow_non_convergence"}}
    h3 = _br(tmp_path / "c", _br_rows(override=odd))["H-BR3"]
    assert h3["decision"] == "indeterminate" and "F1" in h3["reason"]


def test_hbr4_lower_by_more_than_the_resolution_with_the_interval_below_supports(tmp_path) -> None:
    h4 = _br(tmp_path, _br_rows())["H-BR4"]
    f3 = {r["feeder"]: r for r in h4["feeders"]}["F3"]
    assert h4["decision"] == "supported" and f3["status"] == "supports"
    assert f3["relative_difference"] == pytest.approx(-0.3)
    assert f3["stochastic_ci"] == [pytest.approx(1.0), pytest.approx(1.8)]
    assert set(f3["adoption_check"]) == {"adopt0.1-0.4", "adopt0.7-1.0", "n200"}   # group J check repeated
    assert all(v["direction_holds"] for v in f3["adoption_check"].values())


def test_hbr4_a_difference_within_the_resolution_or_an_interval_above_the_deterministic_capacity_fails(
        tmp_path) -> None:
    tie = {"T-F2-prodist-stoch|stochastic": {"lambda_max": 1.495, "hc_lambda_ci_high": 1.4}}   # 0.005 below det
    h4 = _br(tmp_path / "a", _br_rows(override=tie))["H-BR4"]
    assert h4["decision"] == "not supported"
    assert {r["feeder"]: r["status"] for r in h4["feeders"]}["F2"] == "against"
    wide = {"T-F2-prodist-stoch|stochastic": {"lambda_max": 1.0, "hc_lambda_ci_high": 1.6}}    # ci_high above det
    h4 = _br(tmp_path / "b", _br_rows(override=wide))["H-BR4"]
    f2 = {r["feeder"]: r for r in h4["feeders"]}["F2"]
    assert h4["decision"] == "not supported" and f2["lower_by_more_than_resolution"] is True
    assert f2["ci_high_below_deterministic"] is False


def test_hbr4_missing_run_alpha_other_than_h3_and_a_missing_interval_are_not_verdicts(tmp_path) -> None:
    assert _br(tmp_path / "a", _br_rows(drop=("T-F1-prodist-stoch",)))["H-BR4"]["decision"] == "no result"
    other = {"T-F1-prodist-stoch|stochastic": {"alpha": 0.5}}
    h4 = _br(tmp_path / "b", _br_rows(override=other))["H-BR4"]
    assert h4["decision"] == "indeterminate" and "H3 value" in h4["reason"]
    no_ci = {"T-F1-prodist-stoch|stochastic": {"hc_lambda_ci_high": None}}
    h4 = _br(tmp_path / "c", _br_rows(override=no_ci))["H-BR4"]
    assert h4["decision"] == "indeterminate" and "interval" in h4["reason"]


def test_hbr5_levels_that_move_every_capacity_but_not_the_ranking_support_and_are_listed(tmp_path) -> None:
    h5 = _br(tmp_path, _br_rows(), _br_protocol(expanded=True))["H-BR5"]
    assert h5["decision"] == "supported"
    assert [g["group"] for g in h5["groups"]] == ["U_br_trafo_limit", "V_br_operating_point",
                                                 "W_br_source_voltage", "X_br_power_factor"]
    level = h5["groups"][0]["levels"][0]
    assert level["ranking"] == "unchanged" and level["rank_base"] == level["rank_level"]
    assert level["capacity_change"]["F1"] == pytest.approx(0.1)                    # the cost of the assumption


def test_hbr5_one_swapped_pair_in_any_sweep_qualifies_the_conclusion(tmp_path) -> None:
    swap = {"V-F1-prodist-x0.3|deterministic": {"lambda_max": 1.9}}               # F1 passes F2 (1.5 * 1.2 = 1.8)
    h5 = _br(tmp_path, _br_rows(override=swap), _br_protocol(expanded=True))["H-BR5"]
    assert h5["decision"] == "not supported"
    v = {g["group"]: g for g in h5["groups"]}["V_br_operating_point"]
    assert v["decision"] == "not supported"
    bad = [lv for lv in v["levels"] if lv["status"] == "against"]
    assert [lv["level"] for lv in bad] == [0.3] and bad[0]["swapped_pairs"] == ["F1/F2"]
    assert all(g["decision"] == "supported" for g in h5["groups"] if g["group"] != "V_br_operating_point")


def test_hbr5_a_missing_level_run_base_run_or_group_is_no_result(tmp_path) -> None:
    h5 = _br(tmp_path / "a", _br_rows(drop=("W-F2-prodist-1.04",)), _br_protocol(expanded=True))["H-BR5"]
    assert h5["decision"] == "no result"
    w = {g["group"]: g for g in h5["groups"]}["W_br_source_voltage"]
    assert w["decision"] == "no result" and "W-F2-prodist-1.04" in w["levels"][1]["reason"]
    assert _br(tmp_path / "b", _br_rows(drop=("S-F2-prodist",)))["H-BR5"]["decision"] == "no result"
    h5 = _br(tmp_path / "c", _br_rows(skip_sweeps=("U", "V")))["H-BR5"]
    assert h5["decision"] == "no result"
    assert {g["group"]: g["decision"] for g in h5["groups"]}["U_br_trafo_limit"] == "no result"


def test_hbr5_a_pair_that_is_a_tie_in_one_ranking_and_ordered_in_the_other_is_indeterminate(tmp_path) -> None:
    # base: F1 1.0 and F2 1.5 (ordered); at X level 0.92 they are 1.62 and 1.625, a tie at resolution 0.01
    tie = {"X-F1-prodist-0.92|deterministic": {"lambda_max": 1.62},
           "X-F2-prodist-0.92|deterministic": {"lambda_max": 1.625}}
    h5 = _br(tmp_path, _br_rows(override=tie), _br_protocol(expanded=True))["H-BR5"]
    x = {g["group"]: g for g in h5["groups"]}["X_br_power_factor"]
    assert x["levels"][0]["ranking"] == "indeterminate" and h5["decision"] == "indeterminate"


def _r_rows(pairs: dict[str, tuple[float | None, float | None]]) -> list[dict]:
    """Group R rows: ``feeder -> (lambda DRP/DRC, lambda tau = 0)``; None leaves that run out."""
    rows = []
    for f, values in pairs.items():
        for suffix, value in zip(("drp-drc", "tau0"), values):
            if value is not None:
                rows.append(_row(f"protocol-v6/R-{f}-{suffix}", "qsts", f"bdgd_R_{f}_{suffix}", {"lambda_max": value}))
    return rows


def _h2(tmp_path, pairs, tol: float = 0.01) -> dict:
    return _br(tmp_path, _br_rows() + _r_rows(pairs), tol=tol)["H-BR2"]


def test_hbr2_supported_when_g_exceeds_the_resolution_in_every_feeder(tmp_path) -> None:
    h = _h2(tmp_path, {"F1": (1.2, 1.0), "F2": (1.8, 1.5), "F3": (2.5, 2.0)})
    assert h["decision"] == "supported" and h["feeders_supporting"] == ["F1", "F2", "F3"]
    first = h["feeders"][0]
    assert first["g"] == pytest.approx(0.2) and first["difference"] == pytest.approx(0.2)


def test_hbr2_in_some_feeders_only_is_not_supported_and_names_them(tmp_path) -> None:
    h = _h2(tmp_path, {"F1": (1.2, 1.0), "F2": (1.5, 1.5), "F3": (2.5, 2.0)})
    assert h["decision"] == "not supported" and h["feeders_supporting"] == ["F1", "F3"]
    assert "F1, F3 only" in h["reason"] and h["feeders"][1]["status"] == "against"


@pytest.mark.parametrize("drp", [1.0, 1.005, 0.9])
def test_hbr2_a_difference_within_the_resolution_or_negative_is_no_support(tmp_path, drp) -> None:
    h = _h2(tmp_path, {f: (drp, 1.0) for f in BR_FEEDERS})
    assert h["decision"] == "not supported" and h["feeders_supporting"] == [] and h["reason"] is None


@pytest.mark.parametrize("pair", [(2.02, 2.005), (0.5, 0.0)])
def test_hbr2_cases_the_frozen_text_leaves_open_are_indeterminate(tmp_path, pair) -> None:
    h = _h2(tmp_path, {"F1": pair, "F2": (1.8, 1.5), "F3": (2.5, 2.0)})
    assert h["decision"] == "indeterminate" and h["feeders"][0]["status"] == "indeterminate"


def test_hbr2_a_missing_run_is_no_result_even_when_other_feeders_fail(tmp_path) -> None:
    h = _h2(tmp_path, {"F1": (1.0, 1.0), "F2": (1.8, None), "F3": (2.5, 2.0)})
    assert h["decision"] == "no result" and "R-F2-tau0" in h["feeders"][1]["reason"]


def test_hbr2_numbers_and_the_typical_curve_caveat_are_printed(tmp_path) -> None:
    out_dir = tmp_path / "protocol-v6"
    _write(out_dir, _br_rows() + _r_rows({f: (1.2, 1.0) for f in BR_FEEDERS}))
    a, _ = analyze_protocol.analyze(out_dir, _br_protocol(), 0.01, 0)
    md = "\n".join(analyze_protocol.render_hbr(a["hypotheses_br"]))
    assert "g = +20.0 %" in md
    assert "typical curves" in md


def test_hbr6_is_untested_with_the_protocols_reason_even_when_rows_exist(tmp_path) -> None:
    h = _br(tmp_path, _br_rows())
    assert h["H-BR6"]["decision"] == "untested" and "unbalanced build" in h["H-BR6"]["reason"]


def test_hbr_templates_match_the_run_names_of_protocol_v6() -> None:
    protocol = json.loads((ROOT / "protocol" / "protocol-v6.json").read_text(encoding="utf-8"))
    assert {g["group"] for g in protocol["groups"]} >= set(analyze_protocol.BR_RUN_TEMPLATES)
    seen: set[tuple[str, str]] = set()
    for run in protocol["runs"]:
        match = analyze_protocol.match_br_run(run["name"])
        assert match is not None and match[0] == run["group"], run["name"]
        seen.add((match[0], match[1]))
    assert seen == {(g, role) for g, roles in analyze_protocol.BR_RUN_TEMPLATES.items() for role in roles}


def test_load_transformer_ratings_keeps_the_latest_row_and_ignores_invalid_values(tmp_path) -> None:
    def row(stamp: str, rating) -> dict:
        return _row("protocol-v6/S-F1-prodist", "deterministic", "n",
                    {"lambda_max": 1.0, "params": {"transformer_rating_kva": rating}}, stamp=stamp)
    _write(tmp_path / "a", [row("2026-01-02", 112.5), row("2026-01-01", 75.0)])
    assert analyze_protocol.load_transformer_ratings(tmp_path / "a") == {("S-F1-prodist", "deterministic"): 112.5}
    _write(tmp_path / "b", [row("2026-01-01", -3), row("2026-01-02", True)])
    assert analyze_protocol.load_transformer_ratings(tmp_path / "b") == {}


def test_hbr_section_is_written_by_analyze_and_the_cli_only_for_a_v6_protocol(tmp_path, capsys) -> None:
    out_dir = tmp_path / "protocol-v6"
    _write(out_dir, _br_rows())
    protocol = _br_protocol()
    a, _ = analyze_protocol.analyze(out_dir, protocol, 0.01, 0)
    assert {h["id"]: h["decision"] for h in a["hypotheses_br"]["hypotheses"]}["H-BR1"] == "supported"
    pfile = tmp_path / "p.json"
    pfile.write_text(json.dumps(protocol), encoding="utf-8")
    assert analyze_protocol.main([str(out_dir), "--protocol", str(pfile), "--out", str(tmp_path / "rep")]) == 0
    printed = capsys.readouterr().out
    assert "H-BR1: supported" in printed and "H-BR2: no result" in printed and "H-BR5: supported" in printed
    md = (tmp_path / "rep" / "tables.md").read_text(encoding="utf-8")
    assert "## H-BR checks (protocol v6)" in md and "F3 (380/220 V)" in md
    saved = json.loads((tmp_path / "rep" / "analysis.json").read_text(encoding="utf-8"))
    assert saved["hypotheses_br"]["hypotheses"][2]["feeders"][0]["rating_kva"] == 75.0
    plain, _ = analyze_protocol.analyze(out_dir, {"id": "p", "runs": []}, 0.01, 0)
    assert "hypotheses_br" not in plain


def test_hbr5_a_level_of_the_expanded_run_list_that_no_feeder_ran_is_no_result(tmp_path) -> None:
    gone = tuple(f"W-{f}-prodist-1.04" for f in BR_FEEDERS)
    h5 = _br(tmp_path / "a", _br_rows(drop=gone), _br_protocol(expanded=True))["H-BR5"]
    w = {g["group"]: g for g in h5["groups"]}["W_br_source_voltage"]
    assert h5["decision"] == "no result" and [lv["level"] for lv in w["levels"]] == [0.98, 1.04]
    assert w["levels"][1]["status"] == "no_result"
    # without the expanded list the analysis cannot know the level was planned: it judges the levels it has
    assert _br(tmp_path / "b", _br_rows(drop=gone), _br_protocol())["H-BR5"]["decision"] == "supported"
