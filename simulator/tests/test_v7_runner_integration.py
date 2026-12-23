"""The lanes of the v7 runner together: real ``extra_arms``, real ``arm_config``, the runs builder and the runner.

Synthetic decisions and tiny synthetic networks only; no panel network is built and no hosting-capacity study runs on one.
The weekly (duration) arm is executed with a recording evaluator because a seven-day study of even a tiny network takes
minutes; the evaluator is injected, which is exactly the seam the runner offers.
"""

from __future__ import annotations

import dataclasses
import json
import re
import subprocess
import sys
from pathlib import Path

import pandapower as pp
import pytest

from gridsense_sim import benchmark_panel as bp
from gridsense_sim import benchmark_runs as br
from gridsense_sim.benchmark_arms import arm_config, main_criterion_name
from gridsense_sim.benchmark_evaluator import EVALUATOR_VERSION, MAIN, evaluate_network
from gridsense_sim.hosting_capacity.duration import get_criterion
from gridsense_sim.hosting_capacity.timeseries import TimeSeries, build_synthetic_series
from gridsense_sim.pathutil import absolute_path_in

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import run_protocol_v7 as rp  # noqa: E402

EV_SHA = "e" * 64
ARM = bp.EXTRA_ARM_NAME
PROTOCOL_REL = "docs/drafts/protocol-v7-draft.json"
PANEL = {"panel_id": "panel-synthetic", "decision_date": "2026-12-22"}


def _tiny(n: int = 3, name: str = "x") -> pp.pandapowerNet:
    net = pp.create_empty_network(name=name)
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


def _brazil(origin: str = "selection", cod: str = "SYN0001", slot: str = "BR-sel-1") -> dict:
    return {"slot": slot, "origin": origin, "id": cod, "label": "synthetic", "lv_kv": 0.38, "state": "fixed"}


def _europe(slot: str = "EU-a", key: str = "net_a") -> dict:
    cc = {"status": "PASS", "max_abs_dv_pu": 1e-5}
    return {"slot": slot, "used": "primary", "used_key": key, "used_source_id": "s", "slot_filled": True, "reason": "r",
            "primary": {"cross_check": cc}, "fallback": None, "series": None}


def _doc(brazil=None, europe=None) -> dict:
    return br.assemble_draft(PANEL, "a" * 64, "seed-x", EV_SHA, europe if europe is not None else [_europe()],
                             brazil if brazil is not None else [_brazil()])


# ------------------------------------------------------------------------------------------------ the runs
@pytest.mark.parametrize("origin", ["selection", "protocol-v6"])
def test_a_brazilian_decision_yields_the_main_run_and_the_prodist_arm_run(origin):
    runs = br.runs_for_decision(_brazil(origin), PANEL, seed="s", evaluator_sha256=EV_SHA)
    assert [r["criterion"]["name"] for r in runs] == [main_criterion_name(), ARM]
    assert len({r["run_id"] for r in runs}) == 2
    main, arm = runs
    assert main["arm"]["role"] == "main" and arm["arm"]["role"] == "extra"
    assert (main["criterion"]["v_min_pu"], main["criterion"]["v_max_pu"]) == (0.95, 1.05)
    assert main["criterion"]["kind"] == "deterministic" and main["criterion"]["series"] is None
    assert arm["arm"]["label"] == "prodist_m8_drp_drc" and arm["arm"]["rationale"]
    assert arm["network_key"] == main["network_key"] == "br_SYN0001"


def test_the_prodist_run_is_a_weekly_duration_run_that_states_its_series_requirement():
    arm = br.runs_for_decision(_brazil(), PANEL)[1]["criterion"]
    assert arm["kind"] == "weekly" and arm["duration_criterion"] == "prodist_m8_drp_drc"
    assert arm["series"] == {"days": 7, "resolution_minutes": 10}          # window of 1008 readings, from the criterion
    assert not any(isinstance(v, (list, dict)) and k != "series" for k, v in arm.items())      # a declaration, no data
    assert tuple(arm) == br.WEEKLY_CRITERION_FIELDS                    # no band, load scale or loading limit: not executed


def test_the_prodist_rationale_states_the_band_the_evaluator_executes():
    crit = get_criterion("prodist_m8_drp_drc")
    rationale = br.runs_for_decision(_brazil(), PANEL)[1]["arm"]["rationale"]
    assert f"{crit.adequate_lo_pu:.4f}" in rationale and f"{crit.adequate_hi_pu:.4f}" in rationale
    assert repr(crit.adequate_lo_pu) in rationale and "not applied in the weekly run" in rationale
    assert br.runs_for_decision(_brazil(), PANEL)[0]["arm"]["rationale"] is None


