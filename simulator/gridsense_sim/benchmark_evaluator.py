"""The one evaluator of the benchmark (protocol v7 draft): same code for every network, whatever its origin.

``evaluate_network(net, config)`` receives **only** a pandapower network and a :class:`CriterionConfig`. Nothing in this
module knows where a network came from: it does not import a loader, does not read a network name, a key or an origin
tag, and no branch depends on one. ``tests/test_benchmark_evaluator.py`` enforces this (imports, parameters, identifiers
and strings in every condition, and identical results for the same network under different names).

What it computes
----------------
* **Result header** (every result, whatever the criterion): ``control_mode`` ("unity_power_factor" unless the configuration
  sets another power factor), ``pv_power_factor`` and ``source_setpoint_pu`` (the external grid ``vm_pu`` of the network).
* ``kind == "deterministic"``: the deterministic hosting capacity ``lambda_max`` (PV as a fraction of the nominal load at the
  critical point, allocation proportional to load) with the band ``[v_min_pu, v_max_pu]`` applied in per unit on the
  declared base of each bus (``vm_pu``), to the buses at the nominal voltage of the transformer low-voltage busbar, the
  source and generator buses excluded. Same search as :mod:`gridsense_sim.hosting_capacity.deterministic`
  (bisection, same tolerance); a baseline that already violates is reported as ``baseline_infeasible``, not hidden.
* ``kind == "weekly"``: the duration criterion of :mod:`gridsense_sim.hosting_capacity.duration` named in the configuration
  (``en50160_weekly`` for sensitivity S2), computed only when ``config.series`` covers at least 7 days; the series
  resolution is whatever the series declares and the existing flag ``resolution_matches_criterion`` is reported next to
  the result. S2 inherits ``to_verify`` from that criterion.

The module is a thin composition of the existing hosting-capacity primitives; it adds no new physics.
"""

from __future__ import annotations

import copy
import math
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any

import pandapower as pp

from .hosting_capacity.allocation import apply_allocation, proportional_to_load, reactive_per_active
from .hosting_capacity.baseline import require_feasible_baseline
from .hosting_capacity.conditions import DEFAULT_CRITICAL_LOAD_SCALE, apply_load_scale
from .hosting_capacity.duration import get_criterion
from .hosting_capacity.errors import BaselineInfeasibleError
from .hosting_capacity.limits import NETWORK_DEFAULT_FRAMEWORK, NETWORK_VOLTAGE_LEVELS_KV, NetworkLimits
from .hosting_capacity.qsts_duration import find_hosting_capacity_duration
from .hosting_capacity.scope import voltage_scope_buses
from .hosting_capacity.search import SEARCH_DEFAULTS, bisect_max_feasible
from .hosting_capacity.timeseries import TimeSeries
from .hosting_capacity.violations import check_violations

EVALUATOR_VERSION = "v7-draft-1"
MIN_SERIES_DAYS = 7
_NEUTRAL_KEY = "benchmark_network"


@dataclass(frozen=True)
class CriterionConfig:
    """One criterion of the benchmark. ``name`` is a label for the report, never used to decide anything."""

    name: str
    kind: str = "deterministic"                 # "deterministic" or "weekly"
    v_min_pu: float = 0.95
    v_max_pu: float = 1.05
    duration_criterion: str | None = None       # key of DURATION_CRITERIA, for kind == "weekly"
    series: TimeSeries | None = None            # for kind == "weekly"
    load_scale: float = DEFAULT_CRITICAL_LOAD_SCALE
    pv_power_factor: float = 1.0
    tolerance: float = SEARCH_DEFAULTS.tolerance
    max_line_loading_percent: float = 100.0
    max_trafo_loading_percent: float = 100.0

    def __post_init__(self) -> None:
        if self.kind not in ("deterministic", "weekly"):
            raise ValueError("kind must be 'deterministic' or 'weekly'.")
        if self.kind == "weekly" and not self.duration_criterion:
            raise ValueError("a weekly criterion needs duration_criterion.")


MAIN = CriterionConfig(name="main_0.95_1.05")
S1 = CriterionConfig(name="S1_upper_1.10", v_max_pu=1.10)
S2 = CriterionConfig(name="S2_en50160_weekly", kind="weekly", duration_criterion="en50160_weekly")


def _lv_nominal_kv(net: pp.pandapowerNet) -> float:
    """Declared per-unit base of the checked buses: the nominal voltage of the transformer low-voltage busbar."""
    return float(net.bus.at[int(net.trafo["lv_bus"].iloc[0]), "vn_kv"])


def _header(net: pp.pandapowerNet, config: CriterionConfig) -> dict[str, Any]:
    pf = config.pv_power_factor
    return {"control_mode": "unity_power_factor" if pf == 1.0 else f"fixed_power_factor_{pf:g}",
            "pv_power_factor": pf, "source_setpoint_pu": float(net.ext_grid["vm_pu"].iloc[0]),
            "criterion": config.name, "evaluator_version": EVALUATOR_VERSION}


