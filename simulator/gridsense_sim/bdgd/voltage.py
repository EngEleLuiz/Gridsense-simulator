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
* ``TEN_FORN`` codes: 380/220 V observed in one real V11 release; the 127/220 V
  convention is **inferred and unverified** (no such release was inspected).
  The code domain table is a secondary source.
"""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class VoltageLevel:
    name: str                       # "line-line/phase-neutral" in volts, e.g. "380/220"
    line_line_kv: float
    phase_neutral_kv: float
    annex_table: str
    criterion_phase_neutral: str    # on the phase-neutral base (approximate on the bus pu scale)
    criterion_line_line: str        # ... on the line-line base
    consumer_codes: tuple[str, str]  # TEN_FORN codes: (phase-neutral, line-line)
    consumer_codes_status: str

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
                 ("10", "15"), "observed in one real V11 release (code table from a secondary source)"),
    VoltageLevel("220/127", 0.22, 0.127, "Annex 8.A, Table 4", "prodist_m8_drp_drc_127v", "prodist_m8_drp_drc",
                 ("6", "10"), "inferred, unverified: no 127/220 V release was inspected"),
)

def level_for_line_line_kv(kv: float, tolerance: float = 1e-6) -> VoltageLevel | None:
    """The supported nominal system with this line-line voltage in kV, or ``None``."""
    for level in LEVELS:
        if abs(level.line_line_kv - kv) <= tolerance:
            return level
    return None


__all__ = ["LEVELS", "VoltageLevel", "level_for_line_line_kv"]
