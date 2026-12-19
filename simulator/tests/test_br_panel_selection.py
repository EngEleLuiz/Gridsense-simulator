"""R-BR-10: selection of the Brazilian networks of the 10-network panel (items A8b and A9).

Synthetic populations only: identifiers below are invented, and the BDGD-shaped CSV used for the command-line
tests is the synthetic fixture of ``_bdgd_fixtures``. The four given networks of the production run are read
from the committed ``data-manifests`` only to check how they map to cells.
"""

from __future__ import annotations

import hashlib
import json
import random
import re
import sys
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))                 # the simulator folder of this tree
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

import _bdgd_fixtures as fx  # noqa: E402
import bdgd_shortlist as sl  # noqa: E402
import select_br_panel as cli  # noqa: E402
from gridsense_sim.bdgd import panel_selection as ps  # noqa: E402
from gridsense_sim.bdgd.panel_selection import ConverterFacts, NetworkFacts, TechnicalOutcome  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
SEED = "gridsense-v7-br-2026-12-19"
KV = {"A": 0.22, "B": 0.38}
KVA = {"S": 30.0, "M": 60.0, "L": 150.0}


def digest(cod_id: str, seed: str = SEED) -> str:
    """Independent of the module: the documented string is the seed, a vertical bar and the COD_ID."""
    return hashlib.sha256((seed + "|" + cod_id).encode("utf-8")).hexdigest()


def net(distributor: str, cod_id: str, cell: str = "A-S", **over) -> NetworkFacts:
    system, klass = cell.split("-")
    base = dict(distributor=distributor, source=f"src-{distributor}", edition="V11", cod_id=cod_id,
                rated_kva=KVA[klass], supply_kv=KV[system], secondary_phase_code="ABCN",
                single_transformer_id=True, shares_node_with_other_transformer=False, connected=True,
                consumer_units=20, longest_path_m=120.0, converter=ConverterFacts(False, (), 0.0))
    base.update(over)
    return NetworkFacts(**base)


def population(per_cell: int = 4, distributors: tuple[str, ...] = ("D1", "D2", "D3")) -> list[NetworkFacts]:
    out = []
    for cell in ps.CELLS:
        for i in range(per_cell):
            out.append(net(distributors[i % len(distributors)], f"{cell}-{i}", cell))
    return out


def given_four(distributors: tuple[str, str] = ("D1", "D1")) -> list[ps.GivenNetwork]:
    """Four given networks laid out like the real ones: A-L, A-L, B-L, B-M (voltage and rating decide the cell)."""
    return ps.parse_given([
        {"distributor": distributors[0], "cod_id": "GIVEN-1", "lv_kv": 0.22, "rated_kva": 225.0},
        {"distributor": distributors[0], "cod_id": "GIVEN-2", "lv_kv": 0.22, "rated_kva": 150.0},
        {"distributor": distributors[1], "cod_id": "GIVEN-3", "lv_kv": 0.38, "rated_kva": 112.5},
        {"distributor": distributors[1], "cod_id": "GIVEN-4", "lv_kv": 0.38, "rated_kva": 75.0}])


def manifest_of(sel: ps.PanelSelection) -> dict:
    return ps.build_manifest(sel, [{"label": "synthetic", "distributor": "D1", "edition": "V11"}])


def cells_of(sel: ps.PanelSelection) -> list[str]:
    return [p["cell"] for p in sel.picks]


# --- hash order -----------------------------------------------------------------------------------------------------

def test_hash_order_uses_the_documented_string() -> None:
    ids = [f"X{i}" for i in range(30)]
    expected = sorted(ids, key=digest)
    got = [r.cod_id for r in ps.hash_order(SEED, [net("D1", i) for i in ids])]
    assert got == expected
    assert ps.network_hash(SEED, "X7") == digest("X7")
    assert ps.DEFAULT_SEED == SEED


def test_pick_is_the_first_of_its_cell_in_hash_order_and_records_the_digest() -> None:
    pop = [net("D1", f"S{i}", "A-S") for i in range(8)] + [net("D2", f"T{i}", "A-S") for i in range(8)]
    sel = ps.select_panel(pop, [], quotas={**dict.fromkeys(ps.CELLS, 0), "A-S": 2}, steps=2, technical_check=None)
    first_two = sorted((r.cod_id for r in pop), key=digest)[:2]
    assert [p["cod_id"] for p in sel.picks] == first_two
    assert [p["hash"] for p in sel.picks] == [digest(c) for c in first_two]


# --- determinism and row order --------------------------------------------------------------------------------------

def test_two_runs_are_byte_identical() -> None:
    a = ps.dump_json(manifest_of(ps.select_panel(population(), given_four())))
    b = ps.dump_json(manifest_of(ps.select_panel(population(), given_four())))
    assert a == b and a.endswith("}\n") and "\r" not in a and a.isascii()


def test_selection_does_not_depend_on_row_order() -> None:
    pop = population(per_cell=6)
    base = ps.dump_json(manifest_of(ps.select_panel(pop, given_four())))
    for seed in range(5):
        shuffled = list(pop)
        random.Random(seed).shuffle(shuffled)
        assert ps.dump_json(manifest_of(ps.select_panel(shuffled, given_four()))) == base


