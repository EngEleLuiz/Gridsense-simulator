"""criteria/jurisdictions/*.json are data mirrors: they must agree with the built-ins and the protocol files.

The built-ins (``limits.py``, ``duration.py``) and ``protocol/criteria/*.json`` stay the executable source;
these tests are what stops a number drifting in one place only. Every comparison is exact (the files were
written from the same expressions), and ``test_a_changed_number_is_caught`` proves that each numeric field is
really compared by mutating it.
"""

from __future__ import annotations

import copy
import dataclasses
import json
from pathlib import Path
from typing import Any, Callable

import pytest

from gridsense_sim.hosting_capacity.duration import DURATION_CRITERIA, DurationCriterion, criterion_from_dict
from gridsense_sim.hosting_capacity.limits import (
    FRAMEWORKS,
    PRODIST_M8_BT_BY_NOMINAL,
    CriterionKind,
)


def _repo_root() -> Path:
    for parent in Path(__file__).resolve().parents:
        if (parent / "criteria" / "jurisdictions").is_dir() and (parent / "protocol").is_dir():
            return parent
    raise FileNotFoundError("Repository root not found: no parent directory holds criteria/jurisdictions and protocol.")


ROOT = _repo_root()
JURISDICTIONS = ROOT / "criteria" / "jurisdictions"
PROTOCOL_CRITERIA = ROOT / "protocol" / "criteria"

STATUSES = {"verified-in-text", "provisional-to_verify"}   # "not-read" has no JSON file (README, regulatory map)
FAMILY = "voltage band with tolerance share"
REQUIRED = {
    "schema_version": int, "id": str, "jurisdiction": str, "status": str, "family": str, "provisional": bool,
    "notes": list, "adequate_lo_pu": float, "adequate_hi_pu": float, "upper_precarious_max": float,
    "upper_critical_max": float, "lower_precarious_max": float, "lower_critical_max": float,
    "thermal_max": float, "reference": str, "to_verify": bool, "verification": str,
}
SHARES = ("upper_precarious_max", "upper_critical_max", "lower_precarious_max", "lower_critical_max", "thermal_max")
EDGE_KEYS = ("adequate_lo_pu", "adequate_hi_pu", "critical_lo_pu", "critical_hi_pu")


def load_all() -> dict[str, dict[str, Any]]:
    """Every criteria/jurisdictions/*.json by file stem."""
    files = sorted(JURISDICTIONS.glob("*.json"))
    assert files, f"No criterion files in {JURISDICTIONS}."
    return {f.stem: json.loads(f.read_text(encoding="utf-8")) for f in files}


def builtin_snapshot() -> str:
    """A text image of every built-in object that the files mirror."""
    return repr((
        {k: dataclasses.asdict(v) for k, v in sorted(FRAMEWORKS.items())},
        {k: dataclasses.asdict(v) for k, v in sorted(PRODIST_M8_BT_BY_NOMINAL.items())},
        {k: v.to_dict() for k, v in sorted(DURATION_CRITERIA.items())},
    ))


def _protocol(name: str) -> dict[str, Any]:
    return json.loads((PROTOCOL_CRITERIA / name).read_text(encoding="utf-8"))


def _is_number(x: Any) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool)


# --------------------------------------------------------------------------- comparisons with the built-ins

def _same_numbers(spec: dict[str, Any], crit: DurationCriterion, keys: tuple[str, ...]) -> None:
    for k in keys:
        assert spec[k] == getattr(crit, k), f"{spec['id']}.{k}: file {spec[k]!r} != built-in {getattr(crit, k)!r}"


