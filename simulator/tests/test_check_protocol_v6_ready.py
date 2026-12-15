"""scripts/check_protocol_v6_ready.py (checklist A8c): the pre-freeze dry check, on SYNTHETIC inputs.

A small v6 document, params, repository root and manifests are built in tmp_path. Nothing here reads BDGD data, and
nothing runs a power flow (the solver entry points of the study runner are patched to raise). The real
protocol-v6.json is only read, and its check output goes to tmp_path.
"""

from __future__ import annotations

import copy
import hashlib
import inspect
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import build_protocol_v6 as builder
import check_protocol_v6_ready as checker
import run_hosting_capacity_study as study

OWNER = "<OWNER: synthetic>"
SRC_A = "data/raw/bdgd/synthetic_a.gdb"
SRC_B = "data/raw/bdgd/synthetic_b.gdb"
SERIES = "data/raw/series/synthetic.parquet"
# transformer id -> (source, secondary kV, distributor, label)
FEEDERS = {"XFMR-ALPHA-7": (SRC_A, 0.22, "Dist A", "fa"), "XFMR-BETA-8": (SRC_B, 0.38, "Dist B", "fb"),
           "XFMR-GAMMA-9": (SRC_B, 0.38, "Dist B", "fc")}
SOURCE_SHA = {"Dist A": "a" * 64, "Dist B": "b" * 64}
# values that must never be echoed: nothing of the data or of the manifests belongs in the output
SECRET_VALUES = ["13.8137", "0.4137", "4.2113", *SOURCE_SHA.values(), *FEEDERS]


def _bdgd(methods: list[str], tail: list[str]) -> list[str]:
    return ["--bdgd-source", OWNER, "--bdgd-transformer", OWNER, "--bdgd-mv-kv", OWNER, "--bdgd-lv-kv", OWNER,
            "--bdgd-load-factor", OWNER, "--bdgd-vk-percent", OWNER, "--bdgd-source-label", OWNER,
            "--methods", *methods, "--framework", "prodist_m8_bt", *tail]


def _tpl(name: str, methods: list[str], tail: list[str], **extra: Any) -> dict:
    return {"args_template": _bdgd(methods, tail), "estimate_min": OWNER, "name_template": name,
            "per_feeder": True, "requires": [OWNER], **extra}


def _protocol() -> dict:
    return {
        "id": "protocol-v6", "description": f"draft with {OWNER}", "freeze_checklist": [f"replace every {OWNER}"],
        "open_parameters": [OWNER], "status": "partial", "frozen": False, "output_dir": "data/protocol-v6-synthetic",
        "fixed_parameters": {"seed": 42}, "untested": [],
        "feeders": {
            "count": 3, "expansion": "per feeder", "exclusions": OWNER, "selection_rule": OWNER,
            "list": [{"bdgd_source": src, "label": OWNER, "lv_kv": kv, "mv_kv": OWNER,
                      "source_label": f"{dist}, BDGD edition V1, position date 2030-01-01", "transformer_id": tid}
                     for tid, (src, kv, dist, _label) in FEEDERS.items()],
        },
        "groups": [
            {"group": "S_x", "runs": [_tpl("S-{feeder}-det", ["deterministic"], ["--load-scale", OWNER])]},
            {"group": "R_x", "runs": [
                _tpl("R-{feeder}-zt", ["qsts"], ["--qsts-series", OWNER, "--qsts-criterion", "prodist_m8_zero_tolerance"]),
                _tpl("R-{feeder}-drp", ["qsts"], ["--qsts-series", OWNER, "--qsts-criterion", "prodist_m8_drp_drc"])]},
        ],
    }


def _params() -> dict:
    return {
        "schema_version": 1, "selection_rule": "synthetic rule", "exclusions": "none",
        "bdgd_load_factor": 0.4137, "bdgd_vk_percent": 4.2113, "load_scale": 0.25, "keep_bdgd_ids": False,
        "qsts_series": SERIES,
        "feeders": {tid: {"label": v[3], "mv_kv": 13.8137} for tid, v in FEEDERS.items()},
        # S: 3 runs x 3 = 9 min; R: zt 3 x 5 = 15 min, drp 7 + 8 + 9 = 24 min
        "estimate_min": {"S-{feeder}-det": 3, "R-{feeder}-zt": 5, "R-{feeder}-drp": {"fa": 7, "fb": 8, "fc": 9}},
    }


