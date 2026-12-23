"""Item A4b: solver cross-check against OpenDSS on feeders built from the synthetic BDGD export."""

from __future__ import annotations

import copy
import json
import math
import sys
from pathlib import Path

import pytest

import _bdgd_fixtures as fx
from _bdgd_report_compare import assert_runs_agree
from gridsense_sim.bdgd import BdgdSchema, BuildOptions, build_lv_network, read_tables
from gridsense_sim.networks import NETWORKS

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

import validate_bdgd_against_opendss as script  # noqa: E402

OPT = BuildOptions(mv_kv=13.8, lv_kv=0.38, load_factor=0.5, vk_percent=4.5)
COMMON = ["--bdgd-mv-kv", "13.8", "--bdgd-load-factor", "0.5", "--bdgd-vk-percent", "4.5"]


@pytest.fixture()
def src(tmp_path) -> Path:
    return fx.write(tmp_path / "bdgd")


@pytest.fixture()
def opendss():
    return pytest.importorskip("opendssdirect")


def _argv(src: Path, *extra: str, tid: str = "T2") -> list[str]:
    return ["--bdgd-source", str(src), "--bdgd-transformer", tid, *COMMON, *extra]


def _feeder(src: Path, tid: str = "T2"):
    net, built = build_lv_network(read_tables(src, BdgdSchema()), tid, OPT, BdgdSchema())
    return net, built


def test_report_has_both_metrics_and_the_limitation(src, tmp_path, opendss, capsys) -> None:
    out = tmp_path / "report.json"
    assert script.main(_argv(src, "--nominal-pair", "220/380", "--out", str(out))) == 0
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["schema"] == script.SCHEMA and "NOT the unbalanced real feeder" in report["limitation"]
    (feeder,) = report["feeders"]
    assert feeder["feeder"].startswith("bdgd_") and feeder["status"] == "ok"
    assert {"n_buses", "n_lines", "n_trafos", "n_loads", "max_abs_dv_pu", "bus_of_max_dv", "state_of_max_dv",
            "states", "hosting_capacity", "batched_vs_opendss"} <= set(feeder)
    assert math.isfinite(feeder["max_abs_dv_pu"]) and 0.0 <= feeder["max_abs_dv_pu"] < 1e-3
    assert set(feeder["states"]) == {"no_pv", "at_capacity", "above_capacity"}
    hc = feeder["hosting_capacity"]
    assert hc["status_pandapower"] == hc["status_opendss"] == "ok"
    assert math.isfinite(hc["percent_difference"]) and hc["percent_difference"] < 5.0
    assert hc["criterion"]["framework"] == "prodist_m8_bt@220/380"
    assert math.isfinite(feeder["batched_vs_opendss"]["max_abs_dv_pu"])
    assert report["settings"]["nominal_pair"] == "220/380" and report["settings"]["tolerance_pu"] is None
    text = capsys.readouterr().out
    assert "NOT the unbalanced real feeder" in text and "does not validate the BDGD data" in text
    assert "nominal pair 220/380" in text and "tolerance" not in text.split("Feeder", 1)[1]
    assert feeder["feeder"] not in NETWORKS                      # the temporary registration is undone


def test_json_body_is_deterministic_and_provenance_is_the_only_difference(src, tmp_path, opendss) -> None:
    """The body (everything but ``provenance``) is identical and has no timestamp or commit; the provenance
    block is complete, its hash is that of the body, and only ``generated_utc`` may differ between two runs."""
    a, b = tmp_path / "a.json", tmp_path / "b.json"
    assert script.main(_argv(src, "--out", str(a))) == 0 and script.main(_argv(src, "--out", str(b))) == 0
    assert_runs_agree(json.loads(a.read_text(encoding="utf-8")), json.loads(b.read_text(encoding="utf-8")))


def test_report_holds_only_counts_and_metrics_no_bdgd_identifiers(src, tmp_path, opendss) -> None:
    out = tmp_path / "report.json"
    assert script.main(_argv(src, "--out", str(out))) == 0
    text = out.read_text(encoding="utf-8")
    for bdgd_id in ("T1", "T2", "U8", "S7", "K0", "K1"):          # transformer, consumer, segment and node ids
        assert f'"{bdgd_id}"' not in text and f"bdgd_{bdgd_id}" not in text


