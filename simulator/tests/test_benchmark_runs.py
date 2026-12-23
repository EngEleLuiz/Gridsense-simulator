"""The machine-readable v7 draft: run schema, the extra-arms seam, validation and deterministic bytes (synthetic only)."""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pytest

from gridsense_sim import benchmark_panel as bp
from gridsense_sim import benchmark_runs as br
from gridsense_sim.benchmark_evaluator import EVALUATOR_VERSION, MAIN, CriterionConfig

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import build_protocol_v7_draft as build  # noqa: E402

EV_SHA = "e" * 64
PANEL = {"panel_id": "panel-test", "decision_date": "2026-12-19"}


def _eu(slot: str = "EU-a", key: str = "net_a", used: str = "primary", series=None, filled: bool = True) -> dict:
    cc = {"status": "PASS", "max_abs_dv_pu": 2.5e-05}
    return {"slot": slot, "used": used, "used_key": key, "used_source_id": "src", "slot_filled": filled, "reason": "r",
            "primary": dict(cross_check=cc), "fallback": dict(cross_check=cc) if used == "fallback" else None,
            "series": series}


def _brazil(slot: str = "BR-v6-1", cod: str | None = "GUA04263", origin: str = "protocol-v6") -> dict:
    return {"slot": slot, "origin": origin, "id": cod, "label": "elektro-a", "lv_kv": 0.22, "state": "fixed"}


def _fake_arms(decision):
    if decision.get("origin") == "europe":
        return []
    return [{"name": "prodist_m8_band", "band_min_pu": 0.9181818181818182, "band_max_pu": 1.05, "kind": "extra",
             "rationale": "arm named in protocol v6"}]


@pytest.fixture(autouse=True)
def _no_extra_arms_by_default(monkeypatch):
    """The seam is tested explicitly; whatever the panel module offers today is not part of these tests."""
    monkeypatch.delattr(bp, "extra_arms", raising=False)


def _doc(*, with_arms: bool = False, monkeypatch=None) -> dict:
    if with_arms:
        monkeypatch.setattr(bp, "extra_arms", _fake_arms, raising=False)
    return br.assemble_draft(PANEL, "a" * 64, "seed-x", EV_SHA, [_eu(), _eu("EU-b", "net_b", "fallback")],
                             [_brazil(), _brazil("BR-sel-1", "ABC1", "selection"), _brazil("BR-sel-2", None, "selection")])


# ------------------------------------------------------------------------------------------------ runs
def test_one_explicit_main_run_per_network_when_the_panel_module_has_no_extra_arms():
    assert getattr(bp, "extra_arms", None) is None
    doc = _doc()
    assert [r["network_key"] for r in doc["runs"]] == ["net_a", "net_b", "br_GUA04263", "br_ABC1"]
    assert {r["criterion"]["name"] for r in doc["runs"]} == {MAIN.name}
    assert all(r["arm"]["role"] == "main" for r in doc["runs"])
    assert doc["slots_without_run"] == [{"slot": "BR-sel-2", "reason": "R-BR-10 selection manifest not present"}]


def test_run_dict_carries_the_decision_the_criterion_and_the_provenance():
    run = br.runs_for_decision(_eu("EU-b", "net_b", "fallback"), PANEL, seed="s", evaluator_sha256=EV_SHA)[0]
    assert set(run) == set(br.RUN_FIELDS)
    assert run["run_id"] == f"net_b.{MAIN.name}" and run["slot"] == "EU-b" and run["source_decision"] == "fallback"
    assert run["cross_check"] == {"status": "PASS", "max_abs_dv_pu": 2.5e-05}
    assert (run["panel_id"], run["seed"], run["evaluator_version"], run["evaluator_sha256"]) == (
        "panel-test", "s", EVALUATOR_VERSION, EV_SHA)
    assert (run["criterion"]["v_min_pu"], run["criterion"]["v_max_pu"]) == (0.95, 1.05)
    assert br.criterion_from_dict(run["criterion"]) == MAIN


