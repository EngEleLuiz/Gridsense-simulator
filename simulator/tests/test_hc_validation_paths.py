"""Argument validation and edge paths of the hosting-capacity package (fast, deterministic)."""

from __future__ import annotations

import copy

import numpy as np
import pandapower as pp
import pytest
from gridsense_sim.hosting_capacity import (
    NetworkLimits,
    TimeSeries,
    ViolationReport,
    bisect_max_feasible,
    bisect_within,
    check_violations,
    estimate_hosting_capacity_stochastic,
    find_hosting_capacity_deterministic,
    limits_for,
    min_samples_for_ci,
    quantile_with_ci,
    voltage_scope_buses,
)
from gridsense_sim.hosting_capacity import stochastic as sto
from gridsense_sim.hosting_capacity.conditions import apply_load_multipliers, apply_load_scale
from gridsense_sim.hosting_capacity.duration import DurationCriterion
from gridsense_sim.hosting_capacity.quantiles import empirical_quantile
from gridsense_sim.hosting_capacity.study_design import block_average, critical_point


def _ts(load, pv, spd: int = 4) -> TimeSeries:
    return TimeSeries(np.array(load, dtype=float), np.array(pv, dtype=float), spd)


# ----------------------------------------------------------------- limits / criteria
def test_limits_and_criterion_reject_inconsistent_numbers() -> None:
    with pytest.raises(ValueError, match="Voltage band"):
        NetworkLimits(1.05, 0.95)
    with pytest.raises(ValueError, match="Thermal limits"):
        NetworkLimits(0.92, 1.05, max_line_loading_percent=0.0)
    ok = dict(name="c", adequate_lo_pu=0.95, adequate_hi_pu=1.05, critical_lo_pu=0.9, critical_hi_pu=1.1,
              upper_precarious_max=0.03, upper_critical_max=0.005, lower_precarious_max=0.03,
              lower_critical_max=0.005)
    DurationCriterion(**ok)
    with pytest.raises(ValueError, match="bands must satisfy"):
        DurationCriterion(**{**ok, "critical_lo_pu": 0.97})
    with pytest.raises(ValueError, match="allowed fractions"):
        DurationCriterion(**{**ok, "upper_critical_max": 1.0})
    with pytest.raises(ValueError, match="reading_minutes and window_days"):
        DurationCriterion(**{**ok, "window_days": 0})


# ----------------------------------------------------------------- load helpers
def test_load_scaling_helpers_validate_their_input(cigre) -> None:
    net = copy.deepcopy(cigre)
    with pytest.raises(ValueError, match="load_scale must be > 0"):
        apply_load_scale(net, 0.0)
    with pytest.raises(ValueError, match="one value per load"):
        apply_load_multipliers(net, [1.0])
    with pytest.raises(ValueError, match=">= 0"):
        apply_load_multipliers(net, -np.ones(len(net.load)))
    before = net.load["p_mw"].sum()
    apply_load_multipliers(net, 0.5 * np.ones(len(net.load)))
    assert net.load["p_mw"].sum() == pytest.approx(0.5 * before)


def test_deterministic_rejects_out_of_range_pv_scale(cigre) -> None:
    with pytest.raises(ValueError, match="pv_scale"):
        find_hosting_capacity_deterministic(cigre, "cigre_lv", pv_scale=2.0)


# ----------------------------------------------------------------- search
def test_search_argument_checks() -> None:
    with pytest.raises(ValueError, match="tolerance"):
        bisect_max_feasible(lambda lam: lam > 1, tolerance=0.0)
    with pytest.raises(ValueError, match="lambda_start"):
        bisect_max_feasible(lambda lam: lam > 1, lambda_start=0.0)
    with pytest.raises(ValueError, match="tolerance"):
        bisect_within(lambda lam: lam > 1, 0.0, 2.0, tolerance=-1.0)
    with pytest.raises(ValueError, match="Invalid bracket"):
        bisect_within(lambda lam: lam > 1, 2.0, 1.0)


# ----------------------------------------------------------------- quantiles
def test_quantile_helpers_reject_bad_arguments_and_report_missing_bounds() -> None:
    with pytest.raises(ValueError, match="No samples"):
        empirical_quantile([], 0.5)
    with pytest.raises(ValueError, match="q must be in"):
        empirical_quantile([1.0, 2.0], 1.0)
    with pytest.raises(ValueError, match="q must be in"):
        min_samples_for_ci(0.0)
    with pytest.raises(ValueError, match="confidence"):
        min_samples_for_ci(0.1, confidence=1.0)
    with pytest.raises(ValueError, match="confidence"):
        quantile_with_ci([1.0, 2.0, 3.0], 0.5, confidence=0.0)
    few = quantile_with_ci([1.0, 2.0, 3.0], 0.1)  # n far below min_samples_for_ci(0.1)
    assert few.low is None and few.achieved_coverage is None
    assert quantile_with_ci(list(range(100)), 0.5).low is not None


# ----------------------------------------------------------------- scope
def test_voltage_scope_excludes_generators_and_rejects_an_empty_scope(cigre) -> None:
    net = copy.deepcopy(cigre)
    lim = limits_for("cigre_lv")
    base = voltage_scope_buses(net, lim)
    pp.create_gen(net, bus=base[0], p_mw=0.001, vm_pu=1.0)
    assert base[0] not in voltage_scope_buses(net, lim)
    with pytest.raises(ValueError, match="Voltage scope is empty"):
        voltage_scope_buses(net, NetworkLimits(0.92, 1.05, voltage_levels_kv=(123.0,)))