def test_same_cod_id_in_two_distributors_is_ordered_by_distributor_whatever_the_row_order() -> None:
    a, b = net("D1", "SHARED", "A-S"), net("D2", "SHARED", "A-S")
    assert [r.distributor for r in ps.hash_order(SEED, [b, a])] == ["D1", "D2"]
    quotas = {**dict.fromkeys(ps.CELLS, 0), "A-S": 1}
    for rows in ([a, b], [b, a]):
        sel = ps.select_panel(rows, [], quotas=quotas, steps=1)
        assert (sel.picks[0]["distributor"], sel.picks[0]["cod_id"]) == ("D1", "SHARED")


def test_duplicate_network_keys_are_refused() -> None:
    with pytest.raises(ps.SelectionInputError, match="repeats"):
        ps.select_panel([net("D1", "X"), net("D1", "X")], [])


# --- quotas, deficits, tie-break ---------------------------------------------------------------------------------------

def test_given_networks_count_toward_their_cells() -> None:
    g = given_four()
    assert [x.cell for x in g] == ["A-L", "A-L", "B-L", "B-M"]
    assert ps.size_class(45.0) == "S" and ps.size_class(45.1) == "M" and ps.size_class(75.0) == "M"
    assert ps.size_class(75.1) == "L"


def test_default_run_fills_six_largest_deficits_in_fixed_order_recomputing_each_step() -> None:
    sel = ps.select_panel(population(per_cell=6), given_four())
    # deficits A-S 2, A-M 2, A-L 0 (given 2 of quota 1), B-S 2, B-M 1, B-L 0; six steps, one network per step
    assert sel.initial_deficits == {"A-S": 2, "A-M": 2, "A-L": 0, "B-S": 2, "B-M": 1, "B-L": 0}
    assert cells_of(sel) == ["A-S", "A-M", "B-S", "A-S", "A-M", "B-S"]
    assert [p["step"] for p in sel.picks] == [1, 2, 3, 4, 5, 6]
    m = manifest_of(sel)
    assert m["cells"]["A-L"]["over_quota"] == 1 and m["cells"]["B-M"]["residual_deficit"] == 1
    assert m["cells"]["B-M"]["not_filled_step_budget"] == 1 and m["cells"]["B-M"]["unmet_no_eligible_network"] == 0
    assert m["steps"] == 6 and m["complete"] is True and m["unmet_deficits"] == {}


def test_largest_deficit_wins_and_ties_follow_the_fixed_cell_order() -> None:
    quotas = {"A-S": 1, "A-M": 1, "A-L": 1, "B-S": 1, "B-M": 3, "B-L": 1}
    sel = ps.select_panel(population(per_cell=6), [], quotas=quotas, steps=3)
    assert cells_of(sel) == ["B-M", "B-M", "A-S"]       # 3, then 2, then a five-way tie at 1 -> first in order
    quotas = {"A-S": 2, "A-M": 2, "A-L": 0, "B-S": 2, "B-M": 0, "B-L": 0}
    assert cells_of(ps.select_panel(population(per_cell=6), [], quotas=quotas, steps=4)) == \
        ["A-S", "A-M", "B-S", "A-S"]


def test_quota_arithmetic_rejects_bad_quotas_and_too_many_given() -> None:
    with pytest.raises(ps.SelectionInputError, match="quotas"):
        ps.select_panel(population(), [], quotas={"A-S": 1})
    with pytest.raises(ps.SelectionInputError, match="exceed"):
        ps.select_panel(population(), given_four(), quotas={**dict.fromkeys(ps.CELLS, 0), "A-S": 2})


def test_given_networks_are_never_picked_again() -> None:
    g = given_four()
    pop = population(per_cell=6) + [net("D1", "GIVEN-4", "B-M")]
    sel = ps.select_panel(pop, g, quotas={**dict.fromkeys(ps.CELLS, 0), "B-M": 3}, steps=2)
    assert "GIVEN-4" not in [p["cod_id"] for p in sel.picks]


def test_given_mapping_is_validated() -> None:
    with pytest.raises(ps.SelectionInputError, match="neither 0.22"):
        ps.parse_given([{"distributor": "D", "cod_id": "x", "lv_kv": 0.23, "rated_kva": 30}])
    with pytest.raises(ps.SelectionInputError, match="missing"):
        ps.parse_given([{"distributor": "D", "cod_id": "x", "lv_kv": 0.22}])
    with pytest.raises(ps.SelectionInputError, match="repeat"):
        ps.parse_given([{"distributor": "D", "cod_id": "x", "lv_kv": 0.22, "rated_kva": 30}] * 2)


def test_the_four_networks_of_the_committed_manifests_map_to_cells() -> None:
    ref = cli.load_reference(REPO / "data-manifests" / "shortlist.json")
    given = {g.cod_id: g for g in cli.load_given(None, ref)}
    assert {k: v.cell for k, v in given.items()} == {"GUA04263": "A-L", "RIC08441": "A-L", "1_156": "B-L",
                                                     "1_43": "B-M"}
    assert given["GUA04263"].distributor == "Neoenergia Elektro" and given["1_43"].distributor == "Mux Energia"


