"""Curtailment metrics (item A13): hand-computed example, properties and refusals.

HAND-COMPUTED EXAMPLE (two PV buses, four steps)
------------------------------------------------
Allocation at lambda = 1 (MW -> kW): bus 10 has a1 = 0.004 MW = 4 kW and bus 20
has a2 = 0.006 MW = 6 kW, so the total is 10 kW (total_base_mw = 0.010).
PV per unit of rating p = [0.0, 0.5, 1.0, 0.5]; sum(p) = 2.0.
steps_per_day = 48, so dt = 24 / 48 = 0.5 h. Four steps = 2 h.
Absolute export caps: c1 = 2.5 kW (bus 10), c2 = 12 kW (bus 20).

Available energy at lambda (every bus, every step, no cap):
    kW-steps = lambda * (a1 + a2) * sum(p) = lambda * 10 * 2 = 20 * lambda
    kWh      = 20 * lambda * dt = 10 * lambda

Curtailed power at (bus, step) is (lambda * a_i * p_t - c_i)+ . Bus 20 binds
only when 6 * lambda * 1.0 > 12, i.e. lambda > 2. Bus 10 binds at the peak step
(p = 1) when 4 * lambda > 2.5, i.e. lambda > 0.625, and at the two p = 0.5
steps when 2 * lambda > 2.5, i.e. lambda > 1.25.

(A) lambda = 1:
    bus 10 injection a1*lambda*p = [0, 2, 4, 2]; cap 2.5 -> [0, 2, 2.5, 2]
        curtailed kW per step = [0, 0, 1.5, 0]
    bus 20 injection = [0, 3, 6, 3]; cap 12 never binds.
    curtailed = 1.5 kW-steps * 0.5 h = 0.75 kWh
    available = 10 kWh
    share = 0.75 / 10 = 0.075 (7.5 %)
    hours curtailed: only step 2 -> 1 step * 0.5 h = 0.5 h
    installed = 1 * 10 kW = 10 kW

(B) lambda = 3:
    bus 10: a1*lambda*p = 12 * p = [0, 6, 12, 6] -> curtailed above 2.5:
        [0, 3.5, 9.5, 3.5] = 16.5 kW-steps
    bus 20: 18 * p = [0, 9, 18, 9] -> curtailed above 12: [0, 0, 6, 0] = 6 kW-steps
    curtailed = 22.5 kW-steps * 0.5 h = 11.25 kWh
    available = 10 * 3 = 30 kWh
    share = 11.25 / 30 = 0.375
    hours curtailed: steps 1, 2, 3 (step 0 has no PV) -> 3 * 0.5 = 1.5 h
    installed = 30 kW

Closed form for lambda in (0.625, 1.25] (only bus 10 at the peak step binds):
    share(lambda) = (4 * lambda - 2.5) / 20 / lambda = (4 - 2.5 / lambda) / 20
    (check at lambda = 1: (4 - 2.5) / 20 = 0.075, as in (A))
    share = 0.03 -> 4 - 2.5/lambda = 0.6 -> lambda = 2.5 / 3.4 = 25/34 = 0.7352941...
    share = 0.05 -> 4 - 2.5/lambda = 1.0 -> lambda = 2.5 / 3   = 5/6  = 0.8333333...
    share = 0.00 -> threshold where the cap starts to bind: lambda = 2.5 / 4 = 0.625
    All three lie inside (0.625, 1.25], so the closed form applies.
    In kW: 0.625 * 10 = 6.25 kW; 25/34 * 10 = 7.3529... kW; 5/6 * 10 = 8.3333... kW.

Comparison policy: exact values (A) and (B) are asserted to relative 1e-12 (sums of
floats); the capacities come from a bisection, so they are asserted within the
search tolerance used (1e-9 for the tight check, the package default 0.01 for the
default-controls check) and the bracket lambda_max <= exact < lambda_fail is
asserted for the tolerances above 0 percent.
"""

from __future__ import annotations

import json
import math

import numpy as np
import pytest

import gridsense_sim.hosting_capacity as hc
from gridsense_sim.hosting_capacity import (
    PVAllocation,
    TimeSeries,
    capped_injection_kw,
    curtailment_metrics,
    find_curtailment_hosting_capacity,
)
from gridsense_sim.hosting_capacity import curtailment as cur

ALLOC = PVAllocation(base_mw_per_bus={10: 0.004, 20: 0.006})
SERIES = TimeSeries(load_mult=np.ones(4), pv_mult=np.array([0.0, 0.5, 1.0, 0.5]), steps_per_day=48)
CAPS = {10: 2.5, 20: 12.0}

