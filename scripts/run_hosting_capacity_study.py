"""Run hosting-capacity methodologies and write Bronze-pattern Parquet.

Output layout (unchanged)::

    {output_dir}/network={network}/method={method}/part-{ts_ms}.parquet

with columns ``network, method, run_id, run_timestamp, raw_value``
(``raw_value`` = JSON, schema-on-read by
``transform/models/staging/stg_hosting_capacity_results.sql``).

Payload schema v2 (this review)
-------------------------------
Every ``raw_value`` now carries the same envelope:

``schema_version`` (2), ``status`` (``"ok"`` or an error code such as
``"baseline_infeasible"`` / ``"no_daylight"``), ``error``,
``lambda_max``, ``lambda_fail``, ``bounded``, ``total_pv_mw``,
``binding_constraint``, ``conditions`` (criterion + operating point),
``params`` (every argument that shaped the number) and
``provenance`` (git commit, dirty flag, library versions).

A failed method is **recorded**, not crashed on: "PRODIST at nominal
load is infeasible before any PV" is a result the dissertation needs.
Any other exception in one method (review finding R08) is recorded as
``status = "error"`` with its type and message, so the methods that did
finish are still written; the script then exits with code 1.

Arguments are validated before any power flow runs (finding R09).

Real data (Phase 7): ``--qsts-series PATH`` runs QSTS on a series built by
``gridsense-data build-series`` (measured load + irradiance). The file's
integrity is verified on load and its manifest SHA-256, source and path
are recorded in ``params`` and in the result, so every number points back
to the exact raw files it came from.

For ``stochastic``, ``lambda_max``/``total_pv_mw`` hold ``F^-1(alpha)``
(``alpha`` recorded), i.e. the conservative stochastic HC; the legacy
budget-bound estimator is no longer written by this script.

Run with::

    python scripts/run_hosting_capacity_study.py --network cigre_lv \\
        --framework prodist_m8_bt --methods deterministic stochastic -v

One call from a BDGD export to a report (no separate ``gridsense-bdgd build``): each
``--bdgd-transformer`` (default: every transformer of the export) is converted in
process, studied, and written as one feeder to a single ``report.csv`` / ``report.html``::

    python scripts/run_hosting_capacity_study.py --bdgd-source data/raw/bdgd \\
        --bdgd-transformer 123456 --bdgd-transformer 654321 --bdgd-mv-kv 13.8 \\
        --bdgd-load-factor 0.45 --bdgd-vk-percent 4.5 --report-dir data/reports/bdgd
"""

from __future__ import annotations

import argparse
import contextlib
import csv
import dataclasses
import html
import json
import logging
import math
import sys
import tempfile
import uuid
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import numpy as np
import pandapower as pp
import pyarrow as pa
import pyarrow.parquet as pq

from gridsense_sim.bdgd import BdgdSchema, BuildOptions, build_lv_network, list_transformers, read_tables, save_network
from gridsense_sim.hosting_capacity import (
    DEFAULT_CRITICAL_LOAD_SCALE,
    limits_for,
    FRAMEWORKS,
    AdoptionModel,
    HostingCapacityError,
    estimate_hosting_capacity_stochastic,
    min_samples_for_ci,
    find_hosting_capacity_deterministic,
    find_hosting_capacity_qsts,
)
from gridsense_sim.hosting_capacity import limits as _limits_module
from gridsense_sim.hosting_capacity.allocation import MIN_PV_POWER_FACTOR
from gridsense_sim.hosting_capacity.limits import PRODIST_M8_BT_BY_NOMINAL
from gridsense_sim.hosting_capacity.duration import DURATION_CRITERIA, for_nominal_pair, load_criterion_file
from gridsense_sim.hosting_capacity.qsts import DEFAULT_STEPS_PER_DAY, DEFAULT_TOTAL_STEPS
from gridsense_sim.hosting_capacity.qsts_duration import find_hosting_capacity_duration, result_to_dict
from gridsense_sim.hosting_capacity.study_design import RULES as CRITICAL_POINT_RULES
from gridsense_sim.hosting_capacity.study_design import block_average, critical_point
from gridsense_sim.hosting_capacity.timeseries import build_synthetic_series
from gridsense_sim.hosting_capacity.unbalanced import (
    PHASE_MODELS,
    estimate_hosting_capacity_unbalanced_stochastic,
    find_hosting_capacity_unbalanced,
    is_unbalanced_network,
)
from gridsense_sim.networks import (
    EXISTING_PV_POLICIES,
    NETWORKS,
    make_network,
    register_network_file,
    unregister_network,
)
from gridsense_sim.provenance import collect_provenance

logger = logging.getLogger("gridsense_sim.run_hosting_capacity_study")

PAYLOAD_SCHEMA_VERSION = 2
DEFAULT_MAX_TRAFO_LOADING_PERCENT = 100.0   # NetworkLimits default; an engineering assumption (no Module 8 source)
METHODS: tuple[str, ...] = ("deterministic", "stochastic", "qsts")
# --nominal-pair choices: the keys of limits.PRODIST_M8_BT_BY_NOMINAL as "<phase-neutral V>/<line-line V>".
NOMINAL_PAIRS: tuple[str, ...] = tuple(f"{pn}/{ll}" for pn, ll in sorted(PRODIST_M8_BT_BY_NOMINAL))

HC_BRONZE_SCHEMA = pa.schema(
    [
        ("network", pa.string()),
        ("method", pa.string()),
        ("run_id", pa.string()),
        ("run_timestamp", pa.string()),
        ("raw_value", pa.string()),
    ]
)

# Single registry (gridsense_sim.networks): transmission test cases and the
# Phase 7.3 distribution panel. The existing-PV policy is applied in main().
SUPPORTED_NETWORKS: dict[str, Callable[[], pp.pandapowerNet]] = {
    key: (lambda k=key: make_network(k)) for key in NETWORKS
}


def _finite(x: float | None) -> float | None:
    """JSON-safe float: ``inf``/``nan`` -> ``None``."""
    if x is None or not math.isfinite(x):
        return None
    return float(x)


@contextlib.contextmanager
def _trafo_limit_override(percent: float | None):
    """Run the estimators with ``max_trafo_loading_percent`` set to ``percent``.

    Every estimator builds its limits with ``limits_for`` (each module imported the name), so the
    override replaces that function in ``limits`` and in every ``gridsense_sim.hosting_capacity``
    module that bound it, and restores them on exit, also for modules imported meanwhile (the torch
    backend is imported lazily). ``None`` changes nothing: runs without the option are untouched.
    """
    if percent is None:
        yield
        return
    original = _limits_module.limits_for

    def overridden(network_name: str, framework: str | None = None, nominal_pair: tuple[int, int] | None = None):
        return dataclasses.replace(original(network_name, framework, nominal_pair),
                                   max_trafo_loading_percent=percent)

    def rebind(old, new) -> None:
        for name, module in list(sys.modules.items()):
            if name.startswith("gridsense_sim.hosting_capacity") and getattr(module, "limits_for", None) is old:
                module.limits_for = new

    try:
        rebind(original, overridden)      # inside the try: a partial patch is always restored
        yield
    finally:
        rebind(overridden, original)


def _envelope(method: str, network: str, params: dict[str, Any], provenance: dict) -> dict:
    return {
        "schema_version": PAYLOAD_SCHEMA_VERSION,
        "method": method,
        "network_name": network,
        "status": "ok",
        "error": None,
        "params": params,
        "provenance": provenance,
    }


