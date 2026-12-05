"""Criteria carry their verification status, and cited runs can refuse unverified ones."""

from __future__ import annotations

import dataclasses
import json
import re
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import run_hosting_capacity_study as study  # noqa: E402
import run_protocol  # noqa: E402
from gridsense_sim.hosting_capacity.duration import (  # noqa: E402
    DURATION_CRITERIA,
    DurationCriterion,
    criterion_from_dict,
    register_criterion,
    unverified,
)
from gridsense_sim.hosting_capacity.qsts_duration import _EPS, _verify, lower_side_at_capacity


def test_every_unverified_criterion_says_what_was_checked() -> None:
    for name, crit in DURATION_CRITERIA.items():
        if crit.to_verify:
            assert crit.verification, f"{name}: to_verify without a verification note"
    spec = json.loads((ROOT / "protocol" / "criteria" / "prodist_m8_127v.json").read_text(encoding="utf-8"))
    assert spec["verification"]
    assert criterion_from_dict(spec).verification == spec["verification"]


def test_unverified_lists_only_flagged_criteria() -> None:
    assert unverified(["en50160_weekly", "prodist_m8_drp_drc", "no_such_criterion"]) == ["en50160_weekly"]
    flagged = dataclasses.replace(DURATION_CRITERIA["prodist_m8_drp_drc"], name="_test_flagged",
                                  to_verify=True, verification="not checked in a test")
    register_criterion(flagged)
    try:
        assert unverified(["_test_flagged", "prodist_m8_drp_drc"]) == ["_test_flagged"]
    finally:
        DURATION_CRITERIA.pop("_test_flagged", None)


def test_runner_refuses_an_unverified_criterion_on_request() -> None:
    base = ["--network", "cigre_lv", "--methods", "qsts", "--qsts-criterion", "en50160_weekly"]
    study.parse_args(base)                                             # default: allowed, flag stored with the result
    with pytest.raises(SystemExit):
        study.parse_args([*base, "--require-verified-criterion"])
    study.parse_args(["--network", "cigre_lv", "--methods", "deterministic", "--require-verified-criterion"])
    study.parse_args(["--network", "cigre_lv", "--methods", "qsts", "--qsts-criterion", "prodist_m8_drp_drc",
                      "--require-verified-criterion"])                 # the PRODIST criterion is cleared


def test_protocol_executor_reports_and_can_refuse(tmp_path, capsys, monkeypatch) -> None:
    protocol = {"id": "t", "output_dir": str(tmp_path / "o"), "runs": [
        {"group": "g", "name": "det", "args": ["--network", "cigre_lv", "--methods", "deterministic"],
         "estimate_min": 1},
        {"group": "g", "name": "drp", "args": ["--network", "cigre_lv", "--methods", "qsts",
                                              "--qsts-criterion", "en50160_weekly"], "estimate_min": 1},
        {"group": "g", "name": "ok", "args": ["--network", "cigre_lv", "--methods", "qsts",
                                             "--qsts-criterion", "prodist_m8_drp_drc"], "estimate_min": 1},
    ]}
    pfile = tmp_path / "p.json"
    pfile.write_text(json.dumps(protocol), encoding="utf-8")
    assert run_protocol.unverified_criteria(protocol["runs"]) == {"drp": "en50160_weekly"}   # PRODIST is cleared
    assert run_protocol.main(["--protocol", str(pfile), "--list"]) == 0
    assert "1 run(s) use a criterion still marked to_verify: en50160_weekly" in capsys.readouterr().out
    monkeypatch.setattr(run_protocol, "git", lambda *a: "" if a[0] == "status" else "abc")
    assert run_protocol.main(["--protocol", str(pfile), "--require-verified-criteria"]) == 3
    assert "to_verify" in capsys.readouterr().err
    assert run_protocol.main(["--protocol", str(pfile), "--require-verified-criteria", "--only", "det",
                              "--dry-run"]) == 0
    assert run_protocol.main(["--protocol", str(pfile), "--require-verified-criteria", "--only", "ok",
                              "--dry-run"]) == 0


def test_frozen_protocols_name_their_unverified_criteria() -> None:
    """Only the EN 50160 contrast is still flagged (the standard was not read): a visible, tested inventory."""
    for name in ("protocol-v1.json", "protocol-v2.json"):
        protocol, _ = run_protocol.load_protocol(ROOT / "protocol" / name)
        used = set(run_protocol.unverified_criteria(protocol["runs"]).values())
        assert used == {"en50160_weekly"}
    for name in ("protocol-v3.json", "protocol-v4.json"):
        protocol, _ = run_protocol.load_protocol(ROOT / "protocol" / name)
        assert run_protocol.unverified_criteria(protocol["runs"]) == {}


# ---------------------------------------------------- PRODIST Module 8 criteria (checklist A3)
CRITERIA_DIR = ROOT / "protocol" / "criteria"
# name -> (base in volts, (adequate lo, adequate hi, critical lo, critical hi) in volts, table in the text)
PRODIST = {
    "prodist_m8_drp_drc": (220.0, (202, 231, 191, 233), "Table 4"),
    "prodist_m8_drp_drc_127v": (127.0, (117, 133, 110, 135), "Table 4"),
    "prodist_m8_drp_drc_380v": (380.0, (350, 399, 331, 403), "Table 5"),
    "prodist_m8_zero_tolerance": (220.0, (202, 231, 202, 231), "Table 4"),
}
ALLOWANCES = {"prodist_m8_drp_drc": (0.03, 0.005), "prodist_m8_drp_drc_127v": (0.03, 0.005),
              "prodist_m8_drp_drc_380v": (0.03, 0.005), "prodist_m8_zero_tolerance": (0.0, 0.0)}


