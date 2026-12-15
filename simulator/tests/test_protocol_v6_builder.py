"""scripts/build_protocol_v6.py (checklist A8c): expansion of the v6 run templates, on SYNTHETIC inputs.

Nothing here reads the real protocol-v6.json or any BDGD data, and nothing runs a power flow.
"""

from __future__ import annotations

import copy
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import build_protocol_v6 as builder

OWNER = "<OWNER: synthetic>"
SRC_A = "data/raw/bdgd/synthetic_a.gdb"
SRC_B = "data/raw/bdgd/synthetic_b.gdb"
# transformer id -> (source, secondary kV, nominal pair expected)
FEEDERS = {"T1": (SRC_A, 0.22, "127/220"), "T2": (SRC_B, 0.38, "220/380"), "T3": (SRC_B, 0.22, "127/220")}
LABELS = {"T1": "fa", "T2": "fb-x", "T3": "fc"}


def _bdgd(methods: list[str], tail: list[str]) -> list[str]:
    return ["--bdgd-source", OWNER, "--bdgd-transformer", OWNER, "--bdgd-mv-kv", OWNER, "--bdgd-lv-kv", OWNER,
            "--bdgd-load-factor", OWNER, "--bdgd-vk-percent", OWNER, "--bdgd-source-label", OWNER,
            "--methods", *methods, "--framework", "prodist_m8_bt", *tail]


def _tpl(name: str, methods: list[str], tail: list[str], **extra: Any) -> dict:
    return {"args_template": _bdgd(methods, tail), "estimate_min": OWNER, "name_template": name,
            "per_feeder": True, "requires": [OWNER], **extra}


def _base() -> dict:
    sweep_baseline = {"method": "deterministic", "protocol": "protocol-v6", "run": "S-{feeder}-prodist"}
    return {
        "id": "protocol-v6",
        "description": f"draft with {OWNER}",
        "freeze_checklist": [f"replace every {OWNER}"],
        "open_parameters": [OWNER],
        "status": "partial",
        "frozen": False,
        "output_dir": "data/protocol-v6",
        "base_protocols": [{"id": "protocol-v2", "sha256": "0" * 64}],
        "fixed_parameters": {"seed": 42},
        "hypotheses": {"file": "docs/HYPOTHESES.md"},
        "untested": [],
        "feeders": {
            "count": 3, "expansion": "per feeder", "exclusions": OWNER, "selection_rule": OWNER,
            "list": [{"bdgd_source": src, "label": OWNER, "lv_kv": kv, "mv_kv": OWNER,
                      "source_label": f"origin {tid}", "transformer_id": tid}
                     for tid, (src, kv, _pair) in FEEDERS.items()],
        },
        "groups": [
            {"group": "Q_br_voltage_base", "feeder_subset": "380/220 V feeders only", "runs": [
                _tpl("Q-{feeder}-pn", ["deterministic"], ["--load-scale", OWNER], nominal_pair=None,
                     criterion="prodist_m8_drp_drc"),
                {**_tpl("Q-{feeder}-ll", ["deterministic"], ["--load-scale", OWNER, "--nominal-pair", "220/380"],
                        criterion="prodist_m8_drp_drc_380v"), "nominal_pair": "220/380"}]},
            {"group": "R_br_qsts_duration", "runs": [
                _tpl("R-{feeder}-drp", ["qsts"], ["--qsts-series", OWNER, "--qsts-criterion", "prodist_m8_drp_drc"]),
                _tpl("R-{feeder}-tau0", ["qsts"], ["--qsts-series", OWNER, "--qsts-criterion",
                                                   "prodist_m8_zero_tolerance"])]},
            {"group": "S_br_binding_constraint", "runs": [_tpl("S-{feeder}-prodist", ["deterministic"],
                                                               ["--load-scale", OWNER])]},
            {"group": "T_br_allocation", "runs": [
                _tpl("T-{feeder}-det", ["deterministic"], ["--load-scale", OWNER]),
                _tpl("T-{feeder}-stoch", ["stochastic"], ["--load-scale", OWNER, "--mc-n-scenarios", "60"])]},
            {"group": "U_br_trafo_limit", "factor": {"name": "max_trafo_loading_percent", "base_level": 100,
                                                     "levels": [120, 140], "option": "--max-trafo-loading-percent"},
             "runs": [_tpl("U-{feeder}-{level}", ["deterministic"],
                           ["--load-scale", OWNER, "--max-trafo-loading-percent", "{level}"],
                           baseline=sweep_baseline)]},
            {"group": "V_br_operating_point", "factor": {"name": "load_scale", "base_level": OWNER,
                                                         "levels": [0.1, 0.25, 0.5], "option": "--load-scale"},
             "runs": [_tpl("V-{feeder}-x{level}", ["deterministic"], ["--load-scale", "{level}"],
                           baseline=sweep_baseline)]},
        ],
    }


def _params() -> dict:
    return {
        "schema_version": 1, "selection_rule": "synthetic rule", "exclusions": "none",
        "bdgd_load_factor": 0.4, "bdgd_vk_percent": 4.0, "load_scale": 0.25, "keep_bdgd_ids": False,
        "qsts_series": "data/series/synthetic.parquet",
        "feeders": {tid: {"label": LABELS[tid], "mv_kv": 13.8} for tid in FEEDERS},
        "estimate_min": {t: 2 for t in ("Q-{feeder}-pn", "Q-{feeder}-ll", "R-{feeder}-drp", "R-{feeder}-tau0",
                                        "S-{feeder}-prodist", "T-{feeder}-det", "T-{feeder}-stoch",
                                        "U-{feeder}-{level}", "V-{feeder}-x{level}")},
    }


