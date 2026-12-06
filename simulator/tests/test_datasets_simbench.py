"""SimBench profile adapter on a synthetic table and a stand-in net (no ``simbench`` package needed)."""

from __future__ import annotations

from types import SimpleNamespace

import _dataset_fixtures as fx
import numpy as np
import pandas as pd
import pytest
from gridsense_sim.datasets import DatasetError, ProfileKind, simbench_profiles


def _renewables() -> pd.DataFrame:
    table = fx.simbench_table()
    out = pd.DataFrame({"time": table["time"], "PV1": table["PV1"], "PV2": table["PV1"] * 0.5})
    return out


def _fake_net(with_pv_units: bool = True, load_profiles=("H0-A", "G1-A")) -> SimpleNamespace:
    load = pd.DataFrame({"profile": list(load_profiles), "p_mw": [0.01, 0.03][: len(load_profiles)]})
    sgen = (pd.DataFrame({"type": ["PV", "PV", "wind"], "profile": ["PV1", "PV2", "WP1"],
                          "p_mw": [0.02, 0.02, 0.5]})
            if with_pv_units else pd.DataFrame({"type": [], "profile": [], "p_mw": []}))
    return SimpleNamespace(load=load, sgen=sgen,
                           profiles={"load": fx.simbench_table(), "renewables": _renewables()})


def test_pv_kind_flags_unknown_orientation_and_validates_names() -> None:
    ps = simbench_profiles.from_profiles_table(_renewables(), "pv", None)
    assert ps.kind is ProfileKind.PV_PU and list(ps.data.columns) == ["PV1", "PV2"]
    assert "pv_orientation_unknown" in {i.code for i in ps.quality.issues}
    with pytest.raises(DatasetError, match="unknown PV profiles"):
        simbench_profiles.from_profiles_table(_renewables(), "pv", ["PV9"])
    with pytest.raises(ValueError, match="kind must be"):
        simbench_profiles.from_profiles_table(fx.simbench_table(), "wind", None)


def test_load_goes_through_the_package_api(monkeypatch) -> None:
    calls = []
    fake = SimpleNamespace(
        __version__="9.9",
        get_all_simbench_profiles=lambda scenario: calls.append(scenario)
        or {"load": fx.simbench_table(), "renewables": _renewables()})
    monkeypatch.setattr(simbench_profiles, "_require_simbench", lambda: fake)
    ps = simbench_profiles.load("load", profiles="H0-A, G1-A", scenario="1")
    assert calls == [1] and list(ps.data.columns) == ["H0-A", "G1-A"]
    assert ps.meta["simbench_version"] == "9.9" and ps.meta["scenario"] == 1
    assert simbench_profiles.load("pv").kind is ProfileKind.PV_PU


def test_network_series_weights_pv_by_unit_size_and_checks_bounds() -> None:
    ts, matrix, info = simbench_profiles.network_series(_fake_net(), start="2016-06-01", days=2)
    assert ts.n_steps == 2 * 96 and matrix.shape == (192, 2)
    assert info["pv"]["weights_by_profile"] == {"PV1": 0.5, "PV2": 0.5}
    assert info["load_profiles"] == ["G1-A", "H0-A"]
    assert 0.0 <= float(np.max(ts.pv_mult)) <= 1.0
    # a net without PV units falls back to the mean of all PV profiles
    _, _, info2 = simbench_profiles.network_series(_fake_net(with_pv_units=False), days=1)
    assert info2["pv"] == {"mean_of": ["PV1", "PV2"]}


def test_network_series_rejects_foreign_nets_and_windows() -> None:
    with pytest.raises(DatasetError, match="needs a SimBench net"):
        simbench_profiles.network_series(SimpleNamespace(load=pd.DataFrame({"p_mw": [1.0]})))
    with pytest.raises(DatasetError, match="no step at"):
        simbench_profiles.network_series(_fake_net(), start="2020-01-01")
    with pytest.raises(DatasetError, match="past the end"):
        simbench_profiles.network_series(_fake_net(), start="2016-12-30", days=5)
    with pytest.raises(DatasetError, match="profiles missing"):
        simbench_profiles.network_series(_fake_net(load_profiles=("H0-A", "Z9-Z")))
