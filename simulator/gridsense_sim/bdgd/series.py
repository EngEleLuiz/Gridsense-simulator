"""A QSTS load series for a BDGD feeder from the typical curves of ``CRVCRG``.

What is built
-------------
For one day type (a value of ``TIP_DIA``) every consumer of the feeder gets a 96-step (15 min) shape from its
typical curve, scaled by its own energy, in per unit of the nominal load the loader gave it::

    mean_i   = annual energy_i / 8760 h                   (the loader's own energy, kWh -> kW)
    nominal_i = mean_i / lf_i                              (the loader's "nominal load = peak" convention)
    u_i(t)   = lf_i * POT_t / mean_t(POT)                  (per unit of nominal_i, 96 steps)
    P_i(t)   = nominal_i * u_i(t)                          (mean over the day = mean_i, exactly)

``lf_i`` is the load factor the loader used for the consumer: mean / peak of its typical curve over **all** day
types of that curve, or ``--load-factor`` when it has none. The shape is scale-free (``POT`` is divided by its own
mean), so the unit of ``POT_xx`` does not matter. Because the loader's peak is taken over every day type, the
peak of ``u_i`` on the chosen day is generally not 1: it is ``lf_i * max(POT) / mean(POT)`` of that day (above 1
when the chosen day has a higher peak-to-mean ratio than the average of all day types). The energy is exact; the
peak is not forced.

The file format
---------------
The study option ``--qsts-series`` reads the Phase 7 series file (:func:`gridsense_sim.datasets.series.load_series`):
one **aggregate** ``load_mult`` and one ``pv_mult`` per step, applied to every load. That format has no per-load
column, so the file written here holds the aggregate ``sum_i nominal_i u_i(t) / sum_i nominal_i`` and takes the PV
column, the calendar and the horizon from an existing series file (``--pv-from``); the 96-step day is repeated over
that horizon. The per-load matrix ``u_i(t)`` (96 x number of loads, same order as ``net.load``) is written next to
it as ``<stem>.per_load.parquet`` for the day the study accepts a per-load matrix from a file; the study
script does not read it yet.
"""

from __future__ import annotations

import copy
import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandapower as pp
import pandas as pd

from ..datasets.base import DatasetError
from ..datasets.series import RealSeries, _canonical_sha, _digest_arrays, load_series, save_series
from ..hosting_capacity.timeseries import TimeSeries
from .builder import HOURS_PER_YEAR, BdgdBuildError, BuildOptions, BuildReport, build_lv_network
from .reader import to_number
from .schema import BdgdSchema

STEPS_PER_DAY = 96
LOAD_DATASET = "bdgd_typical_curves"
LOAD_FLOOR = 1e-3        # TimeSeries needs a strictly positive load_mult; same floor as the Phase 7 builder

SCALING_RULE = (
    "u_i(t) = lf_i * POT_t / mean(POT) in per unit of the nominal load (nominal = annual energy / 8760 h / lf_i); "
    "mean of P_i over the day = annual energy / 8760 h; peak not forced to the nominal load")
ASSUMPTIONS = (
    "typical curves of a customer class, not measurements of the consumer",
    "one day type for the whole horizon: no seasonality, no weekday/weekend mix",
    "annual energy only; the monthly profile is ignored",
    "the 96-step day is repeated for every day of the horizon of the PV series",
    "POT_xx used as a shape only (divided by its own mean); its unit is not needed and was not verified",
    "no PV, voltage or demand-response effect on the load; no random component",
)


class BdgdSeriesError(ValueError):
    """The typical curves cannot give the series asked for; the message says what to change."""


@dataclass
class ConsumerSeries:
    """Result of :func:`build_consumer_series` (one 96-step day)."""

    day_type: str
    per_unit: np.ndarray            # (96, n_loads): P_i(t) / nominal_i, columns in the order of net.load
    nominal_mw: np.ndarray          # (n_loads,)
    load_mult_day: np.ndarray       # (96,): sum_i nominal_i u_i(t) / sum_i nominal_i
    flat: np.ndarray                # (n_loads,) bool: flat series at the load factor, no typical curve used
    counts: dict = field(default_factory=dict)


def day_types(tables: dict[str, pd.DataFrame], schema: BdgdSchema | None = None) -> list[str]:
    """The day types present in ``CRVCRG`` (values of ``TIP_DIA``), sorted."""
    schema = schema or BdgdSchema()
    curves = tables.get(schema.load_curves)
    if curves is None or schema.curve_day_type not in curves:
        return []
    return sorted({str(v) for v in curves[schema.curve_day_type]} - {""})