def _manifest(tid: str) -> dict:
    _src, kv, dist, _label = FEEDERS[tid]
    return {"feeder": {"id": tid}, "manifest_version": 1,
            "source": {"distributor": dist, "edition": "V1", "date": "2030-01-01", "label": dist.lower().replace(" ", "-"),
                       "lv_kv": kv, "sha256": SOURCE_SHA[dist]}}


def _dump(path: Path, obj: Any, newline: str = "\n") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes((json.dumps(obj, indent=1, sort_keys=True) + "\n").replace("\n", newline).encode("utf-8"))
    return path


class Setup:
    def __init__(self, tmp: Path) -> None:
        self.root = tmp / "repo"
        self.manifests = self.root / "data-manifests" / "feeders"
        self.protocol_path = self.root / "protocol" / "protocol-v6.json"
        self.params_path = tmp / "owner_params.json"
        self.out = tmp / "report.json"
        for src in (SRC_A, SRC_B, SERIES):
            (self.root / src).parent.mkdir(parents=True, exist_ok=True)
            (self.root / src).write_bytes(b"synthetic")
        sources = []
        for dist, sha in SOURCE_SHA.items():
            sources.append({"label": dist.lower().replace(" ", "-"), "sha256": sha,
                            "path_name": Path(SRC_A if dist == "Dist A" else SRC_B).name})
        _dump(self.root / "data-manifests" / "shortlist.json", {"sources": sources})
        self.hashes = {}
        for tid in FEEDERS:
            path = _dump(self.manifests / f"{FEEDERS[tid][3]}__{tid}.json", _manifest(tid))
            self.hashes[tid] = hashlib.sha256(path.read_bytes()).hexdigest()
        proto = _protocol()
        for f in proto["feeders"]["list"]:
            f["manifest_sha256"] = self.hashes[f["transformer_id"]]
        self.protocol = proto
        self.params = _params()

    def write(self) -> "Setup":
        _dump(self.protocol_path, self.protocol)
        _dump(self.params_path, self.params)
        return self

    def run(self, capsys: pytest.CaptureFixture[str], *extra: str) -> tuple[int, str, dict]:
        self.write()
        code = checker.main(["--protocol", str(self.protocol_path), "--params", str(self.params_path),
                             "--root", str(self.root), "--manifests", str(self.manifests), "--out", str(self.out), *extra])
        text = capsys.readouterr().out
        return code, text, json.loads(self.out.read_text(encoding="ascii"))


@pytest.fixture()
def setup(tmp_path: Path) -> Setup:
    return Setup(tmp_path)


def _codes(doc: dict) -> list[str]:
    return sorted(r["code"] for r in doc["reasons"])


def test_a_fully_ready_synthetic_setup_exits_0(setup: Setup, capsys: pytest.CaptureFixture[str]) -> None:
    code, text, doc = setup.run(capsys)
    assert code == 0 and doc["ready"] is True and doc["reasons"] == []
    assert all(c["status"] == "pass" and c["findings"] == 0 for c in doc["checks"])
    assert [c["check"] for c in doc["checks"]] == list(checker.CHECKS)
    assert "READY" in text and "NOT READY" not in text


def test_counts_per_group_and_the_estimate_sum_are_right(setup: Setup, capsys: pytest.CaptureFixture[str]) -> None:
    code, text, doc = setup.run(capsys)
    assert code == 0
    assert doc["runs_per_group"] == {"R_x": 6, "S_x": 3} and doc["runs_total"] == 9
    assert doc["estimate_min"] == {"per_group": {"R_x": 39, "S_x": 9}, "total": 48}
    assert "R_x: 6 run(s), estimate_min 39" in text and "estimate_min total: 48" in text


def test_an_owner_placeholder_left_in_the_protocol_is_the_only_reason(setup: Setup, capsys: pytest.CaptureFixture[str]) -> None:
    setup.protocol["fixed_parameters"]["seed"] = OWNER                      # not a slot the params fill
    code, text, doc = setup.run(capsys)
    assert code == 1 and _codes(doc) == ["owner_placeholder"]
    (reason,) = doc["reasons"]
    assert reason["path"] == "$.fixed_parameters.seed" and reason["kind"] == "protocol"
    assert "synthetic" not in reason["detail"] and "NOT READY" in text