# --- a cell with no eligible network ------------------------------------------------------------------------------------

def _without_eligible(cell: str) -> list[NetworkFacts]:
    return [net(r.distributor, r.cod_id, cell, consumer_units=3) if r.cod_id.startswith(cell) else r
            for r in population(per_cell=6)]


def test_cell_without_eligible_network_is_skipped_and_its_deficit_stays_unmet() -> None:
    base = ps.select_panel(population(per_cell=6), given_four())
    sel = ps.select_panel(_without_eligible("A-M"), given_four())
    assert not sel.complete
    assert [s["cell"] for s in sel.skipped_cells] == ["A-M"] and sel.skipped_cells[0]["deficit"] == 2
    assert not any(p["cell"] == "A-M" for p in sel.picks)
    for cell in ("A-S", "B-S"):                      # the other cells get exactly the picks they got before
        assert [p["cod_id"] for p in sel.picks if p["cell"] == cell] == \
            [p["cod_id"] for p in base.picks if p["cell"] == cell]
    m = manifest_of(sel)
    assert m["unmet_deficits"] == {"A-M": 2} and m["cells"]["A-M"]["unmet_no_eligible_network"] == 2
    assert m["complete"] is False
    # a deficit is never moved to another cell: A-M stays at 2 whatever else was picked
    assert sum(1 for g in sel.given if g.cell == "A-M") + sum(1 for p in sel.picks if p["cell"] == "A-M") == 0


# --- cap per distributor -----------------------------------------------------------------------------------------------

def _first_in_hash_is(distributor: str, others: tuple[str, ...]) -> list[NetworkFacts]:
    """A-S candidates where the hash-first one belongs to ``distributor``, the rest to ``others``."""
    ids = sorted((f"A-S-{i}" for i in range(6)), key=digest)
    return [net(distributor if i == 0 else others[i % len(others)], cod, "A-S") for i, cod in enumerate(ids)]


def test_cap_skips_a_first_candidate_that_would_exceed_it() -> None:
    pop = _first_in_hash_is("D1", ("D2", "D3")) + [net("D3", "B-M-0", "B-M"), net("D2", "B-S-0", "B-S")]
    quotas = {**dict.fromkeys(ps.CELLS, 0), "A-S": 1}
    sel = ps.select_panel(pop, given_four(("D1", "D9")), quotas={**quotas, "A-L": 2, "B-L": 1, "B-M": 1},
                          max_per_distributor=2, steps=1)
    first = sorted((f"A-S-{i}" for i in range(6)), key=digest)
    assert sel.cap["active"] is True and sel.cap["distributors_present"] == 3
    assert [s["cod_id"] for s in sel.cap_skips] == [first[0]]
    assert sel.picks[0]["cod_id"] == first[1] and sel.picks[0]["distributor"] != "D1"


def test_cap_is_disabled_with_fewer_than_three_distributors_and_the_limitation_is_recorded() -> None:
    pop = _first_in_hash_is("D1", ("D2",))
    sel = ps.select_panel(pop, given_four(("D1", "D9")), quotas={**dict.fromkeys(ps.CELLS, 0), "A-S": 1, "A-L": 2,
                                                                 "B-L": 1, "B-M": 1},
                          max_per_distributor=2, steps=1)
    first = sorted((f"A-S-{i}" for i in range(6)), key=digest)[0]
    assert sel.cap["active"] is False and sel.cap_skips == [] and sel.picks[0]["cod_id"] == first
    m = manifest_of(sel)
    assert any("cap disabled" in t for t in m["limitations"]) and m["cap"]["distributors_present"] == 2


def test_cap_counts_the_given_networks_and_defaults_to_four() -> None:
    assert ps.DEFAULT_MAX_PER_DISTRIBUTOR == 4 and ps.MIN_DISTRIBUTORS_FOR_CAP == 3
    # D1 holds 2 given; with the cap of 4 only two more D1 networks fit in the panel
    pop = [net("D1", f"A-S-{i}", "A-S") for i in range(10)] + [net("D2", "x", "A-S"), net("D3", "y", "A-S")]
    sel = ps.select_panel(pop, given_four(("D1", "D9")), quotas={**dict.fromkeys(ps.CELLS, 0), "A-S": 8,
                                                                 "A-L": 2, "B-L": 1, "B-M": 1}, steps=8)
    assert sum(1 for p in sel.picks if p["distributor"] == "D1") == 2 and len(sel.picks) == 4


# --- replacement after a technical failure -----------------------------------------------------------------------------

def _scripted_check(plan: dict[str, TechnicalOutcome], calls: list[str]):
    def check(f: NetworkFacts) -> TechnicalOutcome:
        calls.append(f.cod_id)
        return plan.get(f.cod_id, TechnicalOutcome(True, max_abs_dv_pu=1e-4))
    return check