EXACT = {0.0: 0.625, 0.03: 25.0 / 34.0, 0.05: 5.0 / 6.0}
TIGHT = 1e-9


def test_hand_example_lambda_1() -> None:
    m = curtailment_metrics(ALLOC, SERIES, CAPS, 1.0)
    assert m.available_kwh == pytest.approx(10.0, rel=1e-12)
    assert m.curtailed_kwh == pytest.approx(0.75, rel=1e-12)
    assert m.curtailed_energy_share == pytest.approx(0.075, rel=1e-12)
    assert m.hours_curtailed == pytest.approx(0.5, rel=1e-12)
    assert m.installed_kw == pytest.approx(10.0, rel=1e-12)


def test_hand_example_lambda_3_both_buses_bind() -> None:
    m = curtailment_metrics(ALLOC, SERIES, CAPS, 3.0)
    assert m.available_kwh == pytest.approx(30.0, rel=1e-12)
    assert m.curtailed_kwh == pytest.approx(11.25, rel=1e-12)
    assert m.curtailed_energy_share == pytest.approx(0.375, rel=1e-12)
    assert m.hours_curtailed == pytest.approx(1.5, rel=1e-12)
    assert m.installed_kw == pytest.approx(30.0, rel=1e-12)


def test_scalar_cap_equals_mapping_with_that_cap() -> None:
    assert curtailment_metrics(ALLOC, SERIES, 4.0, 2.0) == curtailment_metrics(ALLOC, SERIES, {10: 4.0, 20: 4.0}, 2.0)


def test_capped_injection_hand_values() -> None:
    inj = capped_injection_kw(ALLOC, SERIES, CAPS, 3.0)
    # lambda = 3: bus 10 wants [0, 6, 12, 6] -> capped at 2.5; bus 20 wants [0, 9, 18, 9] -> capped at 12
    np.testing.assert_allclose(inj[10], [0.0, 2.5, 2.5, 2.5])
    np.testing.assert_allclose(inj[20], [0.0, 9.0, 12.0, 9.0])


@pytest.mark.parametrize("search_tol", [TIGHT, 0.01])
def test_capacities_match_closed_form(search_tol: float) -> None:
    res = find_curtailment_hosting_capacity(ALLOC, SERIES, CAPS, tolerance=search_tol)
    assert [c.tolerance for c in res.capacities] == [0.0, 0.03, 0.05]
    for c in res.capacities:
        exact = EXACT[c.tolerance]
        assert c.bounded and c.resolved
        assert c.lambda_max == pytest.approx(exact, abs=search_tol)
        assert c.lambda_max <= exact + 1e-12
        assert c.lambda_fail is not None and c.lambda_fail >= exact
        assert c.lambda_fail - c.lambda_max <= search_tol
        # kW = lambda * total nominal PV basis (10 kW)
        assert c.capacity_kw == pytest.approx(10.0 * c.lambda_max, rel=1e-12)
    assert res.capacities[1].lambda_max < res.capacities[2].lambda_max  # larger tolerance, larger capacity


def test_result_metadata() -> None:
    res = find_curtailment_hosting_capacity(ALLOC, SERIES, CAPS, lambda_report=3.0)
    assert res.mode == "export_cap" and res.criterion == "energy"
    assert res.step_hours == 0.5 and res.n_steps == 4
    assert res.caps_kw == CAPS and res.total_base_mw == pytest.approx(0.010)
    assert res.metrics.curtailed_energy_share == pytest.approx(0.375, rel=1e-12)


def _random_case(seed: int) -> tuple[PVAllocation, TimeSeries, dict[int, float]]:
    rng = np.random.default_rng(seed)
    alloc = PVAllocation(base_mw_per_bus={b: float(rng.uniform(0.002, 0.02)) for b in (1, 2, 3)})
    series = TimeSeries(load_mult=np.ones(96), pv_mult=rng.uniform(0.0, 1.0, 96), steps_per_day=96)
    return alloc, series, {b: float(rng.uniform(1.0, 8.0)) for b in (1, 2, 3)}