def test_a_placeholder_in_an_expanded_run_is_listed_with_the_run_and_the_kind(
        setup: Setup, capsys: pytest.CaptureFixture[str]) -> None:
    setup.protocol["groups"][0]["runs"][0]["criterion"] = OWNER           # copied by the builder into every S run
    code, _text, doc = setup.run(capsys)
    assert code == 1 and _codes(doc) == ["owner_placeholder"] * 4
    kinds = {(r["kind"], r.get("run")) for r in doc["reasons"]}
    assert kinds == {("protocol", None)} | {("expanded_runs", f"S-{lab}-det") for lab in ("fa", "fb", "fc")}


def test_an_unfilled_params_file_lists_its_placeholders_and_the_expansion_error(
        setup: Setup, capsys: pytest.CaptureFixture[str]) -> None:
    setup.params["selection_rule"] = OWNER
    setup.params["feeders"]["XFMR-ALPHA-7"]["label"] = OWNER
    code, _text, doc = setup.run(capsys)
    assert code == 1 and _codes(doc) == ["expansion_error", "owner_placeholder", "owner_placeholder"]
    assert {r["kind"] for r in doc["reasons"] if r["code"] == "owner_placeholder"} == {"params"}
    assert all(c["status"] == "skipped" for c in doc["checks"] if c["check"] in ("cli_parse", "criterion_resolution", "required_paths"))


@pytest.mark.parametrize("tail, message", [(["--mc-n-scenarios", "0"], "--mc-n-scenarios must be >= 1"),
                                           (["--no-such-option", "1"], "unrecognized arguments")])
def test_a_run_the_study_parser_rejects_is_reported_by_name_without_exiting(
        setup: Setup, capsys: pytest.CaptureFixture[str], tail: list[str], message: str) -> None:
    setup.protocol["groups"][0]["runs"][0]["args_template"] += tail
    code, _text, doc = setup.run(capsys)
    assert code == 1 and _codes(doc) == ["cli_parse_error"] * 3
    assert sorted(r["run"] for r in doc["reasons"]) == ["S-fa-det", "S-fb-det", "S-fc-det"]
    assert all(message in r["detail"] for r in doc["reasons"])
    assert {c["check"]: c["findings"] for c in doc["checks"]}["cli_parse"] == 3


def test_two_refused_criterion_pair_combinations_are_both_listed_by_run_name(
        setup: Setup, capsys: pytest.CaptureFixture[str]) -> None:
    setup.params["pair_for_estimators"] = True                             # R-drp then carries --nominal-pair 220/380
    code, text, doc = setup.run(capsys)
    assert code == 1 and _codes(doc) == ["criterion_refused", "criterion_refused"]
    assert sorted(r["run"] for r in doc["reasons"]) == ["R-fb-drp", "R-fc-drp"]       # fa is 127/220: accepted
    assert all("prodist_m8_drp_drc" in r["detail"] and "220/380" in r["detail"] for r in doc["reasons"])
    assert "R-fb-drp" in text and "R-fc-drp" in text
    with pytest.raises(builder.BuildError) as stop:                        # the builder alone stops at the first one
        builder.generate(setup.protocol_path, setup.params_path)
    assert "R-fb-drp" in str(stop.value) and "R-fc-drp" not in str(stop.value)


def test_a_missing_requires_path_is_reported_with_the_run_and_the_path(setup: Setup, capsys: pytest.CaptureFixture[str]) -> None:
    (setup.root / SRC_B).unlink()
    code, _text, doc = setup.run(capsys)
    assert code == 1 and _codes(doc) == ["required_path_missing"] * 6      # S x2 and R x4 of the two SRC_B feeders
    assert {r["path"] for r in doc["reasons"]} == {SRC_B}
    assert sorted(r["run"] for r in doc["reasons"]) == sorted(
        f"{g}-{lab}-{t}" for lab in ("fb", "fc") for g, t in (("S", "det"), ("R", "zt"), ("R", "drp")))


