"""QSTS series from the typical curves of CRVCRG (A8a): scaling, ordering, refusals and the file format."""

from __future__ import annotations

import json
from pathlib import Path

import _bdgd_fixtures as fx
import _dataset_fixtures as dfx
import numpy as np
import pandas as pd
import pytest

pytest.importorskip("pyarrow")

from gridsense_sim.bdgd import BuildOptions, build_lv_network, read_tables, save_network  # noqa: E402
from gridsense_sim.bdgd.builder import BdgdBuildError  # noqa: E402
from gridsense_sim.bdgd.cli import main as bdgd_main  # noqa: E402
from gridsense_sim.bdgd.series import (  # noqa: E402
    BdgdSeriesError,
    build_consumer_series,
    build_series_file,
    day_types,
)
from gridsense_sim.datasets import PRESET_SITES, ProfileKind, ProfileSet, build_series, load_series, save_series  # noqa: E402
from gridsense_sim.datasets.quality import QualityReport  # noqa: E402
from gridsense_sim.hosting_capacity import find_hosting_capacity_qsts  # noqa: E402
from gridsense_sim.networks import make_network, register_network_file, unregister_network  # noqa: E402

OPT = BuildOptions(mv_kv=13.8, lv_kv=0.38, load_factor=0.5, vk_percent=4.5)
ALTERNATING = np.tile([1.0, 3.0], 48)          # DU: mean 2, peak 3
FLAT_DAY = np.ones(96)                         # SA: mean 1, peak 1
SHAPES = {"DU": ALTERNATING, "SA": FLAT_DAY}   # DO keeps the default evening shape
FLO = PRESET_SITES["florianopolis"]


def _tables(tmp_path: Path, name: str = "bdgd", **kw) -> dict[str, pd.DataFrame]:
    return read_tables(fx.write(tmp_path / name, **kw))


def _curve_load_factor() -> float:
    """Mean / peak of RES1 over all its day types, computed here independently of the loader."""
    values = np.concatenate([ALTERNATING, FLAT_DAY, fx.SHAPE.round(4)])
    return float(values.mean() / values.max())


@pytest.fixture()
def tables(tmp_path):
    return _tables(tmp_path, day_shapes=SHAPES)


def _pv_series(path: Path, days: int, steps_per_day: int) -> Path:
    """A real-format series used only for its PV column and calendar."""
    ghi = dfx.clear_sky_ghi("2023-02-01 00:00", 10 * 24, "1h", FLO.latitude, FLO.longitude)
    irr = ProfileSet("demo_irr", ProfileKind.IRRADIANCE, pd.DataFrame({"ghi_wm2": ghi, "temp_air_c": 25.0}),
                     pd.Timedelta("1h"), FLO, quality=QualityReport("demo_irr"))
    utc = pd.date_range("2023-01-25 00:00", periods=14 * 48, freq="30min", tz="UTC")
    load = ProfileSet("demo_load", ProfileKind.LOAD_KW, pd.DataFrame({"h1": np.ones(len(utc))}, index=utc),
                      pd.Timedelta("30min"), FLO, quality=QualityReport("demo_load"))
    real = build_series(load, irr, target=FLO, start="2023-02-02", days=days, steps_per_day=steps_per_day)
    return save_series(real, path)


@pytest.fixture()
def pv_file(tmp_path) -> Path:
    return _pv_series(tmp_path / "pv_series", days=3, steps_per_day=96)


def test_load_inputs_follow_the_loads_and_stay_out_of_the_saved_report(tables) -> None:
    net, report = build_lv_network(tables, "T1", OPT)
    li = report.load_inputs
    assert len(li["curve_code"]) == len(net.load) == 5
    assert li["curve_code"] == ["RES1", "RES1", "", "RES1", ""]            # U1..U5, the order of net.load
    assert li["consumers_of_transformer"] == 7 and li["zero_load_consumers"] == 0
    assert "load_inputs" not in report.to_dict()
    json.dumps(report.to_dict())