def _reject_unsupported_three_phase(kw: dict) -> None:
    """The three-phase path has no PV output scale and no per-load operating point.

    Silently dropping them (as before code review CR-11) reported an HC at
    full PV output while the params claimed a series operating point.
    """
    if kw.get("pv_scale", 1.0) != 1.0:
        raise ValueError(f"pv_scale={kw['pv_scale']} is not supported for three-phase networks "
                         "(--critical-point-from-series needs a balanced network).")
    if kw.get("load_multipliers") is not None:
        raise ValueError("Per-load multipliers are not supported for three-phase networks.")
    if kw.get("pv_power_factor", 1.0) != 1.0:
        raise ValueError(f"pv_power_factor={kw['pv_power_factor']} is not supported for three-phase "
                         "networks (--pv-power-factor needs a balanced network).")
    if kw.get("nominal_pair") is not None:
        raise ValueError("nominal_pair is not supported for three-phase networks "
                         "(--nominal-pair needs a balanced network).")


def _run_deterministic(net: pp.pandapowerNet, network: str, kw: dict) -> dict:
    if is_unbalanced_network(net):  # Phase 7.4: single-phase customers -> three-phase path
        _reject_unsupported_three_phase(kw)
        ukw = {k: v for k, v in kw.items() if k not in ("pv_scale", "load_multipliers", "pv_power_factor")}
        return _run_unbalanced_deterministic(net, network, ukw)
    kw = {k: v for k, v in kw.items() if k not in ("phase_model", "source_vm_pu")}
    r = find_hosting_capacity_deterministic(net, network, **kw)
    return {
        "lambda_max": r.lambda_max,
        "lambda_fail": r.lambda_fail,
        "bounded": r.bounded,
        "resolved": r.resolved,
        "total_pv_mw": r.total_pv_mw if r.bounded else None,
        "binding_constraint": r.binding_constraint,
        "conditions": asdict(r.conditions),
        "iterations": r.iterations,
        "reverse_power_flow_at_hc": r.reverse_power_flow_at_hc,
        "pv_mw_per_bus": r.pv_mw_per_bus,
    }


def _run_stochastic(
    net: pp.pandapowerNet, network: str, kw: dict, alpha: float, include_scenarios: bool
) -> dict:
    if is_unbalanced_network(net):
        ukw = dict(kw)
        out = _run_unbalanced_stochastic(net, network, {**ukw, "alpha": alpha})
        if not include_scenarios:
            out.pop("critical_lambdas", None)
            out.pop("n_adopters", None)
        return out
    kw = {k: v for k, v in kw.items() if k not in ("phase_model", "source_vm_pu")}
    est = estimate_hosting_capacity_stochastic(net, network, **kw)
    q = est.hc_lambda(alpha)
    p50 = est.hc_lambda(0.5)
    lam = _finite(q.point)
    bindings: dict[str, int] = {}
    for s in est.scenarios:
        key = (s.binding_constraint or "unbounded").split(" (")[0]
        bindings[key] = bindings.get(key, 0) + 1
    out = {
        "lambda_max": lam,
        "lambda_fail": None,
        "bounded": lam is not None,
        "resolved": est.all_resolved,
        "total_pv_mw": None if lam is None else round(lam * est.total_nominal_load_mw, 6),
        "binding_constraint": None,
        "conditions": asdict(est.conditions),
        "alpha": alpha,
        "hc_lambda_ci_low": _finite(q.low),
        "hc_lambda_ci_high": _finite(q.high),
        "ci_confidence": q.confidence,
        "ci_achieved_coverage": q.achieved_coverage,
        "hc_lambda_p50": _finite(p50.point),
        "hc_mw_p50": None if _finite(p50.point) is None
        else round(p50.point * est.total_nominal_load_mw, 6),
        "total_nominal_load_mw": est.total_nominal_load_mw,
        "n_scenarios": len(est.scenarios),
        "n_censored": est.n_censored,
        "power_flows": est.power_flows,
        "binding_constraint_counts": bindings,
        "adoption_model": asdict(est.adoption_model),
        # one capacity per scenario, in scenario order; a censored scenario (no violation up to the
        # search ceiling) is null, which the reader maps to +inf
        "scenario_lambdas": [_finite(x) for x in est.lambdas],
    }
    if include_scenarios:
        out["scenarios"] = [
            {**asdict(s), "lambda_critical": _finite(s.lambda_critical)} for s in est.scenarios
        ]
    return out


