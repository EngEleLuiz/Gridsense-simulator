"""The resumable runner of the v7 draft, on synthetic networks in a throw-away git repository."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pandapower as pp
import pytest

from gridsense_sim import benchmark_panel as bp
from gridsense_sim import benchmark_runs as br
from gridsense_sim.benchmark_evaluator import EVALUATOR_VERSION, MAIN, evaluate_network

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import run_protocol_v7 as rp  # noqa: E402

EV_SHA = "e" * 64
CAPACITY = 0.7391825                                  # a value that must never reach the printed text
PROTOCOL_REL = "docs/drafts/protocol-v7-draft.json"


def _tiny(n: int = 3) -> pp.pandapowerNet:
    net = pp.create_empty_network()
    hv = pp.create_bus(net, vn_kv=20.0)
    lv0 = pp.create_bus(net, vn_kv=0.4)
    pp.create_ext_grid(net, hv, vm_pu=1.0)
    pp.create_transformer_from_parameters(net, hv, lv0, sn_mva=0.25, vn_hv_kv=20.0, vn_lv_kv=0.4, vkr_percent=1.0,
                                          vk_percent=4.0, pfe_kw=0.5, i0_percent=0.2)
    prev = lv0
    for _ in range(n):
        b = pp.create_bus(net, vn_kv=0.4)
        pp.create_line_from_parameters(net, prev, b, length_km=0.1, r_ohm_per_km=0.3, x_ohm_per_km=0.08, c_nf_per_km=0.0,
                                       max_i_ka=0.2)
        pp.create_load(net, b, p_mw=0.01, q_mvar=0.003)
        prev = b
    return net


def _eu(slot: str, key: str) -> dict:
    cc = {"status": "PASS", "max_abs_dv_pu": 1e-5}
    return {"slot": slot, "used": "primary", "used_key": key, "used_source_id": "s", "slot_filled": True, "reason": "r",
            "primary": {"cross_check": cc}, "fallback": None, "series": None}


def _fake_arms(decision):
    if decision.get("origin") == "europe":
        return []
    return [{"name": "extra_band", "band_min_pu": 0.92, "band_max_pu": 1.05, "kind": "extra", "rationale": "r"}]


def _make_doc(seed: str = "seed-1") -> dict:
    brazil = [{"slot": "BR-1", "origin": "protocol-v6", "id": "X1", "label": "l", "lv_kv": 0.22, "state": "fixed"}]
    return br.assemble_draft({"panel_id": "p", "decision_date": "2026-12-19"}, "a" * 64, seed, EV_SHA,
                             [_eu("EU-a", "net_a"), _eu("EU-b", "net_b")], brazil)


def _git(repo: Path, *args: str) -> str:
    out = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args], cwd=repo,
                         capture_output=True, text=True, check=True)
    return out.stdout.strip()


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """A clean git repository holding a committed draft; data/ is git-ignored as in the real one."""
    monkeypatch.delattr(bp, "extra_arms", raising=False)
    monkeypatch.setattr(bp, "extra_arms", _fake_arms, raising=False)
    (tmp_path / "docs" / "drafts").mkdir(parents=True)
    br.write_draft(tmp_path / PROTOCOL_REL, _make_doc())
    (tmp_path / ".gitignore").write_text("data/\n", encoding="utf-8")
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "config", "core.autocrlf", "false")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-q", "-m", "draft")
    return tmp_path


class Cap:
    def __init__(self):
        self.lines: list[str] = []

    def __call__(self, text: str) -> None:
        self.lines.append(text)

    @property
    def text(self) -> str:
        return "\n".join(self.lines)


def _fake_eval(calls: list | None = None, fail_on: str | None = None):
    def evaluate(net, config):
        if calls is not None:
            calls.append(config.name)
        if fail_on is not None and config.name == fail_on:
            raise ValueError("secret detail 0.4242")
        return {"status": "ok", "lambda_max": CAPACITY, "criterion": config.name, "v_min_pu": config.v_min_pu}
    return evaluate


def _run(repo: Path, *argv: str, evaluate=None, resolver=None, out=None) -> int:
    return rp.main(list(argv), root=repo, resolver=resolver or (lambda key: _tiny()), evaluate=evaluate or _fake_eval(),
                   out=out or Cap())


def _data(repo: Path) -> Path:
    return repo / "data" / "protocol-v7"


# ------------------------------------------------------------------------------------------------ list
def test_list_shows_every_run_as_todo_writes_nothing_and_needs_no_clean_tree(repo):
    (repo / "dirty.txt").write_text("x", encoding="utf-8")
    cap = Cap()
    assert _run(repo, "--list", out=cap) == 0
    assert len(re.findall(r"\btodo\b", cap.text)) == 4
    assert "net_a.main_0.95_1.05" in cap.text and "br_X1.extra_band" in cap.text
    assert not (repo / "data").exists()
    assert "lambda" not in cap.text and "capacity" not in cap.text.lower()


# ------------------------------------------------------------------------------------------------ run and resume
def test_run_writes_result_and_marker_per_run_and_a_second_pass_skips_everything(repo):
    calls: list[str] = []
    assert _run(repo, evaluate=_fake_eval(calls)) == 0
    assert len(calls) == 4
    data = _data(repo)
    assert len(list(data.glob("*.result.json"))) == 4 and len(list(data.glob("*.marker.json"))) == 4
    marker = json.loads((data / "net_a.main_0.95_1.05.marker.json").read_text(encoding="utf-8"))
    assert marker["status"] == "ok" and marker["exception"] is None and marker["dirty"] is False
    assert marker["commit"] == _git(repo, "rev-parse", "HEAD")
    assert marker["protocol_sha256"] == br.load_draft(repo / PROTOCOL_REL)[1]
    assert marker["protocol"] == PROTOCOL_REL and marker["duration_s"] >= 0
    assert marker["evaluator_version"] == EVALUATOR_VERSION and marker["evaluator_sha256"] == EV_SHA
    result = json.loads((data / "net_a.main_0.95_1.05.result.json").read_text(encoding="utf-8"))
    assert result["evaluation"]["lambda_max"] == CAPACITY and result["criterion"] == MAIN.name
    cap = Cap()
    assert _run(repo, evaluate=_fake_eval(calls), out=cap) == 0
    assert len(calls) == 4 and cap.text.count("skipped (done)") == 4
    listing = Cap()
    _run(repo, "--list", out=listing)
    assert len(re.findall(r"\bdone\b", listing.text)) == 4


def test_a_marker_of_another_commit_is_stale_and_rerun_with_a_message(repo):
    calls: list[str] = []
    _run(repo, evaluate=_fake_eval(calls))
    _git(repo, "commit", "-q", "--allow-empty", "-m", "next")
    listing = Cap()
    _run(repo, "--list", out=listing)
    assert len(re.findall(r"\bstale\b", listing.text)) == 4 and "another commit" in listing.text
    cap = Cap()
    assert _run(repo, evaluate=_fake_eval(calls), out=cap) == 0
    assert len(calls) == 8 and cap.text.count("stale (marker is for another commit); running again") == 4
    new = json.loads((_data(repo) / "net_b.main_0.95_1.05.marker.json").read_text(encoding="utf-8"))
    assert new["commit"] == _git(repo, "rev-parse", "HEAD")


def test_a_marker_of_another_protocol_sha_is_stale_and_rerun(repo):
    calls: list[str] = []
    _run(repo, evaluate=_fake_eval(calls))
    path = _data(repo) / "net_a.main_0.95_1.05.marker.json"
    doc = json.loads(path.read_text(encoding="utf-8"))
    doc["protocol_sha256"] = "0" * 64
    path.write_text(json.dumps(doc), encoding="utf-8")
    cap = Cap()
    assert _run(repo, evaluate=_fake_eval(calls), out=cap) == 0
    assert len(calls) == 5 and "net_a.main_0.95_1.05: stale (marker is for another protocol sha256)" in cap.text
    assert json.loads(path.read_text(encoding="utf-8"))["protocol_sha256"] == br.load_draft(repo / PROTOCOL_REL)[1]


def test_a_result_without_its_marker_is_not_done(repo):
    _run(repo)
    (_data(repo) / "net_a.main_0.95_1.05.marker.json").unlink()
    calls: list[str] = []
    assert _run(repo, evaluate=_fake_eval(calls)) == 0
    assert calls == [MAIN.name]


def test_an_unreadable_marker_is_stale(repo):
    _run(repo)
    (_data(repo) / "net_b.main_0.95_1.05.marker.json").write_text("{broken", encoding="utf-8")
    calls: list[str] = []
    cap = Cap()
    assert _run(repo, evaluate=_fake_eval(calls), out=cap) == 0
    assert len(calls) == 1 and "marker missing or unreadable" in cap.text


# ------------------------------------------------------------------------------------------------ only
def test_only_accepts_run_ids_and_network_key_prefixes_and_builds_nothing_else(repo):
    built: list[str] = []

    def resolver(key):
        built.append(key)
        return _tiny()

    assert _run(repo, "--only", "net_a.main_0.95_1.05,net_b", resolver=resolver) == 0
    assert built == ["net_a", "net_b"]
    built.clear()
    assert _run(repo, "--only", "br_", resolver=resolver) == 0
    assert built == ["br_X1", "br_X1"]                          # the main and the extra arm of the same network
    assert len(list(_data(repo).glob("*.marker.json"))) == 4


def test_only_with_an_unknown_id_exits_2_and_runs_nothing(repo, capsys):
    calls: list[str] = []
    assert _run(repo, "--only", "net_a,nope", evaluate=_fake_eval(calls)) == 2
    assert calls == [] and "nope" in capsys.readouterr().err and not (repo / "data").exists()


# ------------------------------------------------------------------------------------------------ refusals
def test_dirty_tree_is_refused_with_exit_2_before_anything_runs(repo, capsys):
    (repo / "untracked.txt").write_text("x", encoding="utf-8")
    calls: list[str] = []
    assert _run(repo, evaluate=_fake_eval(calls)) == 2
    assert calls == [] and "dirty" in capsys.readouterr().err and not (repo / "data").exists()


def test_ignored_files_do_not_make_the_tree_dirty(repo):
    assert _run(repo) == 0
    assert _git(repo, "status", "--porcelain") == ""
    assert _run(repo) == 0


def test_missing_or_invalid_protocol_is_exit_2(repo, capsys):
    assert _run(repo, "--protocol", str(repo / "nope.json")) == 2
    err = capsys.readouterr().err
    assert "not found" in err and "nope.json" in err and str(repo) not in err
    bad = repo / "bad.json"
    bad.write_text("{}", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "bad")
    assert _run(repo, "--protocol", str(bad)) == 2
    assert "invalid protocol draft" in capsys.readouterr().err


# ------------------------------------------------------------------------------------------------ failures
def test_a_failed_run_is_recorded_by_class_name_only_and_the_others_continue(repo):
    calls: list[str] = []
    cap = Cap()
    assert _run(repo, evaluate=_fake_eval(calls, fail_on="extra_band"), out=cap) == 1
    assert len(calls) == 4
    data = _data(repo)
    marker = json.loads((data / "br_X1.extra_band.marker.json").read_text(encoding="utf-8"))
    assert marker["status"] == "failed" and marker["exception"] == "ValueError"
    assert "secret" not in json.dumps(marker) and "0.4242" not in json.dumps(marker)
    assert "failed (ValueError): secret detail 0.4242" in cap.text      # the console shows the scrubbed message
    assert not (data / "br_X1.extra_band.result.json").exists()
    assert len(list(data.glob("*.result.json"))) == 3
    listing = Cap()
    _run(repo, "--list", out=listing)
    assert "last attempt failed (ValueError)" in listing.text
    again: list[str] = []
    assert _run(repo, evaluate=_fake_eval(again), out=Cap()) == 0           # only the failed run is retried
    assert again == ["extra_band"] and (data / "br_X1.extra_band.result.json").exists()


def test_a_network_that_cannot_be_built_is_a_failed_run(repo):
    resolver = rp.default_resolver(repo, networks_dir=repo / "data" / "bdgd")
    assert _run(repo, "--only", "br_X1.main_0.95_1.05", resolver=resolver) == 1
    marker = json.loads((_data(repo) / "br_X1.main_0.95_1.05.marker.json").read_text(encoding="utf-8"))
    assert marker["exception"] == "NetworkUnavailable"


def test_default_resolver_reads_a_brazilian_network_file_and_the_real_evaluator_runs_on_it(repo):
    (repo / "data" / "bdgd").mkdir(parents=True)
    pp.to_json(_tiny(), str(repo / "data" / "bdgd" / "X1.json"))
    resolver = rp.default_resolver(repo, networks_dir=repo / "data" / "bdgd")
    cap = Cap()
    code = rp.main(["--only", "br_X1.main_0.95_1.05"], root=repo, resolver=resolver, evaluate=evaluate_network, out=cap)
    assert code == 0
    result = json.loads((_data(repo) / "br_X1.main_0.95_1.05.result.json").read_text(encoding="utf-8"))
    assert result["evaluation"]["status"] == "ok" and result["evaluation"]["lambda_max"] > 0
    assert (result["evaluation"]["v_min_pu"], result["evaluation"]["v_max_pu"]) == (0.95, 1.05)


def test_the_evaluator_receives_only_a_network_and_the_criterion_of_the_run(repo):
    seen = []

    def evaluate(*args, **kwargs):
        seen.append((args, kwargs))
        return {"status": "ok"}

    _run(repo, "--only", "br_X1.extra_band", evaluate=evaluate)
    (args, kwargs), = seen
    assert kwargs == {} and len(args) == 2 and isinstance(args[0], pp.pandapowerNet)
    assert args[1].name == "extra_band" and args[1].v_min_pu == 0.92


# ------------------------------------------------------------------------------------------------ timing
def test_timing_mode_prints_durations_only_and_keeps_nothing(repo, capsys):
    (repo / "dirty.txt").write_text("x", encoding="utf-8")        # allowed in timing mode
    cap = Cap()
    assert _run(repo, "--timing", "--only", "net_a", out=cap) == 0
    text = cap.text + capsys.readouterr().out
    assert re.search(r"net_a\.main_0\.95_1\.05: \d+\.\d\d s", text)
    for banned in ("0.7391825", "7391825", "lambda", "capacity", "hosting"):
        assert banned not in text.lower()
    assert not (repo / "data").exists()
    assert "nothing kept" in text


def test_timing_mode_ignores_existing_markers_and_does_not_touch_them(repo):
    _run(repo)
    before = {p.name: p.read_bytes() for p in _data(repo).iterdir()}
    calls: list[str] = []
    assert _run(repo, "--timing", "--only", "net_a", evaluate=_fake_eval(calls)) == 0
    assert calls == [MAIN.name]
    assert {p.name: p.read_bytes() for p in _data(repo).iterdir()} == before


def test_timing_mode_reports_a_failure_by_class_name(repo):
    cap = Cap()
    assert _run(repo, "--timing", "--only", "br_X1.extra_band", evaluate=_fake_eval(fail_on="extra_band"), out=cap) == 1
    assert "failed (ValueError)" in cap.text and "0.4242" not in cap.text


# ------------------------------------------------------------------------------------------------ atomic and paths
def test_atomic_write_replaces_whole_files_and_leaves_no_temporary_file(tmp_path):
    target = tmp_path / "a" / "x.json"
    rp.atomic_write(target, {"k": 1})
    rp.atomic_write(target, {"k": 2})
    assert json.loads(target.read_text(encoding="utf-8")) == {"k": 2}
    assert [p.name for p in target.parent.iterdir()] == ["x.json"]


def test_an_interrupted_write_keeps_the_previous_file_and_cleans_up(tmp_path):
    target = tmp_path / "x.json"
    rp.atomic_write(target, {"k": 1})
    with pytest.raises(TypeError):
        rp.atomic_write(target, {"k": object()})
    assert json.loads(target.read_text(encoding="utf-8")) == {"k": 1}
    assert [p.name for p in tmp_path.iterdir()] == ["x.json"]


def test_numpy_values_are_written_as_plain_json(tmp_path):
    import numpy as np

    rp.atomic_write(tmp_path / "n.json", {"a": np.float64(0.5), "b": np.bool_(True), "c": np.arange(2)})
    assert json.loads((tmp_path / "n.json").read_text(encoding="utf-8")) == {"a": 0.5, "b": True, "c": [0, 1]}


def test_nothing_written_or_printed_contains_an_absolute_path(repo):
    cap = Cap()
    assert _run(repo, out=cap, evaluate=_fake_eval(fail_on="extra_band")) == 1
    texts = [cap.text] + [p.read_text(encoding="utf-8") for p in _data(repo).iterdir()]
    for t in texts:
        assert str(repo) not in t and repo.as_posix() not in t and not br.absolute_path_in(t)
    assert "data/protocol-v7" in cap.text


def test_shown_is_relative_with_forward_slashes_and_hides_foreign_roots(tmp_path):
    root = tmp_path / "repo"
    (root / "data" / "protocol-v7").mkdir(parents=True)
    assert rp.shown(root / "data" / "protocol-v7", root) == "data/protocol-v7"
    foreign = rp.shown(Path("C" + ":/" + "Us" + "ers/someone/else/place/file.json"), root)
    assert foreign == "file.json" and not br.absolute_path_in(foreign)


def test_new_sources_are_ascii():
    for rel in ("scripts/run_protocol_v7.py", "simulator/gridsense_sim/benchmark_runs.py"):
        (ROOT / rel).read_text(encoding="utf-8").encode("ascii")