def test_brazilian_runs_use_a_br_key_and_state_that_the_cross_check_was_not_run_here():
    fixed = br.runs_for_decision(_brazil(), PANEL)[0]
    sel = br.runs_for_decision(_brazil("BR-sel-1", "ABC1", "selection"), PANEL)[0]
    assert (fixed["network_key"], fixed["source_decision"]) == ("br_GUA04263", "fixed")
    assert (sel["network_key"], sel["source_decision"]) == ("br_ABC1", "selection")
    assert fixed["cross_check"] == {"status": "NOT_RUN", "max_abs_dv_pu": None}
    with pytest.raises(ValueError, match="no network yet"):
        br.runs_for_decision(_brazil("BR-sel-2", None, "selection"), PANEL)


def test_seam_appends_the_extra_arms_after_the_main_criterion(monkeypatch):
    seen = []
    monkeypatch.setattr(bp, "extra_arms", lambda d: seen.append(d) or _fake_arms(d), raising=False)
    doc = br.assemble_draft(PANEL, "a" * 64, "s", EV_SHA, [_eu()], [_brazil()])
    ids = [r["run_id"] for r in doc["runs"]]
    assert ids == [f"net_a.{MAIN.name}", f"br_GUA04263.{MAIN.name}", "br_GUA04263.prodist_m8_band"]
    extra = doc["runs"][2]
    assert extra["arm"] == {"role": "extra", "label": "prodist_m8_band", "rationale": "arm named in protocol v6"}
    assert extra["criterion"]["v_min_pu"] == pytest.approx(0.9181818181818182) and extra["criterion"]["kind"] == "deterministic"
    assert {d["slot"] for d in seen} == {"EU-a", "BR-v6-1"} and all(d["network_key"] for d in seen)
    assert br.criterion_from_dict(extra["criterion"]).v_min_pu == extra["criterion"]["v_min_pu"]
    assert MAIN.v_min_pu == 0.95                                   # the common criterion is untouched by an extra arm


def test_seam_tolerates_an_extra_arms_hook_that_returns_nothing(monkeypatch):
    monkeypatch.setattr(bp, "extra_arms", lambda d: None, raising=False)
    assert len(br.runs_for_decision(_brazil(), PANEL)) == 1


def test_weekly_arm_declares_the_series_its_duration_criterion_requires(monkeypatch):
    series = {"days": 366, "resolution_minutes": 15}
    monkeypatch.setattr(bp, "extra_arms", lambda d: [{"name": "wk", "band_min_pu": 0.95, "band_max_pu": 1.05, "kind": "extra",
                                                       "criterion": "en50160_weekly", "rationale": "r"}], raising=False)
    runs = br.runs_for_decision(_eu(series=series), PANEL, seed="s", evaluator_sha256=EV_SHA)
    assert runs[0]["criterion"]["series"] is None and runs[1]["criterion"]["series"] == {"days": 7, "resolution_minutes": 10}
    assert runs[1]["criterion"]["kind"] == "weekly" and runs[1]["arm"]["label"] == "en50160_weekly"
    assert runs[1]["criterion"]["duration_criterion"] == "en50160_weekly"


def test_unfilled_european_slot_has_no_run_and_is_listed():
    doc = br.assemble_draft(PANEL, "a" * 64, "s", EV_SHA, [_eu(), _eu("EU-x", "net_x", "fallback", filled=False)], [])
    assert [r["slot"] for r in doc["runs"]] == ["EU-a"]
    assert [u["slot"] for u in doc["slots_without_run"]] == ["EU-x"]


def test_run_ids_are_stable_and_file_safe():
    assert br.make_run_id("net_a", "main_0.95_1.05") == "net_a.main_0.95_1.05"
    assert br.make_run_id("a b/c", "x:y") == "a-b-c.x-y"


