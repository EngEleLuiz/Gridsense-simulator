"""Phase 8.4: BDGD -> pandapower converter (synthetic export, no real data)."""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import numpy as np
import pandapower as pp
import pandas as pd
import pytest

import _bdgd_fixtures as fx
from gridsense_sim.bdgd import BdgdSchema, BuildOptions, build_lv_network, list_transformers, read_tables, save_network
from gridsense_sim.bdgd.builder import BALANCED_LIMITATION, BdgdBuildError
from gridsense_sim.bdgd.cli import main as bdgd_main
from gridsense_sim.bdgd.reader import GEOMETRY_MISSING, BdgdReadError, _wkb_is_empty, inspect, to_number
from gridsense_sim.bdgd.voltage import (
    LEVELS,
    TEN_FORN_VOLTS,
    TEN_FORN_VOLTS_MV_HV,
    level_for_line_line_kv,
    ten_forn_volts,
)
from gridsense_sim.hosting_capacity import find_hosting_capacity_deterministic
from gridsense_sim.hosting_capacity.duration import criterion_from_dict, get_criterion
from gridsense_sim.networks import NETWORKS, register_network_file, unregister_network

OPT = BuildOptions(mv_kv=13.8, lv_kv=0.38, load_factor=0.5, vk_percent=4.5)
OPT_220 = BuildOptions(mv_kv=13.8, lv_kv=0.22, load_factor=0.5, vk_percent=4.5)


@pytest.fixture()
def src(tmp_path) -> Path:
    return fx.write(tmp_path / "bdgd")


@pytest.fixture()
def gdb(tmp_path) -> Path:
    """The same export as an OpenFileGDB with geometry (needs pyogrio, like the .gdb reader itself)."""
    pytest.importorskip("pyogrio")
    return fx.write(tmp_path / "geo", fmt="gdb")


CRITERIA = Path(__file__).resolve().parents[2] / "protocol" / "criteria"


def _band_volts(spec_or_criterion, base_kv: float) -> tuple[float, ...]:
    """(adequate lo, adequate hi, critical lo, critical hi) in volts for a base voltage in kV."""
    c = spec_or_criterion
    return tuple(round(v * base_kv * 1000.0, 6) for v in
                 (c.adequate_lo_pu, c.adequate_hi_pu, c.critical_lo_pu, c.critical_hi_pu))


def test_each_criteria_file_pins_its_prodist_revision_and_edges() -> None:
    files = {"prodist_m8_127v.json": ("prodist_m8_drp_drc_127v", 0.127, (117, 133, 110, 135), "Table 4"),
             "prodist_m8_380v.json": ("prodist_m8_drp_drc_380v", 0.380, (350, 399, 331, 403), "Table 5")}
    assert {p.name for p in CRITERIA.glob("*.json")} == set(files)
    for name, (crit_name, base_kv, volts, table) in files.items():
        spec = json.loads((CRITERIA / name).read_text(encoding="utf-8"))
        crit = criterion_from_dict(spec)                                # not registered: no global state
        assert crit.name == crit_name and _band_volts(crit, base_kv) == pytest.approx(volts)
        assert not crit.to_verify                                       # read in the REN 956/2021 text
        text = spec["reference"] + " " + spec["verification"]
        assert "REN 956/2021" in text and table in spec["reference"] and "v14" in spec["verification"]
        assert "NOT read" in spec["verification"]                       # v14 is inferred, never claimed
        assert (crit.upper_precarious_max, crit.upper_critical_max) == (0.03, 0.005)


def test_reader_handles_separators_decimal_commas_and_string_ids(src) -> None:
    t = read_tables(src)
    assert t["UCBT_tab"]["COD_ID"].tolist()[0] == "U1"
    assert to_number(t["SEGCON"]["R1"]).tolist() == [0.60, 1.20]          # "0,60" and "1.20"
    assert to_number(t["UCBT_tab"]["ENE_01"]).iloc[0] == 900.0


def test_gdb_fixture_has_spatial_and_plain_layers_and_builds(gdb) -> None:
    import pyogrio

    kinds = {name: kind for name, kind in pyogrio.list_layers(gdb)}
    assert kinds["SSDBT"] == "MultiLineString" and kinds["UNTRMT"] == "Point"
    assert kinds["UCBT_tab"] is None and kinds["RAMLIG"] is None            # plain tables, as in V11
    net, _ = build_lv_network(read_tables(gdb), "T1", OPT)
    assert len(net.load) == 5 and len(net.line) == 5


def test_reader_keeps_nulls_as_empty_strings_not_the_text_none(gdb, src) -> None:
    t = read_tables(gdb)
    for layer in ("SSDBT", "UCBT_tab", "UNTRMT"):
        assert not t[layer].isin(["None", "nan", "NaN", "<NA>"]).any().any(), layer
    assert t["UCBT_tab"]["TIP_CC"].tolist().count("") == 4               # blank in the CSV fixture too
    pd.testing.assert_frame_equal(t["UCBT_tab"], read_tables(src)["UCBT_tab"])


