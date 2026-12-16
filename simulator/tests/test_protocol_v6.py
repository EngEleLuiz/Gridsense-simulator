"""Protocol v6 (checklist A8c): structure only, nothing is run.

The file may be in one of two states, and both are accepted: the partial state (frozen false, status "not frozen"
and "partially filled", placeholders may remain) or a frozen file (frozen true, no "<OWNER" left, no "sha256" field:
the hash lives in the deviation log). Every check takes the document, so in-memory documents go through the same code.
"""

from __future__ import annotations

import copy
import json
import re
import sys
from pathlib import Path
from typing import Any, Iterator

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from build_protocol_v6 import find_placeholders  # noqa: E402  the placeholder scan of the builder

PROTOCOL_DIR = ROOT / "protocol"
V6 = PROTOCOL_DIR / "protocol-v6.json"
SKELETON = PROTOCOL_DIR / "protocol-v6.skeleton.json"
SHORTLIST = ROOT / "data-manifests" / "shortlist.json"
FEEDER_MANIFESTS = ROOT / "data-manifests" / "feeders"
SHORTLIST_COMMIT = "224ea4f"      # the commit that records the shortlist the protocol is filled from

GROUPS = [
    "Q_br_voltage_base", "R_br_qsts_duration", "S_br_binding_constraint", "T_br_allocation",
    "U_br_trafo_limit", "V_br_operating_point", "W_br_source_voltage", "X_br_power_factor",
]
HYPOTHESES = {f"H-BR{n}" for n in range(1, 7)}
RESULT_KEYS = ("results", "sha256", "frozen_sha256", "derived_from")

# Placeholder kinds that may still be present: values the BDGD manifests do not record (or that the owner
# decides), the per-feeder fields of the run templates (expanded once per feeder, so not filled here), and the
# generic "<OWNER: ...>" wording of the freeze checklist and of the description. Trailing digits (feeder
# slot numbers) are stripped before the comparison.
ALLOWED_KINDS = {
    "...",
    "deterministic selection rule of checklist item A8b, with the commit that fixes it",
    "deterministic selection rule of checklist item A8b",
    "feeders excluded by the rule because their quality report shows an island, a null node or a flagged "
    "transformer impedance, each with its name",
    "feeders excluded by the quality-report conditions, with names",
    "feeder label",
    "primary kV",
    "path of the BDGD source of this feeder's distributor (.gdb, .gpkg or layer directory) under data/",
    "transformer id (COD_ID) of this feeder",
    "primary voltage of this feeder, kV line-to-line",
    "secondary voltage of this feeder, kV line-to-line",
    "origin text of this feeder: distributor, BDGD release, position date",
    "load factor for --bdgd-load-factor",
    "short-circuit voltage for --bdgd-vk-percent",
    "operating point, load scale",
    "estimate_min from a timing run",
    "path of the documented per-consumer series",
    "number of feeders selected",
    "label, transformer id (COD_ID), primary kV, secondary kV, BDGD source path and origin text of every "
    "feeder; the sources may differ because checklist A8b asks for at least two distributors or regions",
    "load factor",
    "short-circuit voltage",
    "operating point, load scale shared by groups S, T and the sweeps",
    "keep BDGD ids or not",
    "estimate_min of each run, from a timing run",
    "documented per-consumer series for group R, if one is ever built",
}
_PLACEHOLDER = re.compile(r"<OWNER: (.*?)>")


def _v6() -> dict:
    return json.loads(V6.read_text(encoding="utf-8"))


def _skeleton() -> dict:
    return json.loads(SKELETON.read_text(encoding="utf-8"))


def _skeleton_for(n: int) -> dict:
    """The skeleton with its per-feeder slots extended (or cut) to ``n`` entries, numbered like the existing ones.

    The skeleton file itself is not edited: it keeps the slots it was written with, and a slot beyond them is the
    last one with its trailing number replaced.
    """
    sk = _skeleton()
    slots = sk["feeders"]["list"]
    last = slots[-1]
    while len(slots) < n:
        k = len(slots) + 1
        slots.append({key: re.sub(r"\d+(?=>)", str(k), val) for key, val in last.items()})
    del slots[n:]
    return sk


