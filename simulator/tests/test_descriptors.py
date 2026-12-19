"""LV network descriptors (gridsense_sim.descriptors): analytically solvable toy networks, invariances, units."""

from __future__ import annotations

import copy
import math

import pandapower as pp
import pytest

from gridsense_sim.descriptors import describe_network

UN = 400.0
META = {"origin": "toy", "nominal_voltage_v": UN, "consumer_basis": "load_element", "source_setpoint_pu": 1.0}
SN_MVA, VK, VKR = 0.25, 4.0, 1.0
# transformer referred to 0.4 kV: Z = vk/100 * 0.4**2 / 0.25
Z_T = VK / 100 * 0.4 ** 2 / SN_MVA
R_T = VKR / 100 * 0.4 ** 2 / SN_MVA
X_T = math.sqrt(Z_T ** 2 - R_T ** 2)
STRONG = (0.10, 0.08, 0.40)          # r, x [ohm/km], max_i [kA]
WEAK = (1.00, 0.09, 0.10)
MED = (0.20, 0.10, 0.30)


def toy(edges, loads=(), *, labels=None, split=None, load_kw=10.0, sgen_at=None, tap=None, **trafo_kw):
    """Net with the LV root ``"root"``. ``edges``: (a, b, length_km, (r, x, max_i_ka)) with names as buses;
    ``loads``: bus names. ``labels`` maps names to bus indices; ``split`` is an edge index cut in two halves."""
    names = ["root"] + sorted({n for e in edges for n in e[:2]} - {"root"})
    labels = labels or {n: i + 1 for i, n in enumerate(names)}
    net = pp.create_empty_network()
    mv = pp.create_bus(net, vn_kv=20.0, index=0)
    for n in names:
        pp.create_bus(net, vn_kv=0.4, index=labels[n])
    pp.create_ext_grid(net, mv, vm_pu=1.0)
    kw = dict(sn_mva=SN_MVA, vn_hv_kv=20.0, vn_lv_kv=0.4, vk_percent=VK, vkr_percent=VKR, pfe_kw=0.0,
              i0_percent=0.0, **trafo_kw)
    t = pp.create_transformer_from_parameters(net, mv, labels["root"], **kw)
    if tap:
        net.trafo.loc[t, ["tap_side", "tap_neutral", "tap_min", "tap_max", "tap_step_percent", "tap_pos"]] = tap
    for i, (a, b, length, (r, x, imax)) in enumerate(edges):
        if split == i:
            mid = max(labels.values()) + 1
            pp.create_bus(net, vn_kv=0.4, index=mid)
            for u, v in ((labels[a], mid), (mid, labels[b])):
                pp.create_line_from_parameters(net, u, v, length / 2, r, x, 0.0, imax)
        else:
            pp.create_line_from_parameters(net, labels[a], labels[b], length, r, x, 0.0, imax)
    for n in loads:
        pp.create_load(net, labels[n], p_mw=load_kw / 1000, q_mvar=0.0)
    if sgen_at:
        pp.create_sgen(net, labels[sgen_at], p_mw=0.005)
    return net


def thevenin(r_path, x_path):
    r_k, x_k = R_T + r_path, X_T + x_path
    return r_k, x_k, math.hypot(r_k, x_k)