def _write(path: Path, obj: Any) -> Path:
    path.write_text(json.dumps(obj), encoding="utf-8")
    return path


@pytest.fixture()
def files(tmp_path: Path) -> dict[str, Path]:
    return {"protocol": _write(tmp_path / "partial.json", _base()), "params": _write(tmp_path / "params.json", _params()),
            "out": tmp_path / "expanded.json"}


def _run(files: dict[str, Path], *extra: str) -> int:
    return builder.main(["--protocol", str(files["protocol"]), "--params", str(files["params"]),
                         "--out", str(files["out"]), *extra])


def _built(files: dict[str, Path]) -> dict:
    assert _run(files) == 0
    return json.loads(files["out"].read_text(encoding="utf-8"))


def _methods(run: dict) -> list[str]:
    return builder.option_values(run["args"], "--methods")


def _feeder_of(run: dict) -> str:
    return builder.option_values(run["args"], "--bdgd-transformer")[0]


def test_expansion_count_and_names(files: dict[str, Path]) -> None:
    runs = _built(files)["runs"]
    names = [r["name"] for r in runs]
    assert len(names) == len(set(names)) == 2 * 1 + 2 * 3 + 3 + 2 * 3 + 2 * 3 + 2 * 3   # Q only for T2; V drops 0.25
    assert {n for n in names if n.startswith("Q-")} == {"Q-fb-x-pn", "Q-fb-x-ll"}
    assert {n for n in names if n.startswith("U-")} == {f"U-{lab}-{lv}" for lab in LABELS.values() for lv in (120, 140)}
    assert {n for n in names if n.startswith("V-")} == {f"V-{lab}-x{lv}" for lab in LABELS.values() for lv in ("0.10", "0.50")}
    assert {r["group"] for r in runs} == {g["group"] for g in _base()["groups"]}
    assert all(r["backend"] == "pandapower" and r["estimate_min"] == 2 for r in runs)


def test_run_format_follows_protocol_v5(files: dict[str, Path]) -> None:
    v5 = json.loads((ROOT / "protocol" / "protocol-v5.json").read_text(encoding="utf-8"))
    for run in _built(files)["runs"]:
        assert set(v5["runs"][0]) <= set(run) | {"factor", "baseline"} and {"group", "name", "args", "estimate_min", "backend"} <= set(run)
    sweep = next(r for r in _built(files)["runs"] if r["name"] == "U-fa-120")
    assert set(sweep["factor"]) == set(v5["runs"][0]["factor"]) == {"name", "value", "base_value"}
    assert sweep["factor"] == {"name": "max_trafo_loading_percent", "value": 120, "base_value": 100}
    assert sweep["baseline"] == {"method": "deterministic", "protocol": "protocol-v6", "run": "S-fa-prodist"}
    assert sweep["requires"] == [SRC_A]


def test_owner_values_fill_the_arguments(files: dict[str, Path]) -> None:
    run = next(r for r in _built(files)["runs"] if r["name"] == "S-fb-x-prodist")
    a = run["args"]
    assert builder.option_values(a, "--bdgd-source") == [SRC_B] and builder.option_values(a, "--bdgd-lv-kv") == ["0.38"]
    assert builder.option_values(a, "--bdgd-mv-kv") == ["13.8"] and builder.option_values(a, "--bdgd-load-factor") == ["0.4"]
    assert builder.option_values(a, "--bdgd-vk-percent") == ["4.0"] and builder.option_values(a, "--load-scale") == ["0.25"]
    assert builder.option_values(a, "--bdgd-source-label") == ["origin T2"] and "--bdgd-keep-ids" not in a
    assert all(builder.PLACEHOLDER not in t for r in _built(files)["runs"] for t in r["args"])


def test_every_deterministic_run_carries_the_pair_of_its_feeder(files: dict[str, Path]) -> None:
    runs = _built(files)["runs"]
    det = [r for r in runs if _methods(r) == ["deterministic"] and not r["name"].endswith("-pn")]
    assert len(det) == 1 + 3 + 3 + 6 + 6 and {_feeder_of(r) for r in det} == set(FEEDERS)
    for r in det:
        assert builder.option_values(r["args"], "--nominal-pair") == [FEEDERS[_feeder_of(r)][2]], r["name"]
        assert r["args"].count("--nominal-pair") == 1
    # a 0.22 kV feeder never gets 220/380, and a 0.38 kV feeder never gets 127/220
    assert {tuple(builder.option_values(r["args"], "--nominal-pair")) for r in det if FEEDERS[_feeder_of(r)][1] == 0.22} == {("127/220",)}
    assert {tuple(builder.option_values(r["args"], "--nominal-pair")) for r in det if FEEDERS[_feeder_of(r)][1] == 0.38} == {("220/380",)}


def test_runs_that_cannot_take_the_pair_do_not_get_it_and_group_q_keeps_two_arms(files: dict[str, Path]) -> None:
    runs = {r["name"]: r for r in _built(files)["runs"]}
    for r in runs.values():
        if _methods(r) in (["stochastic"], ["qsts"]):
            assert "--nominal-pair" not in r["args"], r["name"]
    assert "--nominal-pair" not in runs["Q-fb-x-pn"]["args"]
    assert builder.option_values(runs["Q-fb-x-ll"]["args"], "--nominal-pair") == ["220/380"]
    assert runs["Q-fb-x-ll"]["args"].count("--nominal-pair") == 1