def _curve_shapes(tables: dict[str, pd.DataFrame], schema: BdgdSchema, day_type: str,
                  codes: set[str]) -> dict[str, np.ndarray]:
    """Validated 96-value curve of each code for the day type; codes without a record are absent."""
    curves = tables[schema.load_curves]
    if len(schema.curve_values) != STEPS_PER_DAY:
        raise BdgdSeriesError(f"The schema lists {len(schema.curve_values)} curve columns; {STEPS_PER_DAY} "
                              "(quarter hours) are needed.")
    missing = [c for c in schema.curve_values if c not in curves]
    if missing:
        raise BdgdSeriesError(f"Layer {schema.load_curves} lacks {len(missing)} curve column(s) such as "
                              f"{missing[:3]}; check the names with 'gridsense-bdgd inspect' and --schema.")
    rows = curves[(curves[schema.curve_day_type] == day_type) & curves[schema.id].isin(codes)]
    dup = rows[schema.id].duplicated(keep=False)
    if dup.any():
        raise BdgdSeriesError(
            f"{int(rows.loc[dup, schema.id].nunique())} curve code(s) used by the feeder have more than one "
            f"{schema.load_curves} record for day type {day_type!r}; keep one record per "
            f"({schema.id}, {schema.curve_day_type}) in the source.")
    values = pd.concat([to_number(rows[c]) for c in schema.curve_values], axis=1).to_numpy(dtype=float)
    nan = ~np.isfinite(values).all(axis=1)
    if nan.any():
        raise BdgdSeriesError(
            f"{int(nan.sum())} curve(s) used by the feeder for day type {day_type!r} have a blank or non-numeric "
            f"quarter-hour value; fix them in {schema.load_curves} (a gap is not filled).")
    if (values < 0).any():
        raise BdgdSeriesError(f"{int((values < 0).any(axis=1).sum())} curve(s) used by the feeder for day type "
                              f"{day_type!r} have a negative quarter-hour value.")
    zero = ~(values.mean(axis=1) > 0)
    if zero.any():
        raise BdgdSeriesError(f"{int(zero.sum())} curve(s) used by the feeder for day type {day_type!r} are zero in "
                              "every quarter hour; a shape cannot be derived from them.")
    return {str(code): v for code, v in zip(rows[schema.id], values)}


def build_consumer_series(
    tables: dict[str, pd.DataFrame],
    transformer_id: str,
    options: BuildOptions,
    day_type: str,
    *,
    schema: BdgdSchema | None = None,
    flat_without_curve: bool = False,
) -> tuple[pp.pandapowerNet, BuildReport, ConsumerSeries]:
    """Build the network with the loader and one 96-step day per load of it (see the module docstring).

    Raises:
        BdgdSeriesError: unknown day type, a consumer without a curve for it (unless ``flat_without_curve``),
            or a used curve that is duplicated, has a blank value or is all zero.
        BdgdBuildError: the loader refuses the network (as in ``gridsense-bdgd build``).
    """
    schema = schema or BdgdSchema()
    net, report = build_lv_network(tables, transformer_id, options, schema)
    known = day_types(tables, schema)
    if not known:
        raise BdgdSeriesError(f"Layer {schema.load_curves} with a {schema.curve_day_type} column is needed to name "
                              "a day type; the source has none.")
    if day_type not in known:
        raise BdgdSeriesError(f"Unknown day type {day_type!r}; {schema.curve_day_type} has {known}.")
    inputs = report.load_inputs
    codes = np.array(inputs["curve_code"], dtype=object)
    lf = np.array(inputs["load_factor"], dtype=float)
    kwh = np.array(inputs["annual_kwh"], dtype=float)
    nominal_mw = net.load["p_mw"].to_numpy(dtype=float)
    if len(codes) != len(nominal_mw) or not np.allclose(kwh / HOURS_PER_YEAR / lf / 1000.0, nominal_mw, rtol=1e-9):
        raise BdgdBuildError("The loader's nominal loads do not match its recorded energy and load factors; "
                             "the series cannot be mapped onto the loads.")
    shapes = _curve_shapes(tables, schema, day_type, {str(c) for c in codes if c})
    flat = np.array([c not in shapes for c in codes], dtype=bool)
    if flat.any() and not flat_without_curve:
        raise BdgdSeriesError(
            f"{int(flat.sum())} of {len(flat)} consumer(s) have no {schema.load_curves} curve for day type "
            f"{day_type!r}; pass flat_without_curve=True (--flat-without-curve) to give them a flat series at "
            "their load factor, or complete the curves.")
    per_unit = np.empty((STEPS_PER_DAY, len(codes)))
    for k, code in enumerate(codes):
        per_unit[:, k] = lf[k] if flat[k] else lf[k] * shapes[code] / shapes[code].mean()
    load_mult_day = per_unit @ nominal_mw / nominal_mw.sum()
    counts = {
        "consumers_of_transformer": int(inputs["consumers_of_transformer"]),
        "consumers_in_series": int(len(codes)),
        "consumers_with_curve": int((~flat).sum()),
        "consumers_without_curve_flat": int(flat.sum()),
        "consumers_without_any_curve_in_layer": int(len(codes) - sum(inputs["has_typical_curve"])),
        "consumers_dropped_zero_load": int(inputs["zero_load_consumers"]),
        "consumers_dropped_not_in_network": int(report.counts["consumers_not_in_network"]),
        "consumers_peak_above_nominal": int((per_unit.max(axis=0) > 1.0 + 1e-12).sum()),
    }
    return net, report, ConsumerSeries(day_type, per_unit, nominal_mw, load_mult_day, flat, counts)