# ------------------------------------------------------------------------------------------------ a line
def test_line_matches_hand_calculation() -> None:
    net = toy([("root", "a", 0.1, MED), ("a", "b", 0.1, MED)], loads=["b"], load_kw=30.0)
    d = describe_network(net, META)
    r_k, x_k, z_k = thevenin(0.04, 0.02)
    assert d["radial"] and d["cyclomatic_number"] == 0
    assert (d["n_bus"], d["n_bus_reduced"]) == (3, 2)                    # "a" is a passive series bus
    assert d["longest_path_km"] == pytest.approx(0.2)
    assert d["r_path_ohm"] == pytest.approx(0.04) and d["x_path_ohm"] == pytest.approx(0.02)
    assert d["rx_ratio_path"] == pytest.approx(2.0) and d["rx_ratio_network"] == pytest.approx(2.0)
    assert not d["farthest_buses_differ"]
    assert d["trafo_rx_ratio"] == pytest.approx(VKR / math.sqrt(VK ** 2 - VKR ** 2))
    assert d["transformer_kva"] == pytest.approx(250.0) and d["kva_per_consumer"] == pytest.approx(250.0)
    assert d["peak_over_transformer"] == pytest.approx(30.0 / 250.0)
    assert (d["n_leaves"], d["n_feeders"], d["n_branch_points"]) == (1, 1, 0)
    assert d["s_k_mva"] == pytest.approx(UN ** 2 / z_k / 1e6)
    assert d["i_k3_ka"] == pytest.approx(UN / (math.sqrt(3) * z_k) / 1000)
    assert (d["r_k_ohm"], d["x_k_ohm"], d["z_k_ohm"]) == pytest.approx((r_k, x_k, z_k))
    assert d["voltage_sensitivity_pu_per_kw"] == pytest.approx(r_k * 1000 / UN ** 2)
    assert d["linear_load_density_kw_per_km"] == pytest.approx(30.0 / 0.2)
    assert d["length_per_consumer_km"] == pytest.approx(0.2) and d["avg_length_to_consumer_km"] == pytest.approx(0.2)
    assert d["ampacity_min_a"] == pytest.approx(300.0)
    assert d["ampacity_busbar_over_transformer_current"] == pytest.approx(300.0 / (250.0 / (math.sqrt(3) * 0.4)))
    assert d["un_line_neutral_v"] == pytest.approx(UN / math.sqrt(3))
    assert d["v_lv_noload_pu"] == pytest.approx(1.0) and d["headroom_to_105_pu"] == pytest.approx(0.05)
    assert d["length_share_underground"] is not None or d["length_share_unclassified"] == pytest.approx(1.0)


def test_sensitivity_matches_a_power_flow() -> None:
    """dV/dP in pu per kW is the slope of the pandapower voltage at the Thevenin bus (unity power factor)."""
    net = toy([("root", "a", 0.1, MED), ("a", "b", 0.1, MED)], loads=[], load_kw=0.0)
    d = describe_network(net, META)
    base = copy.deepcopy(net)
    pp.runpp(base)
    pp.create_sgen(net, d["thevenin_bus"], p_mw=0.02)                       # 20 kW injected
    pp.runpp(net)
    slope = (net.res_bus.at[d["thevenin_bus"], "vm_pu"] - base.res_bus.at[d["thevenin_bus"], "vm_pu"]) / 20.0
    assert slope == pytest.approx(d["voltage_sensitivity_pu_per_kw"], rel=0.03)


# ------------------------------------------------------------------------------------------------ a star
def test_star_counts_feeders_and_leaves() -> None:
    net = toy([("root", "a", 0.1, MED), ("root", "b", 0.2, MED), ("root", "c", 0.3, MED)], loads=["a", "b", "c"])
    d = describe_network(net, META)
    assert (d["n_feeders"], d["n_leaves"], d["n_branch_points"]) == (3, 3, 0)
    assert (d["n_bus"], d["n_bus_reduced"]) == (4, 4)
    assert d["branching_rate"] == pytest.approx(1 / 4)                    # only the root has degree >= 3
    assert d["longest_path_km"] == pytest.approx(0.3) and d["length_total_km"] == pytest.approx(0.6)
    assert d["avg_length_to_consumer_km"] == pytest.approx(0.2)
    assert d["rx_ratio_network"] == pytest.approx(2.0)
    assert d["ampacity_busbar_over_transformer_current"] == pytest.approx(900.0 / (250.0 / (math.sqrt(3) * 0.4)))
    assert d["branch_points_per_km_longest_path"] == 0.0


