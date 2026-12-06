"""Statistics for comparing hosting capacities.

What each number can and cannot say
-----------------------------------
**Measurement resolution.** Every capacity is the lower end of a bisection
bracket of width ``tolerance`` (0.01 in the protocols). Two capacities that
differ by no more than that are a tie: :func:`relative_effect` reports the
difference and whether it is distinguishable.

**Weekly distribution (QSTS).** The annual capacity is the *minimum* of the
weekly capacities. A minimum hangs on one week, and resampling does not fix
that: the bootstrap is not consistent for an extreme order statistic. So the
minimum is reported together with how much it depends on the critical week
(the gap to the second-lowest week), and resampling is used only for
quantiles (p10, p50), with a circular block bootstrap because consecutive
weeks share weather and season. These intervals describe variability *within*
the simulated year; they say nothing about other weather years.

**Across networks.** With a handful of networks, the per-network relative
differences, their median and their range are the result. A Wilcoxon
signed-rank test is reported for completeness with its sample size: with
``n = 7`` the smallest attainable two-sided p-value is 2 / 2**7 = 0.016, and
with ``n = 3`` it is 0.25, so a non-significant outcome is no evidence of
equality.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Mapping, Sequence

import numpy as np


@dataclass(frozen=True)
class Effect:
    """Difference between two capacities, ``a`` relative to the reference ``b``."""

    a: float
    b: float
    difference: float              # a - b, in lambda
    relative: float                # (a - b) / b
    resolution: float              # the larger of the two search tolerances
    distinguishable: bool          # |a - b| > resolution

    def to_dict(self) -> dict:
        return asdict(self)


def relative_effect(a: float, b: float, tolerance_a: float = 0.01, tolerance_b: float | None = None) -> Effect:
    """Effect of ``a`` relative to ``b`` (``b`` is the reference, e.g. the baseline run).

    Each capacity lies in ``[value, value + tolerance)``, so the difference of
    the true thresholds lies within ``tolerance`` of the reported difference;
    anything at or below that is reported as not distinguishable.
    """
    if not (math.isfinite(a) and math.isfinite(b)):
        raise ValueError("Both capacities must be finite (censored searches have no capacity).")
    if b <= 0:
        raise ValueError("The reference capacity must be positive.")
    tol = max(tolerance_a, tolerance_a if tolerance_b is None else tolerance_b)
    diff = a - b
    return Effect(a, b, diff, diff / b, tol, abs(diff) > tol + 1e-12)


@dataclass(frozen=True)
class WeeklySummary:
    """Distribution of the weekly capacities of one QSTS run."""

    n_weeks: int                   # weeks with an exceedance (a capacity)
    n_censored: int                # weeks without one (only a lower bound)
    minimum: float
    second_lowest: float | None
    gap_to_second: float | None    # second_lowest - minimum: how much the result hangs on one week
    relative_gap: float | None     # gap / minimum
    critical_week: int             # position in the sequence passed in
    p10: float
    p50: float
    p90: float

    def to_dict(self) -> dict:
        return asdict(self)


def weekly_summary(weekly_lambdas: Sequence[float], n_censored: int = 0) -> WeeklySummary:
    """Summary of the weekly capacities; ``weekly_lambdas`` holds only weeks with an exceedance."""
    x = np.asarray(weekly_lambdas, dtype=float)
    if x.size == 0 or not np.all(np.isfinite(x)):
        raise ValueError("Need at least one finite weekly capacity.")
    order = np.sort(x)
    second = float(order[1]) if x.size > 1 else None
    gap = None if second is None else second - float(order[0])
    return WeeklySummary(
        n_weeks=int(x.size), n_censored=int(n_censored), minimum=float(order[0]),
        second_lowest=second, gap_to_second=gap,
        relative_gap=None if gap is None or order[0] <= 0 else gap / float(order[0]),
        critical_week=int(np.argmin(x)),
        p10=float(np.percentile(x, 10)), p50=float(np.percentile(x, 50)), p90=float(np.percentile(x, 90)),
    )


def block_bootstrap_quantile(weekly_lambdas: Sequence[float], q: float = 0.10, *, block: int = 4,
                             n_boot: int = 2000, confidence: float = 0.95, seed: int = 0) -> dict:
    """Percentile interval of a quantile of the weekly capacities (circular block bootstrap).

    Args:
        weekly_lambdas: Weekly capacities in chronological order.
        q: Quantile in (0, 1). The minimum is deliberately not offered (see module docstring).
        block: Block length in weeks (4 keeps roughly one month of autocorrelation together).
        n_boot, confidence, seed: Resampling controls; the seed makes the interval reproducible.

    Returns:
        ``{"q", "point", "low", "high", "confidence", "n", "block", "n_boot"}``.
    """
    x = np.asarray(weekly_lambdas, dtype=float)
    n = x.size
    if not 0.0 < q < 1.0:
        raise ValueError("q must be in (0, 1); the bootstrap is not valid for the minimum.")
    if n < 8:
        raise ValueError("Need at least 8 weekly capacities for a block bootstrap.")
    if not 1 <= block <= n // 2:
        raise ValueError("block must be between 1 and half the number of weeks.")
    rng = np.random.default_rng(seed)
    n_blocks = math.ceil(n / block)
    starts = rng.integers(0, n, size=(n_boot, n_blocks))
    idx = (starts[:, :, None] + np.arange(block)[None, None, :]) % n
    samples = x[idx.reshape(n_boot, -1)[:, :n]]
    stats = np.percentile(samples, 100 * q, axis=1)
    half = (1.0 - confidence) / 2.0
    return {"q": q, "point": float(np.percentile(x, 100 * q)),
            "low": float(np.quantile(stats, half)), "high": float(np.quantile(stats, 1.0 - half)),
            "confidence": confidence, "n": int(n), "block": block, "n_boot": n_boot}


BOOTSTRAP_METHOD = "percentile bootstrap, iid resampling of scenarios with replacement"
_BOOT_CHUNK = 2_000_000          # cap on the resampled values held in memory at once


def bootstrap_quantile_ci(values: Sequence[float], q: float = 0.10, *, n_boot: int = 2000,
                          confidence: float = 0.95, seed: int = 0) -> dict:
    """Percentile bootstrap interval of the q-quantile of independent scenario capacities.

    The point estimate is the inverse-ECDF quantile (type 1), the one the stochastic
    study uses, so ``+inf`` (a censored scenario) is allowed and never interpolated.
    Use :func:`block_bootstrap_quantile` for the autocorrelated weekly capacities of a
    QSTS run; this one assumes the scenarios are independent draws.

    Returns:
        ``{"method", "q", "point", "low", "high", "width", "confidence", "n", "n_boot", "seed"}``;
        ``width`` is ``high - low`` (``inf`` when a bound is censored).
    """
    x = np.asarray(values, dtype=float)
    n = int(x.size)
    if not 0.0 < q < 1.0:
        raise ValueError("q must be in (0, 1).")
    if not 0.0 < confidence < 1.0:
        raise ValueError("confidence must be in (0, 1).")
    if n < 8:
        raise ValueError(f"Need at least 8 scenario capacities for a bootstrap interval, got {n}; "
                         "report the value with an n < 30 caveat instead.")
    if np.isnan(x).any():
        raise ValueError("Scenario capacities must not be NaN (censored scenarios are +inf).")
    if n_boot < 100:
        raise ValueError("n_boot must be at least 100.")
    rng = np.random.default_rng(seed)
    step = max(1, _BOOT_CHUNK // n)
    stats = np.empty(n_boot)
    for start in range(0, n_boot, step):
        rows = min(step, n_boot - start)
        stats[start:start + rows] = np.percentile(x[rng.integers(0, n, size=(rows, n))], 100 * q,
                                                  axis=1, method="inverted_cdf")
    half = (1.0 - confidence) / 2.0
    low = float(np.quantile(stats, half, method="inverted_cdf"))
    high = float(np.quantile(stats, 1.0 - half, method="inverted_cdf"))
    return {"method": BOOTSTRAP_METHOD, "q": q, "point": float(np.percentile(x, 100 * q, method="inverted_cdf")),
            "low": low, "high": high, "width": high - low, "confidence": confidence, "n": n,
            "n_boot": int(n_boot), "seed": int(seed)}


_SIZE_GRID = (8, 10, 15, 20, 30, 40, 60, 80, 100, 150, 200, 300, 500, 750, 1000, 1500, 2000, 3000, 5000)


def default_sizes(n_total: int) -> list[int]:
    """Subsample sizes of a convergence curve: a fixed grid below ``n_total``, then ``n_total``."""
    return [s for s in _SIZE_GRID if s < n_total] + [int(n_total)]


def convergence_curve(values: Sequence[float], q: float = 0.10, *, sizes: Sequence[int] | None = None,
                      n_boot: int = 2000, confidence: float = 0.95, seed: int = 0,
                      n_repeats: int = 20) -> list[dict]:
    """The q-quantile and its bootstrap interval width as a function of the number of scenarios.

    For each size ``n`` below the full sample, ``n_repeats`` subsamples of ``n`` scenarios are
    drawn without replacement and each gets a :func:`bootstrap_quantile_ci`; the row holds the
    mean of the point, the bounds and the width over the repeats (the full sample is a single
    repeat). Averaging over repeats keeps the width a smooth function of ``n``. Every draw is
    seeded from ``(seed, n, repeat)``, so the table is reproducible.

    Returns one dict per size, ascending: ``n``, ``point``, ``low``, ``high``, ``width``,
    ``n_total``, ``n_repeats``, ``n_boot``, ``confidence``, ``seed``, ``method``.
    """
    x = np.asarray(values, dtype=float)
    n_total = int(x.size)
    grid = sorted({int(s) for s in (default_sizes(n_total) if sizes is None else sizes)})
    if not grid or grid[0] < 8 or grid[-1] > n_total:
        raise ValueError(f"sizes must lie in [8, {n_total}] (the number of scenarios available).")
    if n_repeats < 1:
        raise ValueError("n_repeats must be at least 1.")
    out = []
    for n in grid:
        reps = 1 if n == n_total else n_repeats
        res = []
        for r in range(reps):
            rng = np.random.default_rng([seed, n, r])
            sub = x if n == n_total else x[rng.choice(n_total, size=n, replace=False)]
            res.append(bootstrap_quantile_ci(sub, q, n_boot=n_boot, confidence=confidence,
                                             seed=int(rng.integers(0, 2**31 - 1))))
        out.append({"n": n, "point": float(np.mean([e["point"] for e in res])),
                    "low": float(np.mean([e["low"] for e in res])),
                    "high": float(np.mean([e["high"] for e in res])),
                    "width": float(np.mean([e["width"] for e in res])), "n_total": n_total,
                    "n_repeats": reps, "n_boot": int(n_boot), "confidence": confidence, "seed": int(seed),
                    "method": BOOTSTRAP_METHOD})
    return out


@dataclass(frozen=True)
class PairedSummary:
    """Paired comparison of two conditions across networks (``a`` relative to ``b``)."""

    n: int
    relative: dict                 # network -> (a - b) / b
    median_relative: float
    min_relative: float
    max_relative: float
    n_positive: int
    n_negative: int
    n_ties: int                    # pairs not distinguishable at the search resolution
    wilcoxon_p: float | None       # exact two-sided; None when undefined (n < 1 non-tied pair)
    smallest_attainable_p: float | None

    def to_dict(self) -> dict:
        return asdict(self)


def paired_summary(a: Mapping[str, float], b: Mapping[str, float], tolerance: float = 0.01) -> PairedSummary:
    """Compare condition ``a`` with reference ``b`` on the networks they share."""
    keys = sorted(set(a) & set(b))
    if not keys:
        raise ValueError("No network in common.")
    eff = {k: relative_effect(float(a[k]), float(b[k]), tolerance) for k in keys}
    rel = np.array([eff[k].relative for k in keys])
    clear = [k for k in keys if eff[k].distinguishable]
    diffs = np.array([eff[k].difference for k in clear])
    p = attainable = None
    if len(clear) >= 1:
        from scipy.stats import wilcoxon

        attainable = 2.0 / 2 ** len(clear)
        if len(clear) >= 2 or diffs.size == 1:
            try:
                p = float(wilcoxon(diffs, alternative="two-sided", method="exact").pvalue)
            except ValueError:
                p = None
    return PairedSummary(
        n=len(keys), relative={k: eff[k].relative for k in keys},
        median_relative=float(np.median(rel)), min_relative=float(rel.min()), max_relative=float(rel.max()),
        n_positive=int(sum(eff[k].difference > 0 for k in clear)),
        n_negative=int(sum(eff[k].difference < 0 for k in clear)),
        n_ties=len(keys) - len(clear), wilcoxon_p=p, smallest_attainable_p=attainable,
    )


def resolution_bias(capacity_by_block_minutes: Mapping[int, float], reference_minutes: int,
                    tolerance: float = 0.01) -> dict[int, Effect]:
    """Relative bias of a capacity computed on block-averaged data, ``b(w)``.

    ``capacity_by_block_minutes`` maps a block length ``w`` (minutes) to the
    capacity obtained on the series averaged over ``w``; the entry at
    ``reference_minutes`` (the criterion's own reading length) is the reference::

        b(w) = (lambda(w) - lambda(ref)) / lambda(ref)

    A positive value means that coarser data overstate the capacity.
    """
    if reference_minutes not in capacity_by_block_minutes:
        raise ValueError(f"No capacity at the reference resolution ({reference_minutes} min).")
    ref = float(capacity_by_block_minutes[reference_minutes])
    return {int(w): relative_effect(float(v), ref, tolerance)
            for w, v in sorted(capacity_by_block_minutes.items()) if int(w) != reference_minutes}


KENDALL_VARIANT = "Kendall tau-b (ties: exact equality of the values; tied pairs shrink the denominator)"


def competition_ranks(values: Mapping[str, float]) -> dict[str, int]:
    """Rank 1 = largest value; equal values share the best rank ("1224" ranking)."""
    return {k: 1 + sum(1 for w in values.values() if w > v) for k, v in values.items()}


def _tied_pairs(values: Sequence[float]) -> int:
    counts: dict[float, int] = {}
    for v in values:
        counts[v] = counts.get(v, 0) + 1
    return sum(c * (c - 1) // 2 for c in counts.values())


def kendall_tau_b(a: Mapping[str, float], b: Mapping[str, float]) -> dict:
    """Kendall tau-b between two capacity rankings of the networks they share.

    Ties (equal capacities) are handled by tau-b, so a ranking with ties is neither
    broken arbitrarily nor counted as discordant. ``tau`` is ``None`` when it is undefined:
    fewer than 2 common networks, or all values of one ranking equal.

    Returns:
        ``{"tau", "n", "networks", "tied_pairs_a", "tied_pairs_b", "variant"}``.
    """
    keys = sorted(set(a) & set(b))
    xa = [float(a[k]) for k in keys]
    xb = [float(b[k]) for k in keys]
    tau = None
    if len(keys) >= 2 and len(set(xa)) > 1 and len(set(xb)) > 1:
        from scipy.stats import kendalltau

        tau = float(kendalltau(xa, xb, variant="b").statistic)
    return {"tau": tau, "n": len(keys), "networks": keys, "tied_pairs_a": _tied_pairs(xa),
            "tied_pairs_b": _tied_pairs(xb), "variant": KENDALL_VARIANT}


__all__ = [
    "BOOTSTRAP_METHOD", "KENDALL_VARIANT", "competition_ranks", "kendall_tau_b", "Effect", "PairedSummary", "WeeklySummary", "block_bootstrap_quantile",
    "bootstrap_quantile_ci", "convergence_curve", "default_sizes", "paired_summary",
    "relative_effect", "resolution_bias", "weekly_summary",
]