def _walk(node: Any, path: tuple = ()) -> Iterator[tuple[tuple, Any]]:
    yield path, node
    if isinstance(node, dict):
        for k, v in node.items():
            yield from _walk(v, (*path, k))
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from _walk(v, (*path, i))


def _placeholders(doc: dict) -> list[tuple[tuple, str]]:
    return [(p, m) for p, v in _walk(doc) if isinstance(v, str) for m in _PLACEHOLDER.findall(v)]


def _kind(text: str) -> str:
    return re.sub(r"\s*\d+$", "", text)


def _selected() -> list[dict]:
    """The selected feeders of the manifest, in rank order, joined with their source record."""
    sl = json.loads(SHORTLIST.read_text(encoding="utf-8"))
    assert sl["status"] == "ok"
    sources = {s["label"]: s for s in sl["sources"]}
    return [{**sel, "source_record": sources[sel["source"]]} for sel in sorted(sl["selected"], key=lambda r: r["rank"])]


# Placeholders that must remain because no manifest records the value (inventing one would be a guess).
MUST_REMAIN = {
    ("feeders", "selection_rule"), ("feeders", "exclusions"),
    *{("feeders", "list", i, k) for i in range(len(_selected())) for k in ("label", "mv_kv")},
}
# Fields filled from the manifests: no placeholder may remain in any of them.
FILLED = {("feeders", "count"), *{("feeders", "list", i, k) for i in range(len(_selected()))
                                  for k in ("transformer_id", "lv_kv", "bdgd_source", "source_label")}}
# The only places where v6 differs from the skeleton.
CHANGED = FILLED | {("status",), ("description",)}


def _state(doc: dict) -> str:
    """"partial" (frozen false) or "frozen" (frozen true); anything else is rejected."""
    assert isinstance(doc.get("frozen"), bool), f"'frozen' must be true or false, got {doc.get('frozen')!r}"
    return "frozen" if doc["frozen"] else "partial"


def check_header(doc: dict, raw: bytes | None = None) -> str:
    """Both states: identity, the state rules, no result keys, file format. Returns the state.

    partial: frozen false, status says "not frozen" and "partially filled", placeholders may remain.
    frozen:  frozen true, no "<OWNER" left anywhere (the scan of the builder), no "sha256" field (the hash lives
             in the deviation log, not in the file), status no longer says "not frozen".
    """
    assert doc["id"] == "protocol-v6"
    state = _state(doc)
    status = doc["status"]
    if state == "partial":
        assert "not frozen" in status and "partially filled" in status, f"partial state needs the status text: {status!r}"
    else:
        assert "not frozen" not in status.lower(), f"frozen true but the status still says not frozen: {status!r}"
        left = find_placeholders(doc)
        assert not left, f"frozen true but {len(left)} placeholder(s) remain, first: {left[0]}"
        assert "sha256" not in doc, "a frozen file does not carry its own hash; record it in the deviation log"
    for forbidden in RESULT_KEYS:
        assert forbidden not in doc, f"result key {forbidden!r} at the top level"
        assert all(forbidden not in g for g in doc["groups"]), f"result key {forbidden!r} in a group"
    if raw is None:
        raw = (json.dumps(doc, indent=1, sort_keys=True) + "\n").encode("ascii")
    assert b"\r" not in raw and raw.endswith(b"\n")
    assert raw == (json.dumps(json.loads(raw), indent=1, sort_keys=True) + "\n").encode("ascii")   # sorted keys, LF, ASCII
    if state == "partial":
        # partial only: the checklist is the skeleton's; a frozen file written by the builder replaces it
        assert doc["freeze_checklist"] == _skeleton()["freeze_checklist"]
    return state


