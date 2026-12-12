"""Curtailment metrics under a per-bus export cap (opt-in, energy criterion only).

This module is additive: it changes no existing function and is not used by
any study runner. It answers one question -- "how much PV energy is lost if
every PV bus may export at most ``cap_i`` kW, and how much PV can be installed
before that loss exceeds a tolerance?" -- and nothing else.

Definitions (units are part of the contract, see :data:`METRICS`)
-----------------------------------------------------------------
* ``curtailed_energy_share`` (dimensionless, 0-1; also reported in %):
  energy not injected under the cap divided by the available PV energy over
  the study period. Energy is the sum over buses and time steps of
  ``power x step duration``. "Available" is what the same PV, at the same
  installed capacity, would inject without the cap.
* ``hours_curtailed`` (hours): number of time steps in which *any* bus is
  curtailed, times the step duration in hours.
* ``hosting_capacity_at_tolerance`` for a tolerance ``t`` (a fraction; the
  usual values are 0 %, 3 % and 5 %): the largest installed capacity whose
  curtailed energy share is ``<= t``. Reported as ``lambda_`` (total PV /
  total nominal load, dimensionless, the unit of every other estimator in this
  package) and in kW (``lambda_ x allocation.total_base_mw x 1000``), together
  with the bisection flags ``bounded`` and ``resolved`` of
  :class:`~.search.BisectionOutcome`.

The step duration is ``24 / series.steps_per_day`` hours.

Export-cap mode (the default)
-----------------------------
Notation: ``a_i`` is the allocation of bus ``i`` in kW at ``lambda_ == 1``
(``allocation.base_mw_per_bus x 1000``), ``p_t`` the PV output per unit of
rating at step ``t`` (``series.pv_mult``, unity power factor), ``c_i`` the
absolute export cap of bus ``i`` in kW and ``dt`` the step in hours. The
injection is::

    inj_i(t, lambda) = min(lambda * a_i * p_t, c_i)

The cap is **absolute**, not a fraction of the installed capacity: a relative
cap would make the share independent of ``lambda`` and the search meaningless.

Monotonicity (why :func:`~.search.bisect_max_feasible` applies)
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
1. Injection is non-decreasing in ``lambda``: ``lambda -> lambda * a_i * p_t``
   is non-decreasing (``a_i, p_t >= 0``) and ``x -> min(x, c_i)`` is
   non-decreasing, so their composition is.
2. The curtailed power at ``(i, t)`` is ``(lambda a_i p_t - c_i)+``. The
   available energy is ``dt * lambda * sum_i a_i * sum_t p_t`` because every
   bus sees the same series. Dividing, the ``lambda`` of the numerator and
   of the denominator combine::

       share(lambda) = sum_i sum_t (a_i p_t - c_i / lambda)+
                       / ( sum_t p_t * sum_i a_i )

   The denominator does not depend on ``lambda``. Each numerator term
   ``(a_i p_t - c_i / lambda)+`` is non-decreasing in ``lambda`` because
   ``c_i / lambda`` decreases and ``x -> x+`` is non-decreasing. Hence the
   share is non-decreasing in ``lambda`` (equivalently, each (bus, step) loses
   the fraction ``(1 - c_i / (lambda a_i p_t))+`` of its available energy,
   which grows with ``lambda``, and its weight in the total does not depend on
   ``lambda``). The set of steps where any bus
   is curtailed, ``{(i, t): lambda a_i p_t > c_i}``, only grows with
   ``lambda``, so ``hours_curtailed`` is non-decreasing too.
3. ``share(0)`` is ``0`` by definition (nothing installed, nothing lost), so
   ``violates(lambda) = share(lambda) > t`` is False at ``0`` for ``t >= 0``.

Hence the contract of :mod:`.search` (``violates`` monotone non-decreasing,
``violates(0)`` False) holds **for the energy criterion**, and the feasible
set is ``[0, lambda*]``. Both monotonicity claims are checked by a property
test over a ``lambda`` grid.

What this does to the package-docstring contract: the capped injection is no
longer *proportional* to ``lambda`` (the package contract for network
violations); it stays *monotone*. That is enough for the energy criterion
above. It does **not** extend to network violations (voltage, thermal)
evaluated on capped injections: the flows depend on where the energy is
clipped, and nobody has re-verified that those violations stay monotone.
This estimator therefore judges the **energy criterion only** and does not
claim the network is feasible at the capacity it reports. No network check is
offered here (limitation); run a power flow with the capped injections from
:func:`capped_injection_kw` if one is needed, and re-verify monotonicity first.

Voltage-limited mode (refused)
------------------------------
``mode="voltage_limited"`` (curtailment applied to keep voltages within
limits, Volt-Watt-like) is accepted as a name and raises
:class:`NotImplementedError`. The package docstring states that
voltage-dependent control breaks the proportionality that the search relies
on, and monotonicity cannot be shown to survive it: the curtailed power of a
bus would be a function of the voltage, which depends on the injections of
*all* buses, on the loads and on the network, through a power flow. The
injection of a bus is then not a function of ``lambda * a_i * p_t`` alone, and
no argument comparable to the one above gives monotonicity of the capped
injection or of the share in ``lambda`` (extra PV elsewhere can both raise
the voltage at bus ``i`` and relieve it through reverse flows). Without that
argument, a bisection could return a number that is not the largest feasible
capacity, so the mode is not implemented. A test pins the refusal.

What the metrics are not: they are not a regulatory metric and are not
equivalent to any rule of any jurisdiction; see ``docs/CURTAILMENT.md``.

No function in this module mutates its arguments.
"""

