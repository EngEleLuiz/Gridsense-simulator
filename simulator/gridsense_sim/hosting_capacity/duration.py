"""Duration-based voltage criteria for QSTS hosting capacity (review finding C7).

A zero-tolerance QSTS only reports the worst instant of a series, which
is what a snapshot study already does. The regulations that define
voltage quality are *statistical over a week of 10-minute readings*:

* **ANEEL PRODIST, Module 8** -- each measurement uses 1008 valid
  10-minute readings (one week). A reading is *adequate*, *precarious*
  or *critical* according to bands around the reference voltage. The
  relative durations DRP (precarious) and DRC (critical) must stay at or
  below 3 % and 0.5 % (DRP_M, DRC_M).
* **EN 50160** -- in each week 95 % of the 10-minute means must lie in
  Un +-10 %, and *all* of them in Un +10 % / -15 %. The 5 % allowance
  therefore only relaxes the *lower* side: for overvoltage (the PV side)
  no 10-minute mean may exceed +10 %.

Attribution to PV
-----------------
Each constraint is split by the side that new PV can make worse:

* upper voltage and *PV-attributable* overload (loading above both the
  rating and the no-PV loading of that element, i.e. reverse-flow driven)
  grow with PV and determine the hosting capacity;
* lower voltage and forward overload are load-driven: PV can only
  improve them, so they are reported as the *baseline compliance* of the
  network and never block the search. Readings that already violate the
  upper side without PV are counted as baseline, and PV may not make the
  count worse than ``max(regulatory allowance, baseline count)`` (the
  base-relative rule of Jain et al., NREL 2019).

Both PV-side event families are monotone in the PV penetration
``lambda``: a step that violates at ``lambda`` violates at any larger
value. Each step therefore has thresholds ``lambda^P_t <= lambda^C_t``
(leaving the adequate band; becoming critical) and ``lambda^T_t``
(PV-attributable overload). The weekly hosting capacity is the
*first exceedance*::

    HC_w = sup { lambda : for every lambda' <= lambda,
                 #precarious(lambda') <= A_P, #critical(lambda') <= A_C,
                 #overload(lambda')   <= A_T }

which :func:`weekly_capacity` computes exactly from the thresholds by a
single sweep (counts only change at thresholds).

Band edges here are per unit of nominal voltage. The PRODIST values are
Annex 8.A of Module 8 (adequate 202-231 V, precarious 191-202 / 231-233 V,
critical outside, on the 220 V base); the evidence level is stated in the
``verification`` text of each criterion (read in the REN 956/2021 text; the
v14 file of REN 1.137/2025 was not read).

Inequality convention (Annex 8.A, read in the text): the adequate band is
inclusive at both ends, the precarious band is inclusive at its outer edge
(``191 <= V < 202`` and ``231 < V <= 233``), critical is strict
(``V < 191`` or ``V > 233``). The search code implements it as
``precarious iff V > adequate_hi`` / ``V < adequate_lo`` and
``critical iff V > critical_hi`` / ``V < critical_lo``, with a numerical
tolerance of 1e-6 pu (0.0002 V at 220 V).
"""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass, field, fields, replace
from pathlib import Path
from typing import Literal

from .limits import limits_for

EventKind = Literal["precarious", "critical", "thermal"]