@pytest.mark.parametrize("seed", [0, 1, 2])
def test_share_hours_and_injection_are_non_decreasing_in_lambda(seed: int) -> None:
    alloc, series, caps = _random_case(seed)
    grid = np.linspace(0.0, 30.0, 301)
    ms = [curtailment_metrics(alloc, series, caps, float(lam)) for lam in grid]
    shares = np.array([m.curtailed_energy_share for m in ms])
    hours = np.array([m.hours_curtailed for m in ms])
    assert shares[0] == 0.0 and np.all(shares >= 0.0) and np.all(shares <= 1.0)
    assert np.all(np.diff(shares) >= -1e-12)
    assert np.all(np.diff(hours) >= 0.0)
    assert shares[-1] > shares[len(grid) // 10] > 0.0  # the property is not vacuous
    prev = capped_injection_kw(alloc, series, caps, 0.0)
    for lam in grid[1:]:
        cur_inj = capped_injection_kw(alloc, series, caps, float(lam))
        assert all(np.all(cur_inj[b] >= prev[b] - 1e-12) for b in caps)
        prev = cur_inj


def test_cap_never_binding_gives_zero_share_and_hours() -> None:
    m = curtailment_metrics(ALLOC, SERIES, 1e9, 50.0)
    assert m.curtailed_energy_share == 0.0 and m.hours_curtailed == 0.0 and m.curtailed_kwh == 0.0
    assert m.available_kwh == pytest.approx(500.0, rel=1e-12)  # 10 kWh * 50


def test_zero_lambda_is_zero_curtailment() -> None:
    m = curtailment_metrics(ALLOC, SERIES, CAPS, 0.0)
    assert (m.available_kwh, m.curtailed_energy_share, m.hours_curtailed) == (0.0, 0.0, 0.0)


@pytest.mark.parametrize("bad", [0.0, -1.0, math.nan, math.inf, -math.inf, True, "5", None])
def test_scalar_cap_validation(bad: object) -> None:
    with pytest.raises(ValueError, match="Export cap"):
        curtailment_metrics(ALLOC, SERIES, bad, 1.0)  # type: ignore[arg-type]


@pytest.mark.parametrize("bad", [0.0, -3.0, math.nan, math.inf])
def test_mapping_cap_value_validation(bad: float) -> None:
    with pytest.raises(ValueError, match="bus 20"):
        curtailment_metrics(ALLOC, SERIES, {10: 2.5, 20: bad}, 1.0)


def test_mapping_cap_unknown_and_missing_buses() -> None:
    with pytest.raises(ValueError, match=r"not in the PV allocation"):
        curtailment_metrics(ALLOC, SERIES, {10: 2.5, 20: 12.0, 99: 1.0}, 1.0)
    with pytest.raises(ValueError, match=r"missing for PV bus"):
        curtailment_metrics(ALLOC, SERIES, {10: 2.5}, 1.0)


def test_negative_lambda_and_bad_tolerances_rejected() -> None:
    with pytest.raises(ValueError, match="lambda_"):
        curtailment_metrics(ALLOC, SERIES, CAPS, -0.1)
    for bad in [(), (-0.01,), (1.0,), (math.nan,), (0.03, 0.03)]:
        with pytest.raises(ValueError):
            find_curtailment_hosting_capacity(ALLOC, SERIES, CAPS, tolerances=bad)


def test_empty_allocation_rejected() -> None:
    with pytest.raises(ValueError, match="no bus with positive PV basis"):
        curtailment_metrics(PVAllocation(), SERIES, 5.0, 1.0)


def test_unbounded_reports_no_capacity() -> None:
    """Cap so large it never binds: no tolerance is exceeded -> bounded False, no capacity (N1)."""
    res = find_curtailment_hosting_capacity(ALLOC, SERIES, 1e12, max_expansions=6)
    assert len(res.capacities) == 3
    for c in res.capacities:
        assert c.bounded is False and c.resolved is False
        assert c.lambda_max is None and c.capacity_kw is None and c.lambda_fail is None
    d = cur.result_to_dict(res)
    for entry in d["values"]["hosting_capacity_at_tolerance"]:
        assert entry["lambda_max"] is None and entry["capacity_kw"] is None and entry["bounded"] is False


def test_voltage_limited_mode_is_refused_with_reason() -> None:
    """Decision pinned: the mode name is known but not implemented (monotonicity cannot be shown)."""
    assert "voltage_limited" in cur.MODES
    for call in (
        lambda: curtailment_metrics(ALLOC, SERIES, CAPS, 1.0, mode="voltage_limited"),
        lambda: find_curtailment_hosting_capacity(ALLOC, SERIES, CAPS, mode="voltage_limited"),
    ):
        with pytest.raises(NotImplementedError, match="proportionality") as exc:
            call()
        assert "monotonicity" in str(exc.value)


def test_unknown_mode_is_a_value_error() -> None:
    with pytest.raises(ValueError, match="Unknown curtailment mode"):
        curtailment_metrics(ALLOC, SERIES, CAPS, 1.0, mode="relative_cap")


def test_every_metric_has_definition_and_unit_in_table_and_dict() -> None:
    assert set(cur.METRICS) == {"curtailed_energy_share", "hours_curtailed", "hosting_capacity_at_tolerance"}
    d = cur.result_to_dict(find_curtailment_hosting_capacity(ALLOC, SERIES, CAPS))
    for name in cur.METRICS:
        assert cur.METRICS[name]["definition"] and cur.METRICS[name]["unit"]
        assert d["metrics"][name] == cur.METRICS[name]
    assert d["metrics"]["hours_curtailed"]["unit"] == "hours"
    assert "lambda_" in d["metrics"]["hosting_capacity_at_tolerance"]["unit"]
    assert "kW" in d["metrics"]["hosting_capacity_at_tolerance"]["unit"]
    assert "dimensionless" in d["metrics"]["curtailed_energy_share"]["unit"]
    assert d["criterion"] == "energy" and d["network_feasibility_checked"] is False
    d["metrics"]["hours_curtailed"]["unit"] = "x"  # the output is a copy, not the table
    assert cur.METRICS["hours_curtailed"]["unit"] == "hours"
    v = d["values"]
    assert v["curtailed_energy_share_percent"] == pytest.approx(100.0 * v["curtailed_energy_share"])
    assert [e["tolerance_percent"] for e in v["hosting_capacity_at_tolerance"]] == [0.0, 3.0, 5.0]


def test_result_dict_is_deterministic_and_json_serialisable() -> None:
    a = cur.result_to_dict(find_curtailment_hosting_capacity(ALLOC, SERIES, CAPS))
    b = cur.result_to_dict(find_curtailment_hosting_capacity(ALLOC, SERIES, CAPS))
    assert a == b
    assert json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


def test_inputs_are_not_mutated() -> None:
    caps = dict(CAPS)
    pv = SERIES.pv_mult.copy()
    base = dict(ALLOC.base_mw_per_bus)
    find_curtailment_hosting_capacity(ALLOC, SERIES, caps)
    assert caps == CAPS and base == ALLOC.base_mw_per_bus
    np.testing.assert_array_equal(SERIES.pv_mult, pv)


# Names and parameters of the public API before this change (A13 is additive only).
_API_BEFORE = frozenset("""
AdoptionModel BaselineInfeasibleError BisectionOutcome CriterionKind DEFAULT_CRITICAL_LOAD_SCALE
DeterministicHCResult FRAMEWORKS HostingCapacityError NETWORK_LIMITS NetworkLimits NoDaylightError
PVAllocation QstsHCResult QuantileEstimate SEARCH_DEFAULTS ScenarioResult SearchDefaults
StochasticHCEstimate StochasticHCResult StudyConditions TimeSeries ViolationReport VoltageFramework
apply_allocation assess_violations bisect_max_feasible bisect_within build_synthetic_series
check_violations estimate_hosting_capacity_stochastic find_hosting_capacity_deterministic
find_hosting_capacity_qsts limits_for min_samples_for_ci proportional_to_load quantile_with_ci
run_monte_carlo run_power_flow voltage_scope_buses
""".split())


def test_public_api_only_gains_names() -> None:
    assert _API_BEFORE <= set(hc.__all__)
    assert set(hc.__all__) - _API_BEFORE == {
        "CapacityAtTolerance", "CurtailmentMetrics", "CurtailmentResult", "capped_injection_kw",
        "curtailment_metrics", "find_curtailment_hosting_capacity",
    }
    assert len(hc.__all__) == len(set(hc.__all__))
    for name in hc.__all__:
        assert hasattr(hc, name)


def test_existing_search_defaults_and_bisection_unchanged() -> None:
    assert (hc.SEARCH_DEFAULTS.tolerance, hc.SEARCH_DEFAULTS.lambda_start,
            hc.SEARCH_DEFAULTS.max_expansions, hc.SEARCH_DEFAULTS.max_bisections) == (0.01, 1.0, 20, 60)
    out = hc.bisect_max_feasible(lambda x: x > 1.3, tolerance=0.01)
    assert out.lambda_max <= 1.3 < out.lambda_fail