# ------------------------------------------------------------------------------------------------ bytes and guards
def test_bytes_are_deterministic_ascii_lf_and_have_no_timestamp(monkeypatch):
    a, b = br.dumps_draft(_doc(with_arms=True, monkeypatch=monkeypatch)), br.dumps_draft(_doc(with_arms=True,
                                                                                               monkeypatch=monkeypatch))
    assert a == b and a.endswith(b"\n") and b"\r" not in a
    a.decode("ascii")
    assert b'\n "runs": [' in a                                    # indent 1, sorted keys
    keys = list(json.loads(a))
    assert keys == sorted(keys)
    for word in ("timestamp", "created", "generated_at", "utc"):
        assert word not in a.decode().lower()


def test_written_file_round_trips_and_reports_the_sha(tmp_path):
    doc = _doc()
    path = tmp_path / "d.json"
    br.write_draft(path, doc)
    loaded, sha = br.load_draft(path)
    assert loaded == doc and len(sha) == 64
    import hashlib
    assert sha == hashlib.sha256(path.read_bytes()).hexdigest()


def test_draft_has_no_result_key_and_the_panel_guard_accepts_it():
    doc = _doc()
    bp.assert_no_result_keys(doc)
    assert br.draft_problems(doc) == []


def test_result_like_key_anywhere_is_rejected():
    doc = _doc()
    doc["runs"][0]["cross_check"]["lambda_max"] = 0.5
    problems = br.draft_problems(doc)
    assert any("result-like key" in p and "lambda_max" in p for p in problems)
    with pytest.raises(bp.PanelError):
        bp.assert_no_result_keys(doc)


# Built by concatenation so that no source line holds a literal absolute path (a repository-wide scan looks for them).
_DRIVE, _SEP, _U = "C" + ":", "\\", "Us" + "ers"
_ABSOLUTE_SAMPLES = [_DRIVE + _SEP + _U + _SEP + "someone" + _SEP + "repo", _DRIVE + "/" + _U + "/someone/repo",
                     "/" + "mnt/c/" + _U + "/someone/repo", "see /" + "home/someone/repo/data", _SEP * 2 + "server" + _SEP + "share",
                     "/" + "tmp/x/y"]


@pytest.mark.parametrize("text", _ABSOLUTE_SAMPLES)
def test_absolute_paths_are_rejected(text):
    assert br.absolute_path_in(text)
    doc = _doc()
    doc["runs"][0]["arm"]["rationale"] = text
    assert any("absolute path" in p for p in br.draft_problems(doc))


@pytest.mark.parametrize("text", ["data/protocol-v7/x.json", "220/127 V band 202-231 V", "relative/path/only", "0.95 to 1.05 pu"])
def test_relative_paths_and_ratios_are_not_flagged(text):
    assert not br.absolute_path_in(text)


def test_extra_arm_rationale_with_a_local_path_stops_the_draft(monkeypatch):
    arm = dict(_fake_arms({"origin": "x"})[0], rationale="read " + _ABSOLUTE_SAMPLES[0])
    monkeypatch.setattr(bp, "extra_arms", lambda d: [arm], raising=False)
    with pytest.raises(br.DraftError, match="absolute path"):
        br.assemble_draft(PANEL, "a" * 64, "s", EV_SHA, [_eu()], [])


def test_duplicate_unknown_missing_and_inconsistent_fields_are_rejected():
    doc = _doc()
    dup = copy.deepcopy(doc)
    dup["runs"].append(copy.deepcopy(dup["runs"][0]))
    assert any("duplicate run_id" in p for p in br.draft_problems(dup))
    unk = copy.deepcopy(doc)
    unk["runs"][0]["extra"] = 1
    unk["runs"][0]["criterion"]["colour"] = "red"
    assert sum("unknown field" in p for p in br.draft_problems(unk)) == 2
    miss = copy.deepcopy(doc)
    del miss["runs"][0]["criterion"]
    assert any("missing field 'criterion'" in p for p in br.draft_problems(miss))
    other_seed = copy.deepcopy(doc)
    other_seed["runs"][1]["seed"] = "other"
    assert any("seed differs from the header" in p for p in br.draft_problems(other_seed))
    renamed = copy.deepcopy(doc)
    renamed["runs"][0]["run_id"] = "something.else"
    assert any("not derived" in p for p in br.draft_problems(renamed))