def check_prodist(spec: dict[str, Any]) -> None:
    builtin = DURATION_CRITERIA["prodist_m8_drp_drc"]
    legacy = FRAMEWORKS["prodist_m8_bt"]
    # the legacy LV framework band 0.92-1.05 pu
    assert (spec["adequate_lo_pu"], spec["adequate_hi_pu"]) == (legacy.v_min_pu, legacy.v_max_pu)
    # DRP <= 3 %, DRC <= 0.5 % over 1008 ten-minute readings
    _same_numbers(spec, builtin, (*SHARES, "reading_minutes", "window_days"))
    n = spec["window_days"] * 24 * 60 // spec["reading_minutes"]
    assert n == 1008 == builtin.readings_per_window()
    assert DurationCriterion.allowed(spec["upper_precarious_max"], n) == 30
    assert DurationCriterion.allowed(spec["upper_critical_max"], n) == 5
    assert spec["to_verify"] is builtin.to_verify is legacy.to_verify is False
    # Known difference: the protocol files append one sentence on the 2012 text to the built-in evidence text;
    # the file carries the protocol wording (asserted equal to it below) and so starts with the built-in text.
    assert spec["verification"].startswith(builtin.verification)
    pairs = {tuple(p["nominal_pair_v"]): p for p in spec["nominal_pairs"]}
    assert set(pairs) == {(127, 220), (220, 380)}                 # the 230/400 transfer is deliberately not mirrored
    for pair, entry in pairs.items():
        band = PRODIST_M8_BT_BY_NOMINAL[pair]
        assert band.regulatory
        ll, pn = entry["line_line"], entry["phase_neutral"]
        assert ll["base_v"] == pair[1] and pn["base_v"] == pair[0]
        assert (ll["adequate_lo_v"], ll["adequate_hi_v"]) == band.line_adequate_v
        assert (pn["adequate_lo_v"], pn["adequate_hi_v"]) == band.neutral_adequate_v
        assert (ll["adequate_lo_pu"], ll["adequate_hi_pu"]) == (band.v_min_pu, band.v_max_pu)
        for column in (ll, pn):
            for edge in ("adequate_lo", "adequate_hi", "critical_lo", "critical_hi"):
                assert column[f"{edge}_pu"] == column[f"{edge}_v"] / column["base_v"], f"{pair} {edge}"
    # the column on a 220 V base is the built-in duration criterion (both tables carry the same numbers)
    for column in (pairs[(127, 220)]["line_line"], pairs[(220, 380)]["phase_neutral"]):
        assert column["base_v"] == 220
        for k in EDGE_KEYS:
            assert column[k] == getattr(builtin, k), f"220 V column {k}"
    # the other two columns are the protocol criterion files
    for name, column in (("prodist_m8_127v.json", pairs[(127, 220)]["phase_neutral"]),
                         ("prodist_m8_380v.json", pairs[(220, 380)]["line_line"])):
        proto = _protocol(name)
        for k in EDGE_KEYS:
            assert column[k] == proto[k], f"{name} {k}"
        for k in (*SHARES, "reading_minutes", "window_days"):
            assert spec[k] == proto[k], f"{name} {k}"
        assert spec["to_verify"] is proto["to_verify"]
        assert spec["verification"] == proto["verification"]
        crit = criterion_from_dict(proto)
        assert [column[k] for k in EDGE_KEYS] == [getattr(crit, k) for k in EDGE_KEYS]
    # the whole built-in criterion is reproduced from the file, up to its free-text fields
    from_file = DurationCriterion(
        name=builtin.name, reference=builtin.reference, verification=builtin.verification,
        to_verify=spec["to_verify"], reading_minutes=spec["reading_minutes"], window_days=spec["window_days"],
        thermal_max=spec["thermal_max"], upper_precarious_max=spec["upper_precarious_max"],
        upper_critical_max=spec["upper_critical_max"], lower_precarious_max=spec["lower_precarious_max"],
        lower_critical_max=spec["lower_critical_max"],
        **{k: pairs[(127, 220)]["line_line"][k] for k in EDGE_KEYS},
    )
    assert from_file == builtin


def check_en50160(spec: dict[str, Any]) -> None:
    builtin = DURATION_CRITERIA["en50160_weekly"]
    envelope = FRAMEWORKS["en50160_envelope"]
    _same_numbers(spec, builtin, (*EDGE_KEYS, *SHARES, "reading_minutes", "window_days"))
    assert (spec["adequate_lo_pu"], spec["adequate_hi_pu"]) == (envelope.v_min_pu, envelope.v_max_pu)
    assert envelope.kind is CriterionKind.STATISTICAL
    assert spec["reference"] == builtin.reference
    assert spec["to_verify"] is builtin.to_verify is envelope.to_verify is True
    assert spec["verification"].startswith(builtin.verification.split(" (")[0])   # "Not checked against the text of EN 50160"
    assert DurationCriterion.allowed(spec["lower_precarious_max"], 1008) == 50    # the 5 % allowance, lower side only
    text = " ".join(spec["notes"]) + " " + spec["verification"]
    # Known differences with the built-ins (kept on purpose, each one asserted so a change is noticed):
    #  1. the edition cited by the repo, EN 50160:2010+A3:2019, is in the verification text of en50160_envelope only,
    #     not in en50160_weekly; the file cites the same edition.
    assert "EN 50160:2010+A3:2019" in envelope.verification
    assert "EN 50160:2010+A3:2019" in text
    assert "EN 50160:2010+A3:2019" not in builtin.reference + builtin.verification
    #  2. the open edition question (2022+A1:2025) and the 99 % medium-voltage remark exist only in the file.
    assert "EN 50160:2022+A1:2025" in text and "99 %" in text
    assert "2022" not in builtin.reference + builtin.verification + envelope.verification
    assert "99 %" not in builtin.reference + builtin.verification + envelope.verification


