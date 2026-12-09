"""--nominal-pair in the stochastic and QSTS estimators (A8c): the Module 8 band of the pair, no other change.

Band facts used below (cigre_lv, prodist_m8_bt, upper edge 1.05 pu in every pair): the pair moves the lower edge
only (default 0.92, 127/220 202/220 = 0.9182, 220/380 350/380 = 0.9211), so it shows through the baseline gate and
the lower-side report, never through the capacity of a run whose baseline is feasible under every edge.
"""

from __future__ import annotations

import json
import sys
from dataclasses import asdict, replace
from pathlib import Path

import numpy as np
import pandapower.networks as pn
import pyarrow.parquet as pq
import pytest

from gridsense_sim.hosting_capacity import (
    BaselineInfeasibleError,
    estimate_hosting_capacity_stochastic as stochastic,
    find_hosting_capacity_qsts as qsts,
)
from gridsense_sim.hosting_capacity import duration as duration_mod
from gridsense_sim.hosting_capacity import qsts as qsts_mod
from gridsense_sim.hosting_capacity import stochastic as stochastic_mod
from gridsense_sim.hosting_capacity.duration import DURATION_CRITERIA, for_nominal_pair
from gridsense_sim.hosting_capacity.limits import PRODIST_M8_BT_BY_NOMINAL
from gridsense_sim.hosting_capacity.qsts_duration import find_hosting_capacity_duration
from gridsense_sim.hosting_capacity.timeseries import TimeSeries

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import analyze_protocol  # noqa: E402
import run_hosting_capacity_study as study  # noqa: E402
from gridsense_sim.analysis.results import _record  # noqa: E402

PAIRS = [(127, 220), (220, 380)]
BT = "prodist_m8_bt"
STO = {"framework": BT, "n_scenarios": 4, "seed": 3, "tolerance": 0.05}
QS = {"framework": BT, "total_steps": 24, "steps_per_day": 24, "tolerance": 0.1}
# the criterion without a precarious band, over one hourly day (as in test_hc_duration)
ZT_DAY = replace(DURATION_CRITERIA["prodist_m8_zero_tolerance"], name="zt_daily", window_days=1, reading_minutes=60)


def _band(pair: tuple[int, int]) -> tuple[float, float]:
    b = PRODIST_M8_BT_BY_NOMINAL[pair]
    return b.v_min_pu, b.v_max_pu


def _day_series(peak: float) -> TimeSeries:
    h = np.arange(24)
    pv = np.clip(np.sin(np.pi * (h - 6) / 12), 0, None)
    pv[(h < 6) | (h > 18)] = 0
    return TimeSeries(load_mult=0.3 + (peak - 0.3) * np.exp(-((h - 19.5) ** 2) / 4), pv_mult=pv, steps_per_day=24)


@pytest.fixture(scope="module")
def cigre():
    return pn.create_cigre_network_lv()


# ----------------------------------------------------------- default path: nothing changes
# Numbers produced by the code before the option existed (commit 90c294a), same network and arguments.
OLD_STOCHASTIC_LAMBDAS = [0.25, 0.75, 0.59375, 0.8125]
OLD_STOCHASTIC_CONDITIONS = {"network_name": "cigre_lv", "framework": BT, "criterion_kind": "instantaneous",
                             "v_min_pu": 0.92, "v_max_pu": 1.05, "load_scale": 0.25, "n_voltage_buses": 40,
                             "pv_power_factor": 1.0}


def test_stochastic_default_path_is_bit_identical_to_the_code_before_the_option(cigre) -> None:
    omitted = stochastic(cigre, "cigre_lv", load_scale=0.25, **STO)
    explicit = stochastic(cigre, "cigre_lv", load_scale=0.25, nominal_pair=None, **STO)
    assert [float(x) for x in omitted.lambdas] == OLD_STOCHASTIC_LAMBDAS
    assert [float(x) for x in explicit.lambdas] == OLD_STOCHASTIC_LAMBDAS
    assert asdict(omitted.conditions) == asdict(explicit.conditions) == OLD_STOCHASTIC_CONDITIONS


