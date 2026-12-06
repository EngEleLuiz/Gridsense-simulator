"""Deterministic hosting capacity: one coordinated penetration factor.

Searches the largest ``lambda_`` such that PV = ``allocation.mw_at(lambda_)``
on every bus at once, at the **critical operating point**
(``load_scale``, default :data:`~.conditions.DEFAULT_CRITICAL_LOAD_SCALE`),
causes no violation.

Changes vs the original module (doc 06 review):

* C1 -- evaluated at a configurable minimum-load operating point, not
  nominal load; the factor is recorded in ``conditions``.
* C3 -- baseline (PV = 0) must be feasible, else
  :class:`~.errors.BaselineInfeasibleError`.
* C10/C11 -- relative-exceedance ranking, slack/gen/MV buses excluded.
* N1 -- an unbounded search is flagged (``bounded=False``), never
  reported as a capacity.
* N2 -- the caller's ``net`` is never mutated (deep copy).
"""

from __future__ import annotations

import copy
from dataclasses import dataclass

import pandapower as pp

from .allocation import PVAllocation, apply_allocation, proportional_to_load, reactive_per_active
from .baseline import require_feasible_baseline
from .conditions import DEFAULT_CRITICAL_LOAD_SCALE, StudyConditions, apply_load_multipliers, apply_load_scale
from .limits import limits_for
from .scope import voltage_scope_buses
from .search import SEARCH_DEFAULTS, bisect_max_feasible
from .violations import check_violations


@dataclass
class DeterministicHCResult:
    """Result of a deterministic hosting-capacity search.

    Attributes:
        lambda_max: Largest verified-feasible penetration (PV / nominal load).
        lambda_fail: Smallest verified-infeasible penetration, ``None`` if unbounded.
        bounded: ``False`` means no violation was found up to the cap --
            ``lambda_max`` is then a lower bound, not a capacity.
        resolved: ``True`` if the bracket closed within ``tolerance``.
        pv_mw_per_bus, total_pv_mw: PV at ``lambda_max``.
        binding_constraint: What fails first at ``lambda_fail``.
        reverse_power_flow_at_hc: Trafos exporting at ``lambda_max`` (MW, negative).
        iterations: Power flows spent in the search.
        conditions: Criterion and operating point used.
    """

    network_name: str
    lambda_max: float
    lambda_fail: float | None
    bounded: bool
    resolved: bool
    pv_mw_per_bus: dict[int, float]
    total_pv_mw: float
    binding_constraint: str | None
    reverse_power_flow_at_hc: dict[int, float]
    iterations: int
    conditions: StudyConditions


def find_hosting_capacity(
    net: pp.pandapowerNet,
    network_name: str,
    allocation: PVAllocation | None = None,
    *,
    framework: str | None = None,
    load_scale: float = DEFAULT_CRITICAL_LOAD_SCALE,
    tolerance: float = SEARCH_DEFAULTS.tolerance,
    max_expansions: int = SEARCH_DEFAULTS.max_expansions,
    max_bisections: int = SEARCH_DEFAULTS.max_bisections,
    pv_scale: float = 1.0,
    load_multipliers=None,
    pv_power_factor: float = 1.0,
    nominal_pair: tuple[int, int] | None = None,
) -> DeterministicHCResult:
    """Deterministic HC by monotone bisection on ``lambda_``.

    Args:
        net: Nominal network. **Not mutated.**
        network_name: Registered network key (selects default limits).
        allocation: PV basis at ``lambda_ = 1``; defaults to
            :func:`proportional_to_load` on the *nominal* net.
        framework: Voltage framework key; ``None`` = network default.
        load_scale: Load multiplier for the critical operating point.
        pv_scale: PV output per unit of installed capacity at that point
            (from :func:`.study_design.critical_point`); ``lambda`` and the
            reported MW are then *installed* capacity, as in QSTS.
            Pass ``1.0`` to reproduce the old nominal-load number.
        pv_power_factor: Fixed inductive power factor of the PV (1.0 = unity,
            the default). See :func:`.allocation.reactive_per_active`.
        nominal_pair: (phase-neutral V, line-line V) of the PRODIST Module 8
            band, see :func:`.limits.limits_for`; only with ``prodist_m8_bt``.
            ``None`` keeps the framework's own band.
        tolerance, max_expansions, max_bisections: Search controls.

    Raises:
        BaselineInfeasibleError: the network violates at PV = 0.
        ValueError: empty allocation or invalid arguments.
    """
    limits = limits_for(network_name, framework, nominal_pair)
    q_per_p = reactive_per_active(pv_power_factor)
    work = copy.deepcopy(net)
    allocation = allocation or proportional_to_load(work)  # nominal basis
    allocation.require_non_empty()
    if not 0.0 < pv_scale <= 1.5:
        raise ValueError("pv_scale must be in (0, 1.5].")
    installed = allocation
    if pv_scale != 1.0:
        # Search on injected power = lambda * pv_scale * installed basis, so
        # lambda measures installed capacity (comparable with QSTS).
        allocation = PVAllocation({b: w * pv_scale for b, w in installed.base_mw_per_bus.items()})

    if load_multipliers is not None:  # per-load state of a series step (same data as QSTS)
        apply_load_multipliers(work, load_multipliers)
    apply_load_scale(work, load_scale)
    scope = voltage_scope_buses(work, limits)
    conditions = StudyConditions.build(network_name, limits, load_scale, len(scope), pv_power_factor)

    apply_allocation(work, allocation, 0.0, q_per_p)
    require_feasible_baseline(
        work, limits, scope, context=f"(deterministic, load_scale={load_scale})"
    )

    def _violates(lam: float) -> bool:
        apply_allocation(work, allocation, lam, q_per_p)
        return check_violations(work, limits, scope).has_violation

    outcome = bisect_max_feasible(
        _violates,
        tolerance=tolerance,
        max_expansions=max_expansions,
        max_bisections=max_bisections,
    )
    pf_count = outcome.evaluations

    binding: str | None = None
    if outcome.bounded and outcome.lambda_fail is not None:
        apply_allocation(work, allocation, outcome.lambda_fail, q_per_p)
        binding = check_violations(work, limits, scope).binding_constraint()
        pf_count += 1

    apply_allocation(work, allocation, outcome.lambda_max, q_per_p)
    at_hc = check_violations(work, limits, scope)
    pf_count += 1

    pv = installed.mw_at(outcome.lambda_max)  # installed MW
    return DeterministicHCResult(
        network_name=network_name,
        lambda_max=outcome.lambda_max,
        lambda_fail=outcome.lambda_fail,
        bounded=outcome.bounded,
        resolved=outcome.resolved,
        pv_mw_per_bus=pv,
        total_pv_mw=round(sum(pv.values()), 6),
        binding_constraint=binding,
        reverse_power_flow_at_hc=at_hc.reverse_power_flow,
        iterations=pf_count,
        conditions=conditions,
    )