def test_criteria_by_pair_lists_the_runs_without_the_option_and_chooses_nothing(files: dict[str, Path]) -> None:
    crit = _built(files)["criteria_by_pair"]
    assert sorted(crit) == ["127/220", "220/380"]
    assert crit["127/220"]["feeders"] == ["fa", "fc"] and crit["220/380"]["feeders"] == ["fb-x"]
    assert crit["220/380"]["pair_band"]["v_min_pu"] == pytest.approx(350 / 380)
    listed = {i["run"]: i for pair in crit.values() for i in pair["runs_without_nominal_pair"]}
    assert {"T-fa-stoch", "T-fc-stoch", "T-fb-x-stoch", "R-fa-drp", "R-fb-x-tau0", "Q-fb-x-pn"} <= set(listed)
    assert "S-fa-prodist" not in listed and "Q-fb-x-ll" not in listed          # those carry the option
    assert {i["run"] for i in crit["220/380"]["runs_without_nominal_pair"]} == {
        "T-fb-x-stoch", "R-fb-x-drp", "R-fb-x-tau0", "Q-fb-x-pn"}
    stoch = listed["T-fa-stoch"]["criterion_applied"]
    assert (stoch["v_min_pu"], stoch["v_max_pu"]) == (0.92, 1.05)             # the framework band, not the pair band
    qsts = listed["R-fb-x-tau0"]["criterion_applied"]
    assert qsts["name"] == "prodist_m8_zero_tolerance" and qsts["adequate_lo_pu"] == pytest.approx(202 / 220)
    assert crit["220/380"]["status"].startswith("open")


def test_group_r_is_not_expanded_when_the_series_is_null(files: dict[str, Path]) -> None:
    params = _params()
    params["qsts_series"] = None
    for t in ("R-{feeder}-drp", "R-{feeder}-tau0"):
        del params["estimate_min"][t]
    _write(files["params"], params)
    doc = _built(files)
    assert not any(r["group"].startswith("R_") for r in doc["runs"])
    assert [g["group"] for g in doc["groups_not_expanded"]] == ["R_br_qsts_duration"]
    assert "R_br_qsts_duration" not in [g["group"] for g in doc["groups"]]


def test_group_r_runs_carry_the_series_path_and_require_it(files: dict[str, Path]) -> None:
    run = next(r for r in _built(files)["runs"] if r["name"] == "R-fa-drp")
    assert builder.option_values(run["args"], "--qsts-series") == ["data/series/synthetic.parquet"]
    assert run["requires"] == [SRC_A, "data/series/synthetic.parquet"]


SERIES = {tid: f"data/series/{tid.lower()}.parquet" for tid in FEEDERS}


def _per_feeder(files: dict[str, Path], series: Any, drop_r_estimates: bool = False) -> None:
    params = _params()
    params["qsts_series"] = series
    if drop_r_estimates:
        for t in ("R-{feeder}-drp", "R-{feeder}-tau0"):
            del params["estimate_min"][t]
    _write(files["params"], params)


def _group_r(doc: dict) -> list[dict]:
    return [r for r in doc["runs"] if r["group"].startswith("R_")]


def test_per_feeder_series_goes_only_to_the_runs_of_that_feeder(files: dict[str, Path]) -> None:
    _per_feeder(files, dict(SERIES))
    doc = _built(files)
    r_runs = _group_r(doc)
    assert sorted(r["name"] for r in r_runs) == sorted(f"R-{lab}-{k}" for lab in LABELS.values() for k in ("drp", "tau0"))
    for r in r_runs:
        tid = _feeder_of(r)
        assert builder.option_values(r["args"], "--qsts-series") == [SERIES[tid]], r["name"]
        assert r["requires"] == [FEEDERS[tid][0], SERIES[tid]], r["name"]
        assert not {SERIES[o] for o in SERIES if o != tid} & set(r["requires"] + r["args"]), r["name"]
    assert doc["groups_not_expanded"] == []
    # no other run mentions any series file
    assert all(not (set(SERIES.values()) & set(r["requires"] + r["args"])) for r in doc["runs"] if r not in r_runs)


def test_per_feeder_series_keeps_the_nominal_pair_of_mixed_feeders(files: dict[str, Path]) -> None:
    _per_feeder(files, dict(SERIES))
    runs = _built(files)["runs"]
    det = [r for r in runs if _methods(r) == ["deterministic"] and not r["name"].endswith("-pn")]
    for r in det:
        assert builder.option_values(r["args"], "--nominal-pair") == [FEEDERS[_feeder_of(r)][2]], r["name"]
    assert {tuple(builder.option_values(r["args"], "--nominal-pair")) for r in det} == {("127/220",), ("220/380",)}
    assert all("--nominal-pair" not in r["args"] for r in _group_r({"runs": runs}))
    assert len(runs) == 2 * 1 + 2 * 3 + 3 + 2 * 3 + 2 * 3 + 2 * 3


def test_per_feeder_series_with_a_missing_feeder_does_not_expand_that_feeder_only(files: dict[str, Path]) -> None:
    _per_feeder(files, {"T1": SERIES["T1"], "T3": SERIES["T3"]})                # T2 (fb-x) has no entry
    doc = _built(files)
    assert sorted(r["name"] for r in _group_r(doc)) == ["R-fa-drp", "R-fa-tau0", "R-fc-drp", "R-fc-tau0"]
    assert [(g["group"], g["feeder"]) for g in doc["groups_not_expanded"]] == [("R_br_qsts_duration", "fb-x")]
    assert "T2" in doc["groups_not_expanded"][0]["reason"] and "fb-x" in doc["groups_not_expanded"][0]["reason"]
    assert "R_br_qsts_duration" in [g["group"] for g in doc["groups"]]
    assert SERIES["T2"] not in json.dumps(doc["runs"])