def check_ansi(spec: dict[str, Any]) -> None:
    framework = FRAMEWORKS["ansi_c84_range_a"]
    assert (spec["adequate_lo_pu"], spec["adequate_hi_pu"]) == (framework.v_min_pu, framework.v_max_pu)
    assert framework.kind is CriterionKind.INSTANTANEOUS
    # zero tolerance on instantaneous values: no share, no precarious band, no window
    assert [spec[k] for k in SHARES] == [0.0] * len(SHARES)
    assert (spec["critical_lo_pu"], spec["critical_hi_pu"]) == (spec["adequate_lo_pu"], spec["adequate_hi_pu"])
    assert spec["reading_minutes"] is None and spec["window_days"] is None
    assert spec["reference"] == framework.reference
    assert spec["to_verify"] is framework.to_verify is True
    assert spec["verification"] == framework.verification
    # Known difference: the built-in has no DurationCriterion for it, so shares and window have no counterpart
    # to compare against; they follow from the framework being instantaneous (asserted above).
    assert "ansi_c84_range_a" not in DURATION_CRITERIA


CHECKS: dict[str, Callable[[dict[str, Any]], None]] = {
    "prodist_m8": check_prodist,
    "en50160_weekly": check_en50160,
    "ansi_c84_range_a": check_ansi,
}


# --------------------------------------------------------------------------- tests

def test_files_cover_exactly_the_known_sets() -> None:
    assert set(load_all()) == set(CHECKS)


@pytest.mark.parametrize("stem", sorted(CHECKS))
def test_schema(stem: str) -> None:
    spec = load_all()[stem]
    for key, kind in REQUIRED.items():
        assert key in spec, f"{stem}: missing key {key!r}"
        if kind is float:
            assert _is_number(spec[key]), f"{stem}.{key} must be a number"
        else:
            assert type(spec[key]) is kind, f"{stem}.{key} must be {kind.__name__}"
    assert spec["schema_version"] == 1
    assert spec["id"] == stem
    assert spec["family"] == FAMILY
    assert spec["status"] in STATUSES
    assert spec["notes"] and all(isinstance(n, str) and n for n in spec["notes"])
    assert spec["reference"] and spec["verification"]
    assert ("reading_minutes" in spec) and ("window_days" in spec)
    rm, wd = spec["reading_minutes"], spec["window_days"]
    assert (rm is None) == (wd is None), "reading_minutes and window_days are both set or both null"
    if rm is not None:
        assert isinstance(rm, int) and isinstance(wd, int) and rm > 0 and wd > 0
    for k in SHARES:
        assert 0.0 <= spec[k] <= 1.0, f"{stem}.{k} must be in [0, 1]"
    lo, hi = spec["adequate_lo_pu"], spec["adequate_hi_pu"]
    c_lo, c_hi = spec.get("critical_lo_pu", lo), spec.get("critical_hi_pu", hi)
    assert 0.0 < c_lo <= lo < hi <= c_hi, f"{stem}: bands must satisfy crit_lo <= adeq_lo < adeq_hi <= crit_hi"
    for entry in spec.get("nominal_pairs", []):
        assert len(entry["nominal_pair_v"]) == 2
        for name in ("line_line", "phase_neutral"):
            col = entry[name]
            assert col["base_v"] > 0
            assert 0.0 < col["critical_lo_v"] < col["adequate_lo_v"] < col["adequate_hi_v"] < col["critical_hi_v"]
            assert 0.0 < col["critical_lo_pu"] < col["adequate_lo_pu"] < col["adequate_hi_pu"] < col["critical_hi_pu"]