def test_gdb_is_read_without_geopandas(gdb, src, monkeypatch) -> None:
    monkeypatch.setitem(sys.modules, "geopandas", None)                          # import geopandas -> ImportError
    t = read_tables(gdb)
    expected = read_tables(src)
    assert set(t) == set(expected)
    for layer, df in expected.items():
        got = t[layer].drop(columns=[GEOMETRY_MISSING], errors="ignore")
        pd.testing.assert_frame_equal(got, df, obj=layer)                        # same columns, order and values


def test_reader_keeps_nulls_of_a_parquet_export_empty(tmp_path) -> None:
    pytest.importorskip("pyarrow")
    d = fx.write(tmp_path / "pq", fmt="parquet")
    df = pd.read_parquet(d / "SSDBT.parquet")
    df.loc[df["COD_ID"] == "S2", "PAC_1"] = None
    df.to_parquet(d / "SSDBT.parquet", index=False)
    assert read_tables(d)["SSDBT"].set_index("COD_ID").loc["S2", "PAC_1"] == ""


def _wkb_line(*xy: float, byte_order: str = "<") -> bytes:
    import struct
    return struct.pack(byte_order + "BII", 1 if byte_order == "<" else 0, 2, len(xy) // 2) + b"".join(
        struct.pack(byte_order + "d", v) for v in xy)


def test_empty_wkb_detection() -> None:
    import struct
    nan = float("nan")
    assert _wkb_is_empty(None) and _wkb_is_empty(b"")
    assert _wkb_is_empty(struct.pack("<BIdd", 1, 1, nan, nan))                   # POINT EMPTY
    assert not _wkb_is_empty(struct.pack("<BIdd", 1, 1, -52.0, -28.1))
    assert _wkb_is_empty(struct.pack("<BII", 1, 5, 0))                          # MULTILINESTRING EMPTY
    assert _wkb_is_empty(struct.pack("<BII", 1, 2, 0))                          # LINESTRING EMPTY
    assert not _wkb_is_empty(_wkb_line(0.0, 0.0, 1.0, 1.0))
    assert not _wkb_is_empty(_wkb_line(0.0, 0.0, 1.0, 1.0, byte_order=">"))       # big endian


def test_missing_geometry_is_flagged_without_keeping_coordinates(gdb, src) -> None:
    t = read_tables(gdb)
    flags = t["SSDBT"].set_index("COD_ID")[GEOMETRY_MISSING]
    assert flags.to_dict() == {c: ("1" if c == "S4" else "0") for c in flags.index}
    assert set(t["UNTRMT"][GEOMETRY_MISSING]) == {"0"}
    assert GEOMETRY_MISSING not in t["UCBT_tab"] and GEOMETRY_MISSING not in t["RAMLIG"]   # plain tables
    assert GEOMETRY_MISSING not in read_tables(src)["SSDBT"]                     # CSV: not checkable
    for df in t.values():                                                        # no coordinates anywhere
        assert not any(c.lower() in ("geometry", "shape", "geom") for c in df.columns)
        assert not df.apply(lambda col: col.str.contains("-52.0", regex=False)).any().any()


def test_missing_geometry_pages_over_a_large_layer(gdb, monkeypatch) -> None:
    from gridsense_sim.bdgd import reader
    monkeypatch.setattr(reader, "_GEOMETRY_PAGE", 2)                            # 8 segments -> 4 pages
    flags = read_tables(gdb)["SSDBT"].set_index("COD_ID")[GEOMETRY_MISSING]
    assert flags["S4"] == "1" and (flags.drop("S4") == "0").all()


def test_reader_reports_missing_layers_and_columns(tmp_path) -> None:
    d = fx.write(tmp_path / "bdgd")
    (d / "SEGCON.csv").unlink()
    with pytest.raises(BdgdReadError, match="SEGCON not found"):
        read_tables(d)
    rows = {r["layer"]: r for r in inspect(d)}
    assert not rows["SEGCON"]["found"] and rows["SSDBT"]["found"] and not rows["SSDBT"]["missing"]


def test_schema_override_for_older_releases(tmp_path) -> None:
    d = tmp_path / "old"
    d.mkdir()
    for name, df in fx.tables().items():
        df = df.rename(columns={"UNI_TR_MT": "UNI_TR_D"})
        df.to_csv(d / f"{'UNTRD' if name == 'UNTRMT' else name}.csv", sep=";", index=False)
    with pytest.raises(BdgdReadError):
        read_tables(d)
    schema = BdgdSchema(transformers="UNTRD", transformer_link="UNI_TR_D", equipment_link="UNI_TR_D")
    net, _ = build_lv_network(read_tables(d, schema), "T1", OPT, schema)
    assert len(net.load) == 5


