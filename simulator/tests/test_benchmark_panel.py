"""Panel manifest, v6 byte-identity check and the readiness-only substitution rule."""

from __future__ import annotations

import copy
import json
import shutil
from pathlib import Path

import pandapower as pp
import pytest

from gridsense_sim import benchmark_panel as bp

ROOT = Path(__file__).resolve().parents[2]
PANEL = ROOT / "data-manifests" / "panel-v7.json"


def _slot(primary_src="simbench", fallback_src="kerber", pkey="p", fkey="f"):
    side = lambda k, s: {"key": k, "source_id": s, "description": k, "series": None}  # noqa: E731
    return {"slot": "S", "primary": side(pkey, primary_src), "fallback": side(fkey, fallback_src)}


@pytest.fixture
def passing(monkeypatch):
    monkeypatch.setattr(bp, "cross_check", lambda factory: {"status": "PASS", "max_abs_dv_pu": 1e-5})


def test_shipped_manifest_is_valid_and_has_20_slots():
    doc = bp.load_panel(PANEL)
    assert len(doc["brazil"]["slots"]) == 10 and len(doc["europe"]["slots"]) == 10
    assert sorted(s["slot"] for s in doc["brazil"]["slots"] if s["origin"] == "selection") == [f"BR-sel-{i}" for i in range(1, 7)]


def test_pre_declared_pairs():
    pairs = {s["slot"]: (s["primary"]["key"], s["fallback"]["key"]) for s in bp.load_panel(PANEL)["europe"]["slots"]}
    for k in ("rural1", "rural3", "semiurb4", "semiurb5", "urban6"):
        assert pairs[f"EU-{k}"][0] == pairs[f"EU-{k}"][1] == f"simbench_lv_{k}"
    assert pairs["EU-norway-39"] == ("eu_norway_39_semi_urban", "kerber_dorfnetz")
    assert pairs["EU-norway-50"] == ("eu_norway_50_rural", "simbench_lv_rural2")
    assert pairs["EU-porto-236"] == ("eu_porto_236", "kerber_vorstadt")
    assert pairs["EU-oviedo"][1] == "schutterwald_median_substation"
    assert pairs["EU-enwl"] == ("eu_enwl", "ieee_european_lv_offpeak")


@pytest.mark.parametrize("edit", [
    lambda d: d["brazil"]["slots"].pop(),
    lambda d: d["europe"]["slots"].pop(),
    lambda d: d["brazil"]["slots"][0].update(origin="selection", index=0),
    lambda d: d["europe"]["slots"][0]["fallback"].pop("key"),
    lambda d: d["protocol_v6_files"].update({"x": "abc"}),
    lambda d: d["europe"]["slots"][0]["primary"].update(series={"days": 3}),
])
def test_invalid_panels_are_rejected(edit):
    doc = json.loads(PANEL.read_text(encoding="utf-8"))
    edit(doc)
    assert bp.validate_panel(doc)


def test_v6_files_are_byte_identical_now():
    doc = bp.load_panel(PANEL)
    assert bp.verify_v6_files(doc["protocol_v6_files"], ROOT) == doc["protocol_v6_files"]


def test_v6_check_fails_on_a_changed_file(tmp_path):
    (tmp_path / "protocol").mkdir()
    f = tmp_path / "protocol" / "protocol-v6.json"
    f.write_bytes(b"{}")
    good = bp.sha256_file(f)
    assert bp.verify_v6_files({"protocol/protocol-v6.json": good}, tmp_path)
    f.write_bytes(b"{} ")
    with pytest.raises(bp.PanelError, match="byte-identical"):
        bp.verify_v6_files({"protocol/protocol-v6.json": good}, tmp_path)
    with pytest.raises(bp.PanelError):
        bp.verify_v6_files({"protocol/missing.json": good}, tmp_path)


def test_builder_stops_on_a_v6_mismatch_before_any_network_is_touched(tmp_path, monkeypatch):
    import sys

    sys.path.insert(0, str(ROOT / "scripts"))
    import build_protocol_v7_draft as build

    doc = json.loads(PANEL.read_text(encoding="utf-8"))
    doc["protocol_v6_files"]["protocol/protocol-v6.json"] = "0" * 64
    bad = tmp_path / "panel.json"
    bad.write_text(json.dumps(doc), encoding="utf-8")
    monkeypatch.setattr(bp, "available_networks", lambda *a, **k: pytest.fail("networks touched before the v6 check"))
    with pytest.raises(bp.PanelError, match="byte-identical"):
        build.build_documents(bad, ROOT, allow_pending=True, data_root=None, enwl_path=None, run_tests=False)


def test_brazil_pending_without_selection_manifest_and_error_otherwise(tmp_path):
    panel = bp.load_panel(PANEL)
    root = tmp_path
    (root / "protocol").mkdir()
    shutil.copy(ROOT / "protocol" / "protocol-v6.json", root / "protocol" / "protocol-v6.json")
    with pytest.raises(bp.PanelError, match="not present"):
        bp.resolve_brazil(panel, root)
    rows = bp.resolve_brazil(panel, root, allow_pending=True)
    assert [r["id"] for r in rows[:4]] == ["GUA04263", "RIC08441", "1_156", "1_43"]
    assert all(r["state"].startswith("PENDING") for r in rows[4:])