from __future__ import annotations

import math
import numbers
from dataclasses import dataclass
from typing import Mapping

import numpy as np

from .allocation import PVAllocation
from .search import SEARCH_DEFAULTS, bisect_max_feasible
from .timeseries import TimeSeries

MODE_EXPORT_CAP = "export_cap"
MODE_VOLTAGE_LIMITED = "voltage_limited"
MODES: tuple[str, ...] = (MODE_EXPORT_CAP, MODE_VOLTAGE_LIMITED)

DEFAULT_TOLERANCES: tuple[float, ...] = (0.0, 0.03, 0.05)
"""Curtailment tolerances (fractions of the available energy) reported by default."""

METRICS: dict[str, dict[str, str]] = {
    "curtailed_energy_share": {
        "definition": (
            "Energy not injected under the per-bus export cap divided by the available PV energy "
            "over the study period; energy is the sum over buses and time steps of power x step "
            "duration, and available means what the same PV would inject without the cap, at the "
            "same installed capacity."
        ),
        "unit": "dimensionless fraction in [0, 1] (also reported in percent)",
    },
    "hours_curtailed": {
        "definition": (
            "Number of time steps in which any bus is curtailed, times the step duration in hours."
        ),
        "unit": "hours",
    },
    "hosting_capacity_at_tolerance": {
        "definition": (
            "Largest installed PV capacity whose curtailed energy share is less than or equal to "
            "the tolerance (0, 3 and 5 percent by default); energy criterion only, the network is "
            "not checked. Absent (bounded false) when the tolerance is never exceeded within the "
            "search limits."
        ),
        "unit": "lambda_ (total PV / total nominal load, dimensionless) and kW",
    },
}
"""Machine-readable definitions and units of every metric (the output schema)."""


@dataclass(frozen=True)
class CurtailmentMetrics:
    """Curtailment of one installed capacity ``lambda_``.

    Attributes:
        lambda_: Installed capacity, total PV / total nominal load.
        installed_kw: Total installed PV, kW.
        available_kwh: PV energy without the cap, kWh.
        curtailed_kwh: Energy not injected under the cap, kWh.
        curtailed_energy_share: ``curtailed_kwh / available_kwh`` in [0, 1]
            (``0.0`` when nothing is available).
        hours_curtailed: Steps with any curtailment x step duration, hours.
    """

    lambda_: float
    installed_kw: float
    available_kwh: float
    curtailed_kwh: float
    curtailed_energy_share: float
    hours_curtailed: float