# --------------------------------------------- longest path differs from the highest-impedance path
def test_longest_path_and_highest_impedance_path_can_differ() -> None:
    net = toy([("root", "a", 0.1, STRONG), ("a", "b", 0.1, STRONG), ("a", "c", 0.05, WEAK)], loads=["b", "c"])
    d = describe_network(net, META)
    z_b = math.hypot(0.2 * 0.10, 0.2 * 0.08)
    z_c = math.hypot(0.1 * 0.10 + 0.05 * 1.00, 0.1 * 0.08 + 0.05 * 0.09)
    assert z_c > z_b
    assert d["longest_path_km"] == pytest.approx(0.2) and d["longest_path_bus"] == 3          # bus "b"
    assert d["highest_impedance_bus"] == 4 and d["farthest_buses_differ"]                      # bus "c"
    assert d["highest_impedance_bus_length_km"] == pytest.approx(0.15)
    assert d["r_path_ohm"] == pytest.approx(0.06) and d["x_path_ohm"] == pytest.approx(0.0125)
    assert d["z_path_ohm"] == pytest.approx(z_c)
    assert d["rx_ratio_path"] == pytest.approx(0.06 / 0.0125)
    # the network ratio is a ratio of sums, not the mean of segment ratios (1.25, 1.25, 11.1)
    r_sum, x_sum = 0.01 + 0.01 + 0.05, 0.008 + 0.008 + 0.0045
    assert d["rx_ratio_network"] == pytest.approx(r_sum / x_sum)
    assert d["rx_ratio_network"] != pytest.approx((1.25 + 1.25 + 1.0 / 0.09) / 3)
    assert d["thevenin_bus"] == 4 and d["z_k_ohm"] == pytest.approx(thevenin(0.06, 0.0125)[2])
    assert d["n_branch_points"] == 1 and d["branch_points_per_km_longest_path"] == pytest.approx(1 / 0.2)


# ------------------------------------------------------------------------------------------------ a loop
def test_loop_is_reported_and_never_crashes() -> None:
    edges = [("root", "a", 0.1, MED), ("a", "b", 0.1, MED), ("b", "root", 0.5, MED)]
    net = toy(edges, loads=["a", "b"])
    d = describe_network(net, META)
    assert d["cyclomatic_number"] == 1 and d["radial"] is False
    assert any("loop" in n for n in d["notes"])
    # minimum-impedance spanning tree drops the 0.5 km edge: the path to "b" goes through "a"
    assert d["longest_path_km"] == pytest.approx(0.2) and d["r_path_ohm"] == pytest.approx(0.04)
    assert d["length_total_km"] == pytest.approx(0.7)                        # every edge still counts in totals
    assert d["n_feeders"] == 2
    two = toy(edges + [("a", "b", 0.2, MED)], loads=["a", "b"])             # a parallel edge is a second loop
    assert describe_network(two, META)["cyclomatic_number"] == 2


# ----------------------------------------------------------------------------------- invariances
NUMERIC_SKIP = {"root_bus", "longest_path_bus", "highest_impedance_bus", "thevenin_bus"}


def _comparable(d):
    return {k: v for k, v in d.items() if k not in NUMERIC_SKIP and isinstance(v, (int, float, bool))}


def _same(a, b, skip=()):
    ca, cb = _comparable(a), _comparable(b)
    assert ca.keys() == cb.keys()
    for k in ca:
        if k not in skip:
            assert cb[k] == pytest.approx(ca[k], rel=1e-9, abs=1e-12), k


EDGES = [("root", "a", 0.1, STRONG), ("a", "b", 0.1, MED), ("a", "c", 0.05, WEAK), ("b", "d", 0.07, MED)]
LOADS = ["b", "c", "d"]


def test_invariant_under_bus_relabelling() -> None:
    base = describe_network(toy(EDGES, LOADS), META)
    labels = {"root": 40, "a": 7, "b": 3, "c": 25, "d": 11}
    relabelled = describe_network(toy(EDGES, LOADS, labels=labels), META)
    _same(base, relabelled)
    assert relabelled["root_bus"] == 40 and relabelled["longest_path_bus"] == labels["d"]


def test_invariant_under_splitting_a_line_into_two_series_segments() -> None:
    base = describe_network(toy(EDGES, LOADS), META)
    for cut in range(len(EDGES)):
        d = describe_network(toy(EDGES, LOADS, split=cut), META)
        assert d["n_bus"] == base["n_bus"] + 1 and d["n_bus_reduced"] == base["n_bus_reduced"]
        _same(base, d, skip={"n_bus", "base_vmin_pu", "base_vmax_pu"})
        assert d["base_vmin_pu"] == pytest.approx(base["base_vmin_pu"], abs=1e-5)