def test_tolerance_pu_adds_a_line_and_never_changes_the_exit_code(src, tmp_path, opendss, capsys) -> None:
    assert script.main(_argv(src, "--tolerance-pu", "1")) == 0
    assert "tolerance 1 pu: within" in capsys.readouterr().out
    out = tmp_path / "tight.json"
    assert script.main(_argv(src, "--tolerance-pu", "1e-12", "--out", str(out))) == 0
    text = capsys.readouterr().out
    assert "tolerance 1e-12 pu: outside" in text and "1 feeder(s) outside" in text
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["feeders"][0]["within_tolerance"] is False and report["summary"]["n_outside_tolerance"] == 1
    # no default tolerance: without the option there is neither a line nor a flag
    assert script.parse_args(_argv(src)).tolerance_pu is None


@pytest.mark.parametrize("tolerance", ["0", "-1"])
def test_non_positive_tolerance_is_invalid_input(src, tolerance, capsys) -> None:
    assert script.main(_argv(src, "--tolerance-pu", tolerance)) == 2
    assert "--tolerance-pu" in capsys.readouterr().err


def test_invalid_input_exits_with_2(src, tmp_path, capsys) -> None:
    assert script.main(["--bdgd-mv-kv", "13.8"]) == 2                                   # no source
    assert "--bdgd-source is required" in capsys.readouterr().err
    assert script.main(["--bdgd-source", str(tmp_path / "missing"), *COMMON]) == 2      # source does not exist
    assert "does not exist" in capsys.readouterr().err
    assert script.main(_argv(src, tid="NOPE")) == 2                                      # unknown transformer
    assert "unknown BDGD transformer" in capsys.readouterr().err
    assert script.main(["--bdgd-source", str(src), "--bdgd-transformer", "T2"]) == 2    # no primary voltage
    assert "--bdgd-mv-kv is required" in capsys.readouterr().err
    assert script.main(_argv(src, tid="T3")) == 2                                        # 0.22 kV feeder, lv-kv 0.38
    assert "lv_kv" in capsys.readouterr().err
    with pytest.raises(SystemExit) as bad_option:                                        # argparse rejects it
        script.main(_argv(src, "--nominal-pair", "999/999"))
    assert bad_option.value.code == 2


def test_invalid_input_is_exit_2_even_without_opendss(src, tmp_path, monkeypatch, capsys) -> None:
    import gridsense_sim.validation.opendss as dss_module

    monkeypatch.setattr(dss_module, "dss", None)
    assert not script.opendss_available()
    assert script.main(_argv(src, tid="T3")) == 2                    # 0.22 kV feeder with lv-kv 0.38
    assert "lv_kv" in capsys.readouterr().err
    assert script.main(_argv(src, tid="NOPE")) == 2
    assert script.main(["--bdgd-source", str(tmp_path / "missing"), *COMMON]) == 2
    capsys.readouterr()
    with pytest.raises(SystemExit) as valid:                         # valid input: the clear install hint
        script.main(_argv(src))
    assert valid.value.code == script.INSTALL_HINT


def test_unbounded_opendss_search_gives_no_percent_difference(src, opendss, monkeypatch) -> None:
    net, built = _feeder(src)
    real = script.hosting_capacity_with_opendss

    def unbounded(*args, **kwargs):
        return {**real(*args, **kwargs), "bounded": False}           # lambda_max still present, as OpenDSS returns it

    with script.registered_feeder(net, built, "synthetic") as name:
        bounded_row = script.compare_feeder(net, name)
        monkeypatch.setattr(script, "hosting_capacity_with_opendss", unbounded)
        row = script.compare_feeder(net, name)
    assert bounded_row["hosting_capacity"]["bounded_pandapower"] is True
    assert bounded_row["hosting_capacity"]["percent_difference"] is not None
    hc = row["hosting_capacity"]
    assert hc["bounded_pandapower"] is True and hc["bounded_opendss"] is False
    assert hc["percent_difference"] is None and hc["same_binding_family"] is None
    text = script.render(script.build_report([row], {"framework": None, "nominal_pair": None, "load_scale": 0.25,
                                                      "search_tolerance": 0.01, "states": ["no_pv"],
                                                      "opendssdirect": "x", "pandapower": "y"}, None))
    assert "OpenDSS ok (bounded False)" in text and "pandapower ok (bounded True)" in text