def _json_safe(obj: Any) -> Any:
    """Replace inf/NaN with None recursively: PostgreSQL JSONB rejects Infinity and NaN."""
    if isinstance(obj, float):
        return obj if math.isfinite(obj) else None
    if isinstance(obj, dict):
        return {k: _json_safe(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_json_safe(v) for v in obj]
    return obj


def _run_unbalanced_deterministic(net: pp.pandapowerNet, network: str, kw: dict) -> dict:
    """Phase 7.4: three-phase deterministic (single-phase customers)."""
    r = find_hosting_capacity_unbalanced(net, network, **kw)
    return _json_safe({
        "lambda_max": r.lambda_max, "lambda_fail": r.lambda_fail, "bounded": r.bounded,
        "resolved": r.resolved, "total_pv_mw": r.total_pv_mw if r.bounded else None,
        "binding_constraint": r.binding_constraint, "conditions": asdict(r.conditions),
        "phase_model": r.phase_model, "lambda_unit": r.lambda_unit, "n_customers": r.n_customers,
        "pv_mw_per_phase": r.pv_mw_per_phase, "max_vuf_percent": r.max_vuf_percent,
        "vmin_pu": r.vmin_pu, "vmax_pu": r.vmax_pu, "source_vm_pu": r.source_vm_pu,
        "power_flows": r.power_flows, "notes": r.notes,
    })


def _run_unbalanced_stochastic(net: pp.pandapowerNet, network: str, kw: dict) -> dict:
    """Phase 7.4: three-phase stochastic (random single-phase adopters)."""
    _reject_unsupported_three_phase(kw)
    kw = dict(kw)
    model = kw.pop("adoption_model", None)
    if model is not None:
        kw["adoption_fraction"] = tuple(model.adoption_fraction)
    for k in ("pv_scale", "load_multipliers", "pv_power_factor"):
        kw.pop(k, None)
    r = estimate_hosting_capacity_unbalanced_stochastic(net, network, **kw)
    # An infinite quantile (censored scenarios) becomes lambda_max = None and
    # bounded = False, exactly as for the balanced stochastic row (CR-07).
    return _json_safe({
        "lambda_max": _finite(r.hc_lambda), "lambda_fail": None,
        "bounded": _finite(r.hc_lambda) is not None,
        "resolved": True, "total_pv_mw": _finite(r.hc_mw), "binding_constraint": None,
        "conditions": asdict(r.conditions), "alpha": r.alpha,
        "hc_lambda_ci_low": _finite(r.hc_lambda_ci_low), "hc_lambda_ci_high": _finite(r.hc_lambda_ci_high),
        "phase_model": r.phase_model, "lambda_unit": r.lambda_unit, "n_scenarios": r.n_scenarios,
        "n_censored": r.n_censored,
        "hc_mw_ci_low": _finite(r.hc_mw_ci_low), "hc_mw_ci_high": _finite(r.hc_mw_ci_high),
        "critical_lambdas": r.critical_lambdas,
        "scenario_lambdas": [_finite(x) for x in r.critical_lambdas],   # null = censored, as for the balanced row
        "n_adopters": r.n_adopters, "source_vm_pu": r.source_vm_pu, "power_flows": r.power_flows,
    })


def _run_qsts_duration(net: pp.pandapowerNet, network: str, kw: dict) -> dict:
    """QSTS under a weekly duration criterion (PRODIST DRP/DRC, EN 50160): finding C7."""
    kw = dict(kw)
    criterion = kw.pop("criterion")
    series = kw.pop("series", None)
    if series is None:
        series = build_synthetic_series(
            kw.pop("total_steps"), kw.pop("steps_per_day"), kw.pop("profile_seed"),
            peak_load_mult=kw.pop("peak_load_mult", None))
    kw.pop("framework", None)  # the criterion carries its own voltage bands
    backend = kw.pop("backend", "pandapower")
    accel = {k: kw.pop(k) for k in ("device", "dtype", "memory_mb") if k in kw}
    if backend == "torch":  # Phase 8.2: same criterion and result, batched solver (CPU or GPU)
        from gridsense_sim.hosting_capacity.qsts_batched import find_hosting_capacity_duration_batched

        r = find_hosting_capacity_duration_batched(net, network, series, criterion, **kw, **accel)
    else:
        r = find_hosting_capacity_duration(net, network, series, criterion, **kw)
    d = result_to_dict(r)
    critical_start = (d["windows"][[w["index"] for w in d["windows"]].index(r.critical_window)]["start_step"]
                      if r.critical_window is not None else None)
    return _json_safe({
        "lambda_max": _finite(r.lambda_max),
        "lambda_fail": r.lambda_fail,
        "bounded": r.bounded,
        "resolved": r.resolved,
        "total_pv_mw": r.total_pv_mw,
        "pv_mw_per_bus": {str(k): v for k, v in r.pv_mw_per_bus.items()},
        "binding_constraint": r.binding_constraint,
        "conditions": asdict(r.conditions),
        "criterion": r.criterion["name"],
        "criterion_spec": r.criterion,
        "first_violating_step": critical_start,
        "critical_window": r.critical_window,
        "windows": d["windows"],
        "window_lambda_quantiles": r.window_lambda_quantiles,
        "verification": r.verification,
        "baseline_lower_compliant": r.baseline_lower_compliant,
        "resolution_minutes": r.resolution_minutes,
        "resolution_matches_criterion": r.resolution_matches_criterion,
        "total_steps": r.total_steps,
        "steps_per_day": r.steps_per_day,
        "power_flows": r.power_flows,
        "notes": r.notes,
        "series_source": r.series_source,
        "series_manifest_sha256": r.series_manifest_sha256,
        "backend": r.backend,
        "backend_info": r.backend_info,
    })


def _run_qsts(net: pp.pandapowerNet, network: str, kw: dict) -> dict:
    if kw.get("criterion", "zero_tolerance") != "zero_tolerance":
        return _run_qsts_duration(net, network, kw)
    kw = {k: v for k, v in kw.items()
          if k not in ("criterion", "windows", "baseline_report", "backend", "device", "dtype", "memory_mb")}
    r = find_hosting_capacity_qsts(net, network, **kw)
    series_fields = {
        "series_source": r.series_source,
        "series_manifest_sha256": r.series_manifest_sha256,
    }
    return {
        "lambda_max": r.lambda_max,
        "lambda_fail": r.lambda_fail,
        "bounded": r.bounded,
        "resolved": r.resolved,
        "total_pv_mw": r.total_pv_mw if r.bounded else None,
        "binding_constraint": r.binding_constraint,
        "conditions": asdict(r.conditions),
        "criterion": r.criterion,
        "search_strategy": r.strategy,
        "peak_load_mult": r.peak_load_mult,
        "first_violating_step": r.first_violating_step,
        "total_steps": r.total_steps,
        "steps_per_day": r.steps_per_day,
        "daylight_steps": r.daylight_steps,
        "power_flows": r.power_flows,
        **series_fields,
    }


def _network_default_source_vm_pu(
    context_info: dict | None, factory: Callable[[], pp.pandapowerNet],
) -> float | None:
    """The feeder's own source voltage (pu), before any ``--source-vm-pu`` override.

    Read from the network (``ext_grid.vm_pu``), never hardcoded: SimBench LV grids ship 1.025.
    ``None`` when the network has no external grid or the factory fails (the method run then
    records the failure itself).
    """
    recorded = (context_info or {}).get("source_vm_pu_network_default")
    try:
        values = list(recorded) if recorded else factory().ext_grid["vm_pu"].tolist()
    except Exception:  # noqa: BLE001 -- provenance must never block a run
        return None
    return float(values[0]) if values else None


def _transformer_rating_kva(factory: Callable[[], pp.pandapowerNet]) -> float | None:
    """Rated power of the network's transformer(s) in kVA: ``sum(sn_mva * parallel) * 1000``.

    Stored in the ``params`` of every row so that an analysis can read the rating from the result
    (H-BR3 compares the binding constraint with it). ``None`` when the network has no two-winding
    transformer or the factory fails: provenance must never block a run.
    """
    try:
        trafo = factory().trafo
        if trafo.empty:
            return None
        parallel = trafo["parallel"] if "parallel" in trafo.columns else 1
        return round(float((trafo["sn_mva"] * parallel).sum()) * 1000.0, 6)
    except Exception:  # noqa: BLE001
        return None


def build_records(
    network_name: str,
    methods: list[str],
    run_id: str,
    run_timestamp: str,
    deterministic_kwargs: dict,
    stochastic_kwargs: dict,
    qsts_kwargs: dict,
    stochastic_alpha: float = 0.10,
    include_stochastic_scenarios: bool = False,
    network_factory: Callable[[], pp.pandapowerNet] | None = None,
    qsts_series: Any = None,
    qsts_series_info: dict | None = None,
    snapshot_info: dict | None = None,
    context_info: dict | None = None,
) -> list[dict]:
    """Run the requested methods; one Bronze row per method.

    Each method gets a fresh network instance (the estimators also never
    mutate their input, so this is belt-and-braces). A
    :class:`HostingCapacityError` is serialized as ``status``.
    """
    factory = network_factory or SUPPORTED_NETWORKS[network_name]
    provenance = collect_provenance().to_dict()
    source_default = _network_default_source_vm_pu(context_info, factory)
    runners: dict[str, tuple[dict, Callable[[pp.pandapowerNet], dict]]] = {
        "deterministic": (
            {**deterministic_kwargs, **(snapshot_info or {}), **(context_info or {})},
            lambda n: _run_deterministic(n, network_name, deterministic_kwargs),
        ),
        "stochastic": (
            {**stochastic_kwargs, "alpha": stochastic_alpha, **(snapshot_info or {}), **(context_info or {})},
            lambda n: _run_stochastic(
                n, network_name, stochastic_kwargs, stochastic_alpha, include_stochastic_scenarios
            ),
        ),
        "qsts": (
            {**{k: v for k, v in qsts_kwargs.items() if k != "load_matrix"}, **(qsts_series_info or {}),
             **(context_info or {})},
            lambda n: _run_qsts(
                n, network_name,
                {**qsts_kwargs, "series": qsts_series} if qsts_series is not None else qsts_kwargs,
            ),
        ),
    }

    records: list[dict] = []
    trafo_limit = (context_info or {}).get("max_trafo_loading_percent")   # only set when not the default
    for method in methods:
        params, run = runners[method]
        payload = _envelope(method, network_name, _jsonable(params), provenance)
        payload["source_vm_pu_default"] = source_default
        # A2: every row names the device, failed ones too: the one requested for the torch QSTS, else "cpu".
        payload["device"] = (params.get("device") if params.get("backend") == "torch" else None) or "cpu"
        try:
            with _trafo_limit_override(trafo_limit):
                payload.update(run(factory()))
        except HostingCapacityError as exc:
            payload.update(
                status=exc.status,
                error=str(exc),
                bounded=False,
                conditions=_failed_conditions(network_name, params, method),
            )
            logger.warning("%s: %s", method, exc)
        except Exception as exc:  # noqa: BLE001 -- record, never lose sibling results
            payload.update(
                status="error",
                error=f"{type(exc).__name__}: {exc}",
                bounded=False,
                conditions=_failed_conditions(network_name, params, method),
            )
            logger.exception("%s failed; recorded as status='error'", method)
        else:
            # the device the solver actually resolved (e.g. "auto" -> "cuda:0") replaces the requested one
            payload["device"] = (payload.get("backend_info") or {}).get("device") or payload["device"]
            if (context_info or {}).get("source_vm_pu") is not None:
                # same top-level field the three-phase rows carry, so dashboards read one place
                payload.setdefault("source_vm_pu", context_info["source_vm_pu"])
            logger.info(
                "%s: lambda_max=%s total_pv_mw=%s binding=%s",
                method, payload.get("lambda_max"), payload.get("total_pv_mw"),
                payload.get("binding_constraint"),
            )
        if trafo_limit is not None and isinstance(payload.get("conditions"), dict):
            payload["conditions"]["max_trafo_loading_percent"] = trafo_limit
        records.append(
            {
                "network": network_name,
                "method": method,
                "run_id": run_id,
                "run_timestamp": run_timestamp,
                "raw_value": json.dumps(payload, allow_nan=False, default=_json_default),
            }
        )
    return records


def _failed_conditions(network: str, params: dict, method: str) -> dict:
    """Criterion and operating point of a failed run, so the failure is
    still attributable (e.g. "PRODIST at nominal load: infeasible")."""
    try:
        pair = params.get("nominal_pair")
        lim = limits_for(network, params.get("framework"), tuple(pair) if pair else None)
    except ValueError:
        return {"network_name": network, "framework": params.get("framework")}
    return {
        "network_name": network,
        "framework": lim.framework,
        "criterion_kind": lim.kind.value,
        "v_min_pu": lim.v_min_pu,
        "v_max_pu": lim.v_max_pu,
        "load_scale": None if method == "qsts" else params.get("load_scale"),
    }


def _json_default(obj: Any) -> Any:
    if hasattr(obj, "value"):  # Enum
        return obj.value
    if hasattr(obj, "item"):  # numpy scalar
        return obj.item()
    raise TypeError(f"Not JSON serializable: {type(obj)!r}")


def _jsonable(params: dict) -> dict:
    out: dict[str, Any] = {}
    for k, v in params.items():
        if isinstance(v, AdoptionModel):
            out[k] = asdict(v)
        elif hasattr(v, "__dataclass_fields__"):
            out[k] = asdict(v)
        else:
            out[k] = v
    return out


def write_records_to_parquet(records: list[dict], output_dir: str | Path) -> Path | None:
    """Write records partitioned by network/method; return the last file path."""
    if not records:
        return None
    output_dir = Path(output_dir)
    by_partition: dict[tuple[str, str], list[dict]] = {}
    for record in records:
        by_partition.setdefault((record["network"], record["method"]), []).append(record)
    last_path: Path | None = None
    for (network, method), rows in by_partition.items():
        partition_dir = output_dir / f"network={network}" / f"method={method}"
        partition_dir.mkdir(parents=True, exist_ok=True)
        ts_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
        file_path = partition_dir / f"part-{ts_ms}-{uuid.uuid4().hex[:8]}.parquet"
        pq.write_table(pa.Table.from_pylist(rows, schema=HC_BRONZE_SCHEMA), file_path)
        last_path = file_path
        logger.info("Wrote %d record(s) to %s", len(rows), file_path)
    return last_path


REPORT_COLUMNS = (
    "network", "method", "status", "lambda_max", "total_pv_mw", "bounded", "criterion_framework",
    "criterion_kind", "v_min_pu", "v_max_pu", "binding_constraint", "binding_constraint_note",
    "load_scale", "tolerance", "existing_pv", "pv_power_factor", "source_vm_pu", "max_trafo_loading_percent",
    "n_scenarios", "alpha", "seed", "network_source", "git_commit", "error",
)
_NO_BINDING = "none reached (no limit violated within the search range)"


def _binding_text(payload: dict) -> tuple[str, str]:
    """Binding constraint of one row and a note saying where it comes from."""
    binding = payload.get("binding_constraint")
    if binding:
        return str(binding), ""
    counts = payload.get("binding_constraint_counts") or {}
    if counts:  # Monte Carlo: no single failure point, report the most frequent one
        top, n = max(sorted(counts.items()), key=lambda kv: kv[1])
        total = sum(counts.values())
        return str(top), f"most frequent across scenarios ({n} of {total} failing)"
    if payload.get("status") != "ok":
        return "", f"no result: {payload.get('status')}"
    return _NO_BINDING, ""


def report_rows(records: list[dict]) -> list[dict[str, Any]]:
    """One flat, deterministic report row per Bronze record (no run id, no timestamp)."""
    rows: list[dict[str, Any]] = []
    for rec in records:
        payload = json.loads(rec["raw_value"])
        params = payload.get("params") or {}
        cond = payload.get("conditions") or {}
        binding, note = _binding_text(payload)
        commit = (payload.get("provenance") or {}).get("git_commit")
        rows.append({
            "network": rec["network"], "method": rec["method"], "status": payload.get("status"),
            "lambda_max": payload.get("lambda_max"), "total_pv_mw": payload.get("total_pv_mw"),
            "bounded": payload.get("bounded"),
            "criterion_framework": cond.get("framework") or params.get("framework"),
            "criterion_kind": cond.get("criterion_kind"),
            "v_min_pu": cond.get("v_min_pu"), "v_max_pu": cond.get("v_max_pu"),
            "binding_constraint": binding, "binding_constraint_note": note,
            "load_scale": cond.get("load_scale", params.get("load_scale")),
            "tolerance": params.get("tolerance"), "existing_pv": params.get("existing_pv"),
            "pv_power_factor": cond.get("pv_power_factor", params.get("pv_power_factor")),
            "source_vm_pu": payload.get("source_vm_pu", params.get("source_vm_pu")),
            "max_trafo_loading_percent": cond.get("max_trafo_loading_percent"),
            "n_scenarios": params.get("n_scenarios"), "alpha": params.get("alpha"), "seed": params.get("seed"),
            "network_source": params.get("network_source"), "git_commit": commit,
            "error": payload.get("error"),
        })
    return rows


def _cell(value: Any) -> str:
    return "" if value is None else str(value)


def write_report(records: list[dict], report_dir: str | Path) -> tuple[Path, Path]:
    """Write ``report.csv`` and ``report.html`` for one study run.

    The CSV has one row per method (``REPORT_COLUMNS``). The HTML repeats the table and adds
    the assumptions of the run, so the capacity is never read without its criterion and
    operating point. Both files are overwritten, UTF-8, LF, with no timestamp: the same
    records give the same bytes.
    """
    out = Path(report_dir)
    out.mkdir(parents=True, exist_ok=True)
    rows = report_rows(records)
    csv_path, html_path = out / "report.csv", out / "report.html"
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=REPORT_COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows({k: _cell(v) for k, v in row.items()} for row in rows)

    head = ("network", "method", "status", "lambda_max", "total_pv_mw", "criterion_framework",
            "criterion_kind", "binding_constraint", "binding_constraint_note")
    table = ["<table>", "<tr>" + "".join(f"<th>{html.escape(c)}</th>" for c in head) + "</tr>"]
    for row in rows:
        table.append("<tr>" + "".join(f"<td>{html.escape(_cell(row[c]))}</td>" for c in head) + "</tr>")
    table.append("</table>")
    assumed = ("load_scale", "tolerance", "existing_pv", "pv_power_factor", "source_vm_pu",
               "max_trafo_loading_percent", "v_min_pu", "v_max_pu", "n_scenarios", "alpha", "seed",
               "network_source", "git_commit")
    assumptions = []
    for row in rows:
        items = "".join(f"<li>{html.escape(k)} = {html.escape(_cell(row[k]))}</li>"
                        for k in assumed if row[k] is not None)
        assumptions.append(f"<h3>{html.escape(row['network'])} / {html.escape(row['method'])}</h3><ul>{items}</ul>")
    doc = "\n".join([
        "<!DOCTYPE html>", '<html lang="en">',
        '<head><meta charset="utf-8"><title>GridSense hosting-capacity report</title>',
        "<style>body{font-family:sans-serif}table{border-collapse:collapse}"
        "th,td{border:1px solid #999;padding:2px 6px;text-align:left}</style></head>",
        "<body>", "<h1>Hosting-capacity report</h1>",
        "<p>lambda_max is the largest PV scale factor that violates no limit; total_pv_mw is the "
        "installed PV at that point. The binding constraint is the element that fails first just "
        "beyond it. Compare capacities only under the same criterion and operating point.</p>",
        "<h2>Hosting capacity and binding constraint</h2>", *table,
        "<h2>Assumptions</h2>", *assumptions, "</body></html>", ""])
    html_path.write_text(doc, encoding="utf-8", newline="\n")
    logger.info("Wrote report to %s and %s", csv_path, html_path)
    return csv_path, html_path


def _register_plugins(argv: list[str] | None) -> None:
    """Register a network file and criterion files named on the command line.

    They must exist before the main parser is built, because ``--network`` and
    ``--qsts-criterion`` only accept registered names (Phase 8.3).
    """
    pre = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    pre.add_argument("--network")
    pre.add_argument("--network-file")
    pre.add_argument("--bdgd-source")
    pre.add_argument("--network-default-framework")
    pre.add_argument("--network-voltage-kv", type=float, nargs="+")
    pre.add_argument("--qsts-criterion-file", action="append", default=[])
    known, _ = pre.parse_known_args(argv)
    if known.bdgd_source and (known.network or known.network_file):
        pre.error("--bdgd-source cannot be combined with --network or --network-file: use one source, "
                  "a built-in/registered network or a BDGD export")
    for path in known.qsts_criterion_file:
        load_criterion_file(path)
    if known.network_file:
        if not known.network:
            pre.error("--network-file needs --network NAME (the name the results are stored under)")
        try:
            register_network_file(known.network, known.network_file,
                                  default_framework=known.network_default_framework,
                                  voltage_levels_kv=tuple(known.network_voltage_kv)
                                  if known.network_voltage_kv else None)
        except (ValueError, FileNotFoundError) as exc:
            pre.error(f"{exc} (--network-default-framework / --network-voltage-kv)")
        SUPPORTED_NETWORKS[known.network] = lambda k=known.network: make_network(k)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    _register_plugins(argv)
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--network", default=None, choices=sorted(SUPPORTED_NETWORKS),
                   help="Network to study (required unless --bdgd-source is given).")
    p.add_argument("--network-file", default=None, metavar="PATH",
                   help="pandapower JSON file registered under --network for this run (e.g. a feeder "
                        "converted with 'gridsense-bdgd build'). Its SHA-256 is recorded with the result.")
    p.add_argument("--bdgd-source", default=None, metavar="PATH",
                   help="BDGD export (directory of CSV/Parquet layers, or .gdb/.gpkg): build the LV network of "
                        "each --bdgd-transformer in process and study them all. Excludes --network/--network-file.")
    p.add_argument("--bdgd-transformer", action="append", default=[], metavar="ID",
                   help="With --bdgd-source: transformer id (COD_ID); repeatable. Default: every transformer.")
    p.add_argument("--bdgd-mv-kv", type=float, default=None,
                   help="With --bdgd-source (required): primary voltage, kV line-to-line.")
    p.add_argument("--bdgd-lv-kv", type=float, default=0.38,
                   help="With --bdgd-source: secondary voltage, kV line-to-line.")
    p.add_argument("--bdgd-load-factor", type=float, default=None,
                   help="With --bdgd-source: mean / peak demand when no typical curve applies.")
    p.add_argument("--bdgd-vk-percent", type=float, default=None,
                   help="With --bdgd-source: transformer short-circuit voltage when the data has none.")
    p.add_argument("--bdgd-source-label", default="BDGD export",
                   help="With --bdgd-source: origin text stored in the network citation.")
    p.add_argument("--bdgd-keep-ids", action="store_true",
                   help="With --bdgd-source: name feeders and buses by their BDGD ids instead of a hash "
                        "(local use only).")
    p.add_argument("--network-default-framework", default=None, choices=sorted(FRAMEWORKS),
                   help="With --network-file and no sidecar metadata: default voltage framework.")
    p.add_argument("--network-voltage-kv", type=float, nargs="+", default=None,
                   help="With --network-file and no sidecar metadata: nominal voltage(s) of the "
                        "customer buses, in kV (e.g. 0.38).")
    p.add_argument("--qsts-criterion-file", action="append", default=[], metavar="PATH",
                   help="JSON file defining one or more duration criteria; select one by name with "
                        "--qsts-criterion (see protocol/criteria/).")
    p.add_argument("--qsts-backend", default="pandapower", choices=["pandapower", "torch"],
                   help="Duration criteria only. 'torch': batched solver on CPU or GPU (Phase 8.2); "
                        "balanced networks only, results agree with pandapower within --tolerance.")
    p.add_argument("--device", default="auto",
                   help="With --qsts-backend torch: auto (GPU when available), cpu, cuda, cuda:1 ...")
    p.add_argument("--torch-dtype", default="float64", choices=["float64", "float32"],
                   help="With --qsts-backend torch: float32 is for exploration only (1e-5 pu accuracy).")
    p.add_argument("--torch-memory-mb", type=int, default=1024,
                   help="With --qsts-backend torch: working-memory budget per batch.")
    p.add_argument("--methods", nargs="+", default=list(METHODS), choices=METHODS)
    p.add_argument("--framework", default=None, choices=sorted(FRAMEWORKS),
                   help="Voltage framework; default = network default (see limits.py).")
    p.add_argument("--nominal-pair", default=None, choices=NOMINAL_PAIRS, metavar="PN/LL",
                   help="With --framework prodist_m8_bt (balanced networks): read the Module 8 Annex 8.A band of "
                        "this nominal pair (phase-neutral V / line-line V) on the line-line base, e.g. 220/380 = "
                        "350-399 V over 380 V, in the deterministic, stochastic and QSTS methods alike. "
                        "Choices: " + ", ".join(NOMINAL_PAIRS) + " (230/400 is a transfer, not in the "
                        "regulation). Default: the framework's own band (0.92-1.05 pu), so existing runs are "
                        "unchanged. With a duration --qsts-criterion (built-in or from --qsts-criterion-file) the "
                        "criterion still decides the duration rule (allowances, window, thermal share) and the "
                        "pair decides only the voltage band: the criterion's adequate band is replaced by the "
                        "pair's, and a criterion with a precarious band whose adequate edge differs from the "
                        "pair's is refused (the pair stores no outer edge), never half-applied.")
    p.add_argument("--load-scale", type=float, default=None,
                   help="Load multiplier at the critical operating point (deterministic/stochastic). "
                        f"Default {DEFAULT_CRITICAL_LOAD_SCALE} for balanced networks; 1.0 (the snapshot "
                        "as is) for three-phase networks such as the IEEE European LV feeder.")
    p.add_argument("--phase-model", default="unbalanced", choices=PHASE_MODELS,
                   help="Networks with single-phase customers (IEEE European LV): 'unbalanced' keeps each "
                        "customer on its phase; 'balanced_equivalent' splits load and PV evenly (same solver).")
    p.add_argument("--source-vm-pu", type=float, default=None,
                   help="Override the voltage of the external grid (the upstream source), in pu. "
                        "Three-phase networks: the IEEE European LV feeder is specified at 1.05 pu. "
                        "Balanced networks: every external grid is set to this value, which stands for "
                        "the fixed tap / upstream voltage the feeder is operated at (sensitivity to the "
                        "fixed-tap delimitation). Recorded with the result.")
    p.add_argument("--pv-power-factor", type=float, default=1.0,
                   help="Fixed inductive power factor of the study PV (Q = -P tan(acos(pf)), inverter "
                        f"rated S = P / pf). 1.0 = unity (default); allowed range [{MIN_PV_POWER_FACTOR}, 1]. "
                        "Balanced networks only. Recorded in conditions.pv_power_factor.")
    p.add_argument("--max-trafo-loading-percent", type=float, default=DEFAULT_MAX_TRAFO_LOADING_PERCENT,
                   help="Transformer loading limit, percent of rating, applied by every method (default "
                        f"{DEFAULT_MAX_TRAFO_LOADING_PERCENT:g}: an engineering assumption, Module 8 defines "
                        "none). Must be > 0. Recorded in params and conditions only when it is not the "
                        "default, so existing rows are unchanged.")
    p.add_argument("--existing-pv", default="remove", choices=EXISTING_PV_POLICIES,
                   help="PV already installed in the network (SimBench grids): 'remove' = capacity "
                        "on an empty network (default, comparable across networks); 'keep' = "
                        "additional capacity on top of it.")
    p.add_argument("--output-dir", default="data/hosting_capacity")
    p.add_argument("--report-dir", default=None, metavar="DIR",
                   help="Also write report.csv and report.html here: hosting capacity per method, the "
                        "limiting criterion, the binding constraint and the assumptions of the run. "
                        "Works for any network, including one from --network-file.")
    p.add_argument("--tolerance", type=float, default=0.01)
    p.add_argument("--mc-n-scenarios", type=int, default=60)
    p.add_argument("--mc-alpha", type=float, default=0.10,
                   help="Risk level: stochastic HC = F^-1(alpha) of the critical penetration.")
    p.add_argument("--mc-adoption-min", type=float, default=0.3)
    p.add_argument("--mc-adoption-max", type=float, default=1.0)
    p.add_argument("--mc-size-dispersion", type=float, default=0.5)
    p.add_argument("--mc-include-scenarios", action="store_true")
    p.add_argument("--qsts-total-steps", type=int, default=DEFAULT_TOTAL_STEPS)
    p.add_argument("--qsts-steps-per-day", type=int, default=DEFAULT_STEPS_PER_DAY)
    p.add_argument("--qsts-peak-load", type=float, default=None,
                   help="Rescale the synthetic load profile so its peak equals this multiplier "
                        "(e.g. 1.0: nominal load = peak demand). Without it, a 60-day cigre_lv "
                        "series is baseline-infeasible (review finding R22). Recorded in params.")
    p.add_argument("--qsts-series", default=None, metavar="PATH",
                   help="Real-data series (.parquet) from 'gridsense-data build-series'. Replaces the "
                        "synthetic profile; --qsts-total-steps/--qsts-steps-per-day/--qsts-peak-load "
                        "then do not apply.")
    p.add_argument("--qsts-criterion", default="zero_tolerance",
                   choices=["zero_tolerance", *sorted(DURATION_CRITERIA)],
                   help="zero_tolerance: classic QSTS (first violating step). A duration criterion "
                        "(PRODIST DRP/DRC, EN 50160 weekly) evaluates week by week with PV attribution.")
    p.add_argument("--require-verified-criterion", action="store_true",
                   help="Refuse a duration --qsts-criterion that is still marked to_verify (its numbers "
                        "have not been read in the primary source yet). For runs whose results are cited.")
    p.add_argument("--qsts-windows", type=int, nargs="+", default=None,
                   help="Duration criteria only: compliance windows (weeks) to evaluate; default all.")
    p.add_argument("--qsts-skip-night-baseline", action="store_true",
                   help="Duration criteria only: skip night steps (no lower-side compliance report).")
    p.add_argument("--critical-point-from-series", action="store_true",
                   help="Deterministic/stochastic use the operating point taken from --qsts-series "
                        "(max PV with min load) instead of --load-scale; lambda = installed capacity.")
    p.add_argument("--qsts-network-profiles", action="store_true",
                   help="SimBench grids only: QSTS on the grid's own load and PV profiles (one "
                        "profile per load, 15 min, 2016) - no data transfer. Needs a duration "
                        "--qsts-criterion (use prodist_m8_zero_tolerance for tau = 0).")
    p.add_argument("--qsts-aggregate-load", action="store_true",
                   help="With --qsts-network-profiles: replace the per-load profiles by their weighted "
                        "aggregate on every load (sensitivity; the per-load profiles are the main case).")
    p.add_argument("--run-label", default=None,
                   help="Free label stored in params.run_label (e.g. 'protocol-v1/D-semiurb4-drp').")
    p.add_argument("--qsts-start", default="2016-06-01", help="With --qsts-network-profiles.")
    p.add_argument("--qsts-days", type=int, default=28, help="With --qsts-network-profiles.")
    p.add_argument("--qsts-block-average", type=int, default=None, metavar="MIN",
                   help="Experiment E3: average the series over blocks of MIN minutes (held at the "
                        "original step) to measure the effect of coarser data on the criterion.")
    p.add_argument("--critical-point-rule", default="min_load_high_pv", choices=CRITICAL_POINT_RULES)
    p.add_argument("--critical-point-pv-fraction", type=float, default=0.9)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("-v", "--verbose", action="store_true")
    args = p.parse_args(argv)
    _validate_args(p, args)
    return args