def test_qsts_default_path_is_bit_identical_to_the_code_before_the_option(cigre) -> None:
    for kw in ({}, {"nominal_pair": None}):
        r = qsts(cigre, "cigre_lv", peak_load_mult=0.91, **QS, **kw)
        assert (r.lambda_max, r.first_violating_step, r.power_flows) == (1.9375, 12, 49)
        assert asdict(r.conditions) == {**OLD_STOCHASTIC_CONDITIONS, "load_scale": None}


def test_duration_default_path_is_bit_identical_to_the_code_before_the_option(cigre) -> None:
    for kw in ({}, {"nominal_pair": None}):
        r = find_hosting_capacity_duration(cigre, "cigre_lv", _day_series(0.95), ZT_DAY, tolerance=0.01, **kw)
        assert (r.lambda_max, r.power_flows, r.baseline_lower_compliant) == (1.2265625, 75, True)
        assert r.criterion == ZT_DAY.to_dict()                       # the criterion as given, name included
        assert asdict(r.conditions)["framework"] == "zt_daily"
        assert asdict(r.conditions)["v_min_pu"] == ZT_DAY.adequate_lo_pu


# ----------------------------------------------------------- the band reaches the estimator
def _spy(monkeypatch, module):
    calls: list[tuple] = []
    real = module.limits_for

    def spy(*args, **kw):
        calls.append((args, kw))
        return real(*args, **kw)

    monkeypatch.setattr(module, "limits_for", spy)
    return calls


@pytest.mark.parametrize("pair", PAIRS)
def test_stochastic_reads_the_band_of_the_pair(cigre, monkeypatch, pair) -> None:
    calls = _spy(monkeypatch, stochastic_mod)
    est = stochastic(cigre, "cigre_lv", load_scale=0.25, nominal_pair=pair, **STO)
    assert calls == [(("cigre_lv", BT, pair), {})]                    # the deterministic lookup, with the pair
    assert (est.conditions.v_min_pu, est.conditions.v_max_pu) == _band(pair)
    assert est.conditions.framework == f"{BT}@{pair[0]}/{pair[1]}"


@pytest.mark.parametrize("pair", PAIRS)
def test_qsts_reads_the_band_of_the_pair(cigre, monkeypatch, pair) -> None:
    calls = _spy(monkeypatch, qsts_mod)
    r = qsts(cigre, "cigre_lv", peak_load_mult=0.5, nominal_pair=pair, **QS)
    assert calls == [(("cigre_lv", BT, pair), {})]
    assert (r.conditions.v_min_pu, r.conditions.v_max_pu) == _band(pair)
    assert r.conditions.framework == f"{BT}@{pair[0]}/{pair[1]}"


@pytest.mark.parametrize("pair", PAIRS)
def test_duration_qsts_reads_the_band_of_the_pair_into_the_criterion(cigre, monkeypatch, pair) -> None:
    calls = _spy(monkeypatch, duration_mod)
    r = find_hosting_capacity_duration(cigre, "cigre_lv", _day_series(0.6), ZT_DAY, tolerance=0.01,
                                       nominal_pair=pair)
    assert calls == [(("cigre_lv", BT, pair), {})]
    lo, hi = _band(pair)
    assert (r.criterion["adequate_lo_pu"], r.criterion["critical_lo_pu"]) == (lo, lo)
    assert (r.criterion["adequate_hi_pu"], r.criterion["critical_hi_pu"]) == (hi, hi)
    # 127/220 is the band zt_daily already has (202/220): same criterion, same name; 220/380 replaces it
    assert r.criterion["name"] == ("zt_daily" if pair == (127, 220) else "zt_daily@220/380")
    assert (r.conditions.v_min_pu, r.conditions.v_max_pu) == (lo, hi)
    assert ZT_DAY.name == "zt_daily"                                  # the registered/given object is untouched