def check_groups_and_hypotheses(doc: dict) -> None:
    """Both states: groups Q to X, H-BR1 to H-BR6, H-BR2 and H-BR6 untested."""
    assert [g["group"] for g in doc["groups"]] == GROUPS
    in_groups = {g["hypothesis"] for g in doc["groups"]}
    untested = {u["hypothesis"] for u in doc["untested"]}
    assert in_groups == {"H-BR1", "H-BR2", "H-BR3", "H-BR4", "H-BR5"}
    assert untested == {"H-BR6"}
    assert in_groups | untested == HYPOTHESES
    assert [u["runs"] for u in doc["untested"]] == [[]]
    assert doc["untested"][0]["status"].startswith("untested")
    (group_r,) = [g for g in doc["groups"] if g["hypothesis"] == "H-BR2"]
    assert group_r["group"] == "R_br_qsts_duration"
    assert group_r["runnable_with_current_runner"] is False
    assert "untested" in group_r["runner_gap"]
    assert any(u["hypothesis"] == "H-BR6" and "untested" in u["status"] for u in doc["untested"])
    # the groups that can run stay runnable; only R is flagged otherwise
    assert [g["group"] for g in doc["groups"] if not g["runnable_with_current_runner"]] == ["R_br_qsts_duration"]


def _feeder_manifests() -> dict[tuple[str, str], dict]:
    """data-manifests/feeders/*.json keyed by (source label, transformer id)."""
    out: dict[tuple[str, str], dict] = {}
    for path in sorted(FEEDER_MANIFESTS.glob("*.json")):
        m = json.loads(path.read_text(encoding="utf-8"))
        key = (m["source"]["label"], m["feeder"]["id"])
        assert key not in out, f"two manifests for {key}"
        assert path.name == f"{key[0]}__{key[1]}.json", path.name
        out[key] = m
    return out


def check_feeders_from_manifests(doc: dict) -> None:
    """Both states: the manifest-filled fields of the feeders, in rank order, and no placeholder in them.

    Count, ids, sources, source labels and voltages are read from data-manifests/shortlist.json and
    data-manifests/feeders/*.json, never written here.
    """
    feeders = doc["feeders"]
    selected = _selected()
    manifests = _feeder_manifests()
    # no extra and no missing entry: the shortlist, the per-feeder manifests and the protocol list agree
    assert {(s["source"], s["id"]) for s in selected} == set(manifests), "a feeder manifest is missing or extra"
    assert feeders["count"] == len(selected) == len(feeders["list"]) == len(manifests)
    assert [s["rank"] for s in selected] == sorted(s["rank"] for s in selected)
    ids = [f["transformer_id"] for f in feeders["list"]]
    assert ids == [s["id"] for s in selected]                       # the protocol order is the shortlist rank order
    assert len(set(ids)) == len(ids)
    for slot, sel in zip(feeders["list"], selected):
        src = sel["source_record"]
        manifest = manifests[(sel["source"], sel["id"])]
        assert manifest["feeder"]["rank"] == sel["rank"]
        assert manifest["source"]["lv_kv"] == src["lv_kv"] == sel["lv_kv"]
        assert manifest["source"]["distributor"] == src["distributor"]
        assert slot["transformer_id"] == sel["id"]
        assert slot["lv_kv"] == src["lv_kv"] and isinstance(slot["lv_kv"], float)
        assert slot["bdgd_source"] == f"data/raw/bdgd/{src['path_name']}"
        assert slot["bdgd_source"].endswith(src["path_name"])
        assert slot["source_label"] == f"{src['distributor']}, BDGD edition {src['edition']}, position date {src['date']}"
        assert slot["source_label"].split(",")[0] == src["distributor"]
        assert ":" not in slot["bdgd_source"] and "\\" not in slot["bdgd_source"]      # a relative name, not a machine path
    assert [f["lv_kv"] for f in feeders["list"]] == [s["source_record"]["lv_kv"] for s in selected]