def test_list_transformers_summarises_each_feeder(src) -> None:
    df = list_transformers(read_tables(src)).set_index("transformer_id")
    assert df.loc["T1", "consumers"] == 7 and df.loc["T2", "consumers"] == 1
    assert df.loc["T1", "lv_segments"] == 6 and df.loc["T1", "generators"] == 1
    assert df.loc["T1", "annual_mwh"] == pytest.approx((900 + 300 + 250 + 400 + 200 + 20 + 15) * 12 / 1000)


def test_build_topology_loads_and_report(src) -> None:
    net, rep = build_lv_network(read_tables(src), "T1", OPT)
    c = rep.counts
    assert c["loads"] == 5 and c["lines"] == 5                      # 4 segments + 1 service drop
    assert c["self_loop_branches_dropped"] == 1
    assert c["consumers_not_in_network"] == 2                       # U6 on node Q9, U7 on the island
    assert c["consumers_on_disconnected_segments"] == 1
    assert c["disconnected_nodes_removed"] == 2                     # the island X1 - X2
    assert (c["single_phase_loads"], c["two_phase_loads"], c["three_phase_loads"]) == (3, 1, 1)
    assert c["existing_generators"] == 1 and c["existing_pv_mw"] == pytest.approx(0.003)
    # peak = annual energy / 8760 / load factor; U3 has no curve -> option 0.5
    u3 = 250 * 12 / 8760 / 0.5 / 1000
    assert np.isclose(net.load["p_mw"], u3).any()
    # U1 uses the typical curve's load factor (not 0.5)
    lf = float(np.mean(shape := 0.35 + 0.65 * np.exp(-0.5 * ((np.arange(96) - 78) / 8.0) ** 2)) / shape.max())
    assert np.isclose(net.load["p_mw"], 900 * 12 / 8760 / lf / 1000, rtol=1e-3).any()
    assert c["load_factor_from_typical_curve"] == 3
    assert net.load["q_mvar"].iloc[0] == pytest.approx(net.load["p_mw"].iloc[0] * np.tan(np.arccos(0.92)))
    # anonymous by default
    assert net.bus["name"].isna().sum() == len(net.bus) - 1 and rep.transformer_id != "T1"
    assert any("balanced" in a for a in rep.assumptions) and any("single- or two-phase" in w for w in rep.warnings)
    pp.runpp(net)
    assert 0.9 < rep.nominal_state["vm_min_pu"] <= 1.0


def _issues(report) -> dict:
    return {i.code: i for i in report.quality.issues}


def test_quality_report_of_a_clean_feeder_has_no_defect(src) -> None:
    net, rep = build_lv_network(read_tables(src), "T3", BuildOptions(mv_kv=13.8, lv_kv=0.22, load_factor=0.5,
                                                                   vk_percent=4.5))
    assert len(net.load) == 2
    issues = _issues(rep)
    assert set(issues) == {"GEOMETRY_NOT_CHECKED", "PHASE_SHARE", "BALANCED_EQUIVALENT", "VOLTAGE_LEVEL"}
    assert not rep.quality.has_errors and rep.quality.stats["consumers_unmatched"] == 0
    assert json.loads(json.dumps(rep.to_dict()))["quality"]["dataset"] == "bdgd_lv_feeder"   # JSON-safe


def test_quality_reports_disconnected_islands(src) -> None:
    _, rep = build_lv_network(read_tables(src), "T1", OPT)
    assert _issues(rep)["ISLAND_NODES"].count == 2                    # X1 - X2 on one segment
    assert "1 branch" in _issues(rep)["ISLAND_NODES"].detail


def test_quality_reports_self_loops(src) -> None:
    _, rep = build_lv_network(read_tables(src), "T1", OPT)
    assert _issues(rep)["SELF_LOOP"].count == 1


def test_quality_reports_zero_length_segments(src) -> None:
    t = read_tables(src)
    seg = t["SSDBT"]
    seg.loc[seg["COD_ID"] == "S2", "COMP"] = "0"                        # zero
    seg.loc[seg["COD_ID"] == "S3", "COMP"] = ""                         # blank
    net, rep = build_lv_network(t, "T1", OPT)
    assert _issues(rep)["ZERO_LENGTH_SEGMENT"].count == 2 and rep.counts["zero_length_branches"] == 2
    assert net.line["length_km"].min() == pytest.approx(1e-4)
    assert "ZERO_LENGTH_SEGMENT" not in _issues(build_lv_network(read_tables(src), "T1", OPT)[1])


def test_quality_reports_unmatched_consumers(src) -> None:
    net, rep = build_lv_network(read_tables(src), "T1", OPT)
    issue = _issues(rep)["UNMATCHED_CONSUMER"]
    assert issue.count == 2 and issue.severity == "warning"            # U6 off the network, U7 on the island
    assert "1 of them on disconnected segments" in issue.detail
    assert rep.quality.stats["consumers_unmatched"] == 2 and len(net.load) == 5