# ----------------------------------------------------------- results differ only through the band
def _without_band(cond) -> dict:
    return {k: v for k, v in asdict(cond).items() if k not in ("framework", "v_min_pu")}


@pytest.mark.parametrize("pair", PAIRS)
def test_stochastic_pair_changes_the_band_and_nothing_else(cigre, pair) -> None:
    default = stochastic(cigre, "cigre_lv", load_scale=0.25, **STO)
    paired = stochastic(cigre, "cigre_lv", load_scale=0.25, nominal_pair=pair, **STO)
    assert [float(x) for x in paired.lambdas] == [float(x) for x in default.lambdas]    # upper edge is shared
    assert paired.power_flows == default.power_flows
    assert _without_band(paired.conditions) == _without_band(default.conditions)
    assert paired.conditions.v_min_pu != default.conditions.v_min_pu


def test_stochastic_baseline_gate_follows_the_pair(cigre) -> None:
    # load 0.91: lowest scope voltage 0.9209 pu -- inside the default and 127/220 bands, below 220/380 (0.9211)
    ok = dict(load_scale=0.91, **STO)
    assert len(stochastic(cigre, "cigre_lv", **ok).scenarios) == 4
    assert len(stochastic(cigre, "cigre_lv", nominal_pair=(127, 220), **ok).scenarios) == 4
    with pytest.raises(BaselineInfeasibleError, match=r"undervoltage"):
        stochastic(cigre, "cigre_lv", nominal_pair=(220, 380), **ok)
    # load 0.93: 0.9199 pu -- below the default edge 0.92, inside 127/220 (0.9182)
    with pytest.raises(BaselineInfeasibleError):
        stochastic(cigre, "cigre_lv", load_scale=0.93, **STO)
    assert len(stochastic(cigre, "cigre_lv", load_scale=0.93, nominal_pair=(127, 220), **STO).scenarios) == 4


@pytest.mark.parametrize("pair", PAIRS)
def test_qsts_pair_changes_the_band_and_nothing_else(cigre, pair) -> None:
    default = qsts(cigre, "cigre_lv", peak_load_mult=0.5, **QS)
    paired = qsts(cigre, "cigre_lv", peak_load_mult=0.5, nominal_pair=pair, **QS)
    assert (paired.lambda_max, paired.first_violating_step, paired.power_flows) == \
           (default.lambda_max, default.first_violating_step, default.power_flows)
    assert _without_band(paired.conditions) == _without_band(default.conditions)
    assert paired.conditions.v_min_pu != default.conditions.v_min_pu


def test_qsts_baseline_gate_follows_the_pair(cigre) -> None:
    ok = QS
    assert qsts(cigre, "cigre_lv", peak_load_mult=0.91, **ok).lambda_max == 1.9375
    assert qsts(cigre, "cigre_lv", peak_load_mult=0.91, nominal_pair=(127, 220), **ok).lambda_max == 1.9375
    with pytest.raises(BaselineInfeasibleError, match=r"undervoltage"):
        qsts(cigre, "cigre_lv", peak_load_mult=0.91, nominal_pair=(220, 380), **ok)
    with pytest.raises(BaselineInfeasibleError):
        qsts(cigre, "cigre_lv", peak_load_mult=0.92, **ok)
    assert qsts(cigre, "cigre_lv", peak_load_mult=0.92, nominal_pair=(127, 220), **ok).lambda_max == 1.9375


def test_duration_pair_moves_the_lower_side_report_only(cigre) -> None:
    ts = _day_series(0.95)       # lowest voltage between 0.9182 (127/220) and 0.9211 (220/380)
    default = find_hosting_capacity_duration(cigre, "cigre_lv", ts, ZT_DAY, tolerance=0.01)
    p127 = find_hosting_capacity_duration(cigre, "cigre_lv", ts, ZT_DAY, tolerance=0.01, nominal_pair=(127, 220))
    p380 = find_hosting_capacity_duration(cigre, "cigre_lv", ts, ZT_DAY, tolerance=0.01, nominal_pair=(220, 380))
    assert default.baseline_lower_compliant and p127.baseline_lower_compliant
    assert not p380.baseline_lower_compliant and p380.windows[0].baseline_lower["max_drp"] == 0.0
    assert p380.windows[0].baseline_lower["max_drc"] > 0.0
    assert default.lambda_max == p127.lambda_max == p380.lambda_max            # the PV side shares the 1.05 edge
    assert default.power_flows == p127.power_flows == p380.power_flows


