"""Turn a named extra arm of the panel (``benchmark_panel.extra_arms``) into a criterion for the benchmark evaluator.

The evaluator (:mod:`gridsense_sim.benchmark_evaluator`) knows only a pandapower network and a
:class:`~gridsense_sim.benchmark_evaluator.CriterionConfig`; an arm is expressed through that configuration alone
(``name``, band, and for a duration run the duration criterion), so the evaluator never learns where a network came from.
This module is separate from :mod:`gridsense_sim.benchmark_panel` because the rule module must import no evaluator code.

The common criterion that applies to every network is :data:`~gridsense_sim.benchmark_evaluator.MAIN`; an arm is always an
additional criterion with a different name and is never a replacement of it.
"""

from __future__ import annotations

from typing import Any

from .benchmark_evaluator import MAIN, CriterionConfig
from .hosting_capacity.duration import get_criterion
from .hosting_capacity.timeseries import TimeSeries


def main_criterion_name() -> str:
    """Name of the common criterion that applies to every network of the panel."""
    return MAIN.name


def arm_config(arm: dict[str, Any], *, series: TimeSeries | None = None, kind: str = "deterministic") -> CriterionConfig:
    """The :class:`CriterionConfig` of an extra arm.

    ``kind="deterministic"`` applies the arm band (``band_min_pu``, ``band_max_pu``) in the deterministic search.
    ``kind="weekly"`` runs the duration criterion named by ``arm["criterion"]`` on ``series``: the band and allowances are
    those of that criterion, and the weekly mode reads neither a band nor a load scale nor loading limits from the
    configuration, so none is set here (see :func:`executed_band`).
    """
    if arm.get("kind") != "extra":
        raise ValueError(f"arm {arm.get('name')!r} is not an extra arm (kind={arm.get('kind')!r}).")
    if arm["name"] == MAIN.name:
        raise ValueError(f"an extra arm must not be named like the main criterion ({MAIN.name!r}).")
    if kind == "deterministic":
        return CriterionConfig(name=arm["name"], v_min_pu=float(arm["band_min_pu"]), v_max_pu=float(arm["band_max_pu"]))
    if kind == "weekly":
        return CriterionConfig(name=arm["name"], kind="weekly", duration_criterion=arm["criterion"], series=series)
    raise ValueError("kind must be 'deterministic' or 'weekly'.")


def executed_band(arm: dict[str, Any]) -> tuple[float, float]:
    """The adequate band the evaluator applies for ``arm``: that of its duration criterion, else the arm's own band."""
    if arm.get("criterion"):
        crit = get_criterion(str(arm["criterion"]))
        return crit.adequate_lo_pu, crit.adequate_hi_pu
    return float(arm["band_min_pu"]), float(arm["band_max_pu"])


def arm_rationale(arm: dict[str, Any]) -> str | None:
    """The arm rationale followed by the band edges that are executed, read from the criterion object and not typed."""
    text = arm.get("rationale")
    if not arm.get("criterion"):
        return text
    lo, hi = executed_band(arm)
    note = (f"Executed by the evaluator: duration criterion '{arm['criterion']}', adequate band {lo:.4f} to {hi:.4f} pu "
            f"(edges {lo!r} and {hi!r}); the arm's band_min_pu {arm['band_min_pu']!r} and band_max_pu "
            f"{arm['band_max_pu']!r} are the protocol v6 framework band and are not applied in the weekly run.")
    return f"{text} {note}" if text else note


__all__ = ["arm_config", "arm_rationale", "executed_band", "main_criterion_name"]