def test_replacement_after_cross_check_and_conversion_failures_is_logged_in_hash_order() -> None:
    pop = [net("D1", f"A-S-{i}", "A-S") for i in range(6)] + [net("D2", f"B-S-{i}", "B-S") for i in range(3)]
    order = sorted((f"A-S-{i}" for i in range(6)), key=digest)
    plan = {order[0]: TechnicalOutcome(False, "cross_check", 2e-3), order[1]: TechnicalOutcome(False, "conversion")}
    calls: list[str] = []
    quotas = {**dict.fromkeys(ps.CELLS, 0), "A-S": 1}
    sel = ps.select_panel(pop, [], quotas=quotas, steps=1, technical_check=_scripted_check(plan, calls))
    assert sel.picks[0]["cod_id"] == order[2]
    assert calls == order[:3]                                    # lazy: only what the selection needed
    assert [(r["cod_id"], r["reason"], r["stage"], r["replaced_by"]["cod_id"]) for r in sel.replacements] == [
        (order[0], "G6_cross_check_failure", "cross_check", order[2]),
        (order[1], "G6_conversion_failure", "conversion", order[2])]
    assert sel.replacements[0]["max_abs_dv_pu"] == 2e-3
    m = manifest_of(sel)
    assert m["population"]["technical_failures_at_pick_time"] == {"G6_conversion_failure": 1,
                                                                  "G6_cross_check_failure": 1}
    assert m["selected"][0]["gates"]["G6"] == "pass"


def test_replacement_never_leaves_the_cell_and_an_exhausted_cell_is_not_filled_from_another() -> None:
    pop = [net("D1", f"A-S-{i}", "A-S") for i in range(2)] + [net("D2", f"B-S-{i}", "B-S") for i in range(4)]
    plan = {f"A-S-{i}": TechnicalOutcome(False, "cross_check", 5e-3) for i in range(2)}
    quotas = {**dict.fromkeys(ps.CELLS, 0), "A-S": 1, "B-S": 1}
    sel = ps.select_panel(pop, [], quotas=quotas, steps=2, technical_check=_scripted_check(plan, []))
    assert cells_of(sel) == ["B-S"] and not sel.complete
    assert all(r["replaced_by"] is None for r in sel.replacements) and len(sel.replacements) == 2
    assert sel.skipped_cells[0]["cell"] == "A-S"
    assert manifest_of(sel)["unmet_deficits"] == {"A-S": 1}


def test_technical_check_is_the_only_pick_time_input_and_is_called_lazily() -> None:
    calls: list[str] = []
    ps.select_panel(population(per_cell=6), given_four(), technical_check=_scripted_check({}, calls))
    assert len(calls) == 6                                       # six picks, no failure, nothing else evaluated
    import inspect
    params = set(inspect.signature(ps.select_panel).parameters)
    assert params == {"records", "given", "seed", "quotas", "steps", "max_per_distributor", "technical_check",
                      "cross_check_applied"}


def test_skipped_cross_check_is_recorded_loudly() -> None:
    sel = ps.select_panel(population(), given_four(), technical_check=_scripted_check({}, []),
                          cross_check_applied=False)
    m = manifest_of(sel)
    assert m["limitations"][0].startswith("CROSS-CHECK SKIPPED") and m["cross_check"]["applied"] is False
    assert all(p["gates"]["G6"] == "skipped" for p in m["selected"])
    assert "CROSS-CHECK SKIPPED" in ps.render_report(m)


# --- gates ------------------------------------------------------------------------------------------------------------

def test_exclusions_are_counted_under_the_first_failing_gate() -> None:
    pop = [
        net("D1", "dup", single_transformer_id=False, consumer_units=1, converter=None),
        net("D1", "shared", shares_node_with_other_transformer=True, converter=None),
        net("D1", "island", connected=False, converter=None),
        net("D1", "few", consumer_units=5, converter=None, supply_kv=None),
        net("D1", "short", longest_path_m=4.9, converter=None),
        net("D1", "norating", rated_kva=None),
        net("D1", "buildfail", converter=ConverterFacts(True)),
        net("D1", "converror", converter=ConverterFacts(False, ("SERVICE_DROP_LAYER_MISSING",), 0.0)),
        net("D1", "nokv", supply_kv=None, secondary_phase_code="AN"),
        net("D1", "nocode", secondary_phase_code=""),
        net("D1", "mismatch", converter=ConverterFacts(False, (), 0.06), secondary_phase_code="AN"),
        net("D1", "single", secondary_phase_code="AN"),
        net("D1", "two", secondary_phase_code="ABN"),
        net("D1", "ground", secondary_phase_code="AT"),
        net("D1", "othervolt", supply_kv=0.23),
        net("D1", "ok-a", "A-S"), net("D1", "ok-b", "B-L"),
    ]
    m = manifest_of(ps.select_panel(pop, []))
    by = m["population"]["excluded_by_reason"]
    assert {k: v for k, v in by.items() if v} == {
        "G1_duplicate_transformer_id": 1, "G1_shared_node": 1, "G1_not_connected": 1,
        "G2_too_few_consumer_units": 1, "G2_path_too_short": 1, "G3_rating_not_numeric": 1,
        "G3_conversion_error": 1, "G3_error_level_warning": 1, "G4_supply_voltage_missing": 1,
        "G4_phase_code_invalid": 1, "G4_consumer_voltage_code_mismatch": 1, "G5_single_phase": 1,
        "G5_two_phase": 1, "G5_ground_return": 1, "G5_unsupported_voltage": 1}
    assert m["population"]["excluded_by_gate"] == {"G1": 3, "G2": 2, "G3": 3, "G4": 3, "G5": 4}
    assert m["population"]["networks"] == 17 and m["population"]["passed_g1_to_g5"] == 2
    ungated = m["population"]["classification_of_all_networks_ignoring_gates"]
    assert ungated["G5_single_phase"] == 2 and ungated["unclassifiable"] == 3     # "few", "nokv", "nocode"; "mismatch" is single-phase too
    text = " ".join(m["declared_delimitations"]).lower()
    assert "single-phase" in text and "ground-return" in text