def test_quality_reports_zero_load_consumers_and_the_clean_feeder_does_not(tmp_path) -> None:
    src = fx.write(tmp_path / "zero", defects=("zero_load_consumer",))
    net, rep = build_lv_network(read_tables(src), "T1", OPT)
    issue = _issues(rep)["ZERO_LOAD_CONSUMER"]
    assert issue.count == 2 and issue.severity == "warning"             # U3 and U5
    assert len(net.load) == 3 and not rep.quality.has_errors            # left out, reported, build goes on
    clean = _issues(build_lv_network(read_tables(fx.write(tmp_path / "clean")), "T1", OPT)[1])
    assert "ZERO_LOAD_CONSUMER" not in clean


def test_quality_reports_empty_phase_codes_and_the_clean_feeder_does_not(tmp_path) -> None:
    src = fx.write(tmp_path / "phase", defects=("missing_phase",))
    net, rep = build_lv_network(read_tables(src), "T1", OPT)
    issue = _issues(rep)["MISSING_PHASE_CODE"]
    assert issue.count == 3 and issue.severity == "warning"             # consumer U2, segment S4, drop R1
    assert len(net.load) == 5 and net.load["phases"].tolist().count(3) == 2   # U2 counted as three-phase
    clean = _issues(build_lv_network(read_tables(fx.write(tmp_path / "clean")), "T1", OPT)[1])
    assert "MISSING_PHASE_CODE" not in clean


def test_quality_reports_an_undecoded_rating_code_and_still_raises(tmp_path) -> None:
    src = fx.write(tmp_path / "rating", defects=("undecoded_rating",))
    with pytest.raises(BdgdBuildError, match="UNDECODED_RATING_CODE") as exc:
        build_lv_network(read_tables(src), "T1", OPT)
    issue = _issues(exc.value.report)["UNDECODED_RATING_CODE"]
    assert issue.count == 1 and issue.severity == "error" and exc.value.report.quality.has_errors
    build_lv_network(read_tables(src), "T3", OPT_220)                   # other transformers are unaffected
    clean = build_lv_network(read_tables(fx.write(tmp_path / "clean")), "T1", OPT)[1]
    assert "UNDECODED_RATING_CODE" not in _issues(clean)


def test_quality_reports_missing_geometry_from_a_gdb(gdb) -> None:
    _, rep = build_lv_network(read_tables(gdb), "T1", OPT)
    assert _issues(rep)["MISSING_GEOMETRY"].count == 1 and "GEOMETRY_NOT_CHECKED" not in _issues(rep)
    assert rep.quality.stats["geometry_checked"] is True


def test_quality_missing_geometry_counts_the_transformer_point_too(tmp_path) -> None:
    pytest.importorskip("pyogrio")
    g = fx.write(tmp_path / "geo2", fmt="gdb", missing_geometry=("S4", "S2", "T1"))
    _, rep = build_lv_network(read_tables(g), "T1", OPT)
    assert _issues(rep)["MISSING_GEOMETRY"].count == 3
    g = fx.write(tmp_path / "geo3", fmt="gdb", missing_geometry=())
    _, rep = build_lv_network(read_tables(g), "T1", OPT)
    assert "MISSING_GEOMETRY" not in _issues(rep) and rep.quality.stats["geometry_checked"] is True


def test_null_nodes_are_dropped_and_do_not_bridge_an_island(src) -> None:
    t = read_tables(src)
    extra = t["SSDBT"].iloc[[0, 0]].copy()                              # two segments that meet at a null node
    extra["COD_ID"] = ["N1", "N2"]
    extra["PAC_1"], extra["PAC_2"] = ["L4", ""], ["", "X1"]            # L4 - null, null - X1 (X1 - X2 is the island)
    t["SSDBT"] = pd.concat([t["SSDBT"], extra], ignore_index=True)
    net, rep = build_lv_network(t, "T1", OPT)
    assert _issues(rep)["NULL_NODE"].count == 2
    assert _issues(rep)["ISLAND_NODES"].count == 2 and len(net.load) == 5     # X2 consumer still unreached
    assert len(net.line) == 5


def test_quality_error_when_the_service_drop_layer_is_absent(src) -> None:
    t = read_tables(src)
    del t["RAMLIG"]
    net, rep = build_lv_network(t, "T1", BuildOptions(mv_kv=13.8, load_factor=0.5, vk_percent=4.5,
                                                     max_dropped_load_share=0.9))
    assert rep.quality.has_errors and _issues(rep)["SERVICE_DROP_LAYER_MISSING"].severity == "error"
    assert len(net.load) == 4                                           # U5 hung on a service drop


def test_quality_flags_equipment_impedance_but_keeps_the_published_number(src, tmp_path) -> None:
    net, rep = build_lv_network(read_tables(src), "T1", OPT)
    issue = _issues(rep)["TRANSFORMER_IMPEDANCE_FROM_EQUIPMENT"]
    assert "unit unverified" in issue.detail and "1.47 %" in issue.detail   # copper losses (1400-300)/75000
    assert net.trafo["vkr_percent"].iloc[0] == pytest.approx(1.5)           # unchanged
    _, rep = build_lv_network(read_tables(fx.write(tmp_path / "noeq", with_equipment=False)), "T1", OPT)
    assert "TRANSFORMER_IMPEDANCE_FROM_EQUIPMENT" not in _issues(rep)


