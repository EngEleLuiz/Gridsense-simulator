"""The benchmark evaluator is one origin-blind function of (network, configuration)."""

from __future__ import annotations

import ast
import dataclasses
import inspect
import re
from pathlib import Path

import pandapower as pp
import pytest

from gridsense_sim import benchmark_evaluator as be
from gridsense_sim.hosting_capacity.timeseries import build_synthetic_series

SOURCE = Path(be.__file__)
ORIGIN_WORDS = re.compile(r"origin|brazil|brasil|bdgd|europe|eu_|simbench|kerber|norway|porto|enwl|oviedo|mendeley|"
                          r"schutterwald|prodist|distributor|country|network_name|net\.name|source_id", re.I)


def _tiny(name: str = "x", n: int = 4, p_mw: float = 0.01) -> pp.pandapowerNet:
    net = pp.create_empty_network(name=name)
    hv = pp.create_bus(net, vn_kv=20.0)
    lv0 = pp.create_bus(net, vn_kv=0.4)
    pp.create_ext_grid(net, hv, vm_pu=1.0)
    pp.create_transformer_from_parameters(net, hv, lv0, sn_mva=0.25, vn_hv_kv=20.0, vn_lv_kv=0.4, vkr_percent=1.0,
                                          vk_percent=4.0, pfe_kw=0.5, i0_percent=0.2)
    prev = lv0
    for _ in range(n):
        b = pp.create_bus(net, vn_kv=0.4)
        pp.create_line_from_parameters(net, prev, b, length_km=0.1, r_ohm_per_km=0.3, x_ohm_per_km=0.08, c_nf_per_km=0.0,
                                       max_i_ka=0.2)
        pp.create_load(net, b, p_mw=p_mw, q_mvar=0.003)
        prev = b
    return net


def test_header_items_on_every_result():
    for cfg in (be.MAIN, be.S1, be.S2):
        out = be.evaluate_network(_tiny(), cfg)
        assert out["control_mode"] == "unity_power_factor"
        assert out["source_setpoint_pu"] == 1.0


def test_setpoint_header_follows_the_network():
    net = _tiny()
    net.ext_grid["vm_pu"] = 1.02
    assert be.evaluate_network(net, be.MAIN)["source_setpoint_pu"] == pytest.approx(1.02)


def test_main_and_s1_bands():
    main = be.evaluate_network(_tiny(), be.MAIN)
    s1 = be.evaluate_network(_tiny(), be.S1)
    assert (main["v_min_pu"], main["v_max_pu"]) == (0.95, 1.05)
    assert (s1["v_min_pu"], s1["v_max_pu"]) == (0.95, 1.10)
    assert main["status"] == "ok" and s1["lambda_max"] >= main["lambda_max"]


def test_same_result_whatever_the_name():
    a = be.evaluate_network(_tiny("kerber_landnetz"), be.MAIN)
    b = be.evaluate_network(_tiny("bdgd_GUA04263"), be.MAIN)
    assert a == b


def test_s2_needs_a_series_of_seven_days():
    net = _tiny()
    assert be.evaluate_network(net, be.S2)["status"] == "not_computed"
    short = dataclasses.replace(be.S2, series=build_synthetic_series(6 * 24, 24))
    out = be.evaluate_network(net, short)
    assert out["status"] == "not_computed" and out["series_days"] == 6.0 and out["to_verify"] is True


def test_s2_reports_resolution_flag_and_leaves_registry_clean():
    from gridsense_sim.hosting_capacity.limits import NETWORK_DEFAULT_FRAMEWORK

    series = build_synthetic_series(7 * 24, 24)      # hourly steps: the flag must say it is not 10 minutes
    out = be.evaluate_network(_tiny(n=2), dataclasses.replace(be.S2, series=series))
    assert out["status"] == "ok" and out["to_verify"] is True
    assert out["resolution_matches_criterion"] is False and out["resolution_minutes"] == 60.0
    assert be._NEUTRAL_KEY not in NETWORK_DEFAULT_FRAMEWORK


def test_rejects_multi_transformer_network():
    net = _tiny()
    hv = int(net.trafo["hv_bus"].iloc[0])
    b = pp.create_bus(net, vn_kv=0.4)
    pp.create_transformer_from_parameters(net, hv, b, sn_mva=0.1, vn_hv_kv=20.0, vn_lv_kv=0.4, vkr_percent=1.0,
                                          vk_percent=4.0, pfe_kw=0.1, i0_percent=0.1)
    with pytest.raises(ValueError):
        be.evaluate_network(net, be.MAIN)