def test_a_network_without_a_main_criterion_is_rejected(monkeypatch):
    doc = _doc(with_arms=True, monkeypatch=monkeypatch)
    doc["runs"] = [r for r in doc["runs"] if r["arm"]["role"] == "extra"]
    assert any("no main criterion" in p for p in br.draft_problems(doc))


def test_bad_bands_and_weekly_without_criterion_are_rejected():
    doc = _doc()
    doc["runs"][0]["criterion"]["v_min_pu"] = 1.2
    assert any("v_min_pu must be below v_max_pu" in p for p in br.draft_problems(doc))
    doc = _doc()
    doc["runs"][0]["criterion"] = {"name": "w", "kind": "weekly", "duration_criterion": None,
                                   "series": {"days": 7, "resolution_minutes": 10}, "pv_power_factor": 1.0, "tolerance": 0.01}
    assert any("needs duration_criterion" in p for p in br.draft_problems(doc))
    doc["runs"][0]["criterion"]["duration_criterion"] = "en50160_weekly"
    doc["runs"][0]["criterion"]["series"] = None
    assert any("must declare the series" in p for p in br.draft_problems(doc))
    doc["runs"][0]["criterion"] = {**doc["runs"][0]["criterion"], "series": {"days": 7, "resolution_minutes": 10},
                                   "v_min_pu": 0.95}
    assert any("unknown field 'v_min_pu'" in p for p in br.draft_problems(doc))


def test_validate_draft_raises_with_every_problem_and_load_draft_names_the_fix(tmp_path):
    doc = _doc()
    doc["schema"] = "other"
    with pytest.raises(br.DraftError, match="schema must be"):
        br.validate_draft(doc)
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    with pytest.raises(br.DraftError, match="build_protocol_v7_draft"):
        br.load_draft(bad)
    with pytest.raises(br.DraftError):
        br.write_draft(tmp_path / "w.json", {"schema": br.SCHEMA})
    assert not (tmp_path / "w.json").exists()


def test_criterion_dict_round_trips_every_field():
    cfg = CriterionConfig(name="c", v_min_pu=0.9, v_max_pu=1.1, load_scale=0.3, pv_power_factor=0.95, tolerance=0.02,
                          max_line_loading_percent=90.0, max_trafo_loading_percent=80.0)
    d = br.criterion_dict(cfg)
    assert tuple(d) == br.CRITERION_FIELDS
    assert br.criterion_from_dict(d) == cfg


# ------------------------------------------------------------------------------------------------ builder wiring
def test_builder_names_the_json_and_shows_only_repository_relative_paths():
    assert build.RUNS_NAME == "protocol-v7-draft.json"
    assert build._shown(ROOT / "docs" / "drafts") == "docs/drafts"
    shown = build._shown(Path(_ABSOLUTE_SAMPLES[1] + "/out"))
    assert not br.absolute_path_in(shown) and shown == "out"


def test_builder_writes_the_draft_through_the_validated_helper_only():
    src = (ROOT / "scripts" / "build_protocol_v7_draft.py").read_text(encoding="utf-8")
    assert "br.write_draft(" in src and "br.assemble_draft(" in src
    assert src.count("write_text(") == 2                           # the two markdown documents, as before


def test_every_run_declares_the_exploratory_limit_family_metric():
    text = Path(br.__file__).parents[2] / "docs" / "drafts" / "protocol-v7-draft.json"
    doc, _ = br.load_draft(text)
    assert all(r["secondary_metric"] == br.SECONDARY_METRIC for r in doc["runs"])
    doc["runs"][0]["secondary_metric"] = {"name": "other"}
    assert any("secondary_metric" in p for p in br.draft_problems(doc))