# ----------------------------------------------------------- criterion x pair
CRITERION_380V = ROOT / "protocol" / "criteria" / "prodist_m8_380v.json"


def test_builtin_criteria_under_their_own_pair_keep_their_numbers() -> None:
    drp = DURATION_CRITERIA["prodist_m8_drp_drc"]
    out = for_nominal_pair(drp, "cigre_lv", (127, 220))     # Table 4 line-line = the built-in band
    assert out == drp                                       # same numbers: the criterion stays the named one


def test_a_precarious_band_that_disagrees_with_the_pair_is_refused_not_half_applied() -> None:
    drp = DURATION_CRITERIA["prodist_m8_drp_drc"]                 # 202/220 .. 231/220, precarious to 191 and 233
    with pytest.raises(ValueError, match=r"precarious band.*pair 220/380.*drop --nominal-pair"):
        for_nominal_pair(drp, "cigre_lv", (220, 380))
    with pytest.raises(ValueError, match="precarious band"):
        for_nominal_pair(DURATION_CRITERIA["en50160_weekly"], "cigre_lv", (127, 220))


def test_criterion_file_for_the_pair_is_kept_with_its_allowances() -> None:
    spec = json.loads(CRITERION_380V.read_text(encoding="utf-8"))
    from gridsense_sim.hosting_capacity.duration import criterion_from_dict
    crit = criterion_from_dict(spec)
    out = for_nominal_pair(crit, "cigre_lv", (220, 380))
    assert out == crit                                       # the file already is the pair's band: same name
    assert (out.adequate_lo_pu, out.adequate_hi_pu) == _band((220, 380))
    assert (out.critical_lo_pu, out.critical_hi_pu) == (crit.critical_lo_pu, crit.critical_hi_pu)   # file's outer edges
    assert (out.upper_precarious_max, out.upper_critical_max, out.thermal_max) == \
           (crit.upper_precarious_max, crit.upper_critical_max, crit.thermal_max)
    with pytest.raises(ValueError, match="precarious band"):         # the 380 V file under the 220 V pair
        for_nominal_pair(crit, "cigre_lv", (127, 220))


def test_the_name_gets_the_pair_suffix_only_when_the_band_is_replaced() -> None:
    zt = DURATION_CRITERIA["prodist_m8_zero_tolerance"]             # 202/220 .. 231/220 = the 127/220 band
    assert for_nominal_pair(zt, "cigre_lv", (127, 220)) == zt                        # nothing replaced: same name
    assert for_nominal_pair(zt, "cigre_lv", (220, 380)).name == "prodist_m8_zero_tolerance@220/380"
    assert for_nominal_pair(replace(zt, name="zt_default", adequate_lo_pu=0.92, critical_lo_pu=0.92),
                            "cigre_lv", (127, 220)).name == "zt_default@127/220"      # lower edge replaced


def test_transfer_pair_marks_the_criterion_to_verify() -> None:
    out = for_nominal_pair(DURATION_CRITERIA["prodist_m8_zero_tolerance"], "cigre_lv", (230, 400))
    assert out.name.endswith("@230/400-transfer") and out.to_verify
    assert not DURATION_CRITERIA["prodist_m8_zero_tolerance"].to_verify


def test_unmapped_pair_is_refused_by_the_limits_lookup() -> None:
    with pytest.raises(ValueError, match="No PRODIST Module 8 band mapped"):
        for_nominal_pair(DURATION_CRITERIA["prodist_m8_zero_tolerance"], "cigre_lv", (120, 208))