def test_the_run_criterion_is_exactly_what_arm_config_gives_the_evaluator():
    arm = bp.extra_arms({"origin": "selection"})[0]
    block = br.runs_for_decision(_brazil(), PANEL)[1]["criterion"]
    series = build_synthetic_series(7 * 144, 144)
    rebuilt = br.criterion_from_dict(block, series)
    expected = arm_config(arm, series=series, kind="weekly")
    assert dataclasses.replace(rebuilt, series=None) == dataclasses.replace(expected, series=None)
    assert rebuilt.series is series


def test_a_european_decision_yields_only_the_main_run():
    runs = br.runs_for_decision(_europe(), PANEL, seed="s", evaluator_sha256=EV_SHA)
    assert [r["criterion"]["name"] for r in runs] == [MAIN.name]
    assert bp.extra_arms({"origin": "europe", "network_key": "net_a"}) == []
    assert bp.extra_arms({"slot": "EU-a", "used_key": "net_a"}) == []


def test_the_draft_with_both_origins_validates_and_has_no_duplicate_run_id():
    doc = _doc(brazil=[_brazil("protocol-v6", "GUA0001", "BR-v6-1"), _brazil()])
    br.validate_draft(doc)
    ids = [r["run_id"] for r in doc["runs"]]
    assert len(ids) == len(set(ids)) == 5                              # 1 European + 2 x (main + arm)
    assert [r["arm"]["role"] for r in doc["runs"]].count("extra") == 2
    assert json.loads(br.dumps_draft(doc)) == doc                       # serialises and parses back unchanged


def test_the_arm_keys_do_not_leak_into_the_json_other_than_through_the_criterion():
    arm = br.runs_for_decision(_brazil(), PANEL)[1]
    assert set(arm["arm"]) == {"role", "label", "rationale"}            # 'kind' and 'sources' are not copied as modes


# ------------------------------------------------------------------------------------------------ the runner
def _git(repo: Path, *args: str) -> str:
    out = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args], cwd=repo,
                         capture_output=True, text=True, check=True)
    return out.stdout.strip()


@pytest.fixture
def repo(tmp_path):
    (tmp_path / "docs" / "drafts").mkdir(parents=True)
    br.write_draft(tmp_path / PROTOCOL_REL, _doc())                   # real extra_arms, nothing monkeypatched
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


class Recorder:
    """Real evaluator for the deterministic criterion, a recording stand-in for the (slow) weekly one."""

    def __init__(self):
        self.configs = []
        self.series_declarations = []

    def series_factory(self, declaration, network_key):
        self.series_declarations.append(dict(declaration))
        return build_synthetic_series(int(declaration["days"]) * 144, 144)

    def evaluate(self, net, config):
        self.configs.append(config)
        if config.kind == "weekly":
            assert isinstance(config.series, TimeSeries) and config.series.n_steps == 1008
            return {"status": "ok", "lambda_max": 0.31415, "criterion": config.name}
        return evaluate_network(net, config)


def _run(repo: Path, *argv: str, rec: Recorder | None = None, out=None) -> int:
    rec = rec or Recorder()
    return rp.main(list(argv), root=repo, resolver=lambda key: _tiny(), evaluate=rec.evaluate,
                   series_factory=rec.series_factory, out=out or Cap())


def test_both_runs_of_a_brazilian_decision_execute_and_are_resumed(repo):
    rec = Recorder()
    assert _run(repo, rec=rec) == 0
    data = repo / "data" / "protocol-v7"
    expected = [f"{key}.{crit}.{kind}.json" for key, crit in (("br_SYN0001", MAIN.name), ("br_SYN0001", ARM), ("net_a", MAIN.name))
                for kind in ("result", "marker")]
    assert sorted(p.name for p in data.iterdir()) == sorted(expected)
    kinds = {c.name: c.kind for c in rec.configs}
    assert kinds == {MAIN.name: "deterministic", ARM: "weekly"}
    assert rec.series_declarations == [{"days": 7, "resolution_minutes": 10}]
    weekly = next(c for c in rec.configs if c.name == ARM)
    assert weekly.duration_criterion == "prodist_m8_drp_drc"
    marker = json.loads((data / f"br_SYN0001.{ARM}.marker.json").read_text(encoding="utf-8"))
    assert marker["status"] == "ok" and marker["dirty"] is False and marker["protocol"] == PROTOCOL_REL
    assert marker["commit"] == _git(repo, "rev-parse", "HEAD") and len(marker["protocol_sha256"]) == 64

    again = Cap()
    rec2 = Recorder()
    assert _run(repo, rec=rec2, out=again) == 0
    assert again.text.count("skipped (done)") == 3 and rec2.configs == []

    listing = Cap()
    assert _run(repo, "--list", out=listing) == 0
    assert len(re.findall(r"\bdone\b", listing.text)) == 3 and "todo" not in listing.text


