"""The named PRODIST Module 8 extra arm of the Brazilian networks, and the evaluator staying origin-blind."""

from __future__ import annotations

import ast
import copy
import json
import re
from pathlib import Path

import pandapower as pp
import pytest

from gridsense_sim import benchmark_arms as ba
from gridsense_sim import benchmark_evaluator as be
from gridsense_sim import benchmark_panel as bp
from gridsense_sim.hosting_capacity.duration import DURATION_CRITERIA

ROOT = Path(__file__).resolve().parents[2]
PANEL = ROOT / "data-manifests" / "panel-v7.json"
M8 = json.loads((ROOT / "criteria" / "jurisdictions" / "prodist_m8.json").read_text(encoding="utf-8"))
V6 = json.loads((ROOT / "protocol" / "protocol-v6.json").read_text(encoding="utf-8"))


def _tiny(n: int = 4, p_mw: float = 0.01) -> pp.pandapowerNet:
    net = pp.create_empty_network(name="tiny")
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


def _brazil() -> list[dict]:
    return bp.resolve_brazil(bp.load_panel(PANEL), ROOT, allow_pending=True)


def _europe() -> list[dict]:
    return [bp.decide_slot(s, {}) for s in bp.load_panel(PANEL)["europe"]["slots"]]


def _arm() -> dict:
    (arm,) = bp.extra_arms(_brazil()[0])
    return arm


# ---- presence ---------------------------------------------------------------------------------------------------------
def test_arm_present_for_every_brazilian_slot_and_absent_for_every_european_one():
    brazil, europe = _brazil(), _europe()
    assert len(brazil) == 10 and len(europe) == 10
    assert {o["origin"] for o in brazil} == {"protocol-v6", "selection"}      # fixed slots and pending selection slots
    assert all(len(bp.extra_arms(b)) == 1 for b in brazil)
    assert all(bp.extra_arms(d) == [] for d in europe)


def test_arm_reads_nothing_but_the_origin_of_the_decision():
    seen: list[str] = []

    class Spy(dict):
        def get(self, key, default=None):
            seen.append(key)
            return super().get(key, default)

        def __getitem__(self, key):
            seen.append(key)
            return super().__getitem__(key)

    assert len(bp.extra_arms(Spy({"origin": "selection", "id": "X"}))) == 1
    assert bp.extra_arms(Spy({"used_key": "kerber_landnetz"})) == []
    assert set(seen) == {"origin"}


def test_arm_content_and_no_result_keys():
    arm = _arm()
    assert set(arm) == {"name", "criterion", "band_min_pu", "band_max_pu", "rationale", "kind", "sources"}
    assert arm["kind"] == "extra" and arm["name"] == bp.EXTRA_ARM_NAME == "prodist_m8_v6_band"
    assert arm["rationale"].count(".") == 1 and "protocol v6" in arm["rationale"]
    bp.assert_no_result_keys(arm)
    assert not [p for p in arm["sources"] if re.search(r"result|capacity|lambda", p)]


def test_arm_is_deterministic_and_returns_fresh_objects():
    a, b = bp.extra_arms(_brazil()[0]), bp.extra_arms(_brazil()[0])
    assert a == b and a[0] is not b[0]
    a[0]["band_min_pu"] = 0.0
    assert bp.extra_arms(_brazil()[0])[0]["band_min_pu"] != 0.0


# ---- band and criterion come from the data ---------------------------------------------------------------------------
def test_band_and_criterion_equal_the_criteria_data_and_the_v6_protocol():
    arm = _arm()
    assert (arm["band_min_pu"], arm["band_max_pu"]) == (M8["adequate_lo_pu"], M8["adequate_hi_pu"])
    assert V6["fixed_parameters"]["voltage_framework"] == "prodist_m8_bt"
    runs = [r for pair in V6["criteria_by_pair"].values() for r in pair.get("runs_without_nominal_pair", ())]
    seen = {(r["framework_limits_also_read"]["v_min_pu"], r["framework_limits_also_read"]["v_max_pu"]) for r in runs
            if "framework_limits_also_read" in r}
    assert seen == {(arm["band_min_pu"], arm["band_max_pu"])}
    by_group: dict[str, set] = {}
    for r in V6["runs"]:
        if r.get("criterion"):
            by_group.setdefault(r["group"], set()).add(r["criterion"])
    assert arm["criterion"] in by_group["Q_br_voltage_base"] & by_group["R_br_qsts_duration"]
    assert arm["criterion"] in DURATION_CRITERIA
    assert arm["sources"] == [bp.M8_CRITERIA_FILE, bp.V6_PROTOCOL_FILE]
    assert all((ROOT / p).is_file() for p in arm["sources"])


def test_changed_criteria_data_changes_the_arm(tmp_path):
    for rel in (bp.M8_CRITERIA_FILE, bp.V6_PROTOCOL_FILE):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text((ROOT / rel).read_text(encoding="utf-8"), encoding="utf-8")
    doc = json.loads((tmp_path / bp.M8_CRITERIA_FILE).read_text(encoding="utf-8"))
    doc["adequate_lo_pu"] = 0.91
    (tmp_path / bp.M8_CRITERIA_FILE).write_text(json.dumps(doc), encoding="utf-8")
    (arm,) = bp.extra_arms({"origin": "selection"}, tmp_path)
    assert arm["band_min_pu"] == 0.91