def test_quality_states_the_balanced_equivalent_limitation(src) -> None:
    _, rep = build_lv_network(read_tables(src), "T1", OPT)
    assert rep.quality.stats["phase_loads"] == {"1": 3, "2": 1, "3": 1}
    text = _issues(rep)["BALANCED_EQUIVALENT"].detail
    assert text == BALANCED_LIMITATION
    assert "neutral" in text and "phase letters" in text and "over-estimates hosting capacity" in text
    assert _issues(rep)["PHASE_SHARE"].count == 4                         # single- plus two-phase loads


def test_build_is_deterministic_and_independent_of_row_order(src) -> None:
    def build(tables):
        net, rep = build_lv_network(tables, "T1", OPT)
        return pp.to_json(net), json.dumps(rep.to_dict(), sort_keys=True)

    first = build(read_tables(src))
    assert build(read_tables(src)) == first                                  # same input, same output
    shuffled = {name: df.sample(frac=1.0, random_state=7).reset_index(drop=True)
                for name, df in read_tables(src).items()}
    assert any(not shuffled[n].equals(df) for n, df in read_tables(src).items())
    assert build(shuffled) == first                                          # row order does not matter


def _lv_volts(net) -> set[float]:
    return set(net.bus.loc[net.bus["vn_kv"] < 1.0, "vn_kv"]) | set(net.trafo["vn_lv_kv"])


def test_voltage_level_380_220(src) -> None:
    net, rep = build_lv_network(read_tables(src), "T1", OPT)            # TEN_LIN_SE 0.38, FAS_CON_S ABCN
    assert _lv_volts(net) == {0.38}
    st = rep.quality.stats
    assert st["voltage_level"] == "380/220" and st["nominal_line_line_v"] == 380 and st["nominal_phase_neutral_v"] == 220
    assert st["annex_table"] == "Annex 8.A, Table 5" and st["default_base"] == "line_line"
    assert "380/220 V system" in _issues(rep)["VOLTAGE_LEVEL"].detail
    # default: the line-line column (350-399 / 331-403 V), exact on the 380 V bus: vm_pu = V_LL / vn_kv
    ll = criterion_from_dict(json.loads((CRITERIA / "prodist_m8_380v.json").read_text(encoding="utf-8")))
    assert level_for_line_line_kv(0.38).criterion() == st["criterion_line_line"] == ll.name
    bus_v = float(net.bus.loc[net.bus["vn_kv"] < 1.0, "vn_kv"].iloc[0]) * 1000.0       # 380 V
    assert bus_v == 380.0 and _band_volts(ll, bus_v / 1000.0) == pytest.approx((350, 399, 331, 403))
    # the phase-neutral column is an explicit option and an approximation on this pu scale
    pn = get_criterion(st["criterion_phase_neutral"])
    assert level_for_line_line_kv(0.38).criterion("phase_neutral") == pn.name == "prodist_m8_drp_drc"
    assert _band_volts(pn, 0.220) == pytest.approx((202, 231, 191, 233))                # exact on a 220 V base ...
    lo_v = pn.adequate_lo_pu * bus_v / math.sqrt(3.0)                                  # ... but on vm_pu of the 380 V
    assert lo_v == pytest.approx(201.4, abs=0.05) and abs(lo_v - 202.0) > 0.5          # bus it reads 201.4 V, not 202 V
    assert st["phase_neutral_pu_error_percent"] == pytest.approx(0.28, abs=0.005)
    assert "approximate" in _issues(rep)["VOLTAGE_LEVEL"].detail
    assert "CONSUMER_VOLTAGE_CODE_MISMATCH" not in _issues(rep)          # 10 (220 V) and 15 (380 V) only