@pytest.mark.parametrize("change", ["hash", "lv_kv", "distributor", "shortlist_path"])
def test_a_manifest_that_differs_from_what_the_protocol_records_is_a_mismatch(
        setup: Setup, capsys: pytest.CaptureFixture[str], change: str) -> None:
    tid = "XFMR-BETA-8"
    if change == "hash":
        next(f for f in setup.protocol["feeders"]["list"] if f["transformer_id"] == tid)["manifest_sha256"] = "0" * 64
    elif change == "shortlist_path":
        setup.write()
        short = setup.root / "data-manifests" / "shortlist.json"
        doc = json.loads(short.read_text(encoding="utf-8"))
        doc["sources"][1]["path_name"] = "another.gdb"
        _dump(short, doc)
    else:
        path = setup.manifests / f"fb__{tid}.json"
        manifest = _manifest(tid)
        if change == "lv_kv":
            manifest["source"]["lv_kv"] = 0.22
        else:
            manifest["source"]["distributor"] = "Dist Z"
        _dump(path, manifest)
        if change == "lv_kv":                                              # keep the recorded hash right: only lv_kv differs
            next(f for f in setup.protocol["feeders"]["list"] if f["transformer_id"] == tid)["manifest_sha256"] = \
                hashlib.sha256(path.read_bytes()).hexdigest()
    code, _text, doc = setup.run(capsys)
    assert code == 1 and set(_codes(doc)) == {"manifest_mismatch"}
    assert {r["feeder"] for r in doc["reasons"]} == ({"fb", "fc"} if change == "shortlist_path" else {"fb"})


def test_a_crlf_manifest_matches_the_hash_of_its_lf_bytes(setup: Setup, capsys: pytest.CaptureFixture[str]) -> None:
    _dump(setup.manifests / "fa__XFMR-ALPHA-7.json", _manifest("XFMR-ALPHA-7"), newline="\r\n")
    code, _text, doc = setup.run(capsys)
    assert code == 0 and doc["ready"] is True


def test_a_missing_manifest_and_an_invalid_source_hash_have_their_own_codes(
        setup: Setup, capsys: pytest.CaptureFixture[str]) -> None:
    (setup.manifests / "fa__XFMR-ALPHA-7.json").unlink()
    bad = _manifest("XFMR-BETA-8")
    bad["source"]["sha256"] = "ABC"
    _dump(setup.manifests / "fb__XFMR-BETA-8.json", bad)
    for f in setup.protocol["feeders"]["list"]:
        f.pop("manifest_sha256")
    code, _text, doc = setup.run(capsys, "--allow-unrecorded-manifest-hash")
    assert code == 1 and "manifest_missing" in _codes(doc) and "manifest_source_hash_invalid" in _codes(doc)
    assert {r["feeder"] for r in doc["reasons"] if r["code"] == "manifest_missing"} == {"fa"}


def test_an_unrecorded_manifest_hash_is_not_ready_unless_the_flag_is_given(
        setup: Setup, capsys: pytest.CaptureFixture[str]) -> None:
    for f in setup.protocol["feeders"]["list"]:
        f.pop("manifest_sha256")                                           # what protocol-v6.json records today
    code, text, doc = setup.run(capsys)
    assert code == 1 and _codes(doc) == ["manifest_hash_not_recorded"] * 3
    assert {r["feeder"] for r in doc["reasons"]} == {"fa", "fb", "fc"}
    assert "feeders.list[].manifest_sha256" in doc["reasons"][0]["detail"] and "NOT READY" in text
    code, text, doc = setup.run(capsys, "--allow-unrecorded-manifest-hash")
    assert code == 0 and doc["reasons"] == [] and doc["ready"] is True
    assert {c["check"]: c["status"] for c in doc["checks"]}["manifests"] == "not_checkable"
    assert "not checkable" in text and "READY" in text                     # said, not silently passed


def test_an_expansion_error_is_a_reason_and_the_other_checks_still_run(
        setup: Setup, capsys: pytest.CaptureFixture[str]) -> None:
    setup.protocol["feeders"]["list"][0]["label"] = "other"                # protocol says "other", params say "fa"
    for f in setup.protocol["feeders"]["list"]:
        f.pop("manifest_sha256")
    setup.protocol["fixed_parameters"]["seed"] = OWNER
    code, _text, doc = setup.run(capsys)
    assert code == 1
    assert _codes(doc) == ["expansion_error", "manifest_hash_not_recorded", "manifest_hash_not_recorded",
                           "manifest_hash_not_recorded", "owner_placeholder"]
    assert "other" in next(r for r in doc["reasons"] if r["code"] == "expansion_error")["detail"]
    status = {c["check"]: c["status"] for c in doc["checks"]}
    assert status["expansion"] == "fail" and status["cli_parse"] == "skipped" and status["manifests"] == "fail"
    assert doc["runs_total"] == 0 and doc["estimate_min"]["total"] == 0


