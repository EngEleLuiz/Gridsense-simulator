"""Protocol v6 (checklist A8c): the partially filled, not frozen protocol; structure only, nothing is run."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Iterator

ROOT = Path(__file__).resolve().parents[2]
PROTOCOL_DIR = ROOT / "protocol"
V6 = PROTOCOL_DIR / "protocol-v6.json"
SKELETON = PROTOCOL_DIR / "protocol-v6.skeleton.json"
SHORTLIST = ROOT / "data-manifests" / "shortlist.json"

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
# Placeholders that must remain because no manifest records the value (inventing one would be a guess).
MUST_REMAIN = {
    ("feeders", "selection_rule"), ("feeders", "exclusions"),
    *{("feeders", "list", i, k) for i in range(3) for k in ("label", "mv_kv")},
}
# Fields filled from the manifests: no placeholder may remain in any of them.
FILLED = {("feeders", "count"), *{("feeders", "list", i, k) for i in range(3)
                                  for k in ("transformer_id", "lv_kv", "bdgd_source", "source_label")}}
# The only places where v6 differs from the skeleton.
CHANGED = FILLED | {("status",), ("description",)}

_PLACEHOLDER = re.compile(r"<OWNER: (.*?)>")


def _v6() -> dict:
    return json.loads(V6.read_text(encoding="utf-8"))


def _skeleton() -> dict:
    return json.loads(SKELETON.read_text(encoding="utf-8"))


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


def test_v6_parses_is_not_frozen_and_has_no_results_or_hash_claim() -> None:
    raw = V6.read_bytes()
    doc = json.loads(raw)
    assert doc["id"] == "protocol-v6"
    assert doc["frozen"] is False
    assert "not frozen" in doc["status"] and "partially filled" in doc["status"]
    for forbidden in RESULT_KEYS:
        assert forbidden not in doc
        assert all(forbidden not in g for g in doc["groups"])
    assert b"\r" not in raw and raw.endswith(b"\n")
    assert raw == (json.dumps(doc, indent=1, sort_keys=True) + "\n").encode("ascii")   # sorted keys, LF, ASCII
    assert doc["freeze_checklist"] == _skeleton()["freeze_checklist"]


def test_v6_keeps_groups_q_to_x_and_references_every_hypothesis() -> None:
    doc = _v6()
    assert [g["group"] for g in doc["groups"]] == GROUPS
    in_groups = {g["hypothesis"] for g in doc["groups"]}
    untested = {u["hypothesis"] for u in doc["untested"]}
    assert in_groups == {"H-BR1", "H-BR2", "H-BR3", "H-BR4", "H-BR5"}
    assert untested == {"H-BR6"}
    assert in_groups | untested == HYPOTHESES
    assert [u["runs"] for u in doc["untested"]] == [[]]
    assert doc["untested"][0]["status"].startswith("untested")


def test_v6_lists_h_br2_and_h_br6_as_untested() -> None:
    doc = _v6()
    (group_r,) = [g for g in doc["groups"] if g["hypothesis"] == "H-BR2"]
    assert group_r["group"] == "R_br_qsts_duration"
    assert group_r["runnable_with_current_runner"] is False
    assert "untested" in group_r["runner_gap"]
    assert any(u["hypothesis"] == "H-BR6" and "untested" in u["status"] for u in doc["untested"])
    # the groups that can run stay runnable; only R is flagged otherwise
    assert [g["group"] for g in doc["groups"] if not g["runnable_with_current_runner"]] == ["R_br_qsts_duration"]


def test_feeders_are_filled_from_the_manifests_in_rank_order() -> None:
    feeders = _v6()["feeders"]
    selected = _selected()
    assert feeders["count"] == len(selected) == 3
    assert [f["transformer_id"] for f in feeders["list"]] == ["GUA04263", "RIC08441", "1_156"]
    assert [s["source"] for s in selected] == ["elektro", "elektro", "mux-energia"]
    for slot, sel in zip(feeders["list"], selected):
        src = sel["source_record"]
        assert slot["transformer_id"] == sel["id"]
        assert slot["lv_kv"] == src["lv_kv"] and isinstance(slot["lv_kv"], float)
        assert slot["bdgd_source"] == f"data/raw/bdgd/{src['path_name']}"
        assert slot["source_label"] == f"{src['distributor']}, BDGD edition {src['edition']}, position date {src['date']}"
        assert ":" not in slot["bdgd_source"] and "\\" not in slot["bdgd_source"]      # a relative name, not a machine path
    assert [f["lv_kv"] for f in feeders["list"]] == [0.22, 0.22, 0.38]
    assert [f["source_label"].split(",")[0] for f in feeders["list"]] == ["Neoenergia Elektro", "Neoenergia Elektro", "Mux Energia"]


def test_no_placeholder_remains_in_a_field_filled_from_a_manifest() -> None:
    doc = _v6()
    for path, node in _walk(doc):
        if path in FILLED:
            assert not (isinstance(node, str) and "<OWNER" in node), f"placeholder left in filled field {path}"
    for path in FILLED:
        node: Any = doc
        for key in path:
            node = node[key]
        assert not isinstance(node, str) or "<OWNER" not in node


def test_placeholders_left_are_only_values_the_owner_must_still_supply() -> None:
    doc = _v6()
    found = _placeholders(doc)
    assert found, "the file is partially filled: placeholders are expected until the owner supplies the rest"
    kinds = {_kind(m) for _, m in found}
    assert kinds <= ALLOWED_KINDS, f"unexpected placeholder kinds: {sorted(kinds - ALLOWED_KINDS)}"
    located = {p for p, _ in found}
    assert MUST_REMAIN <= located, f"a value no manifest records was invented: {sorted(MUST_REMAIN - located)}"
    assert not located & FILLED
    # strictly fewer placeholders than the skeleton: the manifest fields were really filled
    assert len(found) == len(_placeholders(_skeleton())) - 13


def test_only_the_manifest_fields_and_the_notes_differ_from_the_skeleton() -> None:
    """Nothing else was filled, defaulted or invented: load factor, vk, load scale, estimate_min, series, ..."""
    v6, sk = _v6(), _skeleton()
    for path in CHANGED:
        for doc in (v6, sk):
            parent: Any = doc
            for key in path[:-1]:
                parent = parent[key]
            parent[path[-1]] = None
    assert v6 == sk
    # the owner-only run parameters still carry their placeholder in every group
    for g in _v6()["groups"]:
        for run in g["runs"]:
            assert _PLACEHOLDER.search(run["estimate_min"]), (g["group"], run["name_template"])
            args = run["args_template"]
            for option in ("--bdgd-load-factor", "--bdgd-vk-percent"):
                assert args[args.index(option) + 1].startswith("<OWNER:"), (g["group"], option)
            if "--load-scale" in args and args[args.index("--load-scale") + 1] != "{level}":
                assert args[args.index("--load-scale") + 1].startswith("<OWNER:")
            if "--qsts-series" in args:
                assert args[args.index("--qsts-series") + 1].startswith("<OWNER:")


def test_the_note_says_what_was_filled_and_what_remains() -> None:
    doc = _v6()
    note = doc["description"]
    assert "PARTIALLY" in note and "NOT frozen" in note
    assert "data-manifests/shortlist.json" in note and "a49a913" in note
    for word in ("selection_rule", "exclusions", "mv_kv", "--bdgd-load-factor", "--bdgd-vk-percent", "--load-scale",
                 "estimate_min", "--qsts-series", "path_name"):
        assert word in note, word
    assert set(doc) == set(_skeleton())                     # no new top-level key


def test_group_q_applies_only_to_the_380_220_feeder_of_the_manifest() -> None:
    doc = _v6()
    assert "380/220" in doc["feeders"]["expansion"]
    selected = _selected()
    dual = [s["id"] for s in selected if s["source_record"]["lv_kv"] == 0.38]
    assert dual == ["1_156"]
    assert [f["transformer_id"] for f in doc["feeders"]["list"] if f["lv_kv"] == 0.38] == dual


def test_the_skeleton_is_kept_unfilled_next_to_v6() -> None:
    skeleton = _skeleton()
    assert skeleton["status"] == "skeleton / not frozen"
    assert skeleton["feeders"]["count"].startswith("<OWNER:")
    assert all(_PLACEHOLDER.search(f["transformer_id"]) for f in skeleton["feeders"]["list"])