def test_brazil_with_selection_manifest(tmp_path):
    panel = copy.deepcopy(bp.load_panel(PANEL))
    root = tmp_path
    (root / "protocol").mkdir()
    shutil.copy(ROOT / "protocol" / "protocol-v6.json", root / "protocol" / "protocol-v6.json")
    sel = {"complete": True, "selected": [{"distributor": f"D{i}", "cod_id": f"T{i}", "lv_kv": 0.22, "cell": "A-S"}
                                          for i in range(6)]}
    path = root / "data-manifests" / "br-panel-selection.json"
    path.parent.mkdir()
    path.write_text(json.dumps(sel), encoding="utf-8")
    with pytest.raises(bp.PanelError, match="sha256 differs"):
        bp.resolve_brazil(panel, root)
    panel["selection_manifest"]["sha256"] = bp.sha256_file(path)
    rows = bp.resolve_brazil(panel, root)
    assert [r["id"] for r in rows[4:]] == [f"T{i}" for i in range(6)]
    sel["complete"] = False
    path.write_text(json.dumps(sel), encoding="utf-8")
    panel["selection_manifest"]["sha256"] = bp.sha256_file(path)
    with pytest.raises(bp.PanelError, match="not complete"):
        bp.resolve_brazil(panel, root)


# ---- substitution rule ---------------------------------------------------------------------------------------------
def test_primary_when_loader_licence_and_cross_check_are_ready(passing):
    d = bp.decide_slot(_slot(primary_src="simbench"), {"p": object, "f": object})
    assert d["used"] == "primary" and d["used_key"] == "p" and d["slot_filled"] and d["fallback"] is None


def test_fallback_when_the_loader_is_missing(passing):
    d = bp.decide_slot(_slot(), {"f": object})
    assert d["used"] == "fallback" and d["used_key"] == "f" and "no loader" in d["reason"]


def test_fallback_when_the_licence_manifest_is_incomplete(passing):
    d = bp.decide_slot(_slot(primary_src="kerber", fallback_src="simbench"), {"p": object, "f": object})
    assert d["used"] == "fallback" and "licence manifest" in d["reason"] and d["slot_filled"]


def test_fallback_when_the_licence_manifest_is_missing(passing):
    d = bp.decide_slot(_slot(primary_src="no_such_source", fallback_src="simbench"), {"p": object, "f": object})
    assert d["used"] == "fallback" and "no manifest" in d["reason"]


def test_fallback_when_the_cross_check_fails(monkeypatch):
    monkeypatch.setattr(bp, "cross_check", lambda factory: {"status": "FAIL", "max_abs_dv_pu": 5e-3})
    d = bp.decide_slot(_slot(primary_src="simbench", fallback_src="simbench"), {"p": object, "f": object})
    assert d["used"] == "fallback" and "cross-check FAIL" in d["reason"] and not d["slot_filled"]


def test_cross_check_boundary_is_one_milli_pu():
    assert bp.CROSS_CHECK_TOLERANCE_PU == 1e-3


def test_self_fallback_records_its_own_state(monkeypatch):
    monkeypatch.setattr(bp, "cross_check", lambda factory: {"status": "FAIL", "max_abs_dv_pu": 2e-3})
    s = _slot(primary_src="simbench", fallback_src="simbench", pkey="k", fkey="k")
    d = bp.decide_slot(s, {"k": object})
    assert d["used_key"] == "k" and d["fallback"] == d["primary"] and not d["slot_filled"]


def test_decision_does_not_depend_on_any_result(passing):
    d1 = bp.decide_slot(_slot(primary_src="simbench"), {"p": object, "f": object})
    bp.assert_no_result_keys(d1)
    with pytest.raises(bp.PanelError):
        bp.assert_no_result_keys({"a": [{"lambda_max": 1.0}]})


def test_rule_module_imports_no_evaluator_and_no_hosting_capacity_code():
    import ast

    tree = ast.parse(Path(bp.__file__).read_text(encoding="utf-8"))
    mods = [(n.module or "") + "." + a.name for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) for a in n.names]
    mods += [a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names]
    assert not [m for m in mods if "benchmark_evaluator" in m or "hosting_capacity" in m]


# ---- network helpers -------------------------------------------------------------------------------------------------
def test_median_transformer_picks_the_closest_to_the_median_rating():
    net = pp.create_empty_network()
    hv = pp.create_bus(net, vn_kv=20.0)
    for kva in (250, 400, 630, 630, 630):
        lv = pp.create_bus(net, vn_kv=0.4)
        pp.create_transformer_from_parameters(net, hv, lv, sn_mva=kva / 1000, vn_hv_kv=20.0, vn_lv_kv=0.4,
                                              vkr_percent=1.0, vk_percent=4.0, pfe_kw=0.1, i0_percent=0.1)
    assert int(net.trafo.at[bp.median_kva_trafo(net), "sn_mva"] * 1000) == 630
    assert bp.median_kva_trafo(net) == 2           # ties go to the lowest index


def test_schutterwald_median_substation_is_single_transformer_with_median_rating():
    net = bp.schutterwald_median_substation()
    assert len(net.trafo) == 1 and float(net.trafo["sn_mva"].iloc[0]) == pytest.approx(0.63)
    assert len(net.ext_grid) == 1 and len(net.switch) == 0 and len(net.load) > 100


def test_balanced_equivalent_sums_phases():
    net = pp.create_empty_network()
    b = pp.create_bus(net, vn_kv=0.4)
    pp.create_asymmetric_load(net, b, p_a_mw=0.002, p_b_mw=0.0, p_c_mw=0.0, q_a_mvar=0.001)
    out = bp.balanced_equivalent(net)
    assert len(out.asymmetric_load) == 0 and float(out.load["p_mw"].iloc[0]) == pytest.approx(0.002)
    assert int(out.load["phases"].iloc[0]) == 1
