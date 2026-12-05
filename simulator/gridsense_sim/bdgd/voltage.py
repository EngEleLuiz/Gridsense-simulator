"""Brazilian LV nominal systems and the PRODIST Module 8 band tables that go with them.

PRODIST Module 8, Annex 8.A, gives the adequate / precarious / critical voltage
bands per nominal system and per column: line-line and phase-neutral. The same
numbers appear on different bases (202-231 V is the line-line column of the
220/127 V system and the phase-neutral column of the 380/220 V system), so a
band is only meaningful together with its base. Each (system, column) pair has
its own criterion; the files live in ``protocol/criteria`` and the built-in
``prodist_m8_drp_drc`` covers the 220 V base.

A balanced positive-sequence model reports per-unit voltages that equal the
phase-neutral per-unit voltages, and most Brazilian LV consumers are served
phase-neutral, so ``phase_neutral`` is the default base.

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

from dataclasses import dataclass


@dataclass(frozen=True)
class VoltageLevel:
    name: str                       # "line-line/phase-neutral" in volts, e.g. "380/220"
    line_line_kv: float
    phase_neutral_kv: float
    annex_table: str
    criterion_phase_neutral: str    # name of the duration criterion on the phase-neutral base
    criterion_line_line: str        # ... on the line-line base
    consumer_codes: tuple[str, str]  # TEN_FORN codes: (phase-neutral, line-line)
    consumer_codes_status: str

    def criterion(self, base: str = "phase_neutral") -> str:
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

# Criteria that are JSON files (relative to the repository root); the others are built in.
CRITERION_FILES = {
    "prodist_m8_drp_drc_127v": "protocol/criteria/prodist_m8_127v.json",
    "prodist_m8_drp_drc_380v": "protocol/criteria/prodist_m8_380v.json",
}


def level_for_line_line_kv(kv: float, tolerance: float = 1e-6) -> VoltageLevel | None:
    """The supported nominal system with this line-line voltage in kV, or ``None``."""
    for level in LEVELS:
        if abs(level.line_line_kv - kv) <= tolerance:
            return level
    return None


__all__ = ["CRITERION_FILES", "LEVELS", "VoltageLevel", "level_for_line_line_kv"]
