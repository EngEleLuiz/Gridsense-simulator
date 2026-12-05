"""--max-trafo-loading-percent: the transformer loading limit is a study option (checklist A5)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import run_hosting_capacity_study as study  # noqa: E402
import run_protocol  # noqa: E402

from gridsense_sim.hosting_capacity import limits as limits_module  # noqa: E402
from gridsense_sim.hosting_capacity.limits import limits_for  # noqa: E402

# cigre_lv under the EN 50160 envelope at load x0.25 is bound by the transformer (v2 group A, A5 sweep base).
DET = {"framework": "en50160_envelope", "load_scale": 0.25, "tolerance": 0.01}


def _row(trafo: float | None, **over) -> dict:
    ctx = {} if trafo is None else {"max_trafo_loading_percent": trafo}
    kw = dict(network_name="cigre_lv", methods=["deterministic"], run_id="r", run_timestamp="t",
              deterministic_kwargs=DET, stochastic_kwargs={}, qsts_kwargs={}, context_info=ctx)
    kw.update(over)
    return json.loads(study.build_records(**kw)[0]["raw_value"])


def test_default_is_100_and_not_recorded_so_old_rows_are_unchanged() -> None:
    args = study.parse_args(["--network", "cigre_lv"])
    assert args.max_trafo_loading_percent == 100.0
    old, explicit = _row(None), _row(100.0)
    assert old["binding_constraint"].startswith("trafo_loading")
    assert "max_trafo_loading_percent" not in old["params"]
    assert "max_trafo_loading_percent" not in old["conditions"]
    for key in ("lambda_max", "total_pv_mw", "binding_constraint", "iterations"):   # 100 = the model's own value
        assert explicit[key] == old[key]


def test_140_hosts_more_than_100_on_a_trafo_bound_network_and_is_recorded() -> None:
    base, relaxed = _row(None), _row(140.0)
    assert relaxed["lambda_max"] > base["lambda_max"] * 1.2
    assert relaxed["params"]["max_trafo_loading_percent"] == 140.0
    assert relaxed["conditions"]["max_trafo_loading_percent"] == 140.0


def test_tighter_limit_hosts_less() -> None:
    assert _row(80.0)["lambda_max"] < _row(None)["lambda_max"]


def test_override_reaches_the_stochastic_method_and_is_restored_afterwards() -> None:
    kw = dict(methods=["stochastic"], stochastic_alpha=0.25,
              stochastic_kwargs={**DET, "n_scenarios": 4, "seed": 1})
    assert _row(140.0, **kw)["lambda_max"] > _row(None, **kw)["lambda_max"]
    assert limits_for("cigre_lv").max_trafo_loading_percent == 100.0
    assert limits_module.limits_for("cigre_lv").max_trafo_loading_percent == 100.0
    import gridsense_sim.hosting_capacity.deterministic as det
    assert det.limits_for is limits_module.limits_for                    # every binding is restored


def test_option_validation() -> None:
    for bad in ("0", "-5", "inf", "nan"):
        with pytest.raises(SystemExit):
            study.parse_args(["--network", "cigre_lv", "--max-trafo-loading-percent", bad])
    assert study.parse_args(["--network", "cigre_lv", "--max-trafo-loading-percent", "140"]
                            ).max_trafo_loading_percent == 140.0


def test_protocol_runner_forwards_the_option_and_the_skeleton_runs_parse() -> None:
    sk = json.loads((ROOT / "protocol" / "protocol-v5.skeleton.json").read_text(encoding="utf-8"))
    runs = [r for r in sk["runs"] if r["group"] == "N_trafo_limit"]
    assert runs
    for r in runs:
        cmd = run_protocol.command(r, {"id": "protocol-v5", "output_dir": "data/protocol-v5"}, "python")
        assert cmd[cmd.index("--max-trafo-loading-percent") + 1] == str(r["factor"]["value"])
        study.parse_args([*r["args"], "--output-dir", "x", "--run-label", f"protocol-v5/{r['name']}"])


QSTS = {"framework": "en50160_envelope", "total_steps": 24, "steps_per_day": 24, "tolerance": 0.1,
        "profile_seed": 1, "criterion": "zero_tolerance"}


def test_override_reaches_the_zero_tolerance_qsts_path() -> None:
    kw = dict(methods=["qsts"], qsts_kwargs=QSTS)
    base, relaxed = _row(None, **kw), _row(140.0, **kw)
    assert base["binding_constraint"].startswith("trafo_loading")      # a tiny day on cigre_lv is trafo-bound
    assert relaxed["lambda_max"] > base["lambda_max"] * 1.1
    assert relaxed["params"]["max_trafo_loading_percent"] == 140.0


def test_override_reaches_the_three_phase_path() -> None:
    """The IEEE European LV feeder is voltage-bound at 100 % (its transformer is oversized), so a tight limit shows it."""
    kw = dict(network_name="ieee_european_lv_offpeak",
              deterministic_kwargs={"framework": "en50160_envelope", "tolerance": 0.1})
    base, tight = _row(None, **kw), _row(10.0, **kw)
    assert base["binding_constraint"].startswith("overvoltage")
    assert tight["binding_constraint"].startswith("trafo_loading") and tight["lambda_max"] < base["lambda_max"]
    assert tight["params"]["max_trafo_loading_percent"] == 10.0


def test_duration_and_batched_qsts_modules_read_the_overridden_limit() -> None:
    """Duration QSTS runs take ~30 s even on one week, so the binding is checked instead of a run: both classes
    call ``limits_for`` from their module namespace, which the override replaces and restores."""
    import gridsense_sim.hosting_capacity.qsts_duration as duration

    with study._trafo_limit_override(140.0):
        assert duration.limits_for("cigre_lv", None).max_trafo_loading_percent == 140.0
        assert duration.limits_for("cigre_lv").framework == limits_for("cigre_lv").framework
    assert duration.limits_for("cigre_lv", None).max_trafo_loading_percent == 100.0


def test_a_failing_patch_is_restored(monkeypatch: pytest.MonkeyPatch) -> None:
    import gridsense_sim.hosting_capacity.deterministic as det

    class Boom:
        def __getattr__(self, name):                                    # reading a module attribute fails midway
            raise RuntimeError("boom")

    original = det.limits_for
    monkeypatch.setitem(sys.modules, "gridsense_sim.hosting_capacity.zz_boom", Boom())
    with pytest.raises(RuntimeError, match="boom"):
        with study._trafo_limit_override(140.0):
            pass
    assert det.limits_for is original
