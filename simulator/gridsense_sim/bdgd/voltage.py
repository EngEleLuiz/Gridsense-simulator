"""Brazilian LV nominal systems and the PRODIST Module 8 band tables that go with them.

PRODIST Module 8, Annex 8.A, gives the adequate / precarious / critical voltage
bands per nominal system and per column: line-line and phase-neutral. The same
numbers appear on different bases (202-231 V is the line-line column of the
220/127 V system and the phase-neutral column of the 380/220 V system), so a
band is only meaningful together with its base. Each (system, column) pair has
its own criterion. The built-in ``prodist_m8_drp_drc`` covers the 220 V base;
the 127 V and 380 V ones are JSON files in ``protocol/criteria`` that are not
registered by this package: pass them to the study runner with
``--qsts-criterion-file`` and select them by name with ``--qsts-criterion``.

The builder gives the LV buses the line-line nominal voltage as ``vn_kv``, so a
balanced power flow reports ``vm_pu = V_LL / vn_kv``. A *line-line* column is
therefore exact on that per-unit scale (380 V base at 380/220 V, 220 V base at
220/127 V) and is the default base. A *phase-neutral* column is exact only if
``V_LL / sqrt(3)`` equals the nominal phase-neutral voltage: 380 / sqrt(3) =
219.39 V against 220 V at 380/220 V (0.28 %, about 0.6 V at the band edges, so
the 202-231 V band would read as 201.4-230.4 V), 220 / sqrt(3) = 127.02 V against
127 V at 220/127 V (0.013 %). The phase-neutral base is an explicit option and an
approximation, not the default.

Status
------
* Band edges: read in the text of Annex VIII of REN 956/2021 (third-party
  copy); the ANEEL PDF and Module 8 v14 (REN 1.137/2025) were not read, so
  whether v14 changed Annex 8.A is **unverified**.
* ``TEN_FORN`` code-to-volts table (``TEN_FORN_VOLTS``): read in the ANEEL
  "Manual de Instrucoes da BDGD", revision 2 (effective 2022-01-02), Annex II,
  section 2.17 "Tipo de Tensao (TTEN)", through a mirrored copy. The 2025 edition
  was **not** read, and the domain grew after 2022 (MV and HV codes were added),
  so codes of the 2022 table are assumed, not verified, to be unchanged.
* ``TEN_FORN`` type: the manual (Annex I, UCBT) says the field carries the nominal
  voltage between phases when applicable and between phase and neutral otherwise,
  and does not define "when applicable". The domain has no line-line /
  phase-neutral attribute, so a code has no fixed type: 220 V is line-line at
  220/127 V and phase-neutral at 380/220 V. The check therefore accepts a consumer
  whose ``TEN_FORN`` volts equal either voltage of the system. That the codes
  appear in a given system is **inferred**; 380/220 V was observed in one real
  V11 release, 220/127 V in none.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass

# TEN_FORN domain (TTEN): code -> nominal voltage in volts.
# Source: ANEEL, Manual de Instrucoes da BDGD, revision 2 (effective 2022-01-02),
# Annex II, section 2.17.3, read in a mirrored copy; the 2025 edition was not read.
# The domain grew after 2022 (MV/HV codes 103..109 exist in later converters), so a
# code missing here is "unknown", not invalid. Code 0 is "Nao informado" (not informed).
TEN_FORN_VOLTS: dict[str, float] = {
    "0": 0.0, "1": 110.0, "2": 115.0, "3": 120.0, "4": 121.0, "5": 125.0, "6": 127.0,
    "7": 208.0, "8": 216.0, "9": 216.5, "10": 220.0, "11": 230.0, "12": 231.0, "13": 240.0,
    "14": 254.0, "15": 380.0, "16": 400.0, "17": 440.0, "18": 480.0, "19": 500.0,
    "20": 600.0, "21": 750.0, "22": 1000.0, "23": 2300.0,
}


def ten_forn_volts(code: object) -> float | None:
    """Nominal volts of a ``TEN_FORN`` domain code, or ``None`` when the code is not in the table."""
    return TEN_FORN_VOLTS.get(str(code).strip())


def _code_for_volts(volts: float) -> str:
    return next(code for code, v in TEN_FORN_VOLTS.items() if v == volts)


@dataclass(frozen=True)
class VoltageLevel:
    name: str                       # "line-line/phase-neutral" in volts, e.g. "380/220"
    line_line_kv: float
    phase_neutral_kv: float
    annex_table: str
    criterion_phase_neutral: str    # on the phase-neutral base (approximate on the bus pu scale)
    criterion_line_line: str        # ... on the line-line base
    consumer_codes_status: str

    @property
    def consumer_codes(self) -> tuple[str, str]:
        """``TEN_FORN`` codes of the system's voltages, (phase-neutral, line-line), from ``TEN_FORN_VOLTS``."""
        return (_code_for_volts(round(self.phase_neutral_kv * 1000.0, 6)),
                _code_for_volts(round(self.line_line_kv * 1000.0, 6)))

    def accepts_consumer_code(self, code: object) -> bool:
        """True when the volts of ``code`` equal the line-line or the phase-neutral voltage of this system."""
        volts = ten_forn_volts(code)
        if volts is None:
            return False
        return any(abs(volts - kv * 1000.0) < 1e-6 for kv in (self.line_line_kv, self.phase_neutral_kv))

    def describe_codes(self, codes: Iterable[object]) -> str:
        """Observed ``TEN_FORN`` codes with their volts, e.g. ``"6 (127 V), 99 (not in the table)"``."""
        parts = []
        for code in sorted({str(c).strip() for c in codes}):
            volts = ten_forn_volts(code)
            parts.append(f"{code} (not in the table)" if volts is None else f"{code} ({volts:g} V)")
        return ", ".join(parts)

    @property
    def phase_neutral_pu_error_percent(self) -> float:
        """How far ``V_LL / sqrt(3)`` is from the nominal phase-neutral voltage, in percent."""
        return abs(self.line_line_kv / math.sqrt(3.0) - self.phase_neutral_kv) / self.phase_neutral_kv * 100.0

    def criterion(self, base: str = "line_line") -> str:
        """Criterion name for a base; the default is the line-line base (exact on the bus pu scale)."""
        if base == "phase_neutral":
            return self.criterion_phase_neutral
        if base == "line_line":
            return self.criterion_line_line
        raise ValueError("base must be 'phase_neutral' or 'line_line'.")


LEVELS: tuple[VoltageLevel, ...] = (
    VoltageLevel("380/220", 0.38, 0.22, "Annex 8.A, Table 5", "prodist_m8_drp_drc", "prodist_m8_drp_drc_380v",
                 "380/220 V seen in one real V11 release; code-to-volts mapping from the BDGD manual rev 2 (2022), "
                 "line-line vs phase-neutral type per code inferred and unverified"),
    VoltageLevel("220/127", 0.22, 0.127, "Annex 8.A, Table 4", "prodist_m8_drp_drc_127v", "prodist_m8_drp_drc",
                 "code-to-volts mapping from the BDGD manual rev 2 (2022); type per code inferred and unverified: "
                 "no 127/220 V release was inspected"),
)

def level_for_line_line_kv(kv: float, tolerance: float = 1e-6) -> VoltageLevel | None:
    """The supported nominal system with this line-line voltage in kV, or ``None``."""
    for level in LEVELS:
        if abs(level.line_line_kv - kv) <= tolerance:
            return level
    return None


__all__ = ["LEVELS", "TEN_FORN_VOLTS", "VoltageLevel", "level_for_line_line_kv", "ten_forn_volts"]