def test_a_dirty_tree_is_refused_for_a_run_but_not_for_list_and_timing(repo):
    (repo / "scratch.txt").write_text("x", encoding="utf-8")
    assert _run(repo) == 2
    assert not (repo / "data").exists()
    assert _run(repo, "--list") == 0 and _run(repo, "--timing", "--only", "br_SYN0001") == 0


def test_timing_prints_durations_and_no_capacity_value_or_word(repo):
    cap = Cap()
    assert _run(repo, "--timing", out=cap) == 0
    assert len(re.findall(r"\d+\.\d\d s", cap.text)) >= 3
    low = cap.text.lower()
    for banned in ("0.31415", "capacity", "lambda", "hosting"):
        assert banned not in low
    assert not (repo / "data").exists()


def test_the_runner_marker_and_result_hold_no_absolute_path(repo):
    assert _run(repo) == 0
    for p in (repo / "data" / "protocol-v7").iterdir():
        assert str(repo) not in p.read_text(encoding="utf-8")


# ------------------------------------------------------------------------------------------------ origin blindness
def test_the_evaluator_output_does_not_depend_on_origin_or_network_key(repo):
    assert _run(repo) == 0
    data = repo / "data" / "protocol-v7"
    a = json.loads((data / f"br_SYN0001.{MAIN.name}.result.json").read_text(encoding="utf-8"))
    b = json.loads((data / f"net_a.{MAIN.name}.result.json").read_text(encoding="utf-8"))
    assert a["network_key"] != b["network_key"] and a["evaluation"] == b["evaluation"]
    one = evaluate_network(_tiny(name="bdgd_SYN0001"), MAIN)
    two = evaluate_network(_tiny(name="kerber_x"), MAIN)
    assert one == two == a["evaluation"]
    assert a["evaluator_version"] == EVALUATOR_VERSION


# ------------------------------------------------------------------------------------------------ --series-dir
def _write_series(path: Path, *, days: int = 7, steps_per_day: int = 144) -> Path:
    """A tiny valid series file in the format of datasets.save_series (manifest and hashes built as the loader checks)."""
    import numpy as np
    import pandas as pd
    import pyarrow as pa
    import pyarrow.parquet as pq

    from gridsense_sim.datasets import series as ds

    n = days * steps_per_day
    load = np.full(n, 0.5)
    pv = np.clip(np.sin(np.linspace(0, days * 2 * np.pi, n)), 0.0, 1.0)
    manifest = {"steps_per_day": steps_per_day, "load": {"dataset": "synthetic"}, "pv": {"dataset": "synthetic"},
                "arrays_sha256": ds._digest_arrays(load, pv)}
    manifest["manifest_sha256"] = ds._canonical_sha(manifest)
    idx = pd.date_range("2026-01-05", periods=n, freq=f"{1440 // steps_per_day}min")
    table = pa.table({"local_time": pa.array(idx.strftime("%Y-%m-%dT%H:%M:%S")), "load_mult": pa.array(load),
                      "pv_mult": pa.array(pv)})
    path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(table.replace_schema_metadata({ds.PARQUET_META_KEY: json.dumps(manifest, sort_keys=True).encode()}), path)
    return path


def _cli(repo: Path, *argv: str, rec: Recorder | None = None, out=None) -> int:
    """The CLI path: the series provider comes from --series-dir, not from the injected parameter."""
    rec = rec or Recorder()
    return rp.main(list(argv), root=repo, resolver=lambda key: _tiny(), evaluate=rec.evaluate, out=out or Cap())