def check_no_placeholder_in_filled_fields(doc: dict) -> None:
    """Both states."""
    for path, node in _walk(doc):
        if path in FILLED:
            assert not (isinstance(node, str) and "<OWNER" in node), f"placeholder left in filled field {path}"
    for path in FILLED:
        node: Any = doc
        for key in path:
            node = node[key]
        assert not isinstance(node, str) or "<OWNER" not in node


def check_placeholders_are_owner_values_only(doc: dict) -> None:
    """Partial state only: what may still be a placeholder. (The frozen state has none: see check_header.)"""
    found = _placeholders(doc)
    assert found, "the file is partially filled: placeholders are expected until the owner supplies the rest"
    kinds = {_kind(m) for _, m in found}
    assert kinds <= ALLOWED_KINDS, f"unexpected placeholder kinds: {sorted(kinds - ALLOWED_KINDS)}"
    located = {p for p, _ in found}
    assert MUST_REMAIN <= located, f"a value no manifest records was invented: {sorted(MUST_REMAIN - located)}"
    assert not located & FILLED
    # strictly fewer placeholders than the skeleton: the manifest fields were really filled (the count and the four
    # fields of every feeder)
    n = len(_selected())
    assert len(found) == len(_placeholders(_skeleton_for(n))) - (1 + 4 * n)


def check_only_manifest_fields_differ_from_skeleton(doc: dict) -> None:
    """Partial state only: nothing else was filled, defaulted or invented (a frozen file is the owner's)."""
    v6, sk = copy.deepcopy(doc), _skeleton_for(len(_selected()))
    for path in CHANGED:
        for d in (v6, sk):
            parent: Any = d
            for key in path[:-1]:
                parent = parent[key]
            parent[path[-1]] = None
    assert v6 == sk
    # the owner-only run parameters still carry their placeholder in every group
    for g in doc["groups"]:
        for run in g["runs"]:
            assert _PLACEHOLDER.search(run["estimate_min"]), (g["group"], run["name_template"])
            args = run["args_template"]
            for option in ("--bdgd-load-factor", "--bdgd-vk-percent"):
                assert args[args.index(option) + 1].startswith("<OWNER:"), (g["group"], option)
            if "--load-scale" in args and args[args.index("--load-scale") + 1] != "{level}":
                assert args[args.index("--load-scale") + 1].startswith("<OWNER:")
            if "--qsts-series" in args:
                assert args[args.index("--qsts-series") + 1].startswith("<OWNER:")


def check_partial_note(doc: dict) -> None:
    """Partial state only: the description says what was filled and what remains."""
    note = doc["description"]
    assert "PARTIALLY" in note and "NOT frozen" in note
    assert "data-manifests/shortlist.json" in note
    assert SHORTLIST_COMMIT in note, (
        f"the description must cite {SHORTLIST_COMMIT}, the commit that records data-manifests/shortlist.json: when "
        "the shortlist is regenerated, update SHORTLIST_COMMIT in this test together with the description of "
        "protocol-v6.json")
    assert "adopted" in note and "DRAFT" not in note
    ids = [s["id"] for s in _selected()]
    positions = [note.index(i) for i in ids]
    assert positions == sorted(positions), "the note names the feeders in rank order"
    for word in ("selection_rule", "exclusions", "mv_kv", "--bdgd-load-factor", "--bdgd-vk-percent", "--load-scale",
                 "estimate_min", "--qsts-series", "path_name"):
        assert word in note, word
    assert set(doc) == set(_skeleton())                     # no new top-level key


def check_group_q_feeders(doc: dict) -> None:
    """Both states: group Q applies only to the 380/220 V feeders of the manifests."""
    assert "380/220" in doc["feeders"]["expansion"]
    manifests = _feeder_manifests()
    # the 380/220 V feeders, in rank order, from the shortlist and (independently) from each feeder manifest
    dual = [s["id"] for s in _selected() if s["source_record"]["lv_kv"] == 0.38]
    assert dual == [s["id"] for s in _selected() if manifests[(s["source"], s["id"])]["source"]["lv_kv"] == 0.38]
    assert [f["transformer_id"] for f in doc["feeders"]["list"] if f["lv_kv"] == 0.38] == dual