# ----------------------------------------------------------- the study script
SCRIPT_FAST = ["--network", "cigre_lv", "--framework", BT, "--tolerance", "0.1", "--load-scale", "0.25",
               "--mc-n-scenarios", "4", "--qsts-total-steps", "24", "--qsts-steps-per-day", "24",
               "--qsts-peak-load", "0.5"]


def _rows(out: Path) -> dict[str, dict]:
    rows = {}
    for part in out.rglob("*.parquet"):
        for r in pq.read_table(part).to_pylist():
            rows[r["method"]] = json.loads(r["raw_value"])
    return rows


def test_pair_is_accepted_with_every_method_and_still_refused_without_prodist_m8_bt(capsys) -> None:
    args = study.parse_args(["--network", "cigre_lv", "--framework", BT, "--nominal-pair", "220/380"])
    assert args.nominal_pair == "220/380" and args.methods == list(study.METHODS)
    for methods in (["stochastic"], ["qsts"], ["deterministic", "qsts"]):
        args = study.parse_args(["--network", "cigre_lv", "--framework", BT, "--nominal-pair", "127/220",
                                 "--methods", *methods])
        assert args.nominal_pair == "127/220" and args.methods == methods
    for extra in ([], ["--framework", "en50160_envelope"]):
        with pytest.raises(SystemExit) as exc:
            study.parse_args(["--network", "cigre_lv", "--nominal-pair", "220/380", *extra, "--methods", "stochastic"])
        assert exc.value.code == 2 and f"--framework {BT}" in capsys.readouterr().err


def test_option_help_states_how_the_criterion_file_and_the_pair_combine(capsys) -> None:
    with pytest.raises(SystemExit):
        study.parse_args(["--help"])
    text = " ".join(capsys.readouterr().out.split())
    assert "criterion still decides the duration rule" in text and "pair decides only the voltage band" in text


def test_three_phase_network_refuses_the_pair_for_stochastic_before_any_power_flow(monkeypatch) -> None:
    def must_not_run(*_a, **_k):
        raise AssertionError("an estimator ran")

    monkeypatch.setattr(study, "build_records", must_not_run)
    with pytest.raises(SystemExit, match="not supported for three-phase networks"):
        study.main(["--network", "ieee_european_lv_offpeak", "--framework", BT, "--nominal-pair", "220/380",
                    "--methods", "stochastic"])


def test_rows_without_the_option_keep_their_params_and_band(tmp_path) -> None:
    study.main([*SCRIPT_FAST, "--methods", "stochastic", "qsts", "--output-dir", str(tmp_path)])
    for method, row in _rows(tmp_path).items():
        assert "nominal_pair" not in row["params"], method
        assert row["conditions"]["framework"] == BT and row["conditions"]["v_min_pu"] == 0.92, method


@pytest.mark.parametrize("pair", ["127/220", "220/380"])
def test_rows_with_the_option_record_the_pair_and_its_band(tmp_path, pair) -> None:
    study.main([*SCRIPT_FAST, "--methods", "deterministic", "stochastic", "qsts", "--nominal-pair", pair,
                "--output-dir", str(tmp_path)])
    rows = _rows(tmp_path)
    key = tuple(int(v) for v in pair.split("/"))
    lo, hi = _band(key)
    for method in ("deterministic", "stochastic", "qsts"):
        row = rows[method]
        assert row["status"] == "ok", (method, row.get("error"))
        assert row["params"]["nominal_pair"] == list(key), method              # as the deterministic row records it
        assert row["conditions"]["framework"] == f"{BT}@{pair}", method
        assert (row["conditions"]["v_min_pu"], row["conditions"]["v_max_pu"]) == (lo, hi), method
    study.main([*SCRIPT_FAST, "--methods", "stochastic", "--output-dir", str(tmp_path / "default")])
    assert rows["stochastic"]["lambda_max"] == _rows(tmp_path / "default")["stochastic"]["lambda_max"]