def test_per_feeder_null_value_means_not_expanded_for_that_feeder(files: dict[str, Path]) -> None:
    _per_feeder(files, {"T1": SERIES["T1"], "T2": None, "T3": SERIES["T3"]})
    doc = _built(files)
    assert not any(r["name"].startswith("R-fb-x") for r in doc["runs"])
    assert [(g["group"], g["feeder"]) for g in doc["groups_not_expanded"]] == [("R_br_qsts_duration", "fb-x")]
    assert len(_group_r(doc)) == 4


def test_per_feeder_series_never_reuses_another_feeders_file(files: dict[str, Path]) -> None:
    _per_feeder(files, {"T2": SERIES["T2"]})
    doc = _built(files)
    assert {r["name"] for r in _group_r(doc)} == {"R-fb-x-drp", "R-fb-x-tau0"}
    assert [g["feeder"] for g in doc["groups_not_expanded"]] == ["fa", "fc"]
    assert all(SERIES["T1"] not in json.dumps(r) and SERIES["T3"] not in json.dumps(r) for r in doc["runs"])


def test_per_feeder_series_empty_for_every_feeder_drops_the_group(files: dict[str, Path]) -> None:
    _per_feeder(files, {"T1": None, "T2": None, "T3": None}, drop_r_estimates=True)
    doc = _built(files)
    assert not _group_r(doc) and "R_br_qsts_duration" not in [g["group"] for g in doc["groups"]]
    assert [g["feeder"] for g in doc["groups_not_expanded"]] == ["fa", "fb-x", "fc"]


def test_an_empty_series_object_behaves_like_null(files: dict[str, Path]) -> None:
    _per_feeder(files, {}, drop_r_estimates=True)
    doc = _built(files)
    assert not _group_r(doc)
    assert [g["group"] for g in doc["groups_not_expanded"]] == ["R_br_qsts_duration"]
    assert "feeder" not in doc["groups_not_expanded"][0]
    _per_feeder(files, None, drop_r_estimates=True)
    null_doc = _built(files)
    assert null_doc["groups_not_expanded"] == doc["groups_not_expanded"] and null_doc["runs"] == doc["runs"]


def test_per_feeder_series_with_an_unknown_key_is_refused_naming_it(files: dict[str, Path], capsys: pytest.CaptureFixture[str]) -> None:
    _per_feeder(files, {**SERIES, "T9": "data/series/t9.parquet"})
    assert _run(files) == 2 and not files["out"].exists()
    err = capsys.readouterr().err
    assert "T9" in err and "qsts_series" in err


@pytest.mark.parametrize("bad", [7, ["x"], "", "  ", {"nested": "x"}, True, OWNER])
def test_per_feeder_series_value_must_be_a_non_empty_string_or_null(
        files: dict[str, Path], capsys: pytest.CaptureFixture[str], bad: Any) -> None:
    _per_feeder(files, {**SERIES, "T2": bad})
    assert _run(files) == 2 and not files["out"].exists()
    err = capsys.readouterr().err
    assert "qsts_series" in err and "T2" in err


@pytest.mark.parametrize("bad", [7, ["x"], "", True])
def test_single_series_form_still_refuses_non_path_values(files: dict[str, Path], bad: Any) -> None:
    _per_feeder(files, bad)
    assert _run(files) == 2 and not files["out"].exists()


def test_single_path_form_is_unchanged_and_serves_every_feeder(files: dict[str, Path]) -> None:
    doc = _built(files)
    r_runs = _group_r(doc)
    assert len(r_runs) == 6 and doc["groups_not_expanded"] == []
    assert all(r["requires"][-1] == "data/series/synthetic.parquet" for r in r_runs)
    assert all(builder.option_values(r["args"], "--qsts-series") == ["data/series/synthetic.parquet"] for r in r_runs)
    assert doc["owner_parameters"]["qsts_series"] == "data/series/synthetic.parquet"


def test_a_per_feeder_object_naming_the_same_file_equals_the_single_path_runs(files: dict[str, Path]) -> None:
    single = _built(files)["runs"]
    _per_feeder(files, {tid: "data/series/synthetic.parquet" for tid in FEEDERS})
    assert _built(files)["runs"] == single


def test_sweep_levels_and_factor_base_come_from_the_params(files: dict[str, Path]) -> None:
    params = _params()
    params["load_scale"] = 0.5
    _write(files["params"], params)
    runs = {r["name"]: r for r in _built(files)["runs"]}
    assert "V-fa-x0.25" in runs and "V-fa-x0.50" not in runs and "V-fa-x0.10" in runs
    assert runs["V-fa-x0.25"]["factor"] == {"name": "load_scale", "value": 0.25, "base_value": 0.5}
    assert builder.option_values(runs["V-fa-x0.25"]["args"], "--load-scale") == ["0.25"]


def test_keep_bdgd_ids_adds_the_flag_after_the_source_label(files: dict[str, Path]) -> None:
    params = _params()
    params["keep_bdgd_ids"] = True
    _write(files["params"], params)
    for r in _built(files)["runs"]:
        i = r["args"].index("--bdgd-source-label")
        assert r["args"][i + 2] == "--bdgd-keep-ids" and r["args"].count("--bdgd-keep-ids") == 1