def test_a_network_that_passes_g1_and_g2_needs_converter_facts() -> None:
    with pytest.raises(ps.SelectionInputError, match="converter facts"):
        ps.apply_gates(net("D1", "x", converter=None))
    assert ps.needs_converter_facts(net("D1", "x")) is True
    assert ps.needs_converter_facts(net("D1", "x", consumer_units=2)) is False


@pytest.mark.parametrize("kv,code,expected", [
    (0.22, "ABCN", ("A", None)), (0.38, "ABCN", ("B", None)), (0.38, "ABC", ("B", None)),
    (0.22, "AN", (None, "G5_single_phase")), (0.22, "ABN", (None, "G5_two_phase")),
    (0.22, "AT", (None, "G5_ground_return")), (0.22, "ABT", (None, "G5_ground_return")),
    (0.23, "ABCN", (None, "G5_unsupported_voltage")), (0.254, "ABCN", (None, "G5_unsupported_voltage")),
    (None, "ABCN", (None, "unclassifiable")), (0.22, "", (None, "unclassifiable")),
    (0.22, "XYZ", (None, "unclassifiable"))])
def test_voltage_system_classification(kv, code, expected) -> None:
    assert ps.classify_voltage_system(kv, code) == expected


# --- manifest content and privacy ---------------------------------------------------------------------------------------

def _keys(obj, out=None) -> set[str]:
    out = set() if out is None else out
    if isinstance(obj, dict):
        for k, v in obj.items():
            out.add(str(k).lower())
            _keys(v, out)
    elif isinstance(obj, list):
        for v in obj:
            _keys(v, out)
    return out


def test_manifest_has_identifiers_and_hashes_only() -> None:
    m = manifest_of(ps.select_panel(population(), given_four()))
    keys = _keys(m)
    forbidden = {"geometry", "coordinates", "lat", "lon", "latitude", "longitude", "wkb", "consumers",
                 "consumer", "consumer_units", "customer", "customers", "load", "loads", "energy", "kwh",
                 "address", "name", "x", "y"}
    assert not keys & forbidden
    for pick in m["selected"]:
        assert set(pick) >= {"distributor", "cod_id", "bdgd_edition", "cell", "hash", "gates"}
    assert m["seed"] == SEED and m["quotas"] == ps.DEFAULT_QUOTAS and m["bdgd_editions"] == ["V11"]
    assert "design choice" in m["quotas_note"] and m["gate_order"] == list(ps.GATES)
    assert all(c["to_verify"] in (True, False) for c in m["conventions"])
    assert m["descriptor_ranges"]["status"] == "not_available"


def test_forbidden_keys_are_refused_when_the_manifest_is_built() -> None:
    with pytest.raises(ps.SelectionInputError, match="not allowed"):
        ps.assert_no_forbidden_keys({"selected": [{"cod_id": "x", "geometry": [1, 2]}]})
    sel = ps.select_panel(population(), given_four())
    with pytest.raises(ps.SelectionInputError, match="not allowed"):
        ps.build_manifest(sel, [{"label": "s", "coordinates": "x"}])


def test_descriptor_ranges_come_from_the_supplied_descriptors_and_skip_non_numeric_entries() -> None:
    sel = ps.select_panel(population(per_cell=6), [], quotas={**dict.fromkeys(ps.CELLS, 0), "A-S": 3}, steps=3)
    keys = [(p["distributor"], p["cod_id"]) for p in sel.picks]
    desc = {keys[0]: {"n_bus": 12.0, "radial": True, "notes": ["x"], "origin": "o"},
            keys[1]: {"n_bus": 30, "vmin": 0.93}, keys[2]: None}
    m = ps.build_manifest(sel, [], descriptors=desc)
    dr = m["descriptor_ranges"]
    assert dr["status"] == "computed" and dr["n_networks"] == 2 and dr["n_failed"] == 1
    assert dr["ranges"] == {"n_bus": {"min": 12.0, "max": 30.0, "n": 2}, "vmin": {"min": 0.93, "max": 0.93, "n": 1}}
    none = ps.build_manifest(sel, [], descriptors={}, descriptors_unavailable_reason="why not")["descriptor_ranges"]
    assert none["status"] == "not_available" and none["reason"] == "why not"