@dataclass(frozen=True)
class DurationCriterion:
    """A voltage-quality criterion over a window of fixed-length readings.

    Attributes:
        adequate_lo_pu, adequate_hi_pu: Adequate band.
        critical_lo_pu, critical_hi_pu: Beyond these a reading is critical;
            between them and the adequate band it is precarious. Equal
            edges mean there is no precarious band on that side.
        upper_precarious_max, upper_critical_max: Allowed fraction of the
            window's readings in the upper precarious / critical band.
        lower_precarious_max, lower_critical_max: Same for the lower side
            (baseline compliance only; PV never makes it worse).
        thermal_max: Allowed fraction of readings with a PV-attributable
            overload (0 = instantaneous thermal limit).
        reading_minutes: Length of one regulatory reading.
        window_days: Length of the compliance window.
        reference: The regulation the numbers come from.
        to_verify: ``True`` until every number has been read in the primary
            source (the regulation itself, in the revision in force).
        verification: What has been checked so far, against which document
            and when. Free text, stored with every result.

    How the PRODIST criteria count against the text of Module 8 (Section 8.1,
    items 26.2, 26.5, 26.6, 28): the arithmetic matches (1008 readings of
    10 min = 168 h, DRP <= 3 %, DRC <= 0.5 %, i.e. 30 and 5 allowed readings
    of 1008, edges as in the module docstring). Documented departures, none of
    them a silent change of a number:

    * a reading counts when the *worst bus* of the voltage scope violates
      (any-bus count), not per consumer on its worst phase (item 26.5):
      conservative, and the per-bus counts are reported next to it;
    * every 168-h window must comply (the eventual-measurement rule of item
      26.7), whereas permanent measurement uses the monthly mean of the
      windows (item 26.6): stricter than the text for permanent measurement;
    * the baseline relief (``max(allowance, baseline count)``) is a project
      extension from the hosting-capacity literature, not part of PRODIST;
    * no interval is purged or replaced (items 26.3 and 87): a step whose
      power flow does not converge, or an isolated bus, counts as critical;
    * thresholds carry a numerical tolerance of 1e-6 pu (negligible).
    """

    name: str
    adequate_lo_pu: float
    adequate_hi_pu: float
    critical_lo_pu: float
    critical_hi_pu: float
    upper_precarious_max: float
    upper_critical_max: float
    lower_precarious_max: float
    lower_critical_max: float
    thermal_max: float = 0.0
    reading_minutes: int = 10
    window_days: int = 7
    reference: str = ""
    to_verify: bool = False
    verification: str = ""

    def __post_init__(self) -> None:
        if not (self.critical_lo_pu <= self.adequate_lo_pu < self.adequate_hi_pu <= self.critical_hi_pu):
            raise ValueError(f"{self.name}: bands must satisfy crit_lo <= adeq_lo < adeq_hi <= crit_hi.")
        for f in (self.upper_precarious_max, self.upper_critical_max, self.lower_precarious_max,
                  self.lower_critical_max, self.thermal_max):
            if not 0.0 <= f < 1.0:
                raise ValueError(f"{self.name}: allowed fractions must be in [0, 1).")
        if self.reading_minutes <= 0 or self.window_days <= 0:
            raise ValueError(f"{self.name}: reading_minutes and window_days must be positive.")

    @property
    def has_upper_precarious_band(self) -> bool:
        return self.critical_hi_pu > self.adequate_hi_pu

    @staticmethod
    def allowed(fraction: float, n_readings: int) -> int:
        """Largest count that keeps ``count / n_readings <= fraction``."""
        return math.floor(fraction * n_readings + 1e-9)

    def readings_per_window(self) -> int:
        return self.window_days * 24 * 60 // self.reading_minutes

    def to_dict(self) -> dict:
        return asdict(self)


_M8_EVIDENCE = (
    "Confirmed-primary for REN 956/2021 Module 8 (v13 PDF read via the Internet Archive snapshot of the "
    "ANEEL file, 2025-09-24; read on 2026-12-05): Annex 8.A tables 4 and 5, items 26.2/26.5/26.6/28/87; "
    "v14 (REN 1.137/2025) PDF NOT read, inferred unchanged for Annex 8.A and items 18-28/79-88 from the "
    "amending act text (its Art. 5 rewrites items 171, 172, 173(e), 180, 180-A, 181, 214, 216, 219, 220, 220-A, 225, 226 and 227 and the Annex 8.B tables, none of 18-28, 79-88 or Annex 8.A). Inequality signs "
    "read in the text: adequate inclusive at both ends, precarious outer edge inclusive, critical strict. "
    "Which table column is line-line and which phase-neutral is inferred from the nominal designation "
    "(the tables do not label them). Sources: https://www2.aneel.gov.br/cedoc/aren2021956_prodist_modulo_8_v13.pdf "
    "(archive snapshot 2025-09-24) and https://www2.aneel.gov.br/cedoc/ren20251137.pdf (archive snapshot 2025-11-29)"
)