def test_scaled_shape_has_the_energy_as_mean_and_the_documented_peak(tables) -> None:
    net, _, cs = build_consumer_series(tables, "T1", OPT, "DU", flat_without_curve=True)
    lf = _curve_load_factor()
    p_kw = cs.per_unit * cs.nominal_mw * 1000.0
    kwh = np.array([900, 300, 250, 400, 200]) * 12.0                       # annual energy of U1..U5
    np.testing.assert_allclose(p_kw.mean(axis=0), kwh / 8760.0, rtol=1e-9)  # mean = annual energy / 8760 h
    np.testing.assert_allclose(cs.nominal_mw * 1000.0, np.array([900, 300, 250, 400, 200]) * 12 / 8760
                               / np.array([lf, lf, 0.5, lf, 0.5]), rtol=1e-3)
    # curve consumers: u(t) = lf * POT / mean(POT); the 1 : 3 shape gives 0.5 lf and 1.5 lf
    for k in (0, 1, 3):
        np.testing.assert_allclose(cs.per_unit[:, k], lf * ALTERNATING / 2.0, rtol=1e-9)
        assert cs.per_unit[:, k].max() == pytest.approx(1.5 * lf)          # peak / nominal on this day
    # the day type changes the shape, not the energy
    _, _, sa = build_consumer_series(tables, "T1", OPT, "SA", flat_without_curve=True)
    np.testing.assert_allclose(sa.per_unit[:, 0], lf)
    np.testing.assert_allclose((sa.per_unit * sa.nominal_mw).mean(axis=0) * 1000.0, kwh / 8760.0, rtol=1e-9)
    # the aggregate is the nominal-weighted mean of the per-load series
    np.testing.assert_allclose(cs.load_mult_day, sum(cs.per_unit[:, k] * cs.nominal_mw[k] for k in range(5))
                               / cs.nominal_mw.sum(), rtol=1e-12)
    assert len(net.load) == cs.per_unit.shape[1]


def test_series_columns_are_in_the_order_of_the_network_loads(tables) -> None:
    net, _, cs = build_consumer_series(tables, "T1", OPT, "DU", flat_without_curve=True)
    np.testing.assert_allclose(cs.nominal_mw, net.load["p_mw"].to_numpy())
    assert cs.flat.tolist() == [False, False, True, False, True]            # U3 and U5 have no curve code
    np.testing.assert_allclose(cs.per_unit[:, 2], 0.5)                       # flat at the option load factor
    # a different load order would put the 900 kWh consumer (largest nominal load) elsewhere
    assert int(np.argmax(cs.nominal_mw)) == 0


def test_counts_report_with_curve_without_curve_and_dropped(tables) -> None:
    _, _, cs = build_consumer_series(tables, "T1", OPT, "DU", flat_without_curve=True)
    assert cs.counts == {
        "consumers_of_transformer": 7, "consumers_in_series": 5, "consumers_with_curve": 3,
        "consumers_without_curve_flat": 2, "consumers_without_any_curve_in_layer": 2,
        "consumers_dropped_zero_load": 0, "consumers_dropped_not_in_network": 2,
        "consumers_peak_above_nominal": 0}


def test_zero_load_consumers_are_counted_as_dropped(tmp_path) -> None:
    t = _tables(tmp_path, defects=("zero_load_consumer",), day_shapes=SHAPES)
    _, _, cs = build_consumer_series(t, "T1", OPT, "DU", flat_without_curve=True)
    assert cs.counts["consumers_dropped_zero_load"] == 2 and cs.counts["consumers_in_series"] == 3
    assert cs.per_unit.shape[1] == 3


def test_a_day_with_the_global_peak_and_a_low_mean_exceeds_the_nominal_load(tmp_path) -> None:
    low = np.concatenate([np.full(95, 0.2), [3.0]])         # mean 0.23, peak 3: the global peak
    t = _tables(tmp_path, day_shapes={"DU": low, "SA": np.full(96, 1.0)})
    _, _, cs = build_consumer_series(t, "T1", OPT, "DU", flat_without_curve=True)
    assert cs.counts["consumers_peak_above_nominal"] == 3
    assert cs.per_unit.max() > 1.0


