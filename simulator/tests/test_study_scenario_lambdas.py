"""The stochastic result payload stores one capacity per scenario (`scenario_lambdas`), censored ones as null."""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import run_hosting_capacity_study as study  # noqa: E402

from gridsense_sim.analysis.results import ResultRecord, load_results  # noqa: E402
from gridsense_sim.analysis.stats import bootstrap_quantile_ci  # noqa: E402
from gridsense_sim.networks import make_network  # noqa: E402

KW = {"framework": "prodist_m8_bt", "load_scale": 0.25, "tolerance": 0.05, "n_scenarios": 8, "seed": 1}


def _payload(**over) -> dict:
    kw = dict(network_name="cigre_lv", methods=["stochastic"], run_id="r", run_timestamp="2026-12-05T00:00:00+00:00",
              deterministic_kwargs={}, stochastic_kwargs=KW, qsts_kwargs={}, stochastic_alpha=0.25)
    kw.update(over)
    return json.loads(study.build_records(**kw)[0]["raw_value"])


def test_balanced_payload_has_one_capacity_per_scenario() -> None:
    p = _payload()
    lam = p["scenario_lambdas"]
    assert len(lam) == p["n_scenarios"] == KW["n_scenarios"]
    assert all(isinstance(x, float) and x > 0 for x in lam) and p["n_censored"] == 0
    assert min(lam) <= p["lambda_max"] <= max(lam)        # the reported quantile is one of the stored values
    assert p["lambda_max"] in lam


def test_censored_scenarios_are_null_in_the_payload_and_inf_in_the_reader(tmp_path: Path) -> None:
    kw = {**KW, "max_expansions": 1}          # a one-step search ceiling leaves some scenarios censored
    records = study.build_records(network_name="cigre_lv", methods=["stochastic"], run_id="r", run_timestamp="t",
                                  deterministic_kwargs={}, stochastic_kwargs=kw, qsts_kwargs={},
                                  context_info={"run_label": "protocol-v9/x"})
    p = json.loads(records[0]["raw_value"])
    lam = p["scenario_lambdas"]
    assert len(lam) == KW["n_scenarios"] and 0 < p["n_censored"] == lam.count(None)
    assert all(x is None or x > 0 for x in lam)
    json.loads(records[0]["raw_value"], parse_constant=lambda c: pytest.fail(f"{c} in payload"))   # no Infinity
    study.write_records_to_parquet(records, tmp_path)
    stored = next(iter(load_results(tmp_path).values())).extra["scenario_lambdas"]
    assert [math.isinf(x) for x in stored] == [x is None for x in lam]


def test_reader_maps_null_to_inf_so_the_bootstrap_accepts_censored_scenarios(tmp_path: Path) -> None:
    lam = [0.5, 0.6, None, 0.7, 0.8, 0.9, 1.0, None]
    p = _payload()
    p["scenario_lambdas"] = lam
    from gridsense_sim.analysis.results import _record
    rec = _record({"network": "cigre_lv", "method": "stochastic", "run_timestamp": "t", "raw_value": json.dumps(p)})
    stored = rec.extra["scenario_lambdas"]
    assert stored == [0.5, 0.6, math.inf, 0.7, 0.8, 0.9, 1.0, math.inf]
    ci = bootstrap_quantile_ci(stored, 0.5, n_boot=200, seed=1)       # NaN would raise ValueError
    assert ci["n"] == 8
    p["scenario_lambdas"] = None                                      # rows written before the field existed
    old = _record({"network": "cigre_lv", "method": "stochastic", "run_timestamp": "t", "raw_value": json.dumps(p)})
    assert old.extra["scenario_lambdas"] is None


def test_three_phase_payload_stores_scenario_lambdas_too_censored_as_null() -> None:
    off = make_network("ieee_european_lv_offpeak")
    kw = {"framework": "en50160_envelope", "n_scenarios": 3, "alpha": 0.5, "max_expansions": 1}
    row = study._run_stochastic(off, "ieee_european_lv_offpeak", kw, 0.5, False)
    assert row["scenario_lambdas"] == [None, None, None] and "critical_lambdas" not in row
    json.dumps(row, allow_nan=False)
    row = study._run_stochastic(off, "ieee_european_lv_offpeak",
                                {"framework": "en50160_envelope", "n_scenarios": 3, "alpha": 0.5}, 0.5, True)
    assert len(row["scenario_lambdas"]) == 3 == len(row["critical_lambdas"])
    assert row["scenario_lambdas"] == row["critical_lambdas"] and all(x > 0 for x in row["scenario_lambdas"])


def test_results_csv_columns_do_not_change() -> None:
    """`extra` (where the scenario capacities live) is dropped by `ResultRecord.to_dict`, the source of results.csv."""
    assert "extra" in ResultRecord.__dataclass_fields__
    p = _payload()
    from gridsense_sim.analysis.results import _record
    new = _record({"network": "cigre_lv", "method": "stochastic", "run_timestamp": "t", "raw_value": json.dumps(p)})
    p.pop("scenario_lambdas")
    old = _record({"network": "cigre_lv", "method": "stochastic", "run_timestamp": "t", "raw_value": json.dumps(p)})
    assert list(new.to_dict()) == list(old.to_dict())
    assert "scenario_lambdas" not in new.to_dict()


def test_other_payload_keys_are_unchanged() -> None:
    p = _payload()
    expected = {"schema_version", "method", "network_name", "status", "error", "params", "provenance", "device",
                "source_vm_pu_default", "lambda_max", "lambda_fail", "bounded", "resolved", "total_pv_mw",
                "binding_constraint", "conditions", "alpha", "hc_lambda_ci_low", "hc_lambda_ci_high",
                "ci_confidence", "ci_achieved_coverage", "hc_lambda_p50", "hc_mw_p50", "total_nominal_load_mw",
                "n_scenarios", "n_censored", "power_flows", "binding_constraint_counts", "adoption_model",
                "scenario_lambdas"}
    assert set(p) == expected