DURATION_CRITERIA: dict[str, DurationCriterion] = {
    "prodist_m8_drp_drc": DurationCriterion(
        name="prodist_m8_drp_drc",
        adequate_lo_pu=202 / 220, adequate_hi_pu=231 / 220,
        critical_lo_pu=191 / 220, critical_hi_pu=233 / 220,
        upper_precarious_max=0.03, upper_critical_max=0.005,
        lower_precarious_max=0.03, lower_critical_max=0.005,
        reference="ANEEL PRODIST Module 8 (Annex VIII of REN 956/2021): Annex 8.A, Table 4, 220/127 V "
                  "system, line-line column on a 220 V base (also the phase-neutral column of Table 5, "
                  "380/220 V): adequate 202-231 V, precarious 191-202 and 231-233 V, critical outside; "
                  "items 26.2 (1008 10-min readings = 168 h), 26.5 (nlp/nlc = worst phase), 28 (DRP <= 3 %, "
                  "DRC <= 0.5 %). Each 168-h window must comply (eventual measurement, item 26.7); "
                  "permanent measurement uses the monthly mean of the windows (item 26.6), which is less "
                  "strict. Departures from the text: see the DurationCriterion docstring",
        to_verify=False,
        verification=_M8_EVIDENCE,
    ),
    "en50160_weekly": DurationCriterion(
        name="en50160_weekly",
        adequate_lo_pu=0.90, adequate_hi_pu=1.10,
        critical_lo_pu=0.85, critical_hi_pu=1.10,
        upper_precarious_max=0.0, upper_critical_max=0.0,
        lower_precarious_max=0.05, lower_critical_max=0.0,
        reference="EN 50160: 95 % of weekly 10-min means within Un +-10 %, all within +10 %/-15 % "
                  "(upper side: no 10-min mean above +10 %)",
        to_verify=True,
        verification="Not checked against the text of EN 50160 (the standard is not open access)",
    ),
    "prodist_m8_zero_tolerance": DurationCriterion(
        name="prodist_m8_zero_tolerance",
        adequate_lo_pu=202 / 220, adequate_hi_pu=231 / 220,
        critical_lo_pu=202 / 220, critical_hi_pu=231 / 220,
        upper_precarious_max=0.0, upper_critical_max=0.0,
        lower_precarious_max=0.0, lower_critical_max=0.0,
        reference="Project reference arm, not a regulatory criterion: the PRODIST adequate band "
                  "(Annex 8.A, Table 4 line-line / Table 5 phase-neutral, 202-231 V on a 220 V base, "
                  "Annex VIII of REN 956/2021) with no duration allowance (tau_bar = 0), for measuring "
                  "what the DRP/DRC duration criterion changes. The zero allowance is a project "
                  "construct; PRODIST (item 28) allows DRP <= 3 % and DRC <= 0.5 %",
        to_verify=False,
        verification="Band of prodist_m8_drp_drc. " + _M8_EVIDENCE + ". The zero allowance is a project construct, not in the regulation",
    ),
}


def get_criterion(name: str | DurationCriterion) -> DurationCriterion:
    if isinstance(name, DurationCriterion):
        return name
    try:
        return DURATION_CRITERIA[name]
    except KeyError:
        raise KeyError(f"Unknown duration criterion {name!r}; known: {sorted(DURATION_CRITERIA)}") from None