def test_voltage_level_220_127(src) -> None:
    opt = BuildOptions(mv_kv=13.8, lv_kv=0.22, load_factor=0.5, vk_percent=4.5)
    net, rep = build_lv_network(read_tables(src), "T3", opt)            # TEN_LIN_SE 0.22, FAS_CON_S ABCN
    assert _lv_volts(net) == {0.22} and len(net.load) == 2
    st = rep.quality.stats
    assert st["voltage_level"] == "220/127" and st["nominal_line_line_v"] == 220 and st["nominal_phase_neutral_v"] == 127
    assert st["annex_table"] == "Annex 8.A, Table 4" and st["default_base"] == "line_line"
    assert "220/127 V system" in _issues(rep)["VOLTAGE_LEVEL"].detail
    # default: the line-line column (202-231 / 191-233 V), the built-in criterion, exact on the 220 V bus
    ll = get_criterion(st["criterion_line_line"])
    assert level_for_line_line_kv(0.22).criterion() == st["criterion_line_line"] == "prodist_m8_drp_drc"
    bus_v = float(net.bus.loc[net.bus["vn_kv"] < 1.0, "vn_kv"].iloc[0]) * 1000.0       # 220 V
    assert bus_v == 220.0 and _band_volts(ll, bus_v / 1000.0) == pytest.approx((202, 231, 191, 233))
    # phase-neutral column (117-133 / 110-135 V on 127 V): explicit option, 0.013 % off on this pu scale
    pn = criterion_from_dict(json.loads((CRITERIA / "prodist_m8_127v.json").read_text(encoding="utf-8")))
    assert level_for_line_line_kv(0.22).criterion("phase_neutral") == st["criterion_phase_neutral"] == pn.name
    assert _band_volts(pn, 0.127) == pytest.approx((117, 133, 110, 135))
    assert pn.adequate_lo_pu * bus_v / math.sqrt(3.0) == pytest.approx(117.0, abs=0.05)
    assert st["phase_neutral_pu_error_percent"] == pytest.approx(0.0134, abs=0.0005)
    assert "CONSUMER_VOLTAGE_CODE_MISMATCH" not in _issues(rep)          # 6 (127 V) and 10 (220 V) only
    assert "unverified" in LEVELS[1].consumer_codes_status


def test_consumer_voltage_codes_outside_the_level_are_reported(src) -> None:
    t = read_tables(src)
    t["UCBT_tab"].loc[t["UCBT_tab"]["COD_ID"] == "U5", "TEN_FORN"] = "6"      # code 6 (127 V, unverified) on a 380/220 V feeder
    _, rep = build_lv_network(t, "T1", OPT)
    issue = _issues(rep)["CONSUMER_VOLTAGE_CODE_MISMATCH"]
    assert issue.count == 1 and "380/220" in issue.detail
    t = read_tables(src)
    t["UCBT_tab"].loc[t["UCBT_tab"]["COD_ID"] == "U10", "TEN_FORN"] = "15"    # code 15 (seen in one file as 380 V) on a 220/127 V feeder
    _, rep = build_lv_network(t, "T3", BuildOptions(mv_kv=13.8, lv_kv=0.22, load_factor=0.5, vk_percent=4.5))
    assert _issues(rep)["CONSUMER_VOLTAGE_CODE_MISMATCH"].count == 1 and "unverified" in _issues(rep)[
        "CONSUMER_VOLTAGE_CODE_MISMATCH"].detail


def _mismatch_count(src, link: str, consumer: str, code: str, opt: BuildOptions) -> int:
    t = read_tables(src)
    t["UCBT_tab"].loc[t["UCBT_tab"]["COD_ID"] == consumer, "TEN_FORN"] = code
    _, rep = build_lv_network(t, link, opt)
    issue = _issues(rep).get("CONSUMER_VOLTAGE_CODE_MISMATCH")
    return issue.count if issue else 0


def test_ten_forn_volts_table_matches_the_manual() -> None:
    assert {c: TEN_FORN_VOLTS[c] for c in ("2", "6", "10", "11", "13", "14", "15", "17", "22")} == {
        "2": 115.0, "6": 127.0, "10": 220.0, "11": 230.0, "13": 240.0, "14": 254.0, "15": 380.0, "17": 440.0,
        "22": 1000.0}
    assert sorted(TEN_FORN_VOLTS, key=int) == [str(i) for i in range(24)] and TEN_FORN_VOLTS["9"] == 216.5
    assert ten_forn_volts(" 15 ") == 380.0 and ten_forn_volts("99") is None


@pytest.mark.parametrize(("code", "volts"), [
    ("103", 11000.0), ("104", 11500.0), ("105", 13000.0), ("106", 20000.0),
    ("107", 68000.0), ("108", 85000.0), ("109", 440000.0),
])
def test_mv_hv_codes_of_the_current_manual_resolve_and_are_rejected_for_lv_consumers(src, code, volts) -> None:
    # Annex II 2.17.3 of revision 5 (in force 2026-03-01) adds 103..109 (11, 11.5, 13, 20, 68, 85, 440 kV).
    assert ten_forn_volts(code) == volts and TEN_FORN_VOLTS_MV_HV[code] == volts
    assert not LEVELS[0].accepts_consumer_code(code) and not LEVELS[1].accepts_consumer_code(code)
    assert f"{code} ({volts:g} V)" == LEVELS[0].describe_codes([code])
    assert _mismatch_count(src, "T1", "U5", code, OPT) == 1
    assert _mismatch_count(src, "T3", "U10", code, OPT_220) == 1


def test_codes_not_read_from_the_manual_stay_unknown() -> None:
    # 24..102 exist in the manual but were not compared row by row; 110 (161 kV) is only in an ANEEL SQL script.
    assert set(TEN_FORN_VOLTS) | set(TEN_FORN_VOLTS_MV_HV) == {str(i) for i in (*range(24), *range(103, 110))}
    assert all(ten_forn_volts(c) is None for c in ("24", "50", "100", "101", "102", "110", "111"))
    assert LEVELS[0].describe_codes(["24", "110"]) == "110 (not in the table), 24 (not in the table)"