def test_unknown_day_type_is_refused_and_the_valid_ones_are_listed(tables) -> None:
    assert day_types(tables) == ["DO", "DU", "SA"]
    with pytest.raises(BdgdSeriesError, match=r"Unknown day type 'XX'.*\['DO', 'DU', 'SA'\]"):
        build_consumer_series(tables, "T1", OPT, "XX", flat_without_curve=True)


def test_consumers_without_a_curve_are_refused_unless_flat_is_explicit(tables) -> None:
    with pytest.raises(BdgdSeriesError, match=r"2 of 5 consumer\(s\) have no CRVCRG curve.*flat_without_curve"):
        build_consumer_series(tables, "T1", OPT, "DU")


def test_a_curve_code_missing_from_the_layer_counts_as_without_curve(tmp_path) -> None:
    t = _tables(tmp_path, defects=("unknown_curve_code",), day_shapes=SHAPES)
    with pytest.raises(BdgdSeriesError, match="3 of 5"):                     # U3, U4, U5
        build_consumer_series(t, "T1", OPT, "DU")
    _, _, cs = build_consumer_series(t, "T1", OPT, "DU", flat_without_curve=True)
    assert cs.flat.tolist() == [False, False, True, True, True]


def test_no_load_factor_and_no_curve_is_still_refused_by_the_loader(tmp_path) -> None:
    t = _tables(tmp_path, day_shapes=SHAPES)
    with pytest.raises(BdgdBuildError, match="no typical load curve"):
        build_consumer_series(t, "T1", BuildOptions(mv_kv=13.8, vk_percent=4.5), "DU", flat_without_curve=True)


@pytest.mark.parametrize(("defect", "message"), [
    ("curve_nan", "blank or non-numeric"),
    ("curve_all_zero", "zero in every quarter hour"),
    ("curve_duplicate", "more than one CRVCRG record"),
])
def test_defective_curves_are_refused(tmp_path, defect, message) -> None:
    t = _tables(tmp_path, defects=(defect,))
    with pytest.raises(BdgdSeriesError, match=message):
        build_consumer_series(t, "T1", OPT, "DU", flat_without_curve=True)
    # the same defect on a day type nobody asked for does not block the series
    _, _, cs = build_consumer_series(t, "T1", OPT, "SA", flat_without_curve=True)
    assert cs.counts["consumers_with_curve"] == 3


def test_negative_value_and_missing_column_are_refused(tmp_path) -> None:
    t = _tables(tmp_path)
    t["CRVCRG"].loc[0, "POT_03"] = "-1"
    with pytest.raises(BdgdSeriesError, match="negative"):
        build_consumer_series(t, "T1", OPT, "DU", flat_without_curve=True)
    t = _tables(tmp_path, name="b2")
    t["CRVCRG"] = t["CRVCRG"].drop(columns=["POT_96"])
    with pytest.raises(BdgdSeriesError, match="lacks 1 curve column"):
        build_consumer_series(t, "T1", OPT, "DU", flat_without_curve=True)


def test_a_source_without_the_curve_layer_names_no_day_type(tmp_path) -> None:
    t = _tables(tmp_path, with_curves=False)
    with pytest.raises(BdgdSeriesError, match="is needed to name a day type"):
        build_consumer_series(t, "T1", OPT, "DU", flat_without_curve=True)


