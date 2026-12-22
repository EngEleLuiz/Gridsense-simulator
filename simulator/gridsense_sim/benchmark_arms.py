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
from .hosting_capacity.timeseries import TimeSeries


def main_criterion_name() -> str:
    """Name of the common criterion that applies to every network of the panel."""
    return MAIN.name


def arm_config(arm: dict[str, Any], *, series: TimeSeries | None = None, kind: str = "deterministic") -> CriterionConfig:
    """The :class:`CriterionConfig` of an extra arm.

    ``kind="deterministic"`` applies the arm band (``band_min_pu``, ``band_max_pu``) in the deterministic search.
    ``kind="weekly"`` runs the duration criterion named by ``arm["criterion"]`` (its own band and allowances) on ``series``.
    """
    if arm.get("kind") != "extra":
        raise ValueError(f"arm {arm.get('name')!r} is not an extra arm (kind={arm.get('kind')!r}).")
    if arm["name"] == MAIN.name:
        raise ValueError(f"an extra arm must not be named like the main criterion ({MAIN.name!r}).")
    if kind == "deterministic":
        return CriterionConfig(name=arm["name"], v_min_pu=float(arm["band_min_pu"]), v_max_pu=float(arm["band_max_pu"]))
    if kind == "weekly":
        return CriterionConfig(name=arm["name"], kind="weekly", duration_criterion=arm["criterion"], series=series,
                               v_min_pu=float(arm["band_min_pu"]), v_max_pu=float(arm["band_max_pu"]))
    raise ValueError("kind must be 'deterministic' or 'weekly'.")


__all__ = ["arm_config", "main_criterion_name"]