# ---- main criterion untouched ------------------------------------------------------------------------------------------
def test_main_criterion_is_pinned_and_distinct_from_the_arm():
    assert (be.MAIN.v_min_pu, be.MAIN.v_max_pu) == (0.95, 1.05)
    assert ba.main_criterion_name() == be.MAIN.name == "main_0.95_1.05"
    arm = _arm()
    assert arm["name"] != ba.main_criterion_name() and "main" not in arm["name"]
    assert ba.arm_config(arm).name != be.MAIN.name
    assert (be.MAIN.v_min_pu, be.MAIN.v_max_pu) == (0.95, 1.05)            # building the arm left MAIN as it was


def test_arm_config_refuses_an_arm_that_could_replace_the_main_criterion():
    arm = _arm()
    with pytest.raises(ValueError, match="main criterion"):
        ba.arm_config({**arm, "name": be.MAIN.name})
    with pytest.raises(ValueError, match="not an extra arm"):
        ba.arm_config({**arm, "kind": "main"})
    with pytest.raises(ValueError, match="kind must be"):
        ba.arm_config(arm, kind="other")


# ---- the evaluator accepts the arm without being edited -------------------------------------------------------------
def test_arm_config_runs_in_the_unchanged_evaluator_on_a_synthetic_network():
    arm = _arm()
    cfg = ba.arm_config(arm)
    assert (cfg.name, cfg.kind, cfg.v_min_pu, cfg.v_max_pu) == (arm["name"], "deterministic", arm["band_min_pu"],
                                                                 arm["band_max_pu"])
    net = _tiny()
    out = be.evaluate_network(net, cfg)
    main = be.evaluate_network(net, be.MAIN)
    assert out["status"] == "ok" and out["criterion"] == arm["name"] and out["v_min_pu"] == arm["band_min_pu"]
    assert main["criterion"] == be.MAIN.name and main["v_min_pu"] == 0.95
    assert out["lambda_max"] >= main["lambda_max"]                       # a lower floor with the same ceiling never binds sooner


def test_weekly_arm_config_names_the_duration_criterion():
    arm = _arm()
    cfg = ba.arm_config(arm, kind="weekly")
    assert (cfg.kind, cfg.duration_criterion) == ("weekly", arm["criterion"])
    out = be.evaluate_network(_tiny(), cfg)                             # no series declared: not computed, nothing run
    assert out["status"] == "not_computed" and out["duration_criterion"] == arm["criterion"]


def test_weekly_arm_config_carries_no_band_and_the_rationale_states_the_executed_edges():
    from gridsense_sim.hosting_capacity.duration import get_criterion

    arm = _arm()
    cfg = ba.arm_config(arm, kind="weekly")
    default = be.CriterionConfig(name=arm["name"], kind="weekly", duration_criterion=arm["criterion"])
    assert cfg == default                                  # nothing the weekly mode ignores is set from the arm
    lo, hi = ba.executed_band(arm)
    crit = get_criterion(arm["criterion"])
    assert (lo, hi) == (crit.adequate_lo_pu, crit.adequate_hi_pu)
    text = ba.arm_rationale(arm)
    assert text.startswith(arm["rationale"]) and f"{lo:.4f}" in text and f"{hi:.4f}" in text
    plain = {k: v for k, v in arm.items() if k != "criterion"}
    assert ba.executed_band(plain) == (arm["band_min_pu"], arm["band_max_pu"]) and ba.arm_rationale(plain) == arm["rationale"]


# ---- evaluator independence ---------------------------------------------------------------------------------------------
ORIGIN_TOKEN = re.compile(r"(?<![a-z])(country|origin|source|brazil|bdgd|prodist|europe)(?![a-z])", re.I)


def _code_words(source: str) -> list[str]:
    """Identifiers, attribute names, parameters and non-docstring string constants of a module (no comments, no docstrings)."""
    tree = ast.parse(source)
    docstrings = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.ClassDef)) and ast.get_docstring(node, clean=False):
            docstrings.add(id(node.body[0].value))
    words: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            words.append(node.id)
        elif isinstance(node, ast.Attribute):
            words.append(node.attr)
        elif isinstance(node, ast.arg):
            words.append(node.arg)
        elif isinstance(node, ast.keyword) and node.arg:
            words.append(node.arg)
        elif isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            words.append(node.name)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            words += [a.name for a in node.names] + [getattr(node, "module", None) or ""]
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings:
            words.append(node.value)
    return words


def test_evaluator_code_has_no_origin_like_identifier():
    source = Path(be.__file__).read_text(encoding="utf-8")
    # "source_setpoint_pu" is the electrical external-grid setpoint of the result header, not a network origin.
    words = [w.replace("source_setpoint_pu", "") for w in _code_words(source)]
    assert not [w for w in words if ORIGIN_TOKEN.search(w)]


def test_origin_word_scan_detects_planted_identifiers():
    planted = "def f(net):\n    country = 1\n    return net.bdgd_flag, 'prodist'\n"
    assert len([w for w in _code_words(planted) if ORIGIN_TOKEN.search(w)]) == 3


def test_evaluator_output_is_identical_with_and_without_origin_metadata():
    plain, tagged = _tiny(), _tiny()
    tagged["origin"] = "bdgd"
    tagged["country"] = "BR"
    tagged["source_id"] = "bdgd-v11"
    tagged["user_pf_options"] = {}
    for cfg in (be.MAIN, be.S1, ba.arm_config(_arm())):
        before = copy.deepcopy(tagged)
        assert be.evaluate_network(plain, cfg) == be.evaluate_network(tagged, cfg)
        assert set(tagged) >= {"origin", "country", "source_id"} and set(before) == set(tagged)