def _validate_args(parser: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    """Reject invalid arguments before any power flow runs (finding R09)."""
    if args.bdgd_source and (args.network or args.network_file):
        parser.error("--bdgd-source cannot be combined with --network or --network-file")
    if not args.bdgd_source and not args.network:
        parser.error("one of --network or --bdgd-source is required")
    if args.bdgd_source and args.bdgd_mv_kv is None:
        parser.error("--bdgd-source needs --bdgd-mv-kv (primary voltage, kV line-to-line)")
    if args.bdgd_source and not Path(args.bdgd_source).exists():
        parser.error(f"--bdgd-source {args.bdgd_source} does not exist")
    if not args.bdgd_source and (args.bdgd_transformer or args.bdgd_mv_kv is not None):
        parser.error("--bdgd-transformer and --bdgd-mv-kv only apply with --bdgd-source")
    if args.nominal_pair is not None:
        if args.framework != "prodist_m8_bt":
            parser.error("--nominal-pair needs --framework prodist_m8_bt")
    checks = [
        (args.load_scale is None or args.load_scale > 0, "--load-scale must be > 0"),
        (args.tolerance > 0, "--tolerance must be > 0"),
        (math.isfinite(args.max_trafo_loading_percent) and args.max_trafo_loading_percent > 0,
         "--max-trafo-loading-percent must be a finite number > 0"),
        (args.source_vm_pu is None or 0.9 <= args.source_vm_pu <= 1.1,
         "--source-vm-pu must be in [0.9, 1.1]"),
        (MIN_PV_POWER_FACTOR <= args.pv_power_factor <= 1.0,
         f"--pv-power-factor must be in [{MIN_PV_POWER_FACTOR}, 1]"),
        (0 < args.mc_alpha < 1, "--mc-alpha must be in (0, 1)"),
        (args.mc_n_scenarios >= 1, "--mc-n-scenarios must be >= 1"),
        (0 < args.mc_adoption_min <= args.mc_adoption_max <= 1,
         "--mc-adoption-min/max must satisfy 0 < min <= max <= 1"),
        (0 <= args.mc_size_dispersion < 1, "--mc-size-dispersion must be in [0, 1)"),
        (args.qsts_total_steps >= 1, "--qsts-total-steps must be >= 1"),
        (args.qsts_steps_per_day >= 1, "--qsts-steps-per-day must be >= 1"),
        (args.qsts_peak_load is None or args.qsts_peak_load > 0, "--qsts-peak-load must be > 0"),
        (args.qsts_series is None or Path(args.qsts_series).is_file(),
         f"--qsts-series {args.qsts_series} does not exist"),
        (not args.critical_point_from_series or args.qsts_series is not None or args.qsts_network_profiles,
         "--critical-point-from-series needs --qsts-series or --qsts-network-profiles"),
        (0 < args.critical_point_pv_fraction <= 1, "--critical-point-pv-fraction must be in (0, 1]"),
        (not args.qsts_aggregate_load or args.qsts_network_profiles,
         "--qsts-aggregate-load only applies with --qsts-network-profiles"),
        (not args.qsts_network_profiles or (args.network or "").startswith("simbench_"),
         "--qsts-network-profiles only applies to SimBench networks"),
        (not args.qsts_network_profiles or args.qsts_criterion != "zero_tolerance",
         "--qsts-network-profiles needs a duration --qsts-criterion (prodist_m8_zero_tolerance for tau = 0)"),
        (not (args.qsts_network_profiles and args.qsts_series),
         "use either --qsts-series or --qsts-network-profiles"),
        (args.qsts_block_average is None or args.qsts_series is not None or args.qsts_network_profiles,
         "--qsts-block-average needs --qsts-series"),
        (args.qsts_windows is None or args.qsts_criterion != "zero_tolerance",
         "--qsts-windows only applies to a duration --qsts-criterion"),
        (args.qsts_backend == "pandapower" or args.qsts_criterion != "zero_tolerance",
         "--qsts-backend torch needs a duration --qsts-criterion (prodist_m8_zero_tolerance for tau = 0)"),
        (args.torch_memory_mb >= 16, "--torch-memory-mb must be >= 16"),
        (not args.require_verified_criterion or args.qsts_criterion == "zero_tolerance"
         or not DURATION_CRITERIA[args.qsts_criterion].to_verify,
         f"--require-verified-criterion: '{args.qsts_criterion}' is still marked to_verify "
         "(see its 'verification' note in duration.py or in the criterion file)"),
        (args.qsts_series is None or args.qsts_peak_load is None,
         "--qsts-peak-load does not apply to --qsts-series (the series is already normalised; "
         "use 'gridsense-data build-series --peak-load')"),
    ]
    for ok, message in checks:
        if not ok:
            parser.error(message)


def _warn_underpowered(args: argparse.Namespace) -> None:
    if "stochastic" not in args.methods:
        return
    needed = min_samples_for_ci(args.mc_alpha)
    if args.mc_n_scenarios < needed:
        logger.warning(
            "--mc-n-scenarios %d < %d: no 95%% CI for the %.0f%% quantile; the "
            "stochastic row will be recorded but not comparable.",
            args.mc_n_scenarios, needed, 100 * args.mc_alpha,
        )


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    logging.basicConfig(
        level=logging.INFO if args.verbose else logging.WARNING,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    _warn_underpowered(args)
    records = _bdgd_records(args) if args.bdgd_source else _study_records(args)
    write_records_to_parquet(records, args.output_dir)
    if args.report_dir:
        write_report(records, args.report_dir)
    failed = [r["method"] for r in records if json.loads(r["raw_value"])["status"] == "error"]
    if failed:
        logger.error("Method(s) %s failed with an unexpected error (rows written).", failed)
        sys.exit(1)


def _bdgd_records(args: argparse.Namespace) -> list[dict]:
    """Build the LV network of each selected BDGD transformer and run the study on it, in process.

    The networks go through the same file registration as ``--network-file`` (a temporary
    pandapower JSON plus sidecar written by ``save_network``), so the SHA-256 recorded with
    each result is that of the converted network. Feeders are named ``bdgd_<id>``, where
    ``<id>`` is the builder's anonymised transformer id unless ``--bdgd-keep-ids``.
    """
    schema = BdgdSchema()
    options = BuildOptions(mv_kv=args.bdgd_mv_kv, lv_kv=args.bdgd_lv_kv, load_factor=args.bdgd_load_factor,
                           vk_percent=args.bdgd_vk_percent, keep_ids=args.bdgd_keep_ids)
    try:
        tables = read_tables(args.bdgd_source, schema)
    except ValueError as exc:
        raise SystemExit(f"--bdgd-source {args.bdgd_source}: {exc}") from None
    ids = args.bdgd_transformer or [str(t) for t in list_transformers(tables, schema)["transformer_id"]]
    ids = list(dict.fromkeys(ids))
    records: list[dict] = []
    with tempfile.TemporaryDirectory(prefix="gridsense_bdgd_") as tmp:
        for tid in ids:
            try:
                net, built = build_lv_network(tables, tid, options, schema)
            except ValueError as exc:
                raise SystemExit(f"BDGD transformer {tid!r}: {exc} (choose transformers with "
                                 "--bdgd-transformer, see 'gridsense-bdgd list')") from None
            name = f"bdgd_{built.transformer_id}"
            path = Path(tmp) / f"{name}.json"
            save_network(net, built, path, source_label=args.bdgd_source_label)
            register_network_file(name, path)
            try:
                records += _study_records(argparse.Namespace(**{**vars(args), "network": name}))
            finally:
                unregister_network(name)
    return records


def _study_records(args: argparse.Namespace) -> list[dict]:
    """Run the selected methods on ``args.network`` and return the Bronze records."""
    common = {"framework": args.framework, "tolerance": args.tolerance}
    if args.pv_power_factor != 1.0:  # unity is every estimator's default: old rows keep their params
        common["pv_power_factor"] = args.pv_power_factor
    qsts_kwargs: dict[str, Any] = {
        **common,
        "total_steps": args.qsts_total_steps,
        "steps_per_day": args.qsts_steps_per_day,
        "profile_seed": args.seed,
        "peak_load_mult": args.qsts_peak_load,
        "criterion": args.qsts_criterion,
    }
    duration_extras: dict[str, Any] = {}
    if args.qsts_criterion != "zero_tolerance":
        duration_extras = {"windows": args.qsts_windows,
                           "baseline_report": not args.qsts_skip_night_baseline}
        if args.qsts_backend == "torch":
            duration_extras.update({"backend": "torch", "device": args.device, "dtype": args.torch_dtype,
                                    "memory_mb": args.torch_memory_mb})
        qsts_kwargs.update(duration_extras)
    qsts_series = None
    snapshot_info: dict[str, Any] | None = None
    three_phase = is_unbalanced_network(NETWORKS[args.network].factory())
    if three_phase and "qsts" in args.methods:
        raise SystemExit("QSTS is not implemented for three-phase networks yet (Phase 7.4 covers "
                         "deterministic and stochastic).")
    if args.load_scale is None:
        args.load_scale = 1.0 if three_phase else DEFAULT_CRITICAL_LOAD_SCALE
    det_scales: dict[str, Any] = {"load_scale": args.load_scale}
    pair_kw: dict[str, Any] = {}   # only set when requested: rows of runs without the option keep their params
    if args.nominal_pair is not None:
        pair_kw["nominal_pair"] = tuple(int(v) for v in args.nominal_pair.split("/"))
    if three_phase:
        det_scales.update({"phase_model": args.phase_model, "source_vm_pu": args.source_vm_pu})
    if pair_kw and "qsts" in args.methods and args.qsts_criterion != "zero_tolerance":
        try:  # a criterion that disagrees with the pair is refused before any power flow
            for_nominal_pair(DURATION_CRITERIA[args.qsts_criterion], args.network, pair_kw["nominal_pair"])
        except ValueError as exc:
            raise SystemExit(str(exc)) from None
    qsts_series_info = None
    real = None
    if args.qsts_series and ("qsts" in args.methods or args.critical_point_from_series):
        from gridsense_sim.datasets import load_series  # needs pyarrow (already required here)

        real = load_series(args.qsts_series)
    if args.qsts_network_profiles:
        from gridsense_sim.datasets.simbench_profiles import network_series

        full_net = make_network(args.network, existing_pv="keep")  # PV sizes weight the PV profile
        own_ts, own_matrix, own_info = network_series(full_net, args.qsts_start, args.qsts_days)
        if args.qsts_aggregate_load:  # sensitivity: every load follows the weighted aggregate
            own_matrix = np.tile(np.asarray(own_ts.load_mult, dtype=float)[:, None], (1, own_matrix.shape[1]))
            own_info = {**own_info, "load_aggregated": True}
            # mark the variant in the series identifier, so the mart and dashboards keep it apart
            own_ts = dataclasses.replace(own_ts, source=f"{own_ts.source}|aggregated_load")
        if args.qsts_block_average:
            own_ts = block_average(own_ts, args.qsts_block_average)
            k = args.qsts_block_average // 15  # SimBench step: 15 min
            m = own_matrix.shape[0] - own_matrix.shape[0] % k
            own_matrix = own_matrix.copy()
            own_matrix[:m] = np.repeat(own_matrix[:m].reshape(-1, k, own_matrix.shape[1]).mean(axis=1), k, axis=0)
        if "qsts" in args.methods:
            qsts_series = own_ts
            qsts_kwargs = {**common, "criterion": args.qsts_criterion, **duration_extras,
                           "load_matrix": own_matrix}
            qsts_series_info = {"series_source": own_ts.source, "network_profiles": own_info,
                                "series_block_average_min": args.qsts_block_average,
                                "load_aggregated": bool(args.qsts_aggregate_load)}
        if args.critical_point_from_series:
            cp = critical_point(own_ts, args.critical_point_rule, args.critical_point_pv_fraction)
            # Per-load state of the critical step: the snapshot sees exactly the load
            # distribution the QSTS sees at that step (load_scale 1.0 on top of it).
            det_scales.update({"load_scale": 1.0, "pv_scale": cp.pv_mult,
                               "load_multipliers": own_matrix[cp.step].tolist()})
            snapshot_info = {"critical_point": cp.to_dict(), "network_profiles": own_info,
                             "per_load_operating_point": True}
    if args.critical_point_from_series and real is not None:
        cp = critical_point(real.series, args.critical_point_rule, args.critical_point_pv_fraction)
        # update, not replace: keep phase_model/source_vm_pu (code review CR-11)
        det_scales.update({"load_scale": cp.load_mult, "pv_scale": cp.pv_mult})
        snapshot_info = {"critical_point": cp.to_dict(),
                         "critical_point_local_time": str(real.local_index[cp.step]),
                         "series_path": str(args.qsts_series),
                         "series_manifest_sha256": real.manifest_sha256}
        logger.info("Snapshot operating point from series: step %d (%s), load %.3f, pv %.3f",
                    cp.step, real.local_index[cp.step], cp.load_mult, cp.pv_mult)
    if three_phase:
        try:  # fail before any power flow, not per method after the network is built
            _reject_unsupported_three_phase({**common, **det_scales, **pair_kw})
        except ValueError as exc:
            raise SystemExit(str(exc)) from None
    if real is not None and "qsts" in args.methods:
        qsts_series = real.series
        if args.qsts_block_average:
            qsts_series = block_average(qsts_series, args.qsts_block_average)
        qsts_kwargs = {**common, "criterion": args.qsts_criterion, **duration_extras}
        qsts_series_info = {
            "series_path": str(args.qsts_series),
            "series_manifest_sha256": real.manifest_sha256,
            "series_source": real.series.source,
            "series_steps_per_day": real.series.steps_per_day,
            "series_n_steps": real.series.n_steps,
            "series_start_local": real.manifest.get("start_local"),
            "series_site": real.manifest.get("target_site", {}).get("name"),
            "series_block_average_min": args.qsts_block_average,
        }
        logger.info("QSTS on real series %s (%s, manifest %s)", args.qsts_series,
                    real.series.source, real.manifest_sha256[:12])
    source_info: dict[str, Any] = {}
    trafo_info: dict[str, Any] = {}
    if args.max_trafo_loading_percent != DEFAULT_MAX_TRAFO_LOADING_PERCENT:
        trafo_info = {"max_trafo_loading_percent": args.max_trafo_loading_percent}
    if args.source_vm_pu is not None and not three_phase:
        # Balanced networks: the override is applied to the network itself, so the three
        # methods and both QSTS backends see the same source (three-phase estimators take
        # it as an argument instead).
        defaults = make_network(args.network, args.existing_pv).ext_grid["vm_pu"].tolist()
        source_info = {"source_vm_pu": args.source_vm_pu, "source_vm_pu_network_default": defaults}

    def network_factory() -> pp.pandapowerNet:
        net = make_network(args.network, args.existing_pv)
        if source_info:
            net.ext_grid["vm_pu"] = args.source_vm_pu
        return net

    rating_info: dict[str, Any] = {}
    rating_kva = _transformer_rating_kva(network_factory)
    if rating_kva is not None:      # protocol v6, H-BR3: the binding constraint is read against this rating
        rating_info = {"transformer_rating_kva": rating_kva}

    return build_records(
        network_name=args.network,
        network_factory=network_factory,
        methods=args.methods,
        run_id=str(uuid.uuid4()),
        run_timestamp=datetime.now(timezone.utc).isoformat(),
        deterministic_kwargs={**common, **det_scales, **pair_kw},
        stochastic_kwargs={
            **common,
            **det_scales,
            "n_scenarios": args.mc_n_scenarios,
            "seed": args.seed,
            "adoption_model": AdoptionModel(
                adoption_fraction=(args.mc_adoption_min, args.mc_adoption_max),
                size_dispersion=args.mc_size_dispersion,
            ),
            **pair_kw,
        },
        qsts_kwargs={**qsts_kwargs, **pair_kw},
        stochastic_alpha=args.mc_alpha,
        include_stochastic_scenarios=args.mc_include_scenarios,
        qsts_series=qsts_series,
        qsts_series_info=qsts_series_info,
        snapshot_info=snapshot_info,
        context_info={**source_info, **trafo_info, "existing_pv": args.existing_pv, "run_label": args.run_label,
                      "network_kind": NETWORKS[args.network].kind,
                      "network_country": NETWORKS[args.network].country,
                      "network_source": NETWORKS[args.network].source, **rating_info},
    )


if __name__ == "__main__":
    main()