def test_consumer_codes_status_cites_the_current_manual_and_keeps_the_type_unverified() -> None:
    for level in LEVELS:
        status = level.consumer_codes_status
        assert "revision 5" in status and "2026-03-01" in status and "rev 2" not in status
        assert "type per code inferred and unverified" in status


def test_consumer_codes_are_derived_from_the_table() -> None:
    assert LEVELS[0].consumer_codes == ("10", "15") and LEVELS[1].consumer_codes == ("6", "10")


@pytest.mark.parametrize("code", ["15", "10"])
def test_380_220_accepts_line_line_and_phase_neutral_codes(src, code) -> None:
    assert _mismatch_count(src, "T1", "U5", code, OPT) == 0


@pytest.mark.parametrize("code", ["10", "6"])
def test_220_127_accepts_line_line_and_phase_neutral_codes(src, code) -> None:
    assert _mismatch_count(src, "T3", "U10", code, OPT_220) == 0


@pytest.mark.parametrize("code", ["6", "14", "22", "99"])
def test_380_220_rejects_codes_of_other_voltages_and_unknown_codes(src, code) -> None:
    assert _mismatch_count(src, "T1", "U5", code, OPT) == 1


def test_mismatch_message_lists_the_volts_of_the_offending_codes(src) -> None:
    t = read_tables(src)
    t["UCBT_tab"].loc[t["UCBT_tab"]["COD_ID"] == "U5", "TEN_FORN"] = "22"
    t["UCBT_tab"].loc[t["UCBT_tab"]["COD_ID"] == "U2", "TEN_FORN"] = "99"
    _, rep = build_lv_network(t, "T1", OPT)
    issue = _issues(rep)["CONSUMER_VOLTAGE_CODE_MISMATCH"]
    assert issue.count == 2 and "22 (1000 V)" in issue.detail and "99 (not in the table)" in issue.detail
    assert "manual revision 5" in issue.detail


def test_lv_kv_must_agree_with_the_transformer_secondary(src) -> None:
    with pytest.raises(BdgdBuildError, match=r"pass lv_kv=0\.22"):
        build_lv_network(read_tables(src), "T3", OPT)                    # 0.38 asked, 0.22 in the data
    with pytest.raises(BdgdBuildError, match=r"pass lv_kv=0\.38"):
        build_lv_network(read_tables(src), "T1", BuildOptions(mv_kv=13.8, lv_kv=0.22, load_factor=0.5, vk_percent=4.5))


def test_unsupported_level_and_single_phase_transformer_are_reported_not_guessed(src) -> None:
    t = read_tables(src)
    t["UNTRMT"].loc[t["UNTRMT"]["COD_ID"] == "T2", "TEN_LIN_SE"] = "0.44"      # 440/220 V: no table selected
    _, rep = build_lv_network(t, "T2", BuildOptions(mv_kv=13.8, lv_kv=0.44, load_factor=0.5, vk_percent=4.5))
    assert "VOLTAGE_LEVEL_UNSUPPORTED" in _issues(rep) and rep.quality.stats["voltage_level"] is None
    t = read_tables(src)
    t["UNTRMT"].loc[t["UNTRMT"]["COD_ID"] == "T3", "FAS_CON_S"] = "AN"         # single-phase secondary
    _, rep = build_lv_network(t, "T3", BuildOptions(mv_kv=13.8, lv_kv=0.22, load_factor=0.5, vk_percent=4.5))
    assert "SECONDARY_VOLTAGE_NOT_CHECKED" in _issues(rep) and rep.quality.stats["voltage_level"] == "220/127"


def test_secondary_voltage_absent_from_an_older_export_falls_back_to_lv_kv(src) -> None:
    t = read_tables(src)
    t["UNTRMT"] = t["UNTRMT"].drop(columns=["TEN_LIN_SE", "FAS_CON_S"])
    _, rep = build_lv_network(t, "T1", OPT)
    assert "SECONDARY_VOLTAGE_NOT_IN_DATA" in _issues(rep) and rep.quality.stats["voltage_level"] == "380/220"


def test_transformer_impedance_sources(src, tmp_path) -> None:
    net, rep = build_lv_network(read_tables(src), "T1", OPT)
    assert net.trafo["vkr_percent"].iloc[0] == pytest.approx(1.5)
    assert net.trafo["vk_percent"].iloc[0] == pytest.approx(np.hypot(1.5, 3.2))
    d = fx.write(tmp_path / "noeq", with_equipment=False)
    net, rep = build_lv_network(read_tables(d), "T1", OPT)
    assert net.trafo["vkr_percent"].iloc[0] == pytest.approx((1400 - 300) / 75000 * 100)   # copper losses
    assert net.trafo["vk_percent"].iloc[0] == 4.5
    with pytest.raises(BdgdBuildError, match="vk_percent"):
        build_lv_network(read_tables(d), "T1", BuildOptions(mv_kv=13.8, load_factor=0.5))