def test_nominal_pair_with_another_framework_is_invalid_input(src, capsys) -> None:
    assert script.main(_argv(src, "--framework", "en50160_envelope", "--nominal-pair", "220/380")) == 2
    assert "prodist_m8_bt" in capsys.readouterr().err


def test_a_perturbed_opendss_network_is_reported_as_a_difference(src, opendss) -> None:
    net, built = _feeder(src)
    with script.registered_feeder(net, built, "synthetic") as name:
        same = script.compare_feeder(net, name)
        heavier = copy.deepcopy(net)
        heavier.load["p_mw"] *= 1.5
        heavier.load["q_mvar"] *= 1.5
        perturbed = script.compare_feeder(net, name, opendss_net=heavier)
    assert same["max_abs_dv_pu"] < 1e-3                                  # the two engines agree on the same network
    assert perturbed["max_abs_dv_pu"] > 1e-3 and perturbed["max_abs_dv_pu"] > 20 * same["max_abs_dv_pu"]
    assert perturbed["hosting_capacity"]["percent_difference"] > 1.0 > same["hosting_capacity"]["percent_difference"]
    assert perturbed["batched_vs_opendss"]["max_abs_dv_pu"] > 3 * same["batched_vs_opendss"]["max_abs_dv_pu"]
    bus_dv = script.voltage_difference(net, heavier)
    base_dv = script.voltage_difference(net)["max_abs_dv_pu"]
    assert base_dv < 1e-3 and bus_dv["max_abs_dv_pu"] > 5 * base_dv       # a 50 % heavier load at the no-PV state
    assert bus_dv["bus_of_max_dv"] in {int(b) for b in net.bus.index}


def test_hosting_capacity_percent_is_relative_to_pandapower(src, opendss) -> None:
    net, built = _feeder(src)
    with script.registered_feeder(net, built, "synthetic") as name:
        row = script.compare_feeder(net, name)
        from gridsense_sim.hosting_capacity import find_hosting_capacity_deterministic
        from gridsense_sim.validation import hosting_capacity_with_opendss
        lam_pp = find_hosting_capacity_deterministic(net, name).lambda_max
        lam_dss = hosting_capacity_with_opendss(net, name)["lambda_max"]
    expected = 100.0 * abs(lam_dss - lam_pp) / lam_pp
    assert row["hosting_capacity"]["percent_difference"] == pytest.approx(expected)


def test_opendss_hosting_capacity_follows_the_nominal_pair(opendss) -> None:
    from gridsense_sim.networks import make_network
    from gridsense_sim.validation import hosting_capacity_with_opendss

    legacy = hosting_capacity_with_opendss(make_network("kerber_landnetz"), "kerber_landnetz",
                                           framework="prodist_m8_bt")
    paired = hosting_capacity_with_opendss(make_network("kerber_landnetz"), "kerber_landnetz",
                                           framework="prodist_m8_bt", nominal_pair=(220, 380))
    assert legacy["framework"] == "prodist_m8_bt" and paired["framework"] == "prodist_m8_bt@220/380"


def test_study_runner_and_script_share_the_bdgd_options(src) -> None:
    import run_hosting_capacity_study as study

    argv = ["--bdgd-source", str(src), "--bdgd-transformer", "T1", "--bdgd-transformer", "T2", "--bdgd-mv-kv", "13.8",
            "--bdgd-lv-kv", "0.22", "--bdgd-load-factor", "0.4", "--bdgd-vk-percent", "5", "--bdgd-source-label", "x",
            "--bdgd-keep-ids"]
    a, b = study.parse_args(argv), script.parse_args(argv)
    names = [n for n in vars(b) if n.startswith("bdgd_")]
    assert len(names) == 8 and all(getattr(a, n) == getattr(b, n) for n in names)
    assert a.bdgd_transformer == ["T1", "T2"] and a.bdgd_keep_ids and a.bdgd_lv_kv == 0.22