def test_estimate_min_per_feeder_mapping(files: dict[str, Path]) -> None:
    params = _params()
    params["estimate_min"]["S-{feeder}-prodist"] = {"fa": 3, "fb-x": 4, "fc": 5.5}
    _write(files["params"], params)
    runs = {r["name"]: r for r in _built(files)["runs"]}
    assert [runs[f"S-{lab}-prodist"]["estimate_min"] for lab in ("fa", "fb-x", "fc")] == [3, 4, 5.5]
    params["estimate_min"]["S-{feeder}-prodist"] = {"fa": 3}
    _write(files["params"], params)
    files["out"].unlink()
    assert _run(files) == 2 and not files["out"].exists()


def test_output_is_deterministic_and_mentions_inputs_by_hash(files: dict[str, Path]) -> None:
    first = builder.generate(files["protocol"], files["params"])
    assert builder.generate(files["protocol"], files["params"]) == first
    assert first.endswith(b"\n") and b"\r" not in first
    doc = json.loads(first)
    assert doc["frozen"] is False and "open_parameters" not in doc and builder.PLACEHOLDER not in first.decode()
    assert len(doc["source"]["protocol_sha256"]) == 64 and len(doc["source"]["params_sha256"]) == 64


def test_refuses_to_write_while_a_placeholder_remains(files: dict[str, Path], capsys: pytest.CaptureFixture[str]) -> None:
    proto = _base()
    proto["fixed_parameters"]["tolerance"] = "<OWNER: tolerance still open>"
    _write(files["protocol"], proto)
    assert _run(files) == 2
    err = capsys.readouterr().err
    assert "<OWNER" in err and "fixed_parameters.tolerance" in err and "tolerance still open" in err
    assert not files["out"].exists()


def test_refuses_a_placeholder_in_a_feeder_field_the_params_do_not_cover(files: dict[str, Path], capsys: pytest.CaptureFixture[str]) -> None:
    proto = _base()
    proto["feeders"]["list"][0]["source_label"] = OWNER
    _write(files["protocol"], proto)
    assert _run(files) == 2 and not files["out"].exists()
    assert "--bdgd-source-label" in capsys.readouterr().err