def test_service_drops_survive_a_split_in_both_rules() -> None:
    net = toy(EDGES, LOADS)
    drops = describe_network(net, META)
    assert drops["service_drop_rule"] == "leaf_load_edge"
    # leaves c (0.05) and d (0.07 behind the loaded bus b, which is not passive): edge a-c and b-d
    assert drops["length_service_drops_km"] == pytest.approx(0.12)
    cut = describe_network(toy(EDGES, LOADS, split=3), META)                # split the leaf edge b-d
    assert cut["length_service_drops_km"] == pytest.approx(0.12)
    net.line["name"] = ["segment", "segment", "service_drop", "service_drop"]
    tagged = describe_network(net, META)
    assert tagged["service_drop_rule"] == "tag" and tagged["length_service_drops_km"] == pytest.approx(0.12)
    assert tagged["length_main_km"] == pytest.approx(0.2)


# ------------------------------------------------------------------------------------- unit checks
def test_nominal_voltage_conversions_and_units() -> None:
    net = toy([("root", "a", 0.1, MED)], loads=["a"])
    for un in (380.0, 400.0, 416.0):
        d = describe_network(net, {**META, "nominal_voltage_v": un})
        assert d["un_line_line_v"] == un and d["un_line_neutral_v"] == pytest.approx(un / math.sqrt(3))
        assert d["s_k_mva"] * 1e6 == pytest.approx(un ** 2 / d["z_k_ohm"])             # MVA from V and ohm
        assert d["i_k3_ka"] * 1000 == pytest.approx(un / math.sqrt(3) / d["z_k_ohm"])    # kA from A
    # doubling the resistance seen from the bus doubles the sensitivity share of the line part
    near, far = (describe_network(toy([("root", "a", length, MED)], ["a"]), META) for length in (0.1, 0.2))
    assert far["voltage_sensitivity_pu_per_kw"] - near["voltage_sensitivity_pu_per_kw"] == pytest.approx(
        0.1 * MED[0] * 1000 / UN ** 2)


def test_no_load_voltage_uses_source_and_tap_and_headroom() -> None:
    net = toy([("root", "a", 0.1, MED)], loads=["a"], tap=("hv", 0, -2, 2, 2.5, 1))
    d = describe_network(net, {**META, "source_setpoint_pu": 1.02})
    assert d["v_lv_noload_pu"] == pytest.approx(1.02 / 1.025)                # tap on the HV side raises the ratio
    assert d["headroom_to_105_pu"] == pytest.approx(1.05 - 1.02 / 1.025)
    net_lv = toy([("root", "a", 0.1, MED)], loads=["a"], tap=("lv", 0, -2, 2, 2.5, 1))
    assert describe_network(net_lv, META)["v_lv_noload_pu"] == pytest.approx(1.025)


def test_base_case_is_without_generation_and_does_not_change_the_network() -> None:
    net = toy([("root", "a", 0.1, MED), ("a", "b", 0.2, MED)], loads=["b"], load_kw=50.0, sgen_at="b")
    before = copy.deepcopy(net)
    d = describe_network(net, META)
    ref = toy([("root", "a", 0.1, MED), ("a", "b", 0.2, MED)], loads=["b"], load_kw=50.0)
    pp.runpp(ref)
    assert d["base_vmin_pu"] == pytest.approx(ref.res_bus.loc[1:, "vm_pu"].min())
    assert d["base_vmax_pu"] == pytest.approx(ref.res_bus.loc[1:, "vm_pu"].max())
    assert d["base_max_loading_percent"] == pytest.approx(
        max(ref.res_line["loading_percent"].max(), ref.res_trafo["loading_percent"].max()))
    assert net.sgen["in_service"].all() and net.load.equals(before.load) and net.line.equals(before.line)