def check_protocol(doc: dict, raw: bytes | None = None) -> str:
    """Every check, for the real file and for in-memory documents alike. Returns the state."""
    state = check_header(doc, raw)
    check_groups_and_hypotheses(doc)
    check_feeders_from_manifests(doc)
    check_no_placeholder_in_filled_fields(doc)
    check_group_q_feeders(doc)
    if state == "partial":
        check_placeholders_are_owner_values_only(doc)
        check_only_manifest_fields_differ_from_skeleton(doc)
        check_partial_note(doc)
    return state


def _frozen_shaped(doc: dict) -> dict:
    """A copy of ``doc`` as a frozen file would look: frozen true, no placeholder, no hash, status updated."""
    out = copy.deepcopy(doc)

    def fill(node: Any) -> Any:
        if isinstance(node, str):
            return re.sub(r"<OWNER[^>]*>", "dummy", node)
        if isinstance(node, dict):
            return {k: fill(v) for k, v in node.items()}
        if isinstance(node, list):
            return [fill(v) for v in node]
        return node

    out = fill(out)
    out["frozen"] = True
    out["status"] = "frozen (in-memory test document)"
    out.pop("sha256", None)
    assert not find_placeholders(out)
    return out


def test_v6_parses_and_is_in_a_consistent_state() -> None:
    raw = V6.read_bytes()
    doc = json.loads(raw)
    assert check_header(doc, raw) in ("partial", "frozen")


def test_v6_keeps_groups_q_to_x_and_references_every_hypothesis() -> None:
    doc = _v6()
    check_groups_and_hypotheses(doc)
    assert [g["group"] for g in doc["groups"]] == GROUPS


def test_v6_lists_h_br2_and_h_br6_as_untested() -> None:
    check_groups_and_hypotheses(_v6())


def test_feeders_are_filled_from_the_manifests_in_rank_order() -> None:
    check_feeders_from_manifests(_v6())


def test_no_placeholder_remains_in_a_field_filled_from_a_manifest() -> None:
    check_no_placeholder_in_filled_fields(_v6())


def test_placeholders_left_are_only_values_the_owner_must_still_supply() -> None:
    doc = _v6()
    if _state(doc) == "frozen":       # the frozen counterpart: nothing may be left
        assert not find_placeholders(doc)
        return
    check_placeholders_are_owner_values_only(doc)


def test_only_the_manifest_fields_and_the_notes_differ_from_the_skeleton() -> None:
    doc = _v6()
    if _state(doc) == "frozen":       # partial-state comparison with the skeleton; a frozen file is the owner's
        assert not find_placeholders(doc)
        return
    check_only_manifest_fields_differ_from_skeleton(doc)


def test_the_note_says_what_was_filled_and_what_remains() -> None:
    doc = _v6()
    if _state(doc) == "frozen":       # the note describes the partial file only
        assert not find_placeholders(doc)
        return
    check_partial_note(doc)


def test_the_real_file_passes_the_whole_check() -> None:
    raw = V6.read_bytes()
    assert check_protocol(json.loads(raw), raw) in ("partial", "frozen")


def test_a_frozen_shaped_document_passes_the_same_checks() -> None:
    doc = _frozen_shaped(_v6())
    assert doc["frozen"] is True and not find_placeholders(doc) and "sha256" not in doc
    assert check_protocol(doc) == "frozen"