def test_signature_is_network_and_configuration_only():
    assert list(inspect.signature(be.evaluate_network).parameters) == ["net", "config"]
    assert [f.name for f in dataclasses.fields(be.CriterionConfig)].count("name") == 1


def test_no_evaluator_code_path_branches_on_origin():
    """Fails if a condition, a comprehension filter, a conditional expression or an assert mentions an origin.

    Checked on the abstract syntax tree of this module: every ``if``/``elif``/``while`` test, conditional expression,
    comprehension filter, ``match`` subject and boolean operand; plus the imports (no loader, no registry of networks).
    """
    tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
    tests: list[ast.AST] = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.If, ast.While, ast.IfExp)):
            tests.append(node.test)
        elif isinstance(node, ast.comprehension):
            tests.extend(node.ifs)
        elif isinstance(node, ast.Match):
            tests.append(node.subject)
        elif isinstance(node, ast.Assert):
            tests.append(node.test)
    offenders = [ast.unparse(t) for t in tests if ORIGIN_WORDS.search(ast.unparse(t))]
    assert not offenders, f"conditions that mention an origin: {offenders}"
    imported = {n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)} | \
               {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    assert not [m for m in imported if re.search(r"loader|networks|bdgd|eu_|panel|descriptors", m)]


def test_origin_scan_detects_a_planted_branch():
    planted = ast.parse("def f(net):\n    if net.name.startswith('bdgd'):\n        return 1\n    return 2\n")
    conds = [ast.unparse(n.test) for n in ast.walk(planted) if isinstance(n, ast.If)]
    assert any(ORIGIN_WORDS.search(c) for c in conds)


def test_no_origin_word_in_function_parameters():
    tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
    names = [a.arg for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)
             for a in (*n.args.args, *n.args.kwonlyargs)]
    assert not [n for n in names if ORIGIN_WORDS.search(n)]


def test_limit_families_split_the_combined_capacity():
    out = be.evaluate_network(_tiny(), be.MAIN)
    v, t = out["limit_families"]["voltage"], out["limit_families"]["thermal"]
    assert v["status"] == t["status"] == "ok"
    assert out["lambda_max"] == pytest.approx(min(v["lambda_max"], t["lambda_max"]), abs=be.MAIN.tolerance)
    assert v["binding_constraint"].startswith("overvoltage")
    assert t["binding_constraint"].startswith(("line_loading", "trafo_loading"))


def test_thermally_bound_network_still_reports_its_voltage_capacity():
    net = _tiny(n=1)
    net.line["max_i_ka"] = 0.03
    out = be.evaluate_network(net, be.MAIN)
    assert out["binding_constraint"].startswith("line_loading")
    assert out["limit_families"]["voltage"]["lambda_max"] > out["lambda_max"]


@pytest.mark.parametrize("family, change", [("thermal", ("line", "max_i_ka", 0.001)),
                                            ("voltage", ("ext_grid", "vm_pu", 1.08))])
def test_baseline_infeasible_is_reported_per_family(family, change):
    table, column, value = change
    net = _tiny()
    net[table][column] = value
    out = be.evaluate_network(net, be.MAIN)
    other = next(f for f in be.LIMIT_FAMILIES if f != family)
    assert out["status"] == "baseline_infeasible"
    assert out["limit_families"][family]["status"] == "baseline_infeasible"
    assert out["limit_families"][other]["status"] == "ok"


def test_weekly_limit_families_split_the_combined_capacity():
    net = _tiny(n=2)
    cfg = dataclasses.replace(be.S2, series=build_synthetic_series(7 * 24, 24))
    out = be.evaluate_network(net, cfg)
    v, t = out["limit_families"]["voltage"], out["limit_families"]["thermal"]
    assert out["lambda_max"] == pytest.approx(min(v["lambda_max"], t["lambda_max"]), abs=2 * cfg.tolerance)
    assert v["binding_constraint"] == "upper_voltage_critical"
    assert t["binding_constraint"] == "pv_attributable_overload"


def test_weekly_without_a_series_computes_no_family():
    out = be.evaluate_network(_tiny(), be.S2)
    assert {f["status"] for f in out["limit_families"].values()} == {"not_computed"}