@contextmanager
def _neutral_registration(lv_kv: float):
    """Make the duration estimator look up this network's scope under a neutral key (restored on exit)."""
    NETWORK_DEFAULT_FRAMEWORK[_NEUTRAL_KEY] = "en50160_envelope"
    NETWORK_VOLTAGE_LEVELS_KV[_NEUTRAL_KEY] = (lv_kv,)
    try:
        yield _NEUTRAL_KEY
    finally:
        NETWORK_DEFAULT_FRAMEWORK.pop(_NEUTRAL_KEY, None)
        NETWORK_VOLTAGE_LEVELS_KV.pop(_NEUTRAL_KEY, None)


def _deterministic(net: pp.pandapowerNet, config: CriterionConfig) -> dict[str, Any]:
    limits = NetworkLimits(
        v_min_pu=config.v_min_pu, v_max_pu=config.v_max_pu,
        max_line_loading_percent=config.max_line_loading_percent,
        max_trafo_loading_percent=config.max_trafo_loading_percent,
        framework=config.name, voltage_levels_kv=(_lv_nominal_kv(net),))
    work = copy.deepcopy(net)
    q_per_p = reactive_per_active(config.pv_power_factor)
    allocation = proportional_to_load(work)
    allocation.require_non_empty()
    apply_load_scale(work, config.load_scale)
    scope = voltage_scope_buses(work, limits)
    out: dict[str, Any] = {"n_voltage_buses": len(scope), "v_min_pu": limits.v_min_pu, "v_max_pu": limits.v_max_pu,
                           "load_scale": config.load_scale}
    apply_allocation(work, allocation, 0.0, q_per_p)
    try:
        require_feasible_baseline(work, limits, scope, context="(benchmark evaluator)")
    except BaselineInfeasibleError as exc:
        return {**out, "status": "baseline_infeasible", "detail": str(exc)}

    def violates(lam: float) -> bool:
        apply_allocation(work, allocation, lam, q_per_p)
        return check_violations(work, limits, scope).has_violation

    outcome = bisect_max_feasible(violates, tolerance=config.tolerance)
    binding = None
    if outcome.bounded and outcome.lambda_fail is not None:
        apply_allocation(work, allocation, outcome.lambda_fail, q_per_p)
        binding = check_violations(work, limits, scope).binding_constraint()
    return {**out, "status": "ok", "lambda_max": outcome.lambda_max, "lambda_fail": outcome.lambda_fail,
            "bounded": outcome.bounded, "resolved": outcome.resolved, "binding_constraint": binding,
            "total_pv_mw": round(sum(allocation.mw_at(outcome.lambda_max).values()), 6)}


def _weekly(net: pp.pandapowerNet, config: CriterionConfig) -> dict[str, Any]:
    criterion = get_criterion(config.duration_criterion)
    base = {"duration_criterion": criterion.name, "to_verify": criterion.to_verify,
            "verification": criterion.verification, "min_series_days": MIN_SERIES_DAYS}
    series = config.series
    if series is None:
        return {**base, "status": "not_computed", "detail": "no series declared for this network"}
    days = series.n_steps / series.steps_per_day
    if days < MIN_SERIES_DAYS:
        return {**base, "status": "not_computed", "series_days": days,
                "detail": f"series of {days:g} days is shorter than {MIN_SERIES_DAYS} days"}
    with _neutral_registration(_lv_nominal_kv(net)) as key:
        try:
            res = find_hosting_capacity_duration(net, key, series, criterion, tolerance=config.tolerance,
                                                 pv_power_factor=config.pv_power_factor)
        except BaselineInfeasibleError as exc:
            return {**base, "status": "baseline_infeasible", "series_days": days, "detail": str(exc)}
    return {**base, "status": "ok", "series_days": days, "lambda_max": res.lambda_max, "lambda_fail": res.lambda_fail,
            "bounded": res.bounded, "resolved": res.resolved, "binding_constraint": res.binding_constraint,
            "resolution_minutes": res.resolution_minutes,
            "resolution_matches_criterion": res.resolution_matches_criterion,
            "baseline_lower_compliant": res.baseline_lower_compliant}


def evaluate_network(net: pp.pandapowerNet, config: CriterionConfig) -> dict[str, Any]:
    """Evaluate one network under one criterion. The only inputs are the network and the configuration."""
    if len(net.trafo) != 1:
        raise ValueError("the benchmark evaluates single-transformer networks.")
    out = _header(net, config)
    out.update(_deterministic(net, config) if config.kind == "deterministic" else _weekly(net, config))
    return {k: (None if isinstance(v, float) and not math.isfinite(v) else v) for k, v in out.items()}


__all__ = ["EVALUATOR_VERSION", "MAIN", "MIN_SERIES_DAYS", "S1", "S2", "CriterionConfig", "evaluate_network"]