def _mutations() -> dict[str, Any]:
    def placeholder_left(d: dict) -> None:
        d["feeders"]["selection_rule"] = "<OWNER: deterministic selection rule of checklist item A8b>"

    def placeholder_in_a_run(d: dict) -> None:
        runs = d["runs"] if d.get("runs") else d["groups"][0]["runs"]
        runs[0]["estimate_min"] = "<OWNER: estimate_min from a timing run>"

    def sha_field(d: dict) -> None:
        d["sha256"] = "0" * 64

    def still_not_frozen(d: dict) -> None:
        d["status"] = "skeleton / not frozen"

    def frozen_flag_as_text(d: dict) -> None:
        d["frozen"] = "true"

    return {"placeholder": placeholder_left, "placeholder_in_run": placeholder_in_a_run, "sha256": sha_field,
            "not_frozen_status": still_not_frozen, "frozen_not_bool": frozen_flag_as_text}


@pytest.mark.parametrize("name", sorted(_mutations()))
def test_a_frozen_document_that_breaks_a_rule_is_rejected(name: str) -> None:
    doc = _frozen_shaped(_v6())
    _mutations()[name](doc)
    with pytest.raises(AssertionError):
        check_protocol(doc)


@pytest.mark.parametrize("key", RESULT_KEYS)
def test_a_result_key_is_rejected_in_both_states_at_the_top_level_and_in_a_group(key: str) -> None:
    for make in (_frozen_shaped, copy.deepcopy):
        top = make(_v6())
        top[key] = "x"
        with pytest.raises(AssertionError):
            check_header(top)
        grouped = make(_v6())
        grouped["groups"][0][key] = "x"
        with pytest.raises(AssertionError):
            check_header(grouped)


@pytest.mark.parametrize("status", ["frozen", "not frozen", "partially filled", ""])
def test_a_document_with_frozen_false_must_say_it_is_not_frozen_and_partially_filled(status: str) -> None:
    bad = _frozen_shaped(_v6())
    bad["frozen"] = False
    bad["status"] = status
    bad["freeze_checklist"] = _skeleton()["freeze_checklist"]      # so only the status can be what is rejected
    with pytest.raises(AssertionError):
        check_header(bad)


def test_group_q_applies_only_to_the_380_220_feeders_of_the_manifests() -> None:
    check_group_q_feeders(_v6())


def _feeder_mutations() -> dict[str, Any]:
    def drop_last(d: dict) -> None:
        d["feeders"]["list"].pop()

    def drop_first(d: dict) -> None:
        d["feeders"]["list"].pop(0)

    def count_only(d: dict) -> None:
        d["feeders"]["count"] += 1

    def swap_first_two(d: dict) -> None:
        lst = d["feeders"]["list"]
        lst[0], lst[1] = lst[1], lst[0]

    def other_lv_kv(d: dict) -> None:
        slot = d["feeders"]["list"][-1]
        slot["lv_kv"] = 0.22 if slot["lv_kv"] != 0.22 else 0.38

    def other_source_file(d: dict) -> None:
        d["feeders"]["list"][0]["bdgd_source"] += ".old"

    def extra_entry(d: dict) -> None:
        d["feeders"]["list"].append(copy.deepcopy(d["feeders"]["list"][-1]))
        d["feeders"]["count"] += 1

    return {"drop_last": drop_last, "drop_first": drop_first, "count_only": count_only, "swap": swap_first_two,
            "lv_kv": other_lv_kv, "bdgd_source": other_source_file, "extra": extra_entry}


@pytest.mark.parametrize("name", sorted(_feeder_mutations()))
def test_a_feeder_list_that_departs_from_the_committed_manifests_is_rejected(name: str) -> None:
    doc = _v6()
    _feeder_mutations()[name](doc)
    with pytest.raises(AssertionError):
        check_feeders_from_manifests(doc)


def test_the_skeleton_is_kept_unfilled_next_to_v6() -> None:
    skeleton = _skeleton()
    assert skeleton["status"] == "skeleton / not frozen"
    assert skeleton["feeders"]["count"].startswith("<OWNER:")
    assert all(_PLACEHOLDER.search(f["transformer_id"]) for f in skeleton["feeders"]["list"])
