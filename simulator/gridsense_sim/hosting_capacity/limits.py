"""Voltage/thermal criteria that define a hosting-capacity violation.

Design (review finding C2)
--------------------------
The criterion is a *named regulatory framework*, never an anonymous
pair of numbers, because the frameworks are not interchangeable:

``ansi_c84_range_a`` (0.95-1.05 pu)
    ANSI C84.1 Range A, steady-state service voltage. Used for the
    transmission test cases (case14/39/57/118).
``prodist_m8_bt`` (0.92-1.05 pu)
    ANEEL PRODIST Modulo 8, Annex 8.A (Annex VIII of REN 956/2021),
    Table 4/5, "adequada" range for LV (202-231 V on a 220 V base; read in
    the REN 956/2021 text on 2026-12-05; REN 1.137/2025 read on 2026-12-06, it does not
    touch Annex 8.A; per-nominal bands: :data:`PRODIST_M8_BT_BY_NOMINAL`).
    **Known deviation, kept for continuity of frozen results:** the upper
    edge 1.05 = 231/220 is exact, but the lower edge 0.92 is a rounding of
    the regulation's 202/220 = 0.9182 (117/127 = 0.9213 and 350/380 =
    0.9211 on the other bases), i.e. 0.0018 pu stricter on the lower side.
    At unity power factor PV only raises voltage, so the lower edge decides
    the baseline feasibility; at pf<1 it is checked at every PV level and
    could bind.
    Changing it would change published numbers, so it is a decision for a
    new protocol version, not a fix. The duration criteria in :mod:`.duration`
    use the exact edges.
``en50160_envelope`` (0.90-1.10 pu)
    EN 50160 +-10%. The standard is weekly and statistical on the
    *lower* side only: 95 % of the 10-min means within Un +-10 % and all
    of them within Un +10 %/-15 %. On the *upper* side (the PV side)
    every 10-min mean must stay at or below +10 %, so an instantaneous
    +10 % check is the right test for overvoltage *if* the simulated
    step represents a 10-min mean; it is too strict only for the lower
    side. Flagged :attr:`CriterionKind.STATISTICAL` so every result
    carries the caveat. Source status (``to_verify=True``): corroborated, not
    confirmed, by a vendor technical sheet (TSE006 rev 2.1, Oct 1997) on the
    1994 edition; the standard itself was NOT read. The full weekly criterion is
    ``en50160_weekly`` in :mod:`.duration` (Phase 7.1, finding C7).

The per-network *default* framework below reproduces the behaviour of
the original module exactly (no silent change of published numbers);
pass ``framework=`` explicitly to switch.

Cross-layer consistency: ``transform/seeds/network_voltage_limits.csv``
must hold the same default limits; ``tests/test_hc_cross_layer.py``
fails if they drift apart.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class CriterionKind(str, Enum):
    """Whether a voltage band is meant for instantaneous or statistical use."""

    INSTANTANEOUS = "instantaneous"
    STATISTICAL = "statistical"


@dataclass(frozen=True)
class NetworkLimits:
    """Limits that define a violation for one study.

    Attributes:
        v_min_pu, v_max_pu: Voltage band applied to buses in scope.
        max_line_loading_percent, max_trafo_loading_percent: Thermal limits.
            100 % is an engineering assumption: Module 8 defines no loading
            criterion, so these limits have no regulatory source (they bind
            several results, which is why the protocol-v5 skeleton, not yet frozen,
            sweeps the transformer limit with ``--max-trafo-loading-percent``).
        framework: Name of the regulatory framework the band comes from.
        kind: Instantaneous vs statistical (see module docstring).
        voltage_levels_kv: If set, only buses at these nominal voltages
            are voltage-checked (e.g. ``(0.4,)`` for cigre_lv, so the
            20 kV MV buses -- not customer service points -- are not
            judged by an LV criterion). ``None`` means every level.
    """

    v_min_pu: float
    v_max_pu: float
    max_line_loading_percent: float = 100.0   # engineering assumption, no Module 8 source
    max_trafo_loading_percent: float = 100.0  # engineering assumption, no Module 8 source
    framework: str = "custom"
    kind: CriterionKind = CriterionKind.INSTANTANEOUS
    voltage_levels_kv: tuple[float, ...] | None = None

    def __post_init__(self) -> None:
        if not 0.0 < self.v_min_pu < 1.0 < self.v_max_pu:
            raise ValueError(
                f"Voltage band must satisfy 0 < v_min < 1 < v_max, got "
                f"[{self.v_min_pu}, {self.v_max_pu}]."
            )
        if self.max_line_loading_percent <= 0 or self.max_trafo_loading_percent <= 0:
            raise ValueError("Thermal limits must be positive.")


@dataclass(frozen=True)
class VoltageFramework:
    """A named voltage band from a standard or regulation.

    Attributes:
        reference: Where the band comes from.
        to_verify: ``True`` until the band has been checked against the
            text of the regulation or standard (regulation values are data
            with a source and a verification flag).
        verification: What was read to clear (or not clear) ``to_verify``.
    """

    name: str
    v_min_pu: float
    v_max_pu: float
    kind: CriterionKind
    reference: str
    to_verify: bool = True
    verification: str = ""


FRAMEWORKS: dict[str, VoltageFramework] = {
    "ansi_c84_range_a": VoltageFramework(
        "ansi_c84_range_a", 0.95, 1.05, CriterionKind.INSTANTANEOUS,
        "ANSI C84.1, Range A (service voltage)",
        to_verify=True,
        verification="ANSI C84.1 not read; edition and table unverified",
    ),
    "prodist_m8_bt": VoltageFramework(
        "prodist_m8_bt", 0.92, 1.05, CriterionKind.INSTANTANEOUS,
        "ANEEL PRODIST Modulo 8, Annex 8.A (Annex VIII of REN 956/2021), Tables 4/5, faixa adequada BT "
        "202-231 V on 220 V = 0.9182-1.05 pu; lower edge kept at 0.92 (known deviation, frozen results); "
        "REN 1.137/2025 (21 Oct 2025, in force 30 Oct 2025) does not amend Annex 8.A",
        to_verify=False,
        verification=(
            "Annex 8.A (Annex VIII of REN 956/2021), Tables 4 and 5, read in the Module 8 v13 PDF "
            "(Internet Archive snapshot of the ANEEL file, 2025-09-24) on 2026-12-05; REN 1.137/2025 "
            "Art. 5 read on 2026-12-06: it rewrites other Module 8 items and the Annex 8.B tables, not "
            "Annex 8.A (no consolidated v14 PDF found). Lower edge 0.92 vs 202/220 = 0.9182 "
            "is a known deviation kept for continuity of frozen results"
        ),
    ),
    "en50160_envelope": VoltageFramework(
        "en50160_envelope", 0.90, 1.10, CriterionKind.STATISTICAL,
        "EN 50160, +-10% (95% of 10-min means per week)",
        to_verify=True,
        verification=(
            "Corroborated, not confirmed: vendor technical sheet TSE006 rev 2.1 (Oct 1997) describing the "
            "1994 edition: 95 % of 10-min means per week within Un +/-10 %, Nn/N <= 5 %, counted while "
            "within Un -15 %; the standard itself (current edition EN 50160:2010+A3:2019), its clause and "
            "the 100 % limit were NOT read"
        ),
    ),
}

@dataclass(frozen=True)
class NominalBand:
    """PRODIST Module 8 adequate band of one LV nominal pair, from volts.

    Annex 8.A prints two unlabelled columns separated by "/". Reading them as
    phase-neutral / line-line follows the nominal designation (inferred, not
    printed). The per-unit band for the simulated buses uses the **line-line**
    column, since the networks carry a line-line ``vn_kv``. Edges are computed
    from volts, never rounded.
    """

    nominal_pair_v: tuple[int, int]      # (phase-neutral, line-line)
    line_adequate_v: tuple[float, float]  # adequate band, line-line column
    neutral_adequate_v: tuple[float, float]  # adequate band, phase-neutral column
    source: str
    regulatory: bool = True

    @property
    def v_min_pu(self) -> float:
        return self.line_adequate_v[0] / self.nominal_pair_v[1]

    @property
    def v_max_pu(self) -> float:
        return self.line_adequate_v[1] / self.nominal_pair_v[1]


# Adequate band per nominal pair, Module 8 Annex 8.A (read in v13; REN 1.137/2025
# does not amend the annex). Adequate is inclusive at both ends. The precarious
# and critical bands are not used by the solver and are not stored here.
PRODIST_M8_BT_BY_NOMINAL: dict[tuple[int, int], NominalBand] = {
    (127, 220): NominalBand(
        (127, 220), (202.0, 231.0), (117.0, 133.0),
        "Annex 8.A Table 4 (220/127 V): 202-231 V and 117-133 V",
    ),
    (220, 380): NominalBand(
        (220, 380), (350.0, 399.0), (202.0, 231.0),
        "Annex 8.A Table 5 (380/220 V): 350-399 V and 202-231 V",
    ),
    # TRANSFER FRAMEWORK, NOT REGULATORY. 230/400 V is not listed in Annex 8.A
    # (nearest: Table 5 380/220 and Table 9 230/115). The 220/380 relative band
    # of the line-line column (350/380 to 399/380) is applied to 400 V. It is a
    # modelling assumption for European 0.4 kV networks judged by a Brazilian
    # criterion and must be reported as such.
    (230, 400): NominalBand(
        (230, 400), (400.0 * 350.0 / 380.0, 400.0 * 399.0 / 380.0),
        (230.0 * 202.0 / 220.0, 230.0 * 231.0 / 220.0),
        "transfer of Annex 8.A Table 5 (350/380, 399/380 pu) to 400 V; NOT in the regulation",
        regulatory=False,
    ),
}


NETWORK_DEFAULT_FRAMEWORK: dict[str, str] = {
    "case14": "ansi_c84_range_a",
    "case39": "ansi_c84_range_a",
    "case57": "ansi_c84_range_a",
    "case118": "ansi_c84_range_a",
    "cigre_lv": "en50160_envelope",
    # Phase 7.3 panel: German LV grids (European networks -> EN 50160 default)
    "kerber_landnetz": "en50160_envelope",
    "kerber_vorstadt": "en50160_envelope",
    "simbench_lv_rural1": "en50160_envelope",
    "simbench_lv_semiurb4": "en50160_envelope",
    "simbench_lv_urban6": "en50160_envelope",
    "lv_schutterwald": "en50160_envelope",
    "ieee_european_lv_offpeak": "en50160_envelope",
    "ieee_european_lv_onpeak": "en50160_envelope",
}

NETWORK_VOLTAGE_LEVELS_KV: dict[str, tuple[float, ...] | None] = {
    "cigre_lv": (0.4,),
    "kerber_landnetz": (0.4,),
    "kerber_vorstadt": (0.4,),
    "simbench_lv_rural1": (0.4,),
    "simbench_lv_semiurb4": (0.4,),
    "simbench_lv_urban6": (0.4,),
    "lv_schutterwald": (0.4,),
    "ieee_european_lv_offpeak": (0.416,),
    "ieee_european_lv_onpeak": (0.416,),
}


def limits_for(
    network_name: str,
    framework: str | None = None,
    nominal_pair: tuple[int, int] | None = None,
) -> NetworkLimits:
    """Return the limits for ``network_name`` under ``framework``.

    Args:
        network_name: A registered network key.
        framework: A key of :data:`FRAMEWORKS`; ``None`` uses the
            network's default from :data:`NETWORK_DEFAULT_FRAMEWORK`.
        nominal_pair: (phase-neutral V, line-line V), e.g. ``(220, 380)``.
            Only with the ``prodist_m8_bt`` framework: the band is then the
            one of that pair from :data:`PRODIST_M8_BT_BY_NOMINAL` (framework
            name ``prodist_m8_bt@220/380``). Without it the legacy band
            0.92-1.05 is returned, unchanged, so frozen protocols keep their
            numbers.

    Raises:
        ValueError: unknown network or framework, or a ``nominal_pair``
            not in :data:`PRODIST_M8_BT_BY_NOMINAL` (or combined with another
            framework). Deliberately no
            fallback -- judging a new network by the wrong band
            silently is the bug this module exists to prevent.
    """
    if network_name not in NETWORK_DEFAULT_FRAMEWORK:
        raise ValueError(
            f"No hosting-capacity limits registered for network '{network_name}'. "
            f"Add it to NETWORK_DEFAULT_FRAMEWORK in hosting_capacity/limits.py "
            f"(and to transform/seeds/network_voltage_limits.csv)."
        )
    key = framework or NETWORK_DEFAULT_FRAMEWORK[network_name]
    if nominal_pair is not None:
        if key != "prodist_m8_bt":
            raise ValueError(
                f"nominal_pair applies only to 'prodist_m8_bt', not '{key}'."
            )
        pair = tuple(nominal_pair)
        band = PRODIST_M8_BT_BY_NOMINAL.get(pair)  # type: ignore[arg-type]
        if band is None:
            raise ValueError(
                f"No PRODIST Module 8 band mapped for nominal pair {pair}. "
                f"Mapped: {sorted(PRODIST_M8_BT_BY_NOMINAL)}."
            )
        suffix = "" if band.regulatory else "-transfer"
        return NetworkLimits(
            v_min_pu=band.v_min_pu,
            v_max_pu=band.v_max_pu,
            framework=f"prodist_m8_bt@{pair[0]}/{pair[1]}{suffix}",
            kind=CriterionKind.INSTANTANEOUS,
            voltage_levels_kv=NETWORK_VOLTAGE_LEVELS_KV.get(network_name),
        )
    try:
        fw = FRAMEWORKS[key]
    except KeyError as exc:
        raise ValueError(
            f"Unknown voltage framework '{key}'. Known: {sorted(FRAMEWORKS)}."
        ) from exc
    return NetworkLimits(
        v_min_pu=fw.v_min_pu,
        v_max_pu=fw.v_max_pu,
        framework=fw.name,
        kind=fw.kind,
        voltage_levels_kv=NETWORK_VOLTAGE_LEVELS_KV.get(network_name),
    )


# Backwards-compatible view: network -> default limits.
NETWORK_LIMITS: dict[str, NetworkLimits] = {
    name: limits_for(name) for name in NETWORK_DEFAULT_FRAMEWORK
}