def _prodist(name: str) -> DurationCriterion:
    if name in DURATION_CRITERIA:
        return DURATION_CRITERIA[name]
    suffix = name.rsplit("_", 1)[1]
    spec = json.loads((CRITERIA_DIR / f"prodist_m8_{suffix}.json").read_text(encoding="utf-8"))
    return criterion_from_dict(spec)


@pytest.mark.parametrize("name", sorted(PRODIST))
def test_prodist_criterion_edges_limits_source_and_flag(name: str) -> None:
    crit = _prodist(name)
    base, volts, table = PRODIST[name]
    # band edges, in volts and in per unit of the base
    got = tuple(round(v * base, 6) for v in
                (crit.adequate_lo_pu, crit.adequate_hi_pu, crit.critical_lo_pu, crit.critical_hi_pu))
    assert got == pytest.approx(volts)
    assert crit.adequate_lo_pu == pytest.approx(volts[0] / base)
    assert crit.critical_hi_pu == pytest.approx(volts[3] / base)
    # limits: DRP <= 3 %, DRC <= 0.5 % of 1008 readings -> 30 and 5 (item 28); zero tolerance has none
    assert (crit.reading_minutes, crit.window_days, crit.readings_per_window()) == (10, 7, 1008)
    prec, critical = ALLOWANCES[name]
    for side in ("upper", "lower"):
        assert (getattr(crit, f"{side}_precarious_max"), getattr(crit, f"{side}_critical_max")) == (prec, critical)
    assert (crit.allowed(prec, 1008), crit.allowed(critical, 1008)) == ((30, 5) if prec else (0, 0))
    # source: document, section and date are written down, and the flag is cleared
    assert "REN 956/2021" in crit.reference and "Annex 8.A" in crit.reference and table in crit.reference
    assert re.search(r"\d{4}-\d{2}-\d{2}", crit.verification)
    assert "REN 956/2021" in crit.verification and "Annex 8.A" in crit.verification
    assert not crit.to_verify


def test_prodist_evidence_level_does_not_overclaim_v14() -> None:
    for name in PRODIST:
        text = _prodist(name).verification
        assert "v14" in text and "NOT read" in text and "Internet Archive" in text
        assert "items 26.2/26.5/26.6/28/87" in text and "item 26.x" not in text      # the limits are in item 28


def test_m8_evidence_lists_the_items_rewritten_by_ren_1137_and_matches_the_json_files() -> None:
    """Research section 3.4: Art. 5 rewrites items 171, 172, 173(e), 180, 180-A, 181, 214, 216, 219, ..., 227."""
    from gridsense_sim.hosting_capacity.duration import _M8_EVIDENCE

    items = "items 171, 172, 173(e), 180, 180-A, 181, 214, 216, 219, 220, 220-A, 225, 226 and 227"
    assert items in _M8_EVIDENCE and "171-181" not in _M8_EVIDENCE
    for suffix in ("127v", "380v"):
        spec = json.loads((CRITERIA_DIR / f"prodist_m8_{suffix}.json").read_text(encoding="utf-8"))
        assert spec["verification"].startswith(_M8_EVIDENCE), suffix
        assert "171-181" not in spec["verification"]


def test_zero_tolerance_is_flagged_as_a_project_construct() -> None:
    crit = DURATION_CRITERIA["prodist_m8_zero_tolerance"]
    assert "not a regulatory criterion" in crit.reference and "project construct" in crit.reference
    assert "project construct" in crit.verification


def test_en50160_weekly_stays_flagged_with_its_reason() -> None:
    crit = DURATION_CRITERIA["en50160_weekly"]
    assert crit.to_verify
    assert "EN 50160" in crit.verification and "not open access" in crit.verification


@pytest.mark.parametrize("name", ["prodist_m8_drp_drc", "prodist_m8_drp_drc_127v", "prodist_m8_drp_drc_380v"])
def test_prodist_inequality_convention_matches_the_code(name: str) -> None:
    """Annex 8.A: adequate inclusive at both ends, outer precarious edge inclusive, critical strict."""
    crit = _prodist(name)
    d = 1e-4                                                            # far above the 1e-6 pu tolerance
    # upper side, through the exact verification used at the capacity
    seq = np.array([crit.adequate_hi_pu, crit.adequate_hi_pu + d, crit.critical_hi_pu, crit.critical_hi_pu + d, 1.0])
    ev = SimpleNamespace(ts=SimpleNamespace(pv_mult=np.ones(len(seq))), base_vm={}, scope=[0],
                         solve=lambda t, lam: (True, np.array([seq[t]]), None, None))
    out = _verify(ev, np.arange(len(seq)), 1.0, crit)
    assert out["any_bus_upper_drp"] == pytest.approx(2 / 5)             # above 231 V and exactly 233 V
    assert out["any_bus_upper_drc"] == pytest.approx(1 / 5)             # strictly above 233 V
    # lower side
    low = np.array([[crit.adequate_lo_pu], [crit.adequate_lo_pu - d], [crit.critical_lo_pu],
                    [crit.critical_lo_pu - d]])
    res = lower_side_at_capacity(low, crit)
    assert res["worst_bus_lower_drp"] == pytest.approx(2 / 4)           # below 202 V and exactly 191 V
    assert res["worst_bus_lower_drc"] == pytest.approx(1 / 4)           # strictly below 191 V
    assert _EPS <= 1e-6                                                 # numerical tolerance only (0.0002 V at 220 V)


def test_prodist_limits_are_inclusive_at_30_and_5_of_1008() -> None:
    crit = DURATION_CRITERIA["prodist_m8_drp_drc"]
    assert 30 / 1008 <= 0.03 < 31 / 1008 and 5 / 1008 <= 0.005 < 6 / 1008
    assert crit.allowed(0.03, 1008) == 30 and crit.allowed(0.005, 1008) == 5