def test_check_passes_on_the_fresh_output_and_fails_on_a_different_or_missing_file(
        files: dict[str, Path], capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    assert _run(files) == 0
    committed = tmp_path / "committed.json"
    committed.write_bytes(files["out"].read_bytes())
    before = files["out"].stat().st_mtime_ns
    assert _run(files, "--check", str(committed)) == 0
    assert files["out"].stat().st_mtime_ns == before                          # --check writes nothing
    committed.write_bytes(committed.read_bytes().replace(b"fa-x", b"zz") + b" ")
    assert _run(files, "--check", str(committed)) == 1
    assert "differs" in capsys.readouterr().err
    assert _run(files, "--check", str(tmp_path / "absent.json")) == 1
    params = _params()
    params["bdgd_vk_percent"] = 5.0                                           # a changed owner value changes the output
    _write(files["params"], params)
    committed.write_bytes(files["out"].read_bytes())
    assert _run(files, "--check", str(committed)) == 1


def test_never_overwrites_the_input_protocol_or_a_frozen_name(files: dict[str, Path], tmp_path: Path) -> None:
    original = files["protocol"].read_bytes()
    files["out"] = files["protocol"]
    assert _run(files) == 2 and files["protocol"].read_bytes() == original
    files["out"] = tmp_path / "protocol-v6.json"
    assert _run(files) == 2 and not files["out"].exists()
    files["out"] = tmp_path / "protocol-v9.json"
    assert _run(files) == 2 and not files["out"].exists()
    assert files["protocol"].read_bytes() == original


def test_default_paths_are_not_the_input_protocol() -> None:
    assert builder.DEFAULT_OUT.name == "protocol-v6.expanded.json"
    assert builder.DEFAULT_OUT != builder.V6_PATH and not builder.FROZEN_NAME.search(builder.DEFAULT_OUT.name)


@pytest.mark.parametrize("mutate, needle", [
    (lambda p: p.pop("load_scale"), "load_scale"),
    (lambda p: p.pop("estimate_min"), "estimate_min"),
    (lambda p: p.update(surprise=1), "surprise"),
    (lambda p: p["feeders"].update(T9={"label": "zz", "mv_kv": 1.0}), "T9"),
    (lambda p: p["feeders"].pop("T3"), "T3"),
    (lambda p: p["feeders"]["T1"].update(color="red"), "T1"),
    (lambda p: p["feeders"]["T1"].update(label="fb-x"), "unique"),
    (lambda p: p["feeders"]["T1"].update(label="a b"), "label"),
    (lambda p: p["estimate_min"].pop("S-{feeder}-prodist"), "S-{feeder}-prodist"),
    (lambda p: p["estimate_min"].update({"Z-{feeder}": 1}), "Z-{feeder}"),
    (lambda p: p.update(bdgd_load_factor=1.5), "bdgd_load_factor"),
    (lambda p: p.update(bdgd_vk_percent=OWNER), "bdgd_vk_percent"),
    (lambda p: p.update(keep_bdgd_ids="yes"), "keep_bdgd_ids"),
    (lambda p: p.update(schema_version=2), "schema_version"),
    (lambda p: p.update(selection_rule=OWNER), "selection_rule"),
    (lambda p: p["estimate_min"].update({"S-{feeder}-prodist": 0}), "estimate_min"),
])
def test_bad_params_fail_with_the_key_named(files: dict[str, Path], capsys: pytest.CaptureFixture[str],
                                            mutate: Any, needle: str) -> None:
    params = _params()
    mutate(params)
    _write(files["params"], params)
    assert _run(files) == 2
    assert needle in capsys.readouterr().err and not files["out"].exists()


def test_params_file_missing_or_not_json_is_a_clear_error(files: dict[str, Path], capsys: pytest.CaptureFixture[str]) -> None:
    files["params"].write_text("{not json", encoding="utf-8")
    assert _run(files) == 2 and "params" in capsys.readouterr().err
    files["params"] = files["params"].with_name("absent.json")
    assert _run(files) == 2


def test_params_do_not_override_a_value_already_filled_in_the_protocol(files: dict[str, Path], capsys: pytest.CaptureFixture[str]) -> None:
    proto = _base()
    proto["feeders"]["list"][0]["label"] = "preset"
    _write(files["protocol"], proto)
    assert _run(files) == 2 and "preset" in capsys.readouterr().err
    params = _params()
    params["feeders"]["T1"]["label"] = "preset"
    _write(files["params"], params)
    assert "S-preset-prodist" in [r["name"] for r in _built(files)["runs"]]


@pytest.mark.parametrize("kv", [0.4, 0.416, 0.23, 13.8, OWNER])
def test_a_feeder_whose_kv_has_no_pair_is_refused_not_guessed(files: dict[str, Path], capsys: pytest.CaptureFixture[str], kv: Any) -> None:
    proto = _base()
    proto["feeders"]["list"][0]["lv_kv"] = kv
    _write(files["protocol"], proto)
    assert _run(files) == 2 and not files["out"].exists()
    assert "T1" in capsys.readouterr().err


def test_pair_table_uses_pairs_the_study_script_accepts() -> None:
    from gridsense_sim.hosting_capacity.limits import PRODIST_M8_BT_BY_NOMINAL
    assert builder.PAIR_BY_LV_KV == {0.22: (127, 220), 0.38: (220, 380)}
    assert set(builder.PAIR_BY_LV_KV.values()) <= set(PRODIST_M8_BT_BY_NOMINAL)


def test_a_template_pair_that_differs_from_the_feeder_is_an_error(files: dict[str, Path], capsys: pytest.CaptureFixture[str]) -> None:
    proto = _base()
    proto["feeders"]["list"][1]["lv_kv"] = 0.22                               # T2 becomes 127/220 but Q-ll says 220/380
    proto["groups"][0].pop("feeder_subset")
    _write(files["protocol"], proto)
    assert _run(files) == 2 and "Q-" in capsys.readouterr().err


def test_a_pair_on_a_stochastic_template_is_an_error(files: dict[str, Path], capsys: pytest.CaptureFixture[str]) -> None:
    proto = copy.deepcopy(_base())
    proto["groups"][3]["runs"][1]["args_template"] += ["--nominal-pair", "127/220"]
    _write(files["protocol"], proto)
    assert _run(files) == 2 and "deterministic" in capsys.readouterr().err


def test_a_placeholder_after_an_unknown_option_is_an_error(files: dict[str, Path], capsys: pytest.CaptureFixture[str]) -> None:
    proto = _base()
    proto["groups"][2]["runs"][0]["args_template"] += ["--mystery", OWNER]
    _write(files["protocol"], proto)
    assert _run(files) == 2 and "--mystery" in capsys.readouterr().err


# --- pair_for_estimators: --nominal-pair for the stochastic runs (group T) and the QSTS runs (group R) ---------------
# SHA-256 of the expansion of _base() and _params() (key absent) made by the builder BEFORE this option existed
# (origin/main, b4f73f6). The expansion without the key must stay byte for byte what it was.
GOLDEN_SHA256_BEFORE_THE_OPTION = "d841fb8df7ee14e4f086a6bf3123a1bcad133069fe77ee25575e8912c20caaf3"
GOLDEN_RUNS_BEFORE_THE_OPTION = 29


def _pair_ok_base() -> dict:
    """_base() with group R on criteria that every pair accepts (prodist_m8_drp_drc is refused under 220/380)."""
    proto = _base()
    for tpl in proto["groups"][1]["runs"]:
        tpl["args_template"][tpl["args_template"].index("--qsts-criterion") + 1] = "prodist_m8_zero_tolerance"
    return proto


def _expand(files: dict[str, Path], proto: dict, **params_update: Any) -> dict:
    _write(files["protocol"], proto)
    _write(files["params"], {**_params(), **params_update})
    return _built(files)


def _signature(doc: dict) -> list[tuple[str, str]]:
    return [(r["group"], r["name"]) for r in doc["runs"]]


def _without_source(doc: dict) -> dict:
    return {k: v for k, v in doc.items() if k != "source"}       # the params file bytes (hashed there) differ


def test_without_the_key_the_expansion_is_byte_identical_to_the_one_before_the_option(files: dict[str, Path]) -> None:
    data = builder.generate(files["protocol"], files["params"])
    assert hashlib.sha256(data).hexdigest() == GOLDEN_SHA256_BEFORE_THE_OPTION
    assert len(json.loads(data)["runs"]) == GOLDEN_RUNS_BEFORE_THE_OPTION
    assert "pair_for_estimators" not in json.loads(data)["owner_parameters"]


def test_with_the_key_false_the_expansion_is_the_one_without_the_key(files: dict[str, Path]) -> None:
    absent = _built(files)
    _write(files["params"], {**_params(), "pair_for_estimators": False})
    explicit = _built(files)
    assert _without_source(explicit) == _without_source(absent)
    assert explicit["source"]["protocol_sha256"] == absent["source"]["protocol_sha256"]
    assert "pair_for_estimators" not in explicit["owner_parameters"]
    assert all("--nominal-pair" not in r["args"] for r in explicit["runs"] if _methods(r) in (["stochastic"], ["qsts"]))


def test_true_adds_the_feeders_pair_to_groups_t_and_r_stochastic_and_qsts_runs_only(files: dict[str, Path]) -> None:
    proto = _pair_ok_base()
    before = _expand(files, proto)
    after = _expand(files, proto, pair_for_estimators=True)
    assert _signature(after) == _signature(before) and len(after["runs"]) == len(before["runs"])     # same names, order, count
    changed = []
    for b, a in zip(before["runs"], after["runs"]):
        if _methods(b) in (["stochastic"], ["qsts"]):
            pair = FEEDERS[_feeder_of(b)][2]
            assert a["args"] == [*b["args"], "--nominal-pair", pair], b["name"]
            assert a["args"].count("--nominal-pair") == 1
            changed.append(b["name"])
        else:
            assert a == b, b["name"]                                       # nothing else changes: deterministic, sweeps, Q
    assert sorted(changed) == sorted([f"T-{lab}-stoch" for lab in LABELS.values()] +
                                     [f"R-{lab}-{k}" for lab in LABELS.values() for k in ("drp", "tau0")])
    assert {r["group"] for r in after["runs"] if r["name"] in changed} == {"T_br_allocation", "R_br_qsts_duration"}
    by_name = {r["name"]: r for r in after["runs"]}
    assert builder.option_values(by_name["T-fa-stoch"]["args"], "--nominal-pair") == ["127/220"]      # two different pairs
    assert builder.option_values(by_name["T-fb-x-stoch"]["args"], "--nominal-pair") == ["220/380"]
    assert builder.option_values(by_name["R-fb-x-tau0"]["args"], "--nominal-pair") == ["220/380"]
    assert builder.option_values(by_name["R-fc-drp"]["args"], "--nominal-pair") == ["127/220"]
    assert "--nominal-pair" not in by_name["Q-fb-x-pn"]["args"]                # the phase-neutral arm is never given it
    assert after["owner_parameters"]["pair_for_estimators"] is True
    # the runs now carrying the option leave the list of runs without it
    listed = {i["run"] for pair in after["criteria_by_pair"].values() for i in pair["runs_without_nominal_pair"]}
    assert listed == {"Q-fb-x-pn"}


def test_true_is_deterministic_and_the_check_mode_agrees(files: dict[str, Path], tmp_path: Path) -> None:
    _write(files["protocol"], _pair_ok_base())
    _write(files["params"], {**_params(), "pair_for_estimators": True})
    first = builder.generate(files["protocol"], files["params"])
    assert builder.generate(files["protocol"], files["params"]) == first
    committed = tmp_path / "committed.json"
    committed.write_bytes(first)
    assert _run(files, "--check", str(committed)) == 0
    assert hashlib.sha256(first).hexdigest() != GOLDEN_SHA256_BEFORE_THE_OPTION


def test_true_keeps_a_template_pair_of_null_and_validates_a_named_pair(files: dict[str, Path], capsys: pytest.CaptureFixture[str]) -> None:
    proto = _pair_ok_base()
    proto["groups"][3]["runs"][1]["nominal_pair"] = None                       # the stochastic template opts out
    doc = _expand(files, proto, pair_for_estimators=True)
    stoch = {r["name"]: r for r in doc["runs"] if r["name"].startswith("T-") and r["name"].endswith("-stoch")}
    assert len(stoch) == 3 and all("--nominal-pair" not in r["args"] for r in stoch.values())
    proto = _pair_ok_base()
    proto["groups"][3]["runs"][1]["args_template"] += ["--nominal-pair", "220/380"]       # right for fb-x only
    _write(files["protocol"], proto)
    files["out"].unlink()
    assert _run(files) == 2 and "T-fa-stoch" in capsys.readouterr().err
    assert not files["out"].exists()


def test_true_with_a_criterion_the_pair_cannot_take_is_refused_naming_run_and_criterion(
        files: dict[str, Path], capsys: pytest.CaptureFixture[str]) -> None:
    _write(files["protocol"], _base())                                         # R-drp uses prodist_m8_drp_drc, T2 is 220/380
    _write(files["params"], {**_params(), "pair_for_estimators": True})
    assert _run(files) == 2 and not files["out"].exists()
    err = capsys.readouterr().err
    assert "R-fb-x-drp" in err and "prodist_m8_drp_drc" in err and "220/380" in err and "pair_for_estimators" in err
    # the same criterion is accepted under 127/220: group R restricted to those feeders expands
    proto = _base()
    proto["groups"][1]["feeder_subset"] = "220/127 V feeders only"
    proto["groups"][1]["runs"].pop()
    params = {**_params(), "pair_for_estimators": True}
    del params["estimate_min"]["R-{feeder}-tau0"]
    _write(files["protocol"], proto)
    _write(files["params"], params)
    doc = _built(files)
    drp = {r["name"]: r for r in doc["runs"] if r["group"].startswith("R_")}
    assert sorted(drp) == ["R-fa-drp", "R-fc-drp"]
    assert all(builder.option_values(r["args"], "--nominal-pair") == ["127/220"] for r in drp.values())


def test_true_accepts_classic_zero_tolerance_and_refuses_a_criterion_file_it_cannot_check(
        files: dict[str, Path], capsys: pytest.CaptureFixture[str]) -> None:
    proto = _pair_ok_base()
    for tpl in proto["groups"][1]["runs"]:
        tpl["args_template"][tpl["args_template"].index("--qsts-criterion") + 1] = "zero_tolerance"
    doc = _expand(files, proto, pair_for_estimators=True)
    assert all(builder.option_values(r["args"], "--nominal-pair") for r in doc["runs"] if r["group"].startswith("R_"))
    proto = _pair_ok_base()
    proto["groups"][1]["runs"][0]["args_template"] += ["--qsts-criterion-file", "protocol/criteria/prodist_m8_380v.json"]
    _write(files["protocol"], proto)
    assert _run(files) == 2 and "R-fa-drp" in capsys.readouterr().err
    proto = _pair_ok_base()
    proto["groups"][1]["runs"][0]["args_template"][proto["groups"][1]["runs"][0]["args_template"].index("--qsts-criterion") + 1] = "nope"
    _write(files["protocol"], proto)
    assert _run(files) == 2 and "nope" in capsys.readouterr().err


@pytest.mark.parametrize("bad", ["true", "false", 1, 0, None, [], {}, "yes", OWNER])
def test_pair_for_estimators_must_be_a_boolean(files: dict[str, Path], capsys: pytest.CaptureFixture[str], bad: Any) -> None:
    _write(files["params"], {**_params(), "pair_for_estimators": bad})
    assert _run(files) == 2 and not files["out"].exists()
    assert "pair_for_estimators" in capsys.readouterr().err


def _real_protocol_params(v6: dict, **extra: Any) -> dict:
    """Dummy owner values for the real protocol; a label or mv_kv already filled in the file is repeated, not overridden."""
    feeders = {}
    for i, f in enumerate(v6["feeders"]["list"]):
        label = f.get("label") if isinstance(f.get("label"), str) and builder.PLACEHOLDER not in f["label"] else f"feeder{i}"
        mv = f.get("mv_kv") if isinstance(f.get("mv_kv"), (int, float)) else 13.8
        feeders[f["transformer_id"]] = {"label": label, "mv_kv": mv}
    templates = {r["name_template"] for g in v6["groups"] for r in g["runs"]}
    return {"schema_version": 1, "selection_rule": "dummy rule", "exclusions": "dummy", "bdgd_load_factor": 0.4,
            "bdgd_vk_percent": 4.0, "load_scale": 0.25, "keep_bdgd_ids": False, "qsts_series": "data/series/dummy.parquet",
            "feeders": feeders, "estimate_min": {t: 2 for t in templates}, **extra}


def _committed_feeder_counts() -> tuple[int, int]:
    """(feeders selected, of them 380/220 V) read from the committed shortlist, not from the protocol under test."""
    sl = json.loads((ROOT / "data-manifests" / "shortlist.json").read_text(encoding="utf-8"))
    assert sl["status"] == "ok"
    return len(sl["selected"]), sum(s["lv_kv"] == 0.38 for s in sl["selected"])


def test_the_real_protocol_v6_expands_as_before_with_the_key_absent_or_false(tmp_path: Path) -> None:
    """Read only: the real file is expanded into tmp_path, never written back."""
    v6_path = ROOT / "protocol" / "protocol-v6.json"
    v6 = json.loads(v6_path.read_text(encoding="utf-8"))
    if "runs" in v6:          # a frozen, already expanded file has no templates left: it must carry no placeholder
        assert not builder.find_placeholders(v6)
        return
    before = v6_path.read_bytes()
    docs = {}
    for label, extra in (("absent", {}), ("false", {"pair_for_estimators": False})):
        params = _write(tmp_path / f"{label}.json", _real_protocol_params(v6, **extra))
        docs[label] = json.loads(builder.generate(v6_path, params))
    assert v6_path.read_bytes() == before
    assert _without_source(docs["absent"]) == _without_source(docs["false"])
    runs = docs["absent"]["runs"]
    per_group = {g: sum(r["group"] == g for r in runs) for g in sorted({r["group"] for r in runs})}
    n, n_dual = _committed_feeder_counts()                       # runs per feeder, times the feeders of the shortlist
    assert n >= 1 and n_dual >= 1                                # group Q: 380/220 V feeders only
    assert per_group == {"Q_br_voltage_base": 2 * n_dual, "R_br_qsts_duration": 2 * n, "S_br_binding_constraint": n,
                         "T_br_allocation": 5 * n, "U_br_trafo_limit": 4 * n, "V_br_operating_point": 8 * n,
                         "W_br_source_voltage": 5 * n, "X_br_power_factor": 2 * n}   # as expanded before the option existed
    assert any(_methods(r) == ["stochastic"] for r in runs) and any(_methods(r) == ["qsts"] for r in runs)
    for r in runs:
        if _methods(r) in (["stochastic"], ["qsts"]):
            assert "--nominal-pair" not in r["args"], r["name"]
    det = [r for r in runs if _methods(r) == ["deterministic"]]
    without = [r["name"] for r in det if "--nominal-pair" not in r["args"]]
    assert len(without) == n_dual and all(w.startswith("Q-") for w in without)   # only the phase-neutral arm of group Q, per feeder


def test_the_real_protocol_v6_with_the_key_true_refuses_the_380_v_qsts_criterion_by_name(
        tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Finding on the real templates: R-<feeder>-drp-drc uses prodist_m8_drp_drc, which cannot take 220/380."""
    v6_path = ROOT / "protocol" / "protocol-v6.json"
    v6 = json.loads(v6_path.read_text(encoding="utf-8"))
    if "runs" in v6:
        return
    params = _write(tmp_path / "true.json", _real_protocol_params(v6, pair_for_estimators=True))
    assert builder.main(["--protocol", str(v6_path), "--params", str(params), "--out", str(tmp_path / "out.json")]) == 2
    err = capsys.readouterr().err
    assert "prodist_m8_drp_drc" in err and "220/380" in err and "-drp-drc" in err
    assert not (tmp_path / "out.json").exists()
