"""R-BR-10: deterministic, result-blind selection of Brazilian LV networks for the 10-network panel.

The rule completes a panel of 10 Brazilian networks. Four are given (protocol v6) and stay unchanged; the
other six are picked here from a population of low-voltage networks (one in-service distribution transformer
with its LV segments, service drops and consumer units) read from the BDGD V11 files listed in
``data-manifests/shortlist.json``.

Result-blind by construction. The only inputs are the population (a sequence of :class:`NetworkFacts`, produced
by an injectable provider) and the parameters of :func:`select_panel`. This module opens no file, imports no
hosting-capacity code and has no argument through which a result could enter. The pick-time technical check
is an injected callable that may only say "ok" or "technical failure" (conversion or cross-check).

Declared dependence of G6 (``G6_HOSTING_CAPACITY_NOTE``): the existing OpenDSS cross-check compares two solvers at
states that the hosting-capacity search of the converted network places (no PV, PV at the capacity found, PV 20
percent above it), so running it involves such a search. The selection reads only pass or fail and the maximum
absolute voltage difference, never a hosting-capacity value or a result file, and the technical failure it
reacts to is solver disagreement, not a capacity outcome. The gate is the one the owner fixed; it is not changed.

Gates, in this order; a network is excluded at the FIRST gate it fails and counted under that reason:

* G1 the shortlisting checks of ``docs/BDGD.md``: unique transformer id, no node shared with another
  transformer, connected graph.
* G2 at least ``MIN_CONSUMER_UNITS`` consumer units and a longest path of at least ``MIN_LONGEST_PATH_M``.
* G3 no error-level converter warning (a conversion that raises counts as an error).
* G4 phase coding consistent with the supply voltage field (see ``_g4``).
* G5 voltage system classifiable as A (three-phase 220/127 V) or B (three-phase 380/220 V). Single-phase,
  two-phase, ground-return and other-voltage systems are excluded: a declared delimitation.
* G6 the OpenDSS cross-check at ``CROSS_CHECK_TOLERANCE_PU``. It is the most expensive gate, so it is applied
  lazily at pick time, in hash order inside a cell, and only to the candidates the selection needs. A G6 (or
  conversion) failure after selection is a logged replacement, never a population exclusion.

Strata are voltage system (A, B) times transformer size class (S up to and including 45 kVA, M above 45 and up
to and including 75 kVA, L above 75 kVA): six cells ordered ``CELLS``. The quotas of the final 10 networks are
a design choice, not a population statistic. Selection runs ``steps`` (default: sum of quotas minus given
networks) steps; each step fills the cell with the largest deficit (ties: fixed cell order) with the first
eligible network of that cell in the order of the SHA-256 hex digest of the UTF-8 string ``seed|COD_ID``. A cell
with positive deficit and no pickable network is skipped for good and recorded; it never borrows from another
cell and a skipped cell does not use up a step.

Numeric thresholds below are conventions of this rule. G2 is adapted from the filters of a published feeder
study; the source is not verified here and no citation is given. Every convention is written to the manifest
with ``to_verify: true``.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field

from .builder import BALANCED_LIMITATION
from .voltage import level_for_line_line_kv

RULE_ID = "R-BR-10"
MANIFEST_VERSION = 1
DEFAULT_SEED = "gridsense-v7-br-2026-12-19"
CELLS: tuple[str, ...] = ("A-S", "A-M", "A-L", "B-S", "B-M", "B-L")
DEFAULT_QUOTAS: dict[str, int] = {"A-S": 2, "A-M": 2, "A-L": 1, "B-S": 2, "B-M": 2, "B-L": 1}
SIZE_S_MAX_KVA = 45.0           # S: up to and including
SIZE_M_MAX_KVA = 75.0           # M: above S and up to and including; L: above
MIN_CONSUMER_UNITS = 6
MIN_LONGEST_PATH_M = 5.0
MAX_VOLTAGE_CODE_MISMATCH_SHARE = 0.05      # the existing shortlisting threshold (scripts/bdgd_shortlist.py)
CROSS_CHECK_TOLERANCE_PU = 1e-3
DEFAULT_MAX_PER_DISTRIBUTOR = 4
MIN_DISTRIBUTORS_FOR_CAP = 3
GATES: tuple[str, ...] = ("G1", "G2", "G3", "G4", "G5", "G6")
PHASE_CODE_LETTERS = frozenset("ABCNT")
HASH_STRING_FORMAT = "seed|COD_ID"
HASH_ALGORITHM = "SHA-256 of the UTF-8 string 'seed|COD_ID'; hex digest compared as a string, ascending"
CAP_PRESENT_DEFINITION = (
    "'present' means: distinct distributors among the networks that pass G1 to G5, excluding the given "
    "networks (they cannot be picked), counted before the first pick; G6 is not applied to this count")

# reason code -> (gate, description); the order is the order of the report
REASONS: dict[str, tuple[str, str]] = {
    "G1_duplicate_transformer_id": ("G1", "transformer id repeated in the transformer layer"),
    "G1_shared_node": ("G1", "an LV segment shares a node with a segment of another transformer"),
    "G1_not_connected": ("G1", "LV graph not connected to the transformer secondary node (or no LV segment)"),
    "G2_too_few_consumer_units": ("G2", f"fewer than {MIN_CONSUMER_UNITS} consumer units"),
    "G2_path_too_short": ("G2", f"longest path shorter than {MIN_LONGEST_PATH_M:g} m"),
    "G3_rating_not_numeric": ("G3", "transformer rating blank, not a number or not positive"),
    "G3_conversion_error": ("G3", "the converter refused to build the network"),
    "G3_error_level_warning": ("G3", "the converter quality report holds an error-level issue"),
    "G4_supply_voltage_missing": ("G4", "supply voltage field blank, not a number or not positive"),
    "G4_phase_code_invalid": ("G4", "secondary phase code blank or not made of A, B, C, N, T with a phase"),
    "G4_consumer_voltage_code_mismatch": (
        "G4", f"consumer voltage codes that do not fit the system exceed {MAX_VOLTAGE_CODE_MISMATCH_SHARE:.0%}"),
    "G5_single_phase": ("G5", "single-phase secondary (declared delimitation)"),
    "G5_two_phase": ("G5", "two-phase secondary (declared delimitation)"),
    "G5_ground_return": ("G5", "ground-return secondary, a ground letter and no neutral (declared delimitation)"),
    "G5_unsupported_voltage": ("G5", "three-phase secondary at a voltage that is neither 220/127 V nor 380/220 V"),
}
TECHNICAL_REASONS: dict[str, str] = {
    "G6_conversion_failure": "the conversion of a selected candidate failed at pick time",
    "G6_cross_check_failure": "the OpenDSS cross-check of a selected candidate failed at pick time",
}
FORBIDDEN_KEYS = frozenset({
    "geometry", "geom", "wkb", "coordinates", "coords", "lat", "lon", "latitude", "longitude", "x", "y",
    "consumer", "consumers", "consumer_units", "customer", "customers", "load", "loads", "energy", "kwh",
    "address", "name", "owner"})
CONVENTIONS: tuple[dict, ...] = (
    {"id": "G2_min_consumer_units", "value": MIN_CONSUMER_UNITS, "unit": "consumer units",
     "basis": "adapted from the filters of a published feeder study; the source is not verified here",
     "to_verify": True},
    {"id": "G2_min_longest_path", "value": MIN_LONGEST_PATH_M, "unit": "m",
     "basis": "adapted from the filters of a published feeder study; the source is not verified here; the path "
              "is the longest shortest path from the secondary node over LV segments and service drops, using "
              "the segment length field as metres (unit unverified in the BDGD manual)", "to_verify": True},
    {"id": "G4_consistency", "value": "see manifest.gate_definitions.G4", "unit": None,
     "basis": "convention of this rule; the manual does not define 'consistent'", "to_verify": True},
    {"id": "G4_max_voltage_code_mismatch_share", "value": MAX_VOLTAGE_CODE_MISMATCH_SHARE, "unit": "share",
     "basis": "the admission threshold of the existing shortlisting rule (docs/BDGD.md)", "to_verify": False},
    {"id": "G5_ground_return_coding", "value": "a ground letter T and no neutral N in the secondary phase code",
     "unit": None, "basis": "how the BDGD phase-code domain marks a ground return is not verified here",
     "to_verify": True},
    {"id": "size_classes", "value": {"S_max_kva": SIZE_S_MAX_KVA, "M_max_kva": SIZE_M_MAX_KVA}, "unit": "kVA",
     "basis": "owner design choice of the stratification", "to_verify": False},
    {"id": "G6_tolerance", "value": CROSS_CHECK_TOLERANCE_PU, "unit": "pu",
     "basis": "fixed by the owner for this rule; the draft deviation row records it", "to_verify": False},
)
GATE_DEFINITIONS = {
    "G1": "unique transformer id; no node shared with a segment of another transformer; connected graph "
          "(every node of the LV segments and service drops reachable from the secondary node)",
    "G2": f"at least {MIN_CONSUMER_UNITS} consumer units linked to the transformer; longest path at least "
          f"{MIN_LONGEST_PATH_M:g} m",
    "G3": "the converter builds the network and its quality report holds no error-level issue",
    "G4": "supply voltage field present and positive; secondary phase code non-blank and made of A, B, C, N, T "
          "with at least one phase; share of consumers whose voltage code does not fit the system at most "
          f"{MAX_VOLTAGE_CODE_MISMATCH_SHARE:.0%}",
    "G5": "ground-return, single-phase and two-phase secondaries are excluded; a three-phase secondary is system A "
          "at 220 V line-line (220/127 V) or system B at 380 V line-line (380/220 V), other voltages excluded",
    "G6": "OpenDSS cross-check passes at the tolerance on max_abs_dv_pu, applied lazily at pick time",
}
G6_HOSTING_CAPACITY_NOTE = (
    "The G6 cross-check compares two solvers at states placed by the hosting-capacity search of the converted "
    "network; the selection reads only pass/fail and max abs dV, never a hosting-capacity value or result file, "
    "and the technical failure it reacts to is solver disagreement, not a capacity outcome.")
SKIPPED_CELL_STATEMENT = ("A cell without an eligible network is skipped and the step goes to the next largest "
                          "deficit.")
RESULT_BLIND_STATEMENT = (
    "The selection reads no result file and imports no hosting-capacity code. Its inputs are the population "
    "provider and the parameters recorded here; no replacement is based on a hosting-capacity value or a result "
    "file. " + G6_HOSTING_CAPACITY_NOTE)


class SelectionInputError(ValueError):
    """Bad input to the selection: the message says what to change."""


@dataclass(frozen=True)
class ConverterFacts:
    """What the converter said about one network (G3 and part of G4)."""

    build_failed: bool
    error_issue_codes: tuple[str, ...] = ()
    voltage_code_mismatch_share: float | None = None     # None: the converter did not check it


@dataclass(frozen=True)
class NetworkFacts:
    """Facts about one LV network; identifiers and aggregates only, no geometry and no consumer attributes."""

    distributor: str
    source: str                          # label of the BDGD source
    edition: str                         # BDGD version, for example V11
    cod_id: str                          # transformer COD_ID
    rated_kva: float | None
    supply_kv: float | None              # transformer secondary voltage field (TEN_LIN_SE)
    secondary_phase_code: str
    single_transformer_id: bool          # the id is unique in the transformer layer
    shares_node_with_other_transformer: bool
    connected: bool
    consumer_units: int
    longest_path_m: float | None
    converter: ConverterFacts | None = None      # may be None only when G1 or G2 fails
    descriptors: Mapping[str, float] | None = field(default=None, compare=False)

    @property
    def key(self) -> tuple[str, str]:
        return (self.distributor, self.cod_id)


@dataclass(frozen=True)
class GivenNetwork:
    distributor: str
    cod_id: str
    lv_kv: float
    rated_kva: float
    voltage_system: str
    size_class: str

    @property
    def key(self) -> tuple[str, str]:
        return (self.distributor, self.cod_id)

    @property
    def cell(self) -> str:
        return f"{self.voltage_system}-{self.size_class}"


@dataclass(frozen=True)
class GateOutcome:
    failed_gate: str | None              # first failing gate among G1..G5, or None
    reason: str | None
    voltage_system: str | None = None
    size_class: str | None = None

    @property
    def passed(self) -> bool:
        return self.failed_gate is None

    @property
    def cell(self) -> str | None:
        return f"{self.voltage_system}-{self.size_class}" if self.voltage_system and self.size_class else None


@dataclass(frozen=True)
class TechnicalOutcome:
    """Result of the pick-time check (conversion, then OpenDSS cross-check). ``note`` is never written out."""

    ok: bool
    stage: str | None = None             # "conversion" or "cross_check" when not ok
    max_abs_dv_pu: float | None = None
    note: str = ""


TechnicalCheck = Callable[[NetworkFacts], TechnicalOutcome]


@dataclass
class PanelSelection:
    seed: str
    quotas: dict[str, int]
    steps: int
    given: list[GivenNetwork]
    records: list[NetworkFacts]
    outcomes: dict[tuple[str, str], GateOutcome]
    picks: list[dict]
    replacements: list[dict]
    cap_skips: list[dict]
    skipped_cells: list[dict]
    initial_deficits: dict[str, int]
    counts: dict[str, int]
    cap: dict
    cross_check_applied: bool
    max_per_distributor: int

    @property
    def complete(self) -> bool:
        """False when a cell with a positive deficit had no pickable network (exit code 1 of the script)."""
        return not self.skipped_cells


# --- classification -----------------------------------------------------------------------------------------

def size_class(rated_kva: float) -> str:
    """S up to and including 45 kVA, M above 45 and up to and including 75 kVA, L above 75 kVA."""
    if not (math.isfinite(rated_kva) and rated_kva > 0):
        raise SelectionInputError(f"rated power {rated_kva!r} kVA is not a positive number.")
    if rated_kva <= SIZE_S_MAX_KVA:
        return "S"
    return "M" if rated_kva <= SIZE_M_MAX_KVA else "L"


def parse_phase_code(code: str | None) -> tuple[frozenset[str], bool, bool] | None:
    """(phases among A, B, C; has neutral N; has ground T) of a BDGD phase code, or None when it is not valid."""
    text = str(code or "").strip().upper()
    if not text or not set(text) <= PHASE_CODE_LETTERS:
        return None
    phases = frozenset(ch for ch in text if ch in "ABC")
    if not phases:
        return None
    return phases, "N" in text, "T" in text


def classify_voltage_system(supply_kv: float | None, phase_code: str | None) -> tuple[str | None, str | None]:
    """(system, reason): system is "A" (220/127 V) or "B" (380/220 V); otherwise the G5 reason or "unclassifiable"."""
    parsed = parse_phase_code(phase_code)
    if parsed is None or supply_kv is None or not math.isfinite(supply_kv) or supply_kv <= 0:
        return None, "unclassifiable"
    phases, neutral, ground = parsed
    if ground and not neutral:
        return None, "G5_ground_return"
    if len(phases) == 1:
        return None, "G5_single_phase"
    if len(phases) == 2:
        return None, "G5_two_phase"
    level = level_for_line_line_kv(float(supply_kv))
    if level is None:
        return None, "G5_unsupported_voltage"
    return ("A" if level.name == "220/127" else "B"), None


def cell_of_given(lv_kv: float, rated_kva: float) -> tuple[str, str]:
    level = level_for_line_line_kv(float(lv_kv))
    if level is None:
        raise SelectionInputError(f"lv_kv {lv_kv!r} is neither 0.22 (system A) nor 0.38 (system B).")
    return ("A" if level.name == "220/127" else "B"), size_class(float(rated_kva))


def parse_given(entries: Sequence[Mapping]) -> list[GivenNetwork]:
    """Validate the explicit mapping of the given networks: distributor, cod_id, lv_kv, rated_kva."""
    out: list[GivenNetwork] = []
    for i, entry in enumerate(entries):
        missing = [k for k in ("distributor", "cod_id", "lv_kv", "rated_kva") if entry.get(k) in (None, "")]
        if missing:
            raise SelectionInputError(f"given network {i}: missing key(s) {missing}; each needs distributor, "
                                      "cod_id, lv_kv (kV line-line) and rated_kva.")
        try:
            lv_kv, kva = float(entry["lv_kv"]), float(entry["rated_kva"])
        except (TypeError, ValueError) as exc:
            raise SelectionInputError(f"given network {i}: lv_kv and rated_kva must be numbers.") from exc
        system, klass = cell_of_given(lv_kv, kva)
        out.append(GivenNetwork(str(entry["distributor"]), str(entry["cod_id"]), lv_kv, kva, system, klass))
    keys = [g.key for g in out]
    if len(set(keys)) != len(keys):
        raise SelectionInputError("the given networks repeat a (distributor, cod_id) pair; list each one once.")
    return out


# --- gates ----------------------------------------------------------------------------------------------------

def _g1(f: NetworkFacts) -> str | None:
    if not f.single_transformer_id:
        return "G1_duplicate_transformer_id"
    if f.shares_node_with_other_transformer:
        return "G1_shared_node"
    if not f.connected:
        return "G1_not_connected"
    return None


def _g2(f: NetworkFacts) -> str | None:
    if f.consumer_units < MIN_CONSUMER_UNITS:
        return "G2_too_few_consumer_units"
    if f.longest_path_m is None or not f.longest_path_m >= MIN_LONGEST_PATH_M:
        return "G2_path_too_short"
    return None


def _g3(f: NetworkFacts) -> str | None:
    if f.converter is None:
        raise SelectionInputError(
            f"{f.distributor} {f.cod_id}: converter facts are missing but the network passed G1 and G2; the "
            "provider must run the converter for every network that passes G1 and G2.")
    if f.rated_kva is None or not (math.isfinite(f.rated_kva) and f.rated_kva > 0):
        return "G3_rating_not_numeric"
    if f.converter.build_failed:
        return "G3_conversion_error"
    if f.converter.error_issue_codes:
        return "G3_error_level_warning"
    return None


def _g4(f: NetworkFacts) -> str | None:
    """Phase coding consistent with the supply voltage field: both usable, and the consumers agree with it."""
    if f.supply_kv is None or not (math.isfinite(f.supply_kv) and f.supply_kv > 0):
        return "G4_supply_voltage_missing"
    if parse_phase_code(f.secondary_phase_code) is None:
        return "G4_phase_code_invalid"
    share = f.converter.voltage_code_mismatch_share if f.converter else None
    if share is not None and share > MAX_VOLTAGE_CODE_MISMATCH_SHARE:
        return "G4_consumer_voltage_code_mismatch"
    return None


def apply_gates(f: NetworkFacts) -> GateOutcome:
    """First failing gate among G1..G5 (G6 is applied at pick time); on success the cell is known."""
    for gate, check in (("G1", _g1), ("G2", _g2), ("G3", _g3), ("G4", _g4)):
        reason = check(f)
        if reason:
            return GateOutcome(gate, reason)
    system, reason = classify_voltage_system(f.supply_kv, f.secondary_phase_code)
    if reason:
        return GateOutcome("G5", reason)
    assert system is not None and f.rated_kva is not None
    return GateOutcome(None, None, system, size_class(f.rated_kva))


def needs_converter_facts(f: NetworkFacts) -> bool:
    """True when the network passes G1 and G2, so G3 and G4 need converter facts (a provider hint)."""
    return _g1(f) is None and _g2(f) is None


# --- ordering and selection --------------------------------------------------------------------------------

def network_hash(seed: str, cod_id: str) -> str:
    return hashlib.sha256(f"{seed}|{cod_id}".encode("utf-8")).hexdigest()


def hash_order(seed: str, records: Iterable[NetworkFacts]) -> list[NetworkFacts]:
    """Ascending order of the hex digest of ``seed|COD_ID``; ties (same COD_ID) by distributor, then COD_ID."""
    return sorted(records, key=lambda r: (network_hash(seed, r.cod_id), r.distributor, r.cod_id))


def _digest_of_keys(keys: Iterable[tuple[str, str]]) -> str:
    text = "\n".join(f"{d}\t{c}" for d, c in sorted(keys))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _gates_text(outcome: GateOutcome, g6: str) -> dict[str, str]:
    return {**{g: "pass" for g in GATES[:5]}, "G6": g6} if outcome.passed else {}


def select_panel(records: Sequence[NetworkFacts], given: Sequence[GivenNetwork], *, seed: str = DEFAULT_SEED,
                 quotas: Mapping[str, int] | None = None, steps: int | None = None,
                 max_per_distributor: int = DEFAULT_MAX_PER_DISTRIBUTOR,
                 technical_check: TechnicalCheck | None = None, cross_check_applied: bool = True) -> PanelSelection:
    """Pick the networks that complete the panel; see the module docstring for the rule.

    ``technical_check`` runs lazily, one candidate at a time, in hash order inside a cell. Without it no
    pick-time check is made (and ``cross_check_applied`` should be False so the manifest says so).
    """
    quotas = dict(DEFAULT_QUOTAS if quotas is None else quotas)
    if set(quotas) != set(CELLS) or any((not isinstance(v, int)) or v < 0 for v in quotas.values()):
        raise SelectionInputError(f"quotas must give a non-negative integer for each of {list(CELLS)}.")
    if max_per_distributor < 1:
        raise SelectionInputError("max_per_distributor must be at least 1.")
    n_steps = sum(quotas.values()) - len(given) if steps is None else steps
    if n_steps < 0:
        raise SelectionInputError(f"{len(given)} given networks exceed the total quota {sum(quotas.values())}.")
    ordered = sorted(records, key=lambda r: (r.distributor, r.cod_id, r.source))        # row order never matters
    keys = [r.key for r in ordered]
    if len(set(keys)) != len(keys):
        dup = sorted(k for k, n in Counter(keys).items() if n > 1)[:5]
        raise SelectionInputError(f"the population repeats (distributor, cod_id) pairs, for example {dup}; "
                                  "the provider must list each network once.")
    outcomes = {r.key: apply_gates(r) for r in ordered}
    given_keys = {g.key for g in given}
    pool = [r for r in ordered if outcomes[r.key].passed and r.key not in given_keys]
    present = sorted({r.distributor for r in pool})
    cap_active = len(present) >= MIN_DISTRIBUTORS_FOR_CAP
    by_cell: dict[str, list[NetworkFacts]] = {c: [] for c in CELLS}
    for r in pool:
        by_cell[outcomes[r.key].cell].append(r)       # type: ignore[index]
    queue = {c: hash_order(seed, by_cell[c]) for c in CELLS}
    counts = {c: sum(1 for g in given if g.cell == c) for c in CELLS}
    initial = {c: max(0, quotas[c] - counts[c]) for c in CELLS}
    panel_by_dist = Counter(g.distributor for g in given)
    tried: set[tuple[str, str]] = set()
    exhausted: set[str] = set()
    picks: list[dict] = []
    replacements: list[dict] = []
    cap_skips: list[dict] = []
    skipped_cells: list[dict] = []

    def try_cell(cell: str, step: int) -> dict | None:
        pending: list[dict] = []
        for cand in queue[cell]:
            if cand.key in tried:
                continue
            tried.add(cand.key)
            digest = network_hash(seed, cand.cod_id)
            if cap_active and panel_by_dist[cand.distributor] >= max_per_distributor:
                cap_skips.append({"step": step, "cell": cell, "distributor": cand.distributor,
                                  "cod_id": cand.cod_id, "hash": digest,
                                  "distributor_in_panel": panel_by_dist[cand.distributor],
                                  "max_per_distributor": max_per_distributor})
                continue
            outcome = technical_check(cand) if technical_check is not None else TechnicalOutcome(True)
            if not outcome.ok:
                reason = "G6_conversion_failure" if outcome.stage == "conversion" else "G6_cross_check_failure"
                pending.append({"step": step, "cell": cell, "distributor": cand.distributor, "cod_id": cand.cod_id,
                                "hash": digest, "reason": reason, "stage": outcome.stage,
                                "max_abs_dv_pu": outcome.max_abs_dv_pu, "replaced_by": None})
                continue
            for entry in pending:
                entry["replaced_by"] = {"distributor": cand.distributor, "cod_id": cand.cod_id}
            replacements.extend(pending)
            g6 = ("pass" if cross_check_applied else "skipped") if technical_check is not None else "not_applied"
            gate_outcome = outcomes[cand.key]
            return {"step": step, "cell": cell, "distributor": cand.distributor, "source": cand.source,
                    "bdgd_edition": cand.edition, "cod_id": cand.cod_id, "rated_kva": cand.rated_kva,
                    "voltage_system": gate_outcome.voltage_system, "size_class": gate_outcome.size_class,
                    "hash": digest, "gates": _gates_text(gate_outcome, g6),
                    "technical_max_abs_dv_pu": outcome.max_abs_dv_pu}
        replacements.extend(pending)                      # failures with nobody to replace them
        return None

    for step in range(1, n_steps + 1):
        deficits = {c: quotas[c] - counts[c] for c in CELLS}
        candidates = sorted((c for c in CELLS if deficits[c] > 0 and c not in exhausted),
                            key=lambda c: (-deficits[c], CELLS.index(c)))
        picked = None
        for cell in candidates:
            picked = try_cell(cell, step)
            if picked is not None:
                break
            exhausted.add(cell)
            skipped_cells.append({"step": step, "cell": cell, "deficit": deficits[cell],
                                  "reason": "no eligible network",
                                  "eligible_in_cell": len(queue[cell]),
                                  "detail": ("no network passes G1 to G5 in this cell" if not queue[cell] else
                                             "every eligible network was skipped for the cap or failed the "
                                             "pick-time check")})
        if picked is None:
            break
        picks.append(picked)
        counts[picked["cell"]] += 1
        panel_by_dist[picked["distributor"]] += 1

    cap = {"max_per_distributor": max_per_distributor, "min_distributors_for_cap": MIN_DISTRIBUTORS_FOR_CAP,
           "present_definition": CAP_PRESENT_DEFINITION, "distributors_present": len(present),
           "active": cap_active,
           "limitation": None if cap_active else
           (f"cap disabled: {len(present)} distributor(s) present among the eligible networks, fewer than "
            f"{MIN_DISTRIBUTORS_FOR_CAP}; one distributor may hold more than {max_per_distributor} networks "
            "of the panel")}
    return PanelSelection(seed=seed, quotas=quotas, steps=n_steps, given=list(given), records=ordered,
                          outcomes=outcomes, picks=picks, replacements=replacements, cap_skips=cap_skips,
                          skipped_cells=skipped_cells, initial_deficits=initial, counts=counts, cap=cap,
                          cross_check_applied=cross_check_applied, max_per_distributor=max_per_distributor)


# --- manifest, report and draft row -----------------------------------------------------------------------------

def assert_no_forbidden_keys(obj: object, path: str = "$") -> None:
    """Raise when any mapping key of ``obj`` is a geometry or consumer-attribute name (manifests carry ids only)."""
    if isinstance(obj, Mapping):
        for key, value in obj.items():
            if str(key).lower() in FORBIDDEN_KEYS:
                raise SelectionInputError(f"manifest key {path}.{key} is not allowed: manifests hold identifiers "
                                          "and hashes only, no geometry and no consumer attributes.")
            assert_no_forbidden_keys(value, f"{path}.{key}")
    elif isinstance(obj, (list, tuple)):
        for i, value in enumerate(obj):
            assert_no_forbidden_keys(value, f"{path}[{i}]")


def _numeric(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return float(value)


def _descriptor_ranges(sel: PanelSelection, panel_keys: set[tuple[str, str]],
                       descriptors: Mapping[tuple[str, str], Mapping | None] | None, reason: str | None) -> dict:
    """Min and max of every numeric descriptor over the panel networks that have one.

    ``descriptors`` maps (distributor, cod_id) to the dict of ``describe_network`` (None: it failed). Without it
    the descriptors carried by the facts are used. Non-numeric entries (notes, flags, labels) are skipped.
    """
    if descriptors is None:
        descriptors = {r.key: r.descriptors for r in sel.records if r.key in panel_keys and r.descriptors}
    members = {k: d for k, d in descriptors.items() if d}
    failed = sum(1 for d in descriptors.values() if not d)
    if not members:
        return {"status": "not_available", "n_networks": 0, "n_failed": failed, "ranges": {},
                "reason": reason or "no descriptor was supplied by the provider"}
    names = sorted({k for d in members.values() for k, v in d.items() if _numeric(v) is not None})
    ranges = {}
    for name in names:
        values = [v for v in (_numeric(d.get(name)) for d in members.values()) if v is not None]
        ranges[name] = {"min": min(values), "max": max(values), "n": len(values)}
    return {"status": "computed", "reason": None, "n_networks": len(members), "n_failed": failed,
            "ranges": ranges}


def build_manifest(sel: PanelSelection, sources: Sequence[Mapping], *, extra_limitations: Sequence[str] = (),
                   build_inputs: Mapping | None = None,
                   descriptors: Mapping[tuple[str, str], Mapping | None] | None = None,
                   descriptors_unavailable_reason: str | None = None) -> dict:
    """The selection manifest: deterministic content (no timestamp), identifiers and hashes only."""
    reason_counts = Counter(o.reason for o in sel.outcomes.values() if o.reason)
    by_reason = {code: int(reason_counts.get(code, 0)) for code in REASONS}
    by_gate = {g: sum(n for code, n in by_reason.items() if REASONS[code][0] == g) for g in GATES[:5]}
    technical = Counter(r["reason"] for r in sel.replacements)
    eligible_keys = [k for k, o in sel.outcomes.items() if o.passed]
    cells = {}
    for c in CELLS:
        in_cell = [r for r in sel.records if sel.outcomes[r.key].cell == c]
        selected = sum(1 for p in sel.picks if p["cell"] == c)
        existing = sum(1 for g in sel.given if g.cell == c)
        residual = max(0, sel.quotas[c] - existing - selected)
        skipped = any(s["cell"] == c for s in sel.skipped_cells)
        cells[c] = {"quota": sel.quotas[c], "existing": existing, "selected": selected,
                    "eligible": len(in_cell), "initial_deficit": sel.initial_deficits[c],
                    "residual_deficit": residual, "over_quota": max(0, existing + selected - sel.quotas[c]),
                    "unmet_no_eligible_network": residual if skipped else 0,
                    "not_filled_step_budget": 0 if skipped else residual}
    ungated = Counter()
    for r in sel.records:
        system, reason = classify_voltage_system(r.supply_kv, r.secondary_phase_code)
        ungated[system or reason or "unclassifiable"] += 1
    classified_cell = Counter()
    for r in sel.records:
        system, _ = classify_voltage_system(r.supply_kv, r.secondary_phase_code)
        if system and r.rated_kva is not None and r.rated_kva > 0:
            classified_cell[f"{system}-{size_class(r.rated_kva)}"] += 1
    for c in CELLS:
        cells[c]["population"] = int(classified_cell.get(c, 0))
    by_key = {r.key: r for r in sel.records}
    panel_keys = {g.key for g in sel.given} | {(p["distributor"], p["cod_id"]) for p in sel.picks}
    given_rows = []
    for g in sel.given:
        o = sel.outcomes.get(g.key)
        given_rows.append({
            "distributor": g.distributor, "cod_id": g.cod_id, "lv_kv": g.lv_kv, "rated_kva": g.rated_kva,
            "voltage_system": g.voltage_system, "size_class": g.size_class, "cell": g.cell, "unchanged": True,
            "bdgd_edition": by_key[g.key].edition if g.key in by_key else None,
            "outcome_of_gates_in_this_population": (
                "not in the population" if o is None else "pass G1 to G5" if o.passed else o.reason)})
    limitations = list(extra_limitations)
    if not sel.cross_check_applied:
        limitations.insert(0, "CROSS-CHECK SKIPPED: gate G6 (OpenDSS, tolerance on max_abs_dv_pu) was NOT applied; "
                              "the selected networks have not passed it.")
    if sel.cap["limitation"]:
        limitations.append(sel.cap["limitation"])
    unmet = {c: v["unmet_no_eligible_network"] for c, v in cells.items() if v["unmet_no_eligible_network"]}
    shortfall = {c: v["not_filled_step_budget"] for c, v in cells.items() if v["not_filled_step_budget"]}
    if shortfall:
        limitations.append(
            "QUOTA SHORTFALL: " + ", ".join(f"{c} {n}" for c, n in shortfall.items()) + " not filled because the "
            f"{sel.steps} steps ran out (the given networks overfill: "
            + (", ".join(f"{c} +{v['over_quota']}" for c, v in cells.items() if v["over_quota"]) or "none")
            + "); the exit code stays 0")
    limitations.append(G6_HOSTING_CAPACITY_NOTE)
    manifest = {
        "manifest_version": MANIFEST_VERSION, "rule": RULE_ID, "seed": sel.seed,
        "hash_string_format": HASH_STRING_FORMAT, "hash_algorithm": HASH_ALGORITHM,
        "result_blind": RESULT_BLIND_STATEMENT,
        "bdgd_editions": sorted({r.edition for r in sel.records}),
        "sources": [dict(s) for s in sources],
        "build_inputs": dict(build_inputs or {}),
        "quotas": dict(sel.quotas),
        "quotas_note": "target quotas of the final 10 networks are a design choice, not a population statistic",
        "steps": sel.steps, "cell_order": list(CELLS),
        "gate_order": list(GATES),
        "exclusion_rule": "a network is excluded at the first failing gate G1..G5 and counted under that reason; "
                          "G6 is applied lazily at pick time, in hash order inside a cell, and a G6 or conversion "
                          "failure is a logged replacement",
        "gate_definitions": dict(GATE_DEFINITIONS), "conventions": [dict(c) for c in CONVENTIONS],
        "given_networks": given_rows,
        "population": {
            "networks": len(sel.records), "sha256_of_keys": _digest_of_keys(r.key for r in sel.records),
            "passed_g1_to_g5": len(eligible_keys), "eligible_sha256_of_keys": _digest_of_keys(eligible_keys),
            "excluded_by_gate": by_gate, "excluded_by_reason": by_reason,
            "technical_failures_at_pick_time": {code: int(technical.get(code, 0)) for code in TECHNICAL_REASONS},
            "classification_of_all_networks_ignoring_gates": dict(sorted(ungated.items())),
        },
        "cells": cells,
        "cap": dict(sel.cap), "cap_skips": list(sel.cap_skips),
        "selected": list(sel.picks), "replacements": list(sel.replacements),
        "skipped_cells": list(sel.skipped_cells), "unmet_deficits": unmet,
        "complete": sel.complete,
        "quota_shortfall": shortfall,
        "cross_check": {"applied": sel.cross_check_applied, "tolerance_pu": CROSS_CHECK_TOLERANCE_PU,
                        "scope": "max_abs_dv_pu of the existing cross-check; only its status and this number are used"},
        "g6_depends_on_hosting_capacity_search": True,
        "g6_hosting_capacity_note": G6_HOSTING_CAPACITY_NOTE,
        "descriptor_ranges": _descriptor_ranges(sel, panel_keys, descriptors, descriptors_unavailable_reason),
        "declared_delimitations": declared_delimitations(by_reason, ungated),
        "limitations": limitations,
    }
    assert_no_forbidden_keys(manifest)
    return manifest


def declared_delimitations(by_reason: Mapping[str, int], ungated: Mapping[str, int]) -> list[str]:
    return [
        "Only three-phase low-voltage systems at 220/127 V (A) or 380/220 V (B) are in scope.",
        f"Single-phase systems are excluded by design: {by_reason.get('G5_single_phase', 0)} at gate G5 "
        f"({ungated.get('G5_single_phase', 0)} in the whole population, counting those already excluded earlier).",
        f"Two-phase systems are excluded by design: {by_reason.get('G5_two_phase', 0)} at gate G5 "
        f"({ungated.get('G5_two_phase', 0)} in the whole population).",
        f"Ground-return systems are excluded by design: {by_reason.get('G5_ground_return', 0)} at gate G5 "
        f"({ungated.get('G5_ground_return', 0)} in the whole population).",
        f"Three-phase systems at another voltage are excluded: {by_reason.get('G5_unsupported_voltage', 0)} at gate "
        f"G5 ({ungated.get('G5_unsupported_voltage', 0)} in the whole population).",
        "The converter builds a balanced positive-sequence equivalent: " + BALANCED_LIMITATION + ".",
    ]


def dump_json(obj: Mapping) -> str:
    """Deterministic JSON text: sorted keys, indent 1, ASCII, LF, final newline, no timestamp."""
    return json.dumps(obj, indent=1, sort_keys=True, ensure_ascii=True) + "\n"


def render_report(manifest: Mapping) -> str:
    """Markdown stratum report: counts per cell, exclusions by reason, declared delimitations, limitations."""
    m = manifest
    pop = m["population"]
    lines = [f"# {m['rule']} stratum report", "",
             f"Seed: `{m['seed']}`. Hash string: `{m['hash_string_format']}`. Status: "
             f"{'complete' if m['complete'] else 'INCOMPLETE (unmet deficit)'}.", "",
             "The quotas are a design choice of the panel, not a population statistic. The four given networks "
             "are unchanged and count toward their cells. " + SKIPPED_CELL_STATEMENT, ""]
    if m["quota_shortfall"]:
        lines[2:2] = ["**QUOTA SHORTFALL: " + ", ".join(f"{c} {n}" for c, n in m["quota_shortfall"].items())
                      + f" not filled because the {m['steps']} steps ran out; the given networks overfill other "
                      "cells. The exit code stays 0.**", ""]
    if m["limitations"]:
        lines += ["## Limitations", ""] + [f"- {t}" for t in m["limitations"]] + [""]
    lines += ["## Counts per cell", "",
              "| cell | population | eligible | quota | existing | selected | initial deficit | residual deficit "
              "| unmet (no eligible network) | not filled (step budget) | over quota |",
              "|---|---|---|---|---|---|---|---|---|---|---|"]
    for c in m["cell_order"]:
        v = m["cells"][c]
        lines.append(f"| {c} | {v['population']} | {v['eligible']} | {v['quota']} | {v['existing']} | "
                     f"{v['selected']} | {v['initial_deficit']} | {v['residual_deficit']} | "
                     f"{v['unmet_no_eligible_network']} | {v['not_filled_step_budget']} | {v['over_quota']} |")
    lines += ["", "Population: networks whose voltage system and size class can be determined, whatever the gates. "
              f"Eligible: networks that pass G1 to G5 ({pop['passed_g1_to_g5']} of {pop['networks']}), the given "
              "networks included when they pass. Steps: " + str(m["steps"]) + ".", "",
              "## Exclusions by first failing gate", "", "| gate | reason | networks |", "|---|---|---|"]
    for code, n in pop["excluded_by_reason"].items():
        lines.append(f"| {code.split('_', 1)[0]} | {code} | {n} |")
    for code, n in pop["technical_failures_at_pick_time"].items():
        lines.append(f"| G6 | {code} (at pick time, logged as replacement) | {n} |")
    lines += ["", "## Selected", "", "| step | cell | distributor | COD_ID | hash |", "|---|---|---|---|---|"]
    for p in m["selected"]:
        lines.append(f"| {p['step']} | {p['cell']} | {p['distributor']} | {p['cod_id']} | {p['hash']} |")
    lines += ["", "## Replacements", ""]
    lines += ([f"- step {r['step']}, cell {r['cell']}: {r['distributor']} {r['cod_id']} failed ({r['reason']}); "
               f"replaced by {r['replaced_by']['cod_id'] if r['replaced_by'] else 'nobody (cell exhausted)'}"
               for r in m["replacements"]] or ["None."])
    lines += ["", "## Cap per distributor", "",
              f"Maximum {m['cap']['max_per_distributor']} networks per distributor, counting the given networks; "
              f"active: {m['cap']['active']} ({m['cap']['distributors_present']} distributor(s) present). "
              + m["cap"]["present_definition"] + "."]
    lines += [f"- step {s['step']}, cell {s['cell']}: {s['distributor']} {s['cod_id']} skipped for the cap"
              for s in m["cap_skips"]]
    lines += ["", "## Cells with no eligible network", ""]
    lines += ([f"- {s['cell']}: deficit {s['deficit']} unmet at step {s['step']} ({s['reason']})"
               for s in m["skipped_cells"]] or ["None."])
    lines += ["", "## Declared delimitations", ""] + [f"- {t}" for t in m["declared_delimitations"]]
    dr = m["descriptor_ranges"]
    lines += ["", "## Realised descriptor ranges", "",
              f"Status: {dr['status']}" + (f" ({dr['reason']})" if dr["reason"] else "") + "."]
    for name, r in dr["ranges"].items():
        lines.append(f"- {name}: {r['min']:g} to {r['max']:g} over {r['n']} network(s)")
    lines += ["", "## Conventions", ""]
    lines += [f"- {c['id']}: {c['value']} ({c['basis']}); to verify: {c['to_verify']}" for c in m["conventions"]]
    return "\n".join(lines) + "\n"


PLACEHOLDER = "<fill from the manifest>"
DRAFT_HEADER = ("| Id | Date | What changed | Why | Effect on frozen protocol files |\n|---|---|---|---|---|")


def render_draft_row(manifest: Mapping | None = None) -> str:
    """Markdown with one deviation-log row for the owner to paste; realised counts come from ``manifest``.

    With ``manifest=None`` every realised count is the literal ``<fill from the manifest>``. The row holds no
    decimal number, so the traceability checker (``--strict-tables``) has nothing to tag in it.
    """
    if manifest is None:
        pop = elig = replaced = unmet = picked = short = PLACEHOLDER
    else:
        pop, elig = str(manifest["population"]["networks"]), str(manifest["population"]["passed_g1_to_g5"])
        replaced, unmet = str(len(manifest["replacements"])), (
            ", ".join(f"{c} {n}" for c, n in manifest["unmet_deficits"].items()) or "none")
        short = ", ".join(f"{c} {n}" for c, n in manifest["quota_shortfall"].items()) or "none"
        picked = ", ".join(f"{p['cell']} {p['distributor']} {p['cod_id']}" for p in manifest["selected"]) or "none"
    what = (
        "Selection rule R-BR-10 for the six Brazilian low-voltage networks that complete the ten-network panel, "
        "written before any result of those networks exists, and implemented without reading any result file. "
        "Population: every low-voltage network (one in-service distribution transformer with its LV segments, "
        "service drops and consumer units) in the V11 releases listed in data-manifests/shortlist.json, after "
        "gates in this order, a network being excluded at the first gate it fails: G1 the shortlisting checks of "
        "docs/BDGD.md (single transformer, no node shared with another transformer, connected graph); G2 at least "
        f"{MIN_CONSUMER_UNITS} consumer units and a longest path of at least {MIN_LONGEST_PATH_M:.0f} m "
        "(conventions adapted from the filters of a published feeder study, not verified here); G3 no "
        "error-level converter warning; G4 phase coding consistent with the supply voltage field; G5 voltage "
        "system A (three-phase 220/127 V) or B (three-phase 380/220 V), with single-phase, two-phase and "
        "ground-return systems excluded as a declared delimitation; G6 the OpenDSS cross-check at a tolerance of "
        "1 in 1000 pu on max_abs_dv_pu, applied lazily at pick time. Strata: voltage system times transformer "
        "size class S (up to 45 kVA), M (above 45 and up to 75 kVA) and L (above 75 kVA). The target quotas of the "
        "ten networks, A-S 2, A-M 2, A-L 1, B-S 2, B-M 2 and B-L 1, are a design choice and not a population "
        "statistic. The four networks of protocol v6 (GUA04263 and RIC08441 of Neoenergia Elektro at 220 V, 1_156 "
        "and 1_43 of Mux Energia at 380 V) are unchanged and count toward their cells (A-L, A-L, B-L, B-M). The "
        "six largest deficits are filled one network per step in the cell order A-S, A-M, A-L, B-S, B-M, B-L, "
        "recomputing the deficits after each pick (a cell without an eligible network is skipped and the step goes to "
        "the next largest deficit; a deficit left by the step budget is reported as a quota shortfall); within a cell the candidates are ordered by the SHA-256 hex "
        f"digest of the string seed, a vertical bar and COD_ID, with seed {DEFAULT_SEED}. A cap of "
        f"{DEFAULT_MAX_PER_DISTRIBUTOR} networks per distributor applies when at least {MIN_DISTRIBUTORS_FOR_CAP} "
        "distributors are present among the networks that pass G1 to G5, otherwise it is disabled and the "
        "limitation is recorded. A replacement is allowed only for a technical failure after selection "
        "(conversion or cross-check), takes the next network of the same cell in hash order, and is logged with "
        "its reason. G6 is the existing cross-check, which compares two solvers at states placed by the "
        "hosting-capacity search of the converted network; the selection reads only pass or fail and the maximum "
        "absolute voltage difference, never a hosting-capacity value or a result file, and a replacement reacts "
        "to solver disagreement or a conversion failure, not to a capacity outcome. Realised: "
        f"{pop} networks in the population, {elig} after G1 to G5, selected: {picked}; replacements: {replaced}; "
        f"unmet deficits: {unmet}; quota shortfall: {short}")
    why = ("checklist A8b and A9: the extra Brazilian networks must be fixed by a rule that is committed before "
           "any result on them and that reads no hosting-capacity value and no result file, so no network can be "
           "chosen or dropped because of an outcome")
    effect = ("none; no protocol-v*.json, no provenance/ file, no earlier row, no frozen H-BR text and no "
              "existing file of data-manifests/ is edited, and the four given networks are unchanged")
    return ("# Draft deviation-log row for the R-BR-10 selection\n\n"
            "Paste the last line of this file at the end of the table of the deviation log in docs/HYPOTHESES.md "
            "(the log is not edited by the selection tooling). Replace the id placeholder by the next free "
            "DEV number. The realised counts are filled from the selection manifest by "
            "`scripts/select_br_panel.py --out-draft-row`; until then they are placeholders.\n\n"
            f"{DRAFT_HEADER}\n| DEV-<n> | 2026-12-19 | {what} | {why} | {effect} |\n")


__all__ = [
    "CELLS", "DEFAULT_QUOTAS", "DEFAULT_SEED", "CROSS_CHECK_TOLERANCE_PU", "ConverterFacts", "GivenNetwork",
    "NetworkFacts", "PanelSelection", "SelectionInputError", "TechnicalOutcome", "apply_gates",
    "assert_no_forbidden_keys", "build_manifest", "classify_voltage_system", "dump_json", "hash_order",
    "needs_converter_facts", "network_hash", "parse_given", "render_draft_row", "render_report", "select_panel",
    "size_class"]