def test_phases_consumers_and_conductor_classes() -> None:
    net = toy([("root", "a", 0.1, MED), ("a", "b", 0.1, MED), ("a", "c", 0.1, MED)], loads=["b", "c"], load_kw=10.0)
    d = describe_network(net, META)
    assert d["phase_origin"] == "imposed_balanced" and d["phase_3_share_count"] == 1.0
    net.load["phases"] = [1, 3]
    net.load.loc[net.load.index[1], "p_mw"] = 0.030                       # unequal power: 10 vs 30 kW
    d = describe_network(net, META)
    assert d["phase_origin"] == "registered"
    assert (d["phase_1_share_count"], d["phase_3_share_count"]) == (0.5, 0.5)
    assert d["phase_1_share_power"] == pytest.approx(0.25) and d["phase_3_share_power"] == pytest.approx(0.75)
    net.line["type"] = ["cs", "ol", "ol"]
    net.line["std_type"] = ["NAYY", "NFA2X 4x70", "Al/St 50"]
    d = describe_network(net, META)
    assert d["length_share_underground"] == pytest.approx(1 / 3)
    assert d["length_share_aerial_bundled"] == pytest.approx(1 / 3) and d["length_share_bare_overhead"] == pytest.approx(1 / 3)
    net.line["conductor_class"] = ["underground", "overhead_unclassified", "bare_overhead"]
    assert describe_network(net, META)["length_share_overhead_unclassified"] == pytest.approx(1 / 3)
    assert d["n_consumers"] == 2 and d["n_load_elements"] == 2
    declared = describe_network(net, {**META, "consumer_basis": "declared_customers", "n_consumers": 8})
    assert declared["n_consumers"] == 8 and declared["n_load_elements"] == 2
    assert declared["kva_per_consumer"] == pytest.approx(250 / 8) and declared["consumer_basis"] == "declared_customers"


def test_asymmetric_loads_register_their_phases() -> None:
    net = toy([("root", "a", 0.1, MED)])
    pp.create_asymmetric_load(net, 2, p_a_mw=0.004, q_a_mvar=0.0, p_b_mw=0.0, q_b_mvar=0.0, p_c_mw=0.0, q_c_mvar=0.0)
    pp.create_asymmetric_load(net, 2, p_a_mw=0.002, p_b_mw=0.002, p_c_mw=0.002)
    d = describe_network(net, META)
    assert d["phase_origin"] == "registered" and d["n_load_elements"] == 2
    assert d["phase_1_share_count"] == 0.5 and d["phase_3_share_count"] == 0.5


def test_inputs_are_validated() -> None:
    net = toy([("root", "a", 0.1, MED)], loads=["a"])
    with pytest.raises(ValueError, match="missing"):
        describe_network(net, {"origin": "x"})
    with pytest.raises(ValueError, match="consumer_basis"):
        describe_network(net, {**META, "consumer_basis": "households"})
    with pytest.raises(ValueError, match="n_consumers"):
        describe_network(net, {**META, "consumer_basis": "declared_customers"})
    two = toy([("root", "a", 0.1, MED)])
    pp.create_transformer_from_parameters(two, 0, 2, sn_mva=0.1, vn_hv_kv=20.0, vn_lv_kv=0.4, vk_percent=4.0,
                                          vkr_percent=1.0, pfe_kw=0.0, i0_percent=0.0)
    with pytest.raises(ValueError, match="exactly one transformer"):
        describe_network(two, META)


def test_iec60909_crosscheck_records_the_c_factor() -> None:
    net = toy([("root", "a", 0.1, MED), ("a", "b", 0.1, MED)], loads=["b"], sgen_at="b")
    d = describe_network(net, META, crosscheck=True)
    cc = d["iec60909_crosscheck"]
    assert cc["c_factor_used"] == 1.05
    # pandapower also applies the transformer correction factor K_T: within a few percent of c = 1
    assert cc["ratio_pp_over_c_to_descriptor"] == pytest.approx(1.0, abs=0.03)
    assert "iec60909_crosscheck" not in describe_network(net, META)


def test_panel_networks_run_unchanged() -> None:
    """The same entry point on loader networks: radial, registered phases only where the loader has them."""
    from gridsense_sim.networks import make_network

    for key, un in (("kerber_landnetz", 400.0), ("ieee_european_lv_offpeak", 416.0)):
        net = make_network(key)
        d = describe_network(net, {**META, "nominal_voltage_v": un,
                                   "source_setpoint_pu": float(net.ext_grid["vm_pu"].iloc[0])})
        assert d["radial"] and d["n_consumers"] == len(net.load) + len(net.asymmetric_load)
        assert d["base_vmin_pu"] is not None
    assert d["phase_origin"] == "registered" and d["farthest_buses_differ"] in (True, False)