@dataclass(frozen=True)
class CapacityAtTolerance:
    """Largest installed capacity with curtailed share <= ``tolerance``.

    ``lambda_max`` and ``capacity_kw`` are ``None`` when ``bounded`` is False:
    the tolerance was never exceeded within the search limits, so no capacity
    exists to report (review finding N1 in :mod:`.search`).
    """

    tolerance: float
    lambda_max: float | None
    capacity_kw: float | None
    lambda_fail: float | None
    bounded: bool
    resolved: bool
    evaluations: int


@dataclass(frozen=True)
class CurtailmentResult:
    """Output of :func:`find_curtailment_hosting_capacity`.

    Attributes:
        mode: ``"export_cap"``.
        caps_kw: Absolute export cap per PV bus, kW.
        step_hours: Duration of one time step, hours.
        n_steps: Number of time steps of the series.
        total_base_mw: Total PV at ``lambda_ == 1``, MW.
        metrics: Share and hours at ``lambda_report`` (see the finder).
        capacities: One entry per tolerance, in the order requested.
        criterion: Always ``"energy"``: the network is not checked.
    """

    mode: str
    caps_kw: dict[int, float]
    step_hours: float
    n_steps: int
    total_base_mw: float
    metrics: CurtailmentMetrics
    capacities: tuple[CapacityAtTolerance, ...]
    criterion: str = "energy"


def _check_mode(mode: str) -> None:
    if mode == MODE_VOLTAGE_LIMITED:
        raise NotImplementedError(
            "mode='voltage_limited' is not implemented: a voltage-dependent curtailment (Volt-Watt "
            "like) breaks the proportionality documented in the hosting_capacity package docstring, "
            "and monotonicity of the curtailed share in lambda cannot be shown, so the shared "
            "bisection would not be valid. Use mode='export_cap', or add a power-flow based "
            "estimator whose monotonicity is verified first. See the module docstring of "
            "gridsense_sim.hosting_capacity.curtailment."
        )
    if mode != MODE_EXPORT_CAP:
        raise ValueError(f"Unknown curtailment mode {mode!r}; expected one of {MODES}.")


def _positive_finite(value: object, what: str) -> float:
    if isinstance(value, bool) or not isinstance(value, numbers.Real):
        raise ValueError(f"{what} must be a number of kW, got {value!r}.")
    x = float(value)
    if not math.isfinite(x) or x <= 0.0:
        raise ValueError(f"{what} must be finite and > 0 kW, got {value!r}.")
    return x


def validate_caps_kw(allocation: PVAllocation, caps_kw: float | Mapping[int, float]) -> dict[int, float]:
    """Return the cap in kW of every PV bus (``base_mw > 0``) as a new dict.

    ``caps_kw`` is a scalar applied to every PV bus or a mapping bus -> kW.
    A mapping must name only buses of the allocation and must cover every PV
    bus; every value must be finite and > 0.
    """
    allocation.require_non_empty()
    pv_buses = [b for b, mw in allocation.base_mw_per_bus.items() if mw > 0.0]
    if isinstance(caps_kw, Mapping):
        unknown = sorted(int(b) for b in caps_kw if int(b) not in allocation.base_mw_per_bus)
        if unknown:
            raise ValueError(f"Export cap given for bus(es) {unknown} that are not in the PV allocation.")
        missing = sorted(b for b in pv_buses if b not in {int(k) for k in caps_kw})
        if missing:
            raise ValueError(
                f"Export cap missing for PV bus(es) {missing}: give a cap for every PV bus or a scalar.")
        given = {int(b): v for b, v in caps_kw.items()}
        return {b: _positive_finite(given[b], f"Export cap of bus {b}") for b in pv_buses}
    cap = _positive_finite(caps_kw, "Export cap")
    return {b: cap for b in pv_buses}