def test_manifest_declares_the_g6_dependence_on_the_hosting_capacity_search() -> None:
    m = manifest_of(ps.select_panel(population(), given_four()))
    note = m["g6_hosting_capacity_note"]
    assert m["g6_depends_on_hosting_capacity_search"] is True
    assert note == ps.G6_HOSTING_CAPACITY_NOTE and note in m["limitations"]
    for part in ("two solvers", "hosting-capacity search of the converted network", "pass/fail and max abs dV",
                 "never a hosting-capacity value or result file", "solver disagreement, not a capacity outcome"):
        assert part in note
    assert m["cross_check"]["tolerance_pu"] == 1e-3
    g6 = [c for c in m["conventions"] if c["id"] == "G6_tolerance"][0]
    assert "fixed by the owner" in g6["basis"] and "DEV-22" not in g6["basis"]


def test_quota_shortfall_is_declared_with_the_real_given_networks() -> None:
    ref = cli.load_reference(REPO / "data-manifests" / "shortlist.json")
    given = cli.load_given(None, ref)
    pop = [net("Neoenergia Elektro" if i % 2 else "Mux Energia", r.cod_id, r.cod_id[:3], source="s")
           for i, r in enumerate(population(per_cell=6))]
    sel = ps.select_panel(pop, given)
    m = manifest_of(sel)
    assert m["quota_shortfall"] == {"B-M": 1} and m["complete"] is True and m["unmet_deficits"] == {}
    assert any(t.startswith("QUOTA SHORTFALL: B-M 1") and "A-L +1" in t for t in m["limitations"])
    report = ps.render_report(m)
    assert report.splitlines()[2].startswith("**QUOTA SHORTFALL: B-M 1")
    assert ps.SKIPPED_CELL_STATEMENT in report
    assert ps.build_manifest(ps.select_panel(pop, [], quotas={**dict.fromkeys(ps.CELLS, 0), "A-S": 1}),
                             [])["quota_shortfall"] == {}


# --- result-blind guard ------------------------------------------------------------------------------------------------

def _imports(source: str) -> list[str]:
    return [line.strip() for line in source.splitlines() if re.match(r"\s*(import|from)\s", line)]


def test_selection_module_imports_no_result_reader_and_opens_no_file() -> None:
    src = Path(ps.__file__).read_text(encoding="utf-8")
    assert not [i for i in _imports(src) if re.search(r"hosting_capacity|run_protocol|results|validation|study", i)]
    for token in ("open(", "read_text", "read_bytes", "glob(", "rglob", "os.walk", "pd.read", "json.load(",
                  "data/", "results/"):
        assert token not in src, token
    assert re.search(r"(?m)^(import|from) (os|pathlib|glob|shutil)\b", src) is None


def test_script_reads_no_result_file_and_imports_the_cross_check_lazily() -> None:
    src = (REPO / "scripts" / "select_br_panel.py").read_text(encoding="utf-8")
    assert "hosting_capacity" not in src and "run_protocol" not in src and "results" not in src.replace(
        "result-blind", "")
    assert not re.search(r"(?m)^import validate_bdgd_against_opendss", src)       # only indented (lazy) imports


# --- draft row ------------------------------------------------------------------------------------------------------------

def test_committed_draft_row_is_the_placeholder_rendering_and_is_free_of_decimals() -> None:
    committed = (REPO / "docs" / "drafts" / "deviation-row-br-selection.md").read_text(encoding="utf-8")
    assert committed == ps.render_draft_row(None)
    row = [ln for ln in committed.splitlines() if ln.startswith("| DEV-<n>")][0]
    assert row.count(ps.PLACEHOLDER) == 6 and len(row.split(" | ")) == 5
    assert not re.search(r"\d\.\d", row) and committed.isascii()
    assert "gridsense-v7-br-2026-12-19" in row and "design choice" in row and "unchanged" in row
    assert "a cell without an eligible network is skipped and the step goes to the next largest deficit" in row
    assert "reads only pass or fail and the maximum absolute voltage difference, never a hosting-capacity value or "\
        "a result file" in row
    assert "never based on a hosting-capacity result" not in row and "cannot see a hosting-capacity" not in row


def test_filled_draft_row_has_the_realised_counts() -> None:
    m = manifest_of(ps.select_panel(population(per_cell=6), given_four()))
    text = ps.render_draft_row(m)
    assert ps.PLACEHOLDER not in text
    assert f"{m['population']['networks']} networks in the population" in text
    assert m["selected"][0]["cod_id"] in text


# --- the script on a synthetic BDGD-shaped release ---------------------------------------------------------------------------

def _write_release(root: Path) -> Path:
    """The converter fixture made clean: T1 (75 kVA, 380/220 V) has 6 consumers and a connected network."""
    tables = fx.tables()
    seg = tables["SSDBT"]
    tables["SSDBT"] = seg[seg["COD_ID"] != "S6"].reset_index(drop=True)
    con = tables["UCBT_tab"]
    con = con[~con["COD_ID"].isin(["U6", "U7"])]
    tables["UCBT_tab"] = fx.pd.concat(
        [con, fx.pd.DataFrame([fx._consumer("U11", "L3", "ABCN", 300, "RES1")])], ignore_index=True)
    path = root / "raw" / "rel"
    path.mkdir(parents=True)
    for name, df in tables.items():
        df.to_csv(path / f"{name}.csv", sep=";", index=False)
    return path