def test_series_dir_feeds_the_weekly_run_from_a_file_named_after_the_network(repo):
    _write_series(repo / "data" / "inputs" / "br_SYN0001.parquet")
    rec, cap = Recorder(), Cap()
    assert _cli(repo, "--series-dir", str(repo / "data" / "inputs"), rec=rec, out=cap) == 0
    weekly = next(c for c in rec.configs if c.kind == "weekly")
    assert weekly.series.n_steps == 1008 and weekly.series.steps_per_day == 144
    assert len(rec.configs) == 3                              # the deterministic runs read no series at all
    assert not any(absolute_path_in(line) for line in cap.lines)
    marker = json.loads((repo / "data" / "protocol-v7" / f"br_SYN0001.{ARM}.marker.json").read_text(encoding="utf-8"))
    assert marker["status"] == "ok" and str(repo) not in json.dumps(marker)


def test_a_missing_series_fails_only_that_run_with_a_relative_message(repo):
    (repo / "data" / "inputs").mkdir(parents=True)
    cap = Cap()
    assert _cli(repo, "--series-dir", str(repo / "data" / "inputs"), out=cap) == 1
    line = next(ln for ln in cap.lines if ln.startswith("[") and "failed" in ln)
    assert f"br_SYN0001.{ARM}" in line and "failed (NetworkUnavailable): no series for br_SYN0001 in data/inputs" in line
    assert str(repo) not in cap.text and not any(absolute_path_in(ln) for ln in cap.lines)
    data = repo / "data" / "protocol-v7"
    marker = json.loads((data / f"br_SYN0001.{ARM}.marker.json").read_text(encoding="utf-8"))
    assert marker["status"] == "failed" and marker["exception"] == "NetworkUnavailable"
    assert "no series" not in json.dumps(marker)              # the marker keeps the class name only
    assert len(list(data.glob("*.result.json"))) == 2         # the two deterministic runs went on


@pytest.mark.parametrize("days, steps", [(6, 144), (8, 144), (7, 24)])
def test_a_series_that_does_not_match_the_declaration_fails_the_run(repo, days, steps):
    _write_series(repo / "data" / "inputs" / "br_SYN0001.parquet", days=days, steps_per_day=steps)
    cap = Cap()
    assert _cli(repo, "--series-dir", str(repo / "data" / "inputs"), out=cap) == 1
    assert "but the run declares 7 days at 10 min" in cap.text and str(repo) not in cap.text


def test_an_unreadable_series_file_is_a_scrubbed_failure(repo):
    (repo / "data" / "inputs").mkdir(parents=True)
    (repo / "data" / "inputs" / "br_SYN0001.parquet").write_bytes(b"not parquet")
    cap = Cap()
    assert _cli(repo, "--series-dir", str(repo / "data" / "inputs"), out=cap) == 1
    assert "cannot be read" in cap.text and str(repo) not in cap.text and not any(absolute_path_in(x) for x in cap.lines)


def test_series_dir_must_be_a_folder(repo):
    assert _cli(repo, "--series-dir", str(repo / "nowhere")) == 2


def test_without_a_series_option_the_weekly_run_fails_and_says_what_it_needs(repo):
    cap = Cap()
    assert _cli(repo, out=cap) == 1
    assert "series of 7 days at 10 min" in cap.text


def test_an_unserialisable_result_fails_only_that_run(repo):
    class Bad(Recorder):
        def evaluate(self, net, config):
            out = super().evaluate(net, config)
            if config.name == MAIN.name and len(self.configs) == 1:
                out["oops"] = object()
            return out

    _write_series(repo / "data" / "inputs" / "br_SYN0001.parquet")
    cap = Cap()
    assert _cli(repo, "--series-dir", str(repo / "data" / "inputs"), rec=Bad(), out=cap) == 1
    data = repo / "data" / "protocol-v7"
    markers = {p.name: json.loads(p.read_text(encoding="utf-8")) for p in data.glob("*.marker.json")}
    assert sorted(m["status"] for m in markers.values()) == ["failed", "ok", "ok"]
    bad = next(m for m in markers.values() if m["status"] == "failed")
    assert bad["exception"] == "TypeError" and not (data / f"{bad['run_id']}.result.json").exists()
    assert len(list(data.glob("*.result.json"))) == 2 and "TypeError" in cap.text
    assert not list(data.glob("*.tmp"))


def test_list_and_timing_print_no_capacity_with_a_series_dir(repo):
    _write_series(repo / "data" / "inputs" / "br_SYN0001.parquet")
    for mode in ("--list", "--timing"):
        cap = Cap()
        assert _cli(repo, mode, "--series-dir", str(repo / "data" / "inputs"), out=cap) == 0
        low = cap.text.lower()
        assert "0.31415" not in low and "capacity" not in low and "lambda" not in low and str(repo) not in cap.text