def test_ids_are_unique_and_files_are_ascii() -> None:
    specs = load_all()
    ids = [s["id"] for s in specs.values()]
    assert len(ids) == len(set(ids))
    for path in [*JURISDICTIONS.glob("*.json"), JURISDICTIONS / "README.md"]:
        path.read_bytes().decode("ascii")                         # raises on any non-ASCII byte


@pytest.mark.parametrize("stem", sorted(CHECKS))
def test_set_agrees_with_builtins_and_protocol_files(stem: str) -> None:
    CHECKS[stem](load_all()[stem])


def _numeric_paths(node: Any, path: tuple = ()) -> list[tuple]:
    if isinstance(node, dict):
        return [p for k, v in node.items() if k != "schema_version" for p in _numeric_paths(v, (*path, k))]
    if isinstance(node, list):
        return [p for i, v in enumerate(node) if not isinstance(v, str) for p in _numeric_paths(v, (*path, i))]
    return [path] if _is_number(node) else []


@pytest.mark.parametrize("stem", sorted(CHECKS))
def test_a_changed_number_is_caught(stem: str) -> None:
    """Mutate each numeric field in turn: the comparison with the built-ins must fail every time."""
    spec = load_all()[stem]
    paths = _numeric_paths(spec)
    assert paths
    survivors = []
    for path in paths:
        mutated = copy.deepcopy(spec)
        node = mutated
        for key in path[:-1]:
            node = node[key]
        node[path[-1]] = node[path[-1]] + 1e-6 if isinstance(node[path[-1]], float) else node[path[-1]] + 1
        try:
            CHECKS[stem](mutated)
        except AssertionError:
            continue
        survivors.append(path)
    assert not survivors, f"{stem}: changing these fields was not detected: {survivors}"


def test_provisional_sets_are_flagged_and_none_overclaims() -> None:
    builtin_flags = {
        "prodist_m8": [DURATION_CRITERIA["prodist_m8_drp_drc"].to_verify, FRAMEWORKS["prodist_m8_bt"].to_verify,
                       _protocol("prodist_m8_127v.json")["to_verify"], _protocol("prodist_m8_380v.json")["to_verify"]],
        "en50160_weekly": [DURATION_CRITERIA["en50160_weekly"].to_verify, FRAMEWORKS["en50160_envelope"].to_verify],
        "ansi_c84_range_a": [FRAMEWORKS["ansi_c84_range_a"].to_verify],
    }
    for stem, spec in load_all().items():
        assert spec["provisional"] is (spec["status"] == "provisional-to_verify")
        if spec["provisional"]:
            assert spec["to_verify"] is True, f"{stem}: a provisional set must have to_verify true"
        if spec["status"] == "verified-in-text":
            assert spec["to_verify"] is False
        if not spec["to_verify"]:
            assert not any(builtin_flags[stem]), f"{stem}: claims to_verify false but a built-in says true"
    assert load_all()["en50160_weekly"]["provisional"] and load_all()["ansi_c84_range_a"]["provisional"]
    assert load_all()["prodist_m8"]["status"] == "verified-in-text"


def test_loading_leaves_the_builtins_unchanged() -> None:
    before = builtin_snapshot()
    specs = load_all()
    for stem, check in CHECKS.items():
        check(specs[stem])
    load_all()
    assert builtin_snapshot() == before


def test_only_the_readers_named_in_the_readme_use_these_files() -> None:
    """The README names every module that reads a data mirror; a new reader must update it (and this test)."""
    package = ROOT / "simulator" / "gridsense_sim"
    readers = {path.relative_to(ROOT).as_posix() for path in package.rglob("*.py")
               if "criteria/jurisdictions" in path.read_text(encoding="utf-8")}
    assert readers == {"simulator/gridsense_sim/benchmark_panel.py"}
    readme = (JURISDICTIONS / "README.md").read_text(encoding="utf-8")
    assert all(f"`{reader}`" in readme for reader in readers)


def test_readme_names_the_families_and_the_unread_rise_documents() -> None:
    text = (JURISDICTIONS / "README.md").read_text(encoding="utf-8")
    assert FAMILY in text and "Rise-limit family" in text and "Thermal limits" in text
    for doc in ("VDE-AR-N 4105", "Synergrid C10/11", "ER P28"):
        assert doc in text
    assert "not-read" in text and "statements by the owner" in text and "have not been read" in text
    for status in STATUSES:
        assert status in text
    for stem in CHECKS:
        assert f"`{stem}.json`" in text