def _setup(tmp_path: Path, wrong_hash: bool = False) -> dict[str, Path]:
    rel = _write_release(tmp_path)
    sources = tmp_path / "sources.json"
    sources.write_text(json.dumps([{"label": "rel", "distributor": "Dist X", "edition": "V11",
                                    "date": "2025-12-31", "path": "raw/rel"}]), encoding="utf-8")
    sha = "0" * 64 if wrong_hash else sl.hash_source(rel)[0]
    ref = tmp_path / "ref.json"
    ref.write_text(json.dumps({"sources": [{"label": "rel", "distributor": "Dist X", "edition": "V11",
                                            "sha256": sha}],
                               "selected": [{"id": "G1", "source": "rel", "lv_kv": 0.22, "rated_kva": 225.0},
                                            {"id": "G2", "source": "rel", "lv_kv": 0.22, "rated_kva": 150.0},
                                            {"id": "G3", "source": "rel", "lv_kv": 0.38, "rated_kva": 112.5},
                                            {"id": "G4", "source": "rel", "lv_kv": 0.38, "rated_kva": 75.0}]}),
                   encoding="utf-8")
    return {"sources": sources, "ref": ref, "manifest": tmp_path / "out" / "m.json",
            "report": tmp_path / "out" / "r.md", "draft": tmp_path / "out" / "d.md"}


def _argv(p: dict[str, Path], *extra: str) -> list[str]:
    return ["--sources", str(p["sources"]), "--manifest-ref", str(p["ref"]), "--out-manifest", str(p["manifest"]),
            "--out-report", str(p["report"]), "--out-draft-row", str(p["draft"]), "--mv-kv", "13.8",
            "--load-factor", "0.5", "--vk-percent", "4.5", *extra]


def test_script_selects_the_only_eligible_network_and_exits_1_for_the_empty_cells(tmp_path) -> None:
    p = _setup(tmp_path)
    assert cli.main(_argv(p, "--skip-cross-check")) == 1
    m = json.loads(p["manifest"].read_text(encoding="utf-8"))
    assert [(s["cod_id"], s["cell"]) for s in m["selected"]] == [("T1", "B-M")]
    assert m["population"]["networks"] == 3 and m["population"]["passed_g1_to_g5"] == 1
    assert m["population"]["excluded_by_gate"]["G2"] == 2
    assert [s["cell"] for s in m["skipped_cells"]] == ["A-S", "A-M", "B-S"]
    assert m["limitations"][0].startswith("CROSS-CHECK SKIPPED") and m["cap"]["active"] is False
    assert m["sources"][0]["sha256"] == sl.hash_source(tmp_path / "raw" / "rel")[0]
    assert m["selected"][0]["gates"] == {"G1": "pass", "G2": "pass", "G3": "pass", "G4": "pass", "G5": "pass",
                                         "G6": "skipped"}
    report = p["report"].read_text(encoding="utf-8")
    assert "## Declared delimitations" in report and "ground-return" in report.lower()
    assert "<fill from the manifest>" not in p["draft"].read_text(encoding="utf-8")
    first = {k: p[k].read_bytes() for k in ("manifest", "report", "draft")}
    assert cli.main(_argv(p, "--skip-cross-check")) == 1                        # idempotent: same bytes
    assert first == {k: p[k].read_bytes() for k in ("manifest", "report", "draft")}


def test_script_applies_the_cross_check_lazily_and_logs_a_failure_as_a_replacement(tmp_path) -> None:
    p = _setup(tmp_path)
    seen: list[str] = []

    def failing(net, report, label):
        seen.append(label)
        return "ok", 2e-3

    assert cli.main(_argv(p), cross_check=failing) == 1
    m = json.loads(p["manifest"].read_text(encoding="utf-8"))
    assert seen == ["rel"] and m["selected"] == []
    assert [(r["cod_id"], r["reason"], r["replaced_by"]) for r in m["replacements"]] == [
        ("T1", "G6_cross_check_failure", None)]
    assert not any("CROSS-CHECK SKIPPED" in t for t in m["limitations"])
    assert cli.main(_argv(p), cross_check=lambda n, r, label: ("ok", 5e-4)) == 1
    ok = json.loads(p["manifest"].read_text(encoding="utf-8"))
    assert ok["selected"][0]["gates"]["G6"] == "pass" and ok["selected"][0]["technical_max_abs_dv_pu"] == 5e-4


def test_script_exit_code_2_for_invalid_input(tmp_path) -> None:
    assert cli.main(_argv(_setup(tmp_path / "a", wrong_hash=True), "--skip-cross-check")) == 2
    p = _setup(tmp_path / "b")
    assert cli.main(["--sources", str(tmp_path / "missing.json"), "--manifest-ref", str(p["ref"]),
                     "--out-manifest", str(p["manifest"]), "--out-report", str(p["report"])]) == 2
    assert cli.main(_argv(p, "--skip-cross-check", "--given", str(tmp_path / "nope.json"))) == 2