def step_hours(series: TimeSeries) -> float:
    """Duration of one step of ``series`` in hours (``24 / steps_per_day``)."""
    return 24.0 / series.steps_per_day


def capped_injection_kw(
    allocation: PVAllocation,
    series: TimeSeries,
    caps_kw: float | Mapping[int, float],
    lambda_: float,
) -> dict[int, np.ndarray]:
    """Injection ``min(lambda * a_i * p_t, c_i)`` in kW per PV bus and step."""
    caps = validate_caps_kw(allocation, caps_kw)
    return _capped(allocation, series, caps, lambda_)[1]


def _capped(
    allocation: PVAllocation, series: TimeSeries, caps: dict[int, float], lambda_: float
) -> tuple[dict[int, np.ndarray], dict[int, np.ndarray]]:
    """(available, capped) kW arrays per PV bus; ``caps`` is already validated."""
    if not math.isfinite(lambda_) or lambda_ < 0.0:
        raise ValueError(f"lambda_ must be finite and >= 0, got {lambda_}.")
    available = {b: lambda_ * allocation.base_mw_per_bus[b] * 1000.0 * series.pv_mult for b in caps}
    capped = {b: np.minimum(available[b], caps[b]) for b in caps}
    return available, capped


def _metrics(
    allocation: PVAllocation, series: TimeSeries, caps: dict[int, float], lambda_: float
) -> CurtailmentMetrics:
    available, capped = _capped(allocation, series, caps, lambda_)
    dt = step_hours(series)
    available_kwh = float(sum(a.sum() for a in available.values())) * dt
    curtailed_kwh = float(sum((available[b] - capped[b]).sum() for b in caps)) * dt
    any_curtailed = np.zeros(series.n_steps, dtype=bool)
    for b in caps:
        any_curtailed |= available[b] > capped[b]
    share = curtailed_kwh / available_kwh if available_kwh > 0.0 else 0.0
    return CurtailmentMetrics(
        lambda_=float(lambda_),
        installed_kw=float(lambda_ * allocation.total_base_mw * 1000.0),
        available_kwh=available_kwh,
        curtailed_kwh=curtailed_kwh,
        curtailed_energy_share=share,
        hours_curtailed=float(any_curtailed.sum()) * dt,
    )


def curtailment_metrics(
    allocation: PVAllocation,
    series: TimeSeries,
    caps_kw: float | Mapping[int, float],
    lambda_: float,
    *,
    mode: str = MODE_EXPORT_CAP,
) -> CurtailmentMetrics:
    """Curtailed energy share and hours curtailed at installed capacity ``lambda_``.

    Args:
        allocation: PV basis (MW per bus at ``lambda_ == 1``).
        series: Precomputed series; only ``pv_mult`` and ``steps_per_day`` are used.
        caps_kw: Export cap in kW: a scalar for every PV bus or a mapping bus -> kW.
        lambda_: Installed capacity, total PV / total nominal load (>= 0).
        mode: ``"export_cap"``; ``"voltage_limited"`` raises ``NotImplementedError``.
    """
    _check_mode(mode)
    return _metrics(allocation, series, validate_caps_kw(allocation, caps_kw), lambda_)