def test_duration_qsts_row_carries_the_pair_band(tmp_path) -> None:
    study.main([*SCRIPT_FAST, "--methods", "qsts", "--qsts-criterion", "prodist_m8_zero_tolerance",
                "--qsts-total-steps", "168", "--nominal-pair", "220/380", "--output-dir", str(tmp_path)])
    q = _rows(tmp_path)["qsts"]
    assert q["status"] == "ok", q.get("error")
    assert q["params"]["nominal_pair"] == [220, 380] and q["params"]["criterion"] == "prodist_m8_zero_tolerance"
    assert q["criterion"] == "prodist_m8_zero_tolerance@220/380"
    assert q["criterion_spec"]["adequate_lo_pu"] == _band((220, 380))[0]
    assert q["conditions"]["v_min_pu"] == _band((220, 380))[0]


def test_criterion_file_and_pair_together(tmp_path, monkeypatch) -> None:
    """The file decides the duration criterion, the pair the band; a disagreement is refused up front."""
    base = [*SCRIPT_FAST, "--methods", "qsts", "--qsts-total-steps", "168", "--qsts-criterion-file", str(CRITERION_380V),
            "--qsts-criterion", "prodist_m8_drp_drc_380v"]
    study.main([*base, "--nominal-pair", "220/380", "--output-dir", str(tmp_path)])
    q = _rows(tmp_path)["qsts"]
    spec = json.loads(CRITERION_380V.read_text(encoding="utf-8"))
    assert q["status"] == "ok", q.get("error")
    assert q["params"]["criterion"] == "prodist_m8_drp_drc_380v" and q["params"]["nominal_pair"] == [220, 380]
    assert q["criterion"] == "prodist_m8_drp_drc_380v"                  # the pair did not change the band
    for key in ("upper_precarious_max", "upper_critical_max", "critical_hi_pu", "reading_minutes", "window_days"):
        assert q["criterion_spec"][key] == spec[key], key                # the file's rule, not replaced
    assert q["criterion_spec"]["adequate_lo_pu"] == _band((220, 380))[0]

    def must_not_run(*_a, **_k):
        raise AssertionError("a power flow was run before the combination was refused")

    monkeypatch.setattr(study, "build_records", must_not_run)
    with pytest.raises(SystemExit, match=r"precarious band.*pair 127/220"):
        study.main([*base, "--nominal-pair", "127/220", "--output-dir", str(tmp_path / "refused")])


# ----------------------------------------------------------- readers of the criterion name
def _qsts_record(run: str, criterion: str):
    payload = {"status": "ok", "bounded": True, "lambda_max": 1.5, "criterion": criterion,
               "params": {"run_label": f"protocol-t/{run}"}, "conditions": {"framework": criterion}}
    return _record({"network": "netA", "method": "qsts", "raw_value": json.dumps(payload)})


def test_the_analysis_lists_rows_whose_band_was_replaced_instead_of_leaving_them_out() -> None:
    plain = _qsts_record("D-netA-drp-drc", "prodist_m8_drp_drc")
    paired = _qsts_record("R-netA-drp-drc-220-380", "prodist_m8_zero_tolerance@220/380")
    inv = analyze_protocol.inventory({(plain.run, "qsts"): plain, (paired.run, "qsts"): paired})
    assert inv["replaced_band"] == [{"run": "R-netA-drp-drc-220-380", "method": "qsts",
                                     "criterion": "prodist_m8_zero_tolerance@220/380"}]
    a = {"inventory": inv, "tolerance": 0.01, "panel": [], "methods": [], "weekly": [], "hypotheses": []}
    md = analyze_protocol.render_markdown(a)
    assert "## Criterion with a replaced band" in md and "prodist_m8_zero_tolerance@220/380" in md
    assert "R-netA-drp-drc-220-380" in md
    a["inventory"] = analyze_protocol.inventory({(plain.run, "qsts"): plain})
    assert "replaced band" not in analyze_protocol.render_markdown(a)
    # rows without '@' leave the inventory exactly as it was: no new key
    assert "replaced_band" not in analyze_protocol.inventory({(plain.run, "qsts"): plain})