# ----------------------------------------------------------------- series / study design
def test_timeseries_and_critical_point_validation() -> None:
    with pytest.raises(ValueError, match="equal-length"):
        _ts([1.0, 1.0], [0.0])
    with pytest.raises(ValueError, match="strictly positive"):
        _ts([1.0, 0.0], [0.0, 0.0])
    with pytest.raises(ValueError, match="pv_mult must lie"):
        _ts([1.0, 1.0], [0.0, 1.5])
    with pytest.raises(ValueError, match="steps_per_day"):
        _ts([1.0, 1.0], [0.0, 0.5], spd=0)
    ts = _ts([1.0, 0.5, 0.8, 1.0], [0.0, 0.9, 1.0, 0.2])
    assert critical_point(ts, "max_pv_to_load").step == 1
    with pytest.raises(ValueError, match="rule must be"):
        critical_point(ts, "nope")
    with pytest.raises(ValueError, match="pv_fraction"):
        critical_point(ts, pv_fraction=0.0)
    with pytest.raises(ValueError, match="no PV output"):
        critical_point(_ts([1.0, 1.0], [0.0, 0.0]))
    with pytest.raises(ValueError, match="multiple of the series step"):
        block_average(ts, 7)
    with pytest.raises(ValueError, match="shorter than one block"):
        block_average(_ts([1.0, 1.0, 1.0], [0.0, 0.5, 0.5]), 1440)


# ----------------------------------------------------------------- violations
def test_violation_report_without_limits_cannot_rank() -> None:
    report = ViolationReport(converged=True, has_violation=True, voltage_violations={1: 1.2})
    with pytest.raises(RuntimeError, match="without limits"):
        report.ranked_violations()


def test_check_violations_on_a_net_without_branches_and_on_divergence() -> None:
    net = pp.create_empty_network()
    b0, b1 = pp.create_bus(net, 0.4), pp.create_bus(net, 0.4)
    pp.create_ext_grid(net, b0)
    pp.create_line_from_parameters(net, b0, b1, 0.1, 0.1, 0.1, 100.0, 1.0)
    pp.create_load(net, b1, p_mw=0.001)
    lim = NetworkLimits(0.92, 1.05)
    ok = check_violations(copy.deepcopy(net), lim)  # no transformer: res_trafo is empty
    assert ok.converged and not ok.has_violation and ok.reverse_power_flow == {}
    net.load["p_mw"] = 1e6
    net.load["q_mvar"] = 1e6
    bad = check_violations(net, lim)
    assert not bad.converged and bad.binding_constraint() == "power_flow_non_convergence"


# ----------------------------------------------------------------- stochastic
def test_stochastic_rejects_bad_arguments_and_legacy_helpers_still_work(cigre) -> None:
    with pytest.raises(ValueError, match="n_scenarios"):
        estimate_hosting_capacity_stochastic(cigre, "cigre_lv", n_scenarios=0)
    with pytest.raises(ValueError, match="pv_scale"):
        estimate_hosting_capacity_stochastic(cigre, "cigre_lv", n_scenarios=2, pv_scale=0.0)
    empty = sto.StochasticHCResult("x")
    assert empty.violation_rate == 0.0 and empty.hosting_capacity_mw(0.5) == 0.0
    trials = [sto.MonteCarloTrial({1: 0.01 * k}, k == 4, None) for k in range(1, 5)]
    res = sto.StochasticHCResult("x", trials)
    assert res.violation_rate == 0.25 and res.hosting_capacity_mw(1.0) == pytest.approx(0.03)
    with pytest.warns(DeprecationWarning):
        legacy = sto.run_monte_carlo(cigre, "cigre_lv", n_trials=2, seed=1)
    assert len(legacy.trials) == 2


# ----------------------------------------------------------------- more edge paths
def test_scope_of_a_net_without_ext_grid_excludes_in_service_generators_only() -> None:
    net = pp.create_empty_network()
    b = [pp.create_bus(net, 0.4) for _ in range(3)]
    pp.create_gen(net, b[0], p_mw=0.0, vm_pu=1.0, slack=True)
    pp.create_gen(net, b[1], p_mw=0.0, vm_pu=1.0, in_service=False)
    assert voltage_scope_buses(net, NetworkLimits(0.92, 1.05)) == (1, 2)


def test_stochastic_accepts_series_multipliers_and_a_reduced_pv_scale(cigre) -> None:
    est = estimate_hosting_capacity_stochastic(
        cigre, "cigre_lv", n_scenarios=1, seed=3, load_multipliers=np.ones(len(cigre.load)),
        pv_scale=0.5, tolerance=0.2)
    assert len(est.scenarios) == 1


def test_unbalanced_entry_points_validate_their_arguments(cigre) -> None:
    from gridsense_sim.hosting_capacity.unbalanced import (
        estimate_hosting_capacity_unbalanced_stochastic,
        find_hosting_capacity_unbalanced,
    )
    from gridsense_sim.networks import make_network

    off = make_network("ieee_european_lv_offpeak")
    with pytest.raises(ValueError, match="phase_model must be one of"):
        find_hosting_capacity_unbalanced(off, "ieee_european_lv_offpeak", phase_model="wye")
    with pytest.raises(ValueError, match="asymmetric_load customers"):
        find_hosting_capacity_unbalanced(cigre, "cigre_lv")
    with pytest.raises(ValueError, match="load_scale must be >= 0"):
        find_hosting_capacity_unbalanced(off, "ieee_european_lv_offpeak", load_scale=-1.0)
    with pytest.raises(ValueError, match="adoption_fraction"):
        estimate_hosting_capacity_unbalanced_stochastic(
            off, "ieee_european_lv_offpeak", adoption_fraction=(0.9, 0.3))