def for_nominal_pair(
    criterion: DurationCriterion, network_name: str, nominal_pair: tuple[int, int]
) -> DurationCriterion:
    """The criterion with its adequate band read from a PRODIST Module 8 nominal pair.

    The band comes from :func:`.limits.limits_for` with the ``prodist_m8_bt``
    framework, the same lookup the deterministic search uses, so one pair
    means one band in every method. The criterion keeps everything else it
    defines (allowances, reading length, window, thermal share): a criterion
    file decides the duration criterion, the pair decides only the voltage band.

    ``PRODIST_M8_BT_BY_NOMINAL`` stores the adequate band only, not the
    precarious and critical edges. A side without a precarious band
    (``critical == adequate``) takes the pair's edge for both. A side that has
    one is kept only when its adequate edge already is the pair's edge (for
    example ``prodist_m8_drp_drc`` under ``127/220``, or the 380 V criterion
    file under ``220/380``); otherwise the pair cannot be applied without
    inventing the outer edge, and the combination is refused rather than
    letting one of the two be dropped silently.

    The name records whether the band was replaced: a pair that changes the
    band returns the criterion as ``<name>@<pair>`` (it is not the named
    criterion any more); a pair whose band equals the criterion's returns the
    criterion unchanged, name included, so its results stay in the tables that
    match on that name.

    Raises:
        ValueError: the pair and a precarious band of the criterion disagree,
            or the pair is not mapped (from ``limits_for``).
    """
    band = limits_for(network_name, "prodist_m8_bt", tuple(nominal_pair))
    tol = 1e-9
    new: dict[str, float] = {}
    for side, key, adequate, critical, edge in (
        ("lower", "lo", criterion.adequate_lo_pu, criterion.critical_lo_pu, band.v_min_pu),
        ("upper", "hi", criterion.adequate_hi_pu, criterion.critical_hi_pu, band.v_max_pu),
    ):
        if abs(critical - adequate) <= tol:          # no precarious band on this side
            new[f"adequate_{key}_pu"] = edge
            new[f"critical_{key}_pu"] = edge
        elif abs(adequate - edge) > tol:
            raise ValueError(
                f"Criterion '{criterion.name}' has a precarious band on the {side} side with its adequate edge at "
                f"{adequate:.6f} pu, but the nominal pair {nominal_pair[0]}/{nominal_pair[1]} has {edge:.6f} pu. "
                "The pair stores the adequate band only, so its outer (critical) edge cannot be derived. Use a "
                "criterion whose adequate band is the pair's (e.g. a --qsts-criterion-file written for that pair, "
                "see protocol/criteria/), or a criterion without a precarious band, or drop --nominal-pair."
            )
    suffix = band.framework.removeprefix("prodist_m8_bt")          # "@220/380" or "@230/400-transfer"
    transfer = suffix.endswith("-transfer")
    if all(abs(getattr(criterion, k) - v) <= tol for k, v in new.items()):
        # The pair leaves the band as it is: the criterion stays the named one, so a run made with the pair
        # is still read as that criterion by everything that matches results on the criterion name.
        return replace(criterion, to_verify=True) if transfer and not criterion.to_verify else criterion
    note = (f" Voltage band replaced by the Module 8 adequate band of nominal pair {nominal_pair[0]}/"
            f"{nominal_pair[1]} ({band.framework}); allowances, reading length and window unchanged.")
    return replace(criterion, name=f"{criterion.name}{suffix}", **new,
                   to_verify=criterion.to_verify or transfer,
                   verification=criterion.verification + note)


def criterion_from_dict(spec: dict) -> DurationCriterion:
    """Build a criterion from a plain mapping (e.g. a JSON file); unknown keys are an error."""
    known = {f.name for f in fields(DurationCriterion)}
    unknown = sorted(set(spec) - known)
    if unknown:
        raise ValueError(f"Unknown criterion field(s) {unknown}; allowed: {sorted(known)}")
    return DurationCriterion(**spec)


def register_criterion(criterion: DurationCriterion, *, replace: bool = False) -> DurationCriterion:
    """Add a criterion to :data:`DURATION_CRITERIA` (Phase 8.3).

    The built-in criteria cannot be replaced silently: results cite a criterion
    by name, so one name must always mean the same numbers.
    """
    if criterion.name in DURATION_CRITERIA and not replace:
        if DURATION_CRITERIA[criterion.name] == criterion:
            return criterion
        raise ValueError(f"Criterion {criterion.name!r} is already registered with different values.")
    DURATION_CRITERIA[criterion.name] = criterion
    return criterion