def test_script_converter_failure_at_pick_time_is_a_conversion_replacement(tmp_path) -> None:
    p = _setup(tmp_path)
    original = cli.PickBuilder.build

    def broken(self, facts):
        raise ValueError("synthetic conversion failure")

    cli.PickBuilder.build = broken
    try:
        assert cli.main(_argv(p, "--skip-cross-check")) == 1
    finally:
        cli.PickBuilder.build = original
    m = json.loads(p["manifest"].read_text(encoding="utf-8"))
    assert [r["reason"] for r in m["replacements"]] == ["G6_conversion_failure"] and m["selected"] == []
    assert "synthetic" not in p["manifest"].read_text(encoding="utf-8")               # notes are never written


def test_graph_facts() -> None:
    assert cli.graph_facts("a", [("a", "b", 3.0), ("b", "c", 4.0)]) == (True, 7.0)
    assert cli.graph_facts("a", [("a", "b", 3.0), ("x", "y", 1.0)]) == (False, 3.0)
    assert cli.graph_facts("z", [("a", "b", 3.0)]) == (False, 0.0)
    assert cli.graph_facts("a", []) == (False, 0.0)


def test_opendss_adapter_reads_only_status_and_deviation(monkeypatch) -> None:
    called = {}

    @contextmanager
    def registered_feeder(net, built, label):
        called["label"] = label
        yield "bdgd_x"

    def compare_feeder(net, name, **kw):
        called["kw"] = kw
        return {"status": "ok", "max_abs_dv_pu": 4e-4, "hosting_capacity": {"percent_difference": 99.0}}

    fake = SimpleNamespace(registered_feeder=registered_feeder, compare_feeder=compare_feeder)
    monkeypatch.setitem(sys.modules, "validate_bdgd_against_opendss", fake)
    assert cli.opendss_cross_check(0.25)(object(), object(), "rel") == ("ok", 4e-4)
    assert called == {"label": "rel", "kw": {"load_scale": 0.25}}
    check = cli.make_technical_check(SimpleNamespace(build=lambda f: (object(), object())),
                                     lambda n, r, label: ("unsupported", None))
    assert check(net("D1", "x")).stage == "cross_check"
    check = cli.make_technical_check(SimpleNamespace(build=lambda f: (object(), object())),
                                     lambda n, r, label: ("ok", 1e-3))
    assert check(net("D1", "x")).ok is True                               # the tolerance is inclusive


def test_script_computes_descriptor_ranges_with_an_injected_describer_and_with_the_real_one(tmp_path) -> None:
    p = _setup(tmp_path)
    seen = []

    def fake(net, meta):
        seen.append(meta)
        return {"n_bus": 7.0, "notes": []}

    assert cli.main(_argv(p, "--skip-cross-check"), describe=fake) == 1
    m = json.loads(p["manifest"].read_text(encoding="utf-8"))
    assert m["descriptor_ranges"]["ranges"] == {"n_bus": {"min": 7.0, "max": 7.0, "n": 1}}
    assert seen[0]["origin"] == "bdgd_converter" and seen[0]["consumer_basis"] == "consumer_unit"
    assert seen[0]["nominal_voltage_v"] == pytest.approx(380.0)
    assert "characterization_module" not in m["build_inputs"]
    assert cli.main(_argv(p, "--skip-cross-check")) == 1                        # the real describe_network
    real = json.loads(p["manifest"].read_text(encoding="utf-8"))["descriptor_ranges"]
    assert real["status"] == "computed" and real["n_networks"] == 1 and real["ranges"]
    assert cli.main(_argv(p, "--skip-cross-check", "--skip-descriptors")) == 1
    skipped = json.loads(p["manifest"].read_text(encoding="utf-8"))["descriptor_ranges"]
    assert skipped["status"] == "not_available" and "skip-descriptors" in skipped["reason"]


def test_an_exception_inside_one_cross_check_is_a_logged_technical_failure(tmp_path) -> None:
    p = _setup(tmp_path)

    def crashing(net, report, label):
        raise RuntimeError("solver exploded")

    assert cli.main(_argv(p, "--skip-descriptors"), cross_check=crashing) == 1
    m = json.loads(p["manifest"].read_text(encoding="utf-8"))
    assert [(r["cod_id"], r["reason"]) for r in m["replacements"]] == [("T1", "G6_cross_check_failure")]
    assert "exploded" not in p["manifest"].read_text(encoding="utf-8")


def test_failure_to_load_opendss_and_unexpected_errors_exit_2_not_1(tmp_path, monkeypatch) -> None:
    p = _setup(tmp_path)
    monkeypatch.setitem(sys.modules, "validate_bdgd_against_opendss", None)       # import raises ImportError
    assert cli.main(_argv(p, "--skip-descriptors")) == 2

    def boom(args, cross_check=None, describe=None):
        raise RuntimeError("boom")

    monkeypatch.setattr(cli, "run", boom)
    assert cli.main(_argv(p, "--skip-cross-check")) == 2