def test_the_file_is_accepted_by_the_study_reader_and_by_the_qsts_engine(tables, pv_file, tmp_path) -> None:
    out = tmp_path / "out" / "typical"
    summary = build_series_file(tables, "T1", OPT, "DU", pv_file, out, flat_without_curve=True)
    pv = load_series(pv_file)
    back = load_series(summary["series"])                    # the reader behind --qsts-series verifies the hashes
    _, _, cs = build_consumer_series(tables, "T1", OPT, "DU", flat_without_curve=True)
    assert back.series.n_steps == pv.series.n_steps == 3 * 96 and back.series.steps_per_day == 96
    np.testing.assert_allclose(back.series.load_mult, np.tile(cs.load_mult_day, 3))
    np.testing.assert_array_equal(back.series.pv_mult, pv.series.pv_mult)
    assert back.series.source == "real:bdgd_typical_curves+demo_irr"
    assert (back.local_index == pv.local_index).all()
    m = back.manifest
    assert m["load"]["day_type"] == "DU" and m["load"]["counts"] == cs.counts and m["load"]["flat_without_curve"]
    assert m["load"]["resolution_min"] == 15 and any("typical-curve" in w for w in m["warnings"])
    assert m["load"]["scaling_rule"] and len(m["load"]["assumptions"]) >= 6
    per_load = pd.read_parquet(summary["per_load_matrix"])
    assert per_load.shape == (96, 5) and list(per_load.columns)[:2] == ["load_0000", "load_0001"]
    np.testing.assert_allclose(per_load.to_numpy(), cs.per_unit)
    # the engine runs on the BDGD network with this file (per-unit multiplier on every load)
    net, report = build_lv_network(tables, "T1", OPT)
    path = save_network(net, report, tmp_path / "net.json", source_label="synthetic fixture")
    try:
        register_network_file("br_series_test", Path(str(path)[:-len(".meta.json")]))
        r = find_hosting_capacity_qsts(make_network("br_series_test"), "br_series_test", series=back.series,
                                       tolerance=0.2)
    finally:
        unregister_network("br_series_test")
    assert r.series_source == back.series.source and r.series_manifest_sha256 == back.manifest_sha256
    assert r.bounded and r.lambda_max > 0
    assert json.dumps(summary)


def test_a_modified_file_is_refused_by_the_reader(tables, pv_file, tmp_path) -> None:
    import pyarrow.parquet as pq

    summary = build_series_file(tables, "T1", OPT, "DU", pv_file, tmp_path / "t", flat_without_curve=True)
    table = pq.read_table(summary["series"])
    arr = table.column("load_mult").to_numpy().copy()
    arr[5] *= 1.1
    bad = table.set_column(table.schema.get_field_index("load_mult"), "load_mult", [arr])
    pq.write_table(bad.replace_schema_metadata(table.schema.metadata), tmp_path / "bad.parquet")
    with pytest.raises(Exception, match="do not match"):
        load_series(tmp_path / "bad.parquet")


def test_a_pv_series_that_is_not_96_steps_a_day_is_refused(tables, tmp_path) -> None:
    hourly = _pv_series(tmp_path / "hourly", days=2, steps_per_day=24)
    with pytest.raises(BdgdSeriesError, match="96 per day"):
        build_series_file(tables, "T1", OPT, "DU", hourly, tmp_path / "o", flat_without_curve=True)
    with pytest.raises(BdgdSeriesError, match="Cannot read the PV series"):
        build_series_file(tables, "T1", OPT, "DU", tmp_path / "missing.parquet", tmp_path / "o",
                          flat_without_curve=True)


def test_cli_series_writes_the_file_and_prints_counts_only(tmp_path, pv_file, capsys) -> None:
    src = fx.write(tmp_path / "src", day_shapes=SHAPES)
    out = tmp_path / "cli" / "s.parquet"
    base = ["series", str(src), "--transformer", "T1", "--mv-kv", "13.8", "--load-factor", "0.5",
            "--vk-percent", "4.5", "--pv-from", str(pv_file), "--out", str(out)]
    assert bdgd_main([*base, "--day-type", "DU", "--flat-without-curve"]) == 0
    shown = json.loads(capsys.readouterr().out.split("\nwrote ")[0])
    assert shown["counts"]["consumers_with_curve"] == 3 and shown["day_type"] == "DU"
    assert load_series(out).series.n_steps == 3 * 96
    # refusals exit with 2 and a message on stderr, and write nothing new
    assert bdgd_main([*base, "--day-type", "DU"]) == 2
    assert "no CRVCRG curve" in capsys.readouterr().err
    assert bdgd_main([*base, "--day-type", "ZZ", "--flat-without-curve"]) == 2
    assert "Unknown day type" in capsys.readouterr().err
    with pytest.raises(SystemExit):                                          # the day type has no default
        bdgd_main([*[a for a in base]])