def to_real_series(cs: ConsumerSeries, pv: RealSeries, report: BuildReport, *, flat_without_curve: bool,
                   options: BuildOptions) -> RealSeries:
    """The Phase 7 series object: the aggregate day repeated over the horizon of ``pv``, with ``pv``'s PV column."""
    ts = pv.series
    if ts.steps_per_day != STEPS_PER_DAY or ts.n_steps % STEPS_PER_DAY:
        raise BdgdSeriesError(f"The PV series has {ts.steps_per_day} steps per day and {ts.n_steps} steps; "
                              f"{STEPS_PER_DAY} per day and whole days are needed (build it with 96 steps/day).")
    days = ts.n_steps // STEPS_PER_DAY
    load_mult = np.tile(cs.load_mult_day, days)
    floored = int((load_mult < LOAD_FLOOR).sum())
    load_mult = np.maximum(load_mult, LOAD_FLOOR)
    pv_mult = np.asarray(ts.pv_mult, dtype=float)
    manifest = copy.deepcopy(pv.manifest)
    for key in ("created_at_utc", "manifest_sha256", "diagnostics", "warnings", "arrays_sha256", "load"):
        manifest.pop(key, None)
    manifest["created_at_utc"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    manifest["load"] = {
        "dataset": LOAD_DATASET, "kind": "load_typical_curve", "day_type": cs.day_type,
        "scaling_rule": SCALING_RULE, "assumptions": list(ASSUMPTIONS),
        "flat_without_curve": bool(flat_without_curve), "steps_per_day": STEPS_PER_DAY, "resolution_min": 15,
        "n_loads": int(cs.per_unit.shape[1]), "counts": cs.counts,
        "transformer_id": report.transformer_id, "build_options": asdict(options),
        "per_load_arrays_sha256": _digest_arrays(cs.per_unit), "pv_series_manifest_sha256": pv.manifest_sha256,
    }
    manifest["diagnostics"] = {
        "load_mult_min": float(load_mult.min()), "load_mult_max": float(load_mult.max()),
        "load_mult_mean": float(load_mult.mean()), "pv_capacity_factor": float(pv_mult.mean()),
    }
    manifest["warnings"] = ["typical-curve sensitivity case: not a validation against measured load"]
    if floored:
        manifest["warnings"].append(f"{floored} step(s) with no aggregate demand floored at {LOAD_FLOOR}")
    manifest["arrays_sha256"] = _digest_arrays(load_mult, pv_mult)
    manifest = json.loads(json.dumps(manifest, sort_keys=True, default=str))
    manifest["manifest_sha256"] = _canonical_sha({k: v for k, v in manifest.items() if k != "created_at_utc"})
    out = TimeSeries(load_mult=load_mult, pv_mult=pv_mult, steps_per_day=STEPS_PER_DAY, start_step=0,
                     source=f"real:{LOAD_DATASET}+{manifest['pv']['dataset']}",
                     manifest_sha256=manifest["manifest_sha256"])
    return RealSeries(out, pv.local_index, manifest)


def write_series(cs: ConsumerSeries, real: RealSeries, path: str | Path) -> tuple[Path, Path]:
    """Write ``<path>.parquet`` (+ manifest, by the Phase 7 writer) and ``<stem>.per_load.parquet``."""
    series_path = save_series(real, path)
    per_load = series_path.with_name(series_path.stem + ".per_load.parquet")
    frame = pd.DataFrame(cs.per_unit, columns=[f"load_{k:04d}" for k in range(cs.per_unit.shape[1])])
    frame.index.name = "step_of_day"
    frame.to_parquet(per_load)
    return series_path, per_load


def build_series_file(
    tables: dict[str, pd.DataFrame], transformer_id: str, options: BuildOptions, day_type: str,
    pv_from: str | Path, out: str | Path, *, schema: BdgdSchema | None = None, flat_without_curve: bool = False,
) -> dict:
    """Everything the CLI does: build, write, read the file back through ``load_series``; returns the summary."""
    try:
        pv = load_series(pv_from)
    except (DatasetError, OSError) as exc:
        raise BdgdSeriesError(f"Cannot read the PV series {pv_from}: {exc}") from exc
    _, report, cs = build_consumer_series(tables, transformer_id, options, day_type, schema=schema,
                                          flat_without_curve=flat_without_curve)
    real = to_real_series(cs, pv, report, flat_without_curve=flat_without_curve, options=options)
    path, per_load = write_series(cs, real, out)
    back = load_series(path)               # the file is only reported once the study's own reader accepts it
    return {"series": str(path), "per_load_matrix": str(per_load), "day_type": day_type,
            "steps_per_day": STEPS_PER_DAY, "resolution_min": 15, "n_steps": back.series.n_steps,
            "flat_without_curve": flat_without_curve, "counts": cs.counts,
            "manifest_sha256": back.manifest_sha256, "scaling_rule": SCALING_RULE, "assumptions": list(ASSUMPTIONS)}


__all__ = ["ASSUMPTIONS", "SCALING_RULE", "STEPS_PER_DAY", "BdgdSeriesError", "ConsumerSeries",
           "build_consumer_series", "build_series_file", "day_types", "to_real_series", "write_series"]