def find_curtailment_hosting_capacity(
    allocation: PVAllocation,
    series: TimeSeries,
    caps_kw: float | Mapping[int, float],
    *,
    tolerances: tuple[float, ...] = DEFAULT_TOLERANCES,
    lambda_report: float = 1.0,
    mode: str = MODE_EXPORT_CAP,
    tolerance: float = SEARCH_DEFAULTS.tolerance,
    lambda_start: float = SEARCH_DEFAULTS.lambda_start,
    max_expansions: int = SEARCH_DEFAULTS.max_expansions,
    max_bisections: int = SEARCH_DEFAULTS.max_bisections,
) -> CurtailmentResult:
    """Largest installed capacity at each curtailment tolerance (energy criterion only).

    Args:
        tolerances: Curtailed energy shares as fractions in [0, 1) (0, 0.03, 0.05 by default).
        lambda_report: Capacity at which ``CurtailmentResult.metrics`` is evaluated.
        tolerance, lambda_start, max_expansions, max_bisections: Search controls in
            ``lambda_`` units, defaulting to :data:`~.search.SEARCH_DEFAULTS`.

    The bracket returned by the search has width <= ``tolerance`` (when
    ``resolved``); ``lambda_max`` is a verified-feasible value, so it
    under-estimates the exact threshold by less than ``tolerance``.
    """
    _check_mode(mode)
    caps = validate_caps_kw(allocation, caps_kw)
    if not tolerances:
        raise ValueError("tolerances must not be empty.")
    for t in tolerances:
        if not math.isfinite(t) or not 0.0 <= t < 1.0:
            raise ValueError(f"Curtailment tolerance must be a fraction in [0, 1), got {t!r}.")
    if len(set(tolerances)) != len(tolerances):
        raise ValueError(f"tolerances contain duplicates: {tolerances!r}.")
    report = _metrics(allocation, series, caps, lambda_report)
    capacities = []
    for t in tolerances:
        out = bisect_max_feasible(
            lambda lam, t=t: _metrics(allocation, series, caps, lam).curtailed_energy_share > t,
            tolerance=tolerance, lambda_start=lambda_start,
            max_expansions=max_expansions, max_bisections=max_bisections,
        )
        capacities.append(CapacityAtTolerance(
            tolerance=float(t),
            lambda_max=out.lambda_max if out.bounded else None,
            capacity_kw=out.lambda_max * allocation.total_base_mw * 1000.0 if out.bounded else None,
            lambda_fail=out.lambda_fail,
            bounded=out.bounded,
            resolved=out.resolved,
            evaluations=out.evaluations,
        ))
    return CurtailmentResult(
        mode=mode,
        caps_kw=dict(caps),
        step_hours=step_hours(series),
        n_steps=series.n_steps,
        total_base_mw=allocation.total_base_mw,
        metrics=report,
        capacities=tuple(capacities),
    )


def result_to_dict(result: CurtailmentResult) -> dict:
    """JSON-serialisable dict: the ``metrics`` schema block plus the values.

    ``metrics`` maps each metric name to ``{"definition", "unit"}`` (a copy of
    :data:`METRICS`); ``values`` holds the numbers. A capacity that is not
    bounded has ``null`` for ``lambda_max`` and ``capacity_kw``.
    """
    m = result.metrics
    return {
        "mode": result.mode,
        "criterion": result.criterion,
        "network_feasibility_checked": False,
        "metrics": {name: dict(spec) for name, spec in METRICS.items()},
        "caps_kw": {str(b): c for b, c in sorted(result.caps_kw.items())},
        "step_hours": result.step_hours,
        "n_steps": result.n_steps,
        "total_base_mw": result.total_base_mw,
        "values": {
            "lambda_report": m.lambda_,
            "installed_kw": m.installed_kw,
            "available_kwh": m.available_kwh,
            "curtailed_kwh": m.curtailed_kwh,
            "curtailed_energy_share": m.curtailed_energy_share,
            "curtailed_energy_share_percent": 100.0 * m.curtailed_energy_share,
            "hours_curtailed": m.hours_curtailed,
            "hosting_capacity_at_tolerance": [
                {
                    "tolerance": c.tolerance,
                    "tolerance_percent": 100.0 * c.tolerance,
                    "lambda_max": c.lambda_max,
                    "capacity_kw": c.capacity_kw,
                    "lambda_fail": c.lambda_fail,
                    "bounded": c.bounded,
                    "resolved": c.resolved,
                    "evaluations": c.evaluations,
                }
                for c in result.capacities
            ],
        },
    }