def test_no_silent_defaults(src, tmp_path) -> None:
    with pytest.raises(BdgdBuildError, match="load_factor"):
        build_lv_network(read_tables(src), "T1", BuildOptions(mv_kv=13.8, vk_percent=4.5))
    with pytest.raises(BdgdBuildError, match="not found"):
        build_lv_network(read_tables(src), "nope", OPT)
    t = read_tables(src)
    t["SSDBT"].loc[t["SSDBT"]["COD_ID"] == "S3", "TIP_CND"] = "ZZ"
    with pytest.raises(BdgdBuildError, match="conductor"):
        build_lv_network(t, "T1", OPT)
    _, rep = build_lv_network(t, "T1", BuildOptions(mv_kv=13.8, load_factor=0.5, vk_percent=4.5,
                                                    default_conductor=(1.0, 0.1, 100.0)))
    assert any("default conductor" in a for a in rep.assumptions)


def test_too_much_unattached_load_is_an_error(src) -> None:
    t = read_tables(src)
    t["UCBT_tab"].loc[t["UCBT_tab"]["COD_ID"] == "U1", "PAC"] = "Q1"     # the largest consumer, off-network
    with pytest.raises(BdgdBuildError, match="not in the LV network"):
        build_lv_network(t, "T1", OPT)


def test_save_register_and_run_a_study(src, tmp_path) -> None:
    net, rep = build_lv_network(read_tables(src), "T1", OPT)
    out = tmp_path / "net" / "br_feeder.json"
    meta = json.loads(save_network(net, rep, out, source_label="synthetic test export").read_text(encoding="utf-8"))
    assert meta["default_framework"] == "prodist_m8_bt" and meta["voltage_levels_kv"] == [0.38]
    assert "synthetic test export" in meta["citation"] and meta["build_report"]["counts"]["loads"] == 5
    assert meta["build_report"]["quality"]["dataset"] == "bdgd_lv_feeder"
    assert any(i["code"] == "UNMATCHED_CONSUMER" for i in meta["build_report"]["quality"]["issues"])
    try:
        info = register_network_file("br_feeder_test", out)
        assert info.source.startswith("file:") and info.country == "Brazil"
        from gridsense_sim.networks import make_network
        r = find_hosting_capacity_deterministic(make_network("br_feeder_test"), "br_feeder_test")
        assert r.bounded and r.lambda_max > 0
        assert r.conditions.framework == "prodist_m8_bt"
        assert len(make_network("br_feeder_test", existing_pv="keep").sgen) == 1
    finally:
        unregister_network("br_feeder_test")
    assert "br_feeder_test" not in NETWORKS


def test_cli_inspect_list_build(src, tmp_path, capsys) -> None:
    assert bdgd_main(["inspect", str(src)]) == 0
    assert bdgd_main(["list", str(src), "--min-consumers", "1"]) == 0
    assert "T1" in capsys.readouterr().out
    out = tmp_path / "x.json"
    args = ["build", str(src), "--transformer", "T1", "--mv-kv", "13.8", "--vk-percent", "4.5",
            "--source-label", "synthetic", "--out", str(out)]
    assert bdgd_main(args) == 2                                    # no load factor: refused
    assert "load_factor" in capsys.readouterr().err
    assert bdgd_main([*args, "--load-factor", "0.5"]) == 0
    assert out.is_file() and Path(str(out) + ".meta.json").is_file()


def test_parquet_export_is_read_too(tmp_path) -> None:
    pytest.importorskip("pyarrow")
    d = fx.write(tmp_path / "pq", fmt="parquet")
    net, _ = build_lv_network(read_tables(d), "T1", OPT)
    assert len(net.load) == 5


sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))


def test_study_runner_accepts_a_network_file(src, tmp_path) -> None:
    pytest.importorskip("pyarrow")
    import run_hosting_capacity_study as study

    net, rep = build_lv_network(read_tables(src), "T1", OPT)
    out = tmp_path / "br.json"
    save_network(net, rep, out, source_label="synthetic")
    try:
        study.main(["--network", "br_runner_test", "--network-file", str(out), "--methods", "deterministic",
                    "--output-dir", str(tmp_path / "hc")])
        import pyarrow.parquet as pq
        row = pq.read_table(next((tmp_path / "hc").rglob("*.parquet"))).to_pylist()[0]
        payload = json.loads(row["raw_value"])
        assert payload["status"] == "ok" and payload["conditions"]["framework"] == "prodist_m8_bt"
        assert payload["params"]["network_source"].startswith("file:")
        assert payload["params"]["network_country"] == "Brazil"
    finally:
        unregister_network("br_runner_test")
        study.SUPPORTED_NETWORKS.pop("br_runner_test", None)