def test_an_invalid_input_exits_2(setup: Setup, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    setup.write()
    base = ["--protocol", str(setup.protocol_path), "--root", str(setup.root), "--manifests", str(setup.manifests)]
    assert checker.main([*base, "--params", str(tmp_path / "missing.json")]) == 2
    assert "cannot read the params file" in capsys.readouterr().err
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    assert checker.main([*base, "--params", str(bad)]) == 2
    bad.write_text("[1, 2]", encoding="utf-8")
    assert checker.main([*base, "--params", str(bad)]) == 2
    assert "must be a JSON object" in capsys.readouterr().err
    assert checker.main(["--params", str(setup.params_path), "--protocol", str(tmp_path / "none.json")]) == 2
    assert "cannot read the protocol" in capsys.readouterr().err
    with pytest.raises(SystemExit) as exc:
        checker.main([*base, "--params", str(setup.params_path), "--no-such-option"])
    assert exc.value.code == 2
    with pytest.raises(SystemExit) as exc:
        checker.main(base)                                                  # --params is required
    assert exc.value.code == 2


def test_the_output_has_no_transformer_id_and_no_data_value(setup: Setup, capsys: pytest.CaptureFixture[str]) -> None:
    # a ready run, and a run whose findings quote the ids in their own messages (parser error, manifest, params)
    outputs = [setup.run(capsys)]
    setup.protocol["groups"][0]["runs"][0]["args_template"] += ["--mc-n-scenarios", "0"]
    setup.protocol["feeders"]["list"][0]["lv_kv"] = 0.38
    setup.params["feeders"]["XFMR-ALPHA-7"]["label"] = "XFMR-ALPHA-7"       # an id used as a label is still hidden
    outputs.append(setup.run(capsys))
    assert outputs[1][0] == 1
    for _code, text, doc in outputs:
        blob = text + json.dumps(doc)
        for secret in SECRET_VALUES:
            assert secret not in blob, secret
        assert "data-manifests" not in blob and "__" not in blob            # no manifest file name (it holds an id)


def test_the_output_is_deterministic(setup: Setup, capsys: pytest.CaptureFixture[str]) -> None:
    setup.params["pair_for_estimators"] = True                             # a not-ready result with several reasons
    first = setup.run(capsys)
    first_bytes = setup.out.read_bytes()
    second = setup.run(capsys)
    assert first[:2] == second[:2] and first_bytes == setup.out.read_bytes()
    assert first_bytes == checker.render_json(first[2])
    assert list(first[2]) == sorted(first[2]) and b"time" not in first_bytes.lower()


def test_no_power_flow_is_called(setup: Setup, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch) -> None:
    import pandapower as pp

    def forbidden(*_a: Any, **_k: Any) -> None:
        raise AssertionError("the dry check must not solve anything")

    for name in ("main", "build_records", "_study_records", "_bdgd_records", "_run_deterministic", "_run_stochastic",
                 "_run_qsts", "_run_qsts_duration", "write_records_to_parquet"):
        monkeypatch.setattr(study, name, forbidden)
    for name in ("runpp", "rundcpp", "runopp"):
        monkeypatch.setattr(pp, name, forbidden)
    monkeypatch.setattr(builder, "main", forbidden)
    code, _text, doc = setup.run(capsys)
    assert code == 0 and doc["ready"] is True


def test_the_study_parser_is_the_runners_and_only_two_existence_tests_are_answered_yes(
        setup: Setup, tmp_path: Path) -> None:
    """Guard for the one deliberate difference: a third Path use in _validate_args would need a decision here."""
    assert inspect.getsource(study._validate_args).count("Path(") == 2
    args = ["--bdgd-source", str(tmp_path / "absent.gdb"), "--bdgd-mv-kv", "13.8", "--methods", "deterministic"]
    with pytest.raises(SystemExit):                                          # the runner itself says "does not exist"
        study.parse_args(args)
    assert study.Path is Path
    ns, error = checker.parse_run({"name": "x", "args": args}, {"id": "protocol-v6"}, tmp_path)
    assert error is None and ns.bdgd_source == args[1] and study.Path is Path


def _real_dummy_params(v6: dict, **extra: Any) -> dict:
    feeders = {}
    for i, f in enumerate(v6["feeders"]["list"]):
        label = f["label"] if isinstance(f.get("label"), str) and builder.PLACEHOLDER not in f["label"] else f"feeder{i}"
        mv = f["mv_kv"] if isinstance(f.get("mv_kv"), (int, float)) else 13.8
        feeders[f["transformer_id"]] = {"label": label, "mv_kv": mv}
    templates = {t["name_template"] for g in v6["groups"] for t in g["runs"]}
    return {"schema_version": 1, "selection_rule": "dummy rule", "exclusions": "dummy", "bdgd_load_factor": 0.4,
            "bdgd_vk_percent": 4.0, "load_scale": 0.25, "keep_bdgd_ids": False, "qsts_series": "data/series/dummy.parquet",
            "feeders": feeders, "estimate_min": {t: 2 for t in templates}, **extra}


def test_the_real_protocol_with_dummy_params_is_not_ready_and_nothing_is_written(
        tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    v6_path = ROOT / "protocol" / "protocol-v6.json"
    v6 = json.loads(v6_path.read_text(encoding="utf-8"))
    if "runs" in v6:                       # a frozen, expanded file has no templates: nothing to dry-check with params
        return
    before = {p: p.read_bytes() for p in (ROOT / "protocol").glob("*") if p.is_file()}
    out = tmp_path / "report.json"
    unfilled = _dump(tmp_path / "unfilled.json", {**_real_dummy_params(v6), "selection_rule": OWNER, "exclusions": OWNER})
    complete = _dump(tmp_path / "complete.json", _real_dummy_params(v6))
    empty_root = tmp_path / "empty_root"
    empty_root.mkdir()
    # params that still hold owner placeholders: not ready, with placeholders (and the builder's error), no crash
    assert checker.main(["--protocol", str(v6_path), "--params", str(unfilled), "--root", str(empty_root),
                         "--out", str(out)]) == 1
    capsys.readouterr()
    doc = json.loads(out.read_text(encoding="ascii"))
    assert doc["ready"] is False and {"owner_placeholder", "expansion_error"} <= set(_codes(doc))
    # complete dummy params: it expands (27 runs per feeder plus 2 for each 380/220 V feeder, as the builder's own test)
    # and is not ready for what is really missing
    shortlist = json.loads((ROOT / "data-manifests" / "shortlist.json").read_text(encoding="utf-8"))
    n = len(shortlist["selected"])                                         # the committed shortlist, not the file under test
    n_dual = sum(s["lv_kv"] == 0.38 for s in shortlist["selected"])
    assert checker.main(["--protocol", str(v6_path), "--params", str(complete), "--root", str(empty_root),
                         "--out", str(out)]) == 1
    text = capsys.readouterr().out
    doc = json.loads(out.read_text(encoding="ascii"))
    assert doc["runs_total"] == sum(doc["runs_per_group"].values()) == 27 * n + 2 * n_dual and "cli_parse_error" not in _codes(doc)
    assert set(_codes(doc)) == {"required_path_missing", "manifest_hash_not_recorded"}
    assert _codes(doc).count("manifest_hash_not_recorded") == n and "NOT READY" in text
    assert {p: p.read_bytes() for p in (ROOT / "protocol").glob("*") if p.is_file()} == before
    for tid in (f["transformer_id"] for f in v6["feeders"]["list"]):
        assert tid not in text and tid not in out.read_text(encoding="ascii")


def test_the_script_runs_as_a_command_and_writes_only_the_named_file(setup: Setup, tmp_path: Path) -> None:
    setup.write()
    before = sorted(p.name for p in tmp_path.iterdir())
    done = subprocess.run([sys.executable, str(ROOT / "scripts" / "check_protocol_v6_ready.py"),
                           "--protocol", str(setup.protocol_path), "--params", str(setup.params_path),
                           "--root", str(setup.root), "--manifests", str(setup.manifests), "--out", str(setup.out)],
                          capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr
    assert "READY" in done.stdout and sorted(p.name for p in tmp_path.iterdir()) == sorted([*before, "report.json"])
    assert copy.deepcopy(json.loads(setup.out.read_text(encoding="ascii")))["ready"] is True