def unverified(names) -> list[str]:
    """The criteria among ``names`` that are still marked ``to_verify`` (sorted, unique)."""
    return sorted({n for n in names if n in DURATION_CRITERIA and DURATION_CRITERIA[n].to_verify})


def load_criterion_file(path: str | Path) -> list[DurationCriterion]:
    """Register the criterion (or list of criteria) defined in a JSON file."""
    spec = json.loads(Path(path).read_text(encoding="utf-8"))
    items = spec if isinstance(spec, list) else [spec]
    return [register_criterion(criterion_from_dict(item)) for item in items]


@dataclass
class WeekThresholds:
    """PV-side thresholds collected for one compliance window.

    Lists hold the thresholds of steps whose event occurs below ``cap``
    (a threshold of 0 means the reading already violates without PV);
    every other step has its thresholds at or above ``cap``.
    """

    n_readings: int
    cap: float
    precarious: list[float] = field(default_factory=list)  # leaving the adequate band
    critical: list[float] = field(default_factory=list)
    thermal: list[float] = field(default_factory=list)


@dataclass(frozen=True)
class WeeklyOutcome:
    lambda_max: float
    bounded: bool
    binding: EventKind | None
    counts_at_exceedance: dict[str, int]
    allowances: dict[str, int]
    baseline_counts: dict[str, int]


def weekly_capacity(th: WeekThresholds, criterion: DurationCriterion) -> WeeklyOutcome:
    """Exact first-exceedance capacity of one window from its thresholds.

    ``bounded=False`` means no exceedance below ``th.cap`` (capacity >= cap).
    """
    n = th.n_readings
    base = {
        "precarious": sum(1 for x in th.precarious if x <= 0.0),
        "critical": sum(1 for x in th.critical if x <= 0.0),
        "thermal": sum(1 for x in th.thermal if x <= 0.0),
    }
    # Baseline readings that are already critical are not precarious.
    base_prec_only = max(0, base["precarious"] - base["critical"])
    allow = {
        "precarious": max(criterion.allowed(criterion.upper_precarious_max, n), base_prec_only),
        "critical": max(criterion.allowed(criterion.upper_critical_max, n), base["critical"]),
        "thermal": max(criterion.allowed(criterion.thermal_max, n), base["thermal"]),
    }
    events: list[tuple[float, str]] = (
        [(x, "precarious") for x in th.precarious]
        + [(x, "critical") for x in th.critical]
        + [(x, "thermal") for x in th.thermal]
    )
    events.sort(key=lambda e: e[0])
    n_any = n_crit = n_therm = 0
    i = 0
    while i < len(events):
        theta = events[i][0]
        while i < len(events) and events[i][0] == theta:
            kind = events[i][1]
            if kind == "precarious":
                n_any += 1
            elif kind == "critical":
                n_crit += 1
            else:
                n_therm += 1
            i += 1
        n_prec = max(0, n_any - n_crit)
        violated: EventKind | None = None
        if n_crit > allow["critical"]:
            violated = "critical"
        elif n_therm > allow["thermal"]:
            violated = "thermal"
        elif n_prec > allow["precarious"]:
            violated = "precarious"
        if violated is not None:
            return WeeklyOutcome(
                lambda_max=max(0.0, theta), bounded=True, binding=violated,
                counts_at_exceedance={"precarious": n_prec, "critical": n_crit, "thermal": n_therm},
                allowances=allow, baseline_counts=base,
            )
    return WeeklyOutcome(
        lambda_max=th.cap, bounded=False, binding=None,
        counts_at_exceedance={"precarious": max(0, n_any - n_crit), "critical": n_crit,
                              "thermal": n_therm},
        allowances=allow, baseline_counts=base,
    )


__all__ = [
    "DURATION_CRITERIA", "DurationCriterion", "EventKind", "WeekThresholds", "WeeklyOutcome",
    "criterion_from_dict", "get_criterion", "load_criterion_file", "register_criterion", "unverified",
    "weekly_capacity",
]
