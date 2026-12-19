"""Provenance tables (docs/characterization) and the descriptor CLI, including the BDGD path (synthetic export)."""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pandapower as pp
import pytest

import _bdgd_fixtures as fx
from gridsense_sim import characterization as ch
from gridsense_sim.bdgd import BuildOptions, build_lv_network, read_tables, save_network
from gridsense_sim.descriptors import describe_network
from gridsense_sim.networks import make_network

yaml = pytest.importorskip("yaml")
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import describe_networks as cli  # noqa: E402

OPT = BuildOptions(mv_kv=13.8, lv_kv=0.38, load_factor=0.5, vk_percent=4.5)


def _row(**over):
    row = {"component": "c", "pandapower_element": "line", "parameters_and_units": "u", "value_or_rule": "v",
           "source_reference": "s", "provenance_class": "assumed", "basis": "modeller_default", "source_version": "v1",
           "spatial_scope": "x", "validity_range": "y", "bias_direction": "unknown", "sensitivity_flag": "low",
           "simplification": "z", "verification_status": "to_verify"}
    return {**row, **over}


def _doc(*rows, source_id="toy"):
    return {"source_id": source_id, "description": "d", "rows": list(rows) or [_row()]}


def test_every_shipped_table_is_valid_and_named_after_its_source() -> None:
    files = ch.source_files()
    assert {f.stem for f in files} >= {"bdgd_converter", "cigre_lv", "kerber_landnetz", "kerber_vorstadt", "simbench",
                                       "lv_schutterwald", "ieee_european_lv"}
    for f in files:
        assert ch.summary(ch.validate_file(f))["n_rows"] > 0


def test_validation_fails_on_unknown_classes_missing_fields_and_extras() -> None:
    assert ch.validate_document(_doc(), file_stem="toy") == []
    for field, bad in (("provenance_class", "guess"), ("basis", "hearsay"), ("verification_status", "maybe"),
                       ("pandapower_element", "cable"), ("bias_direction", "up"), ("sensitivity_flag", "huge")):
        errors = ch.validate_document(_doc(_row(**{field: bad})))
        assert any(f"unknown {field}" in e for e in errors), field
    row = _row()
    del row["basis"]
    assert any("missing field 'basis'" in e for e in ch.validate_document(_doc(row)))
    assert any("unknown field 'colour'" in e for e in ch.validate_document(_doc(_row(colour="red"))))
    assert any("non-empty" in e for e in ch.validate_document(_doc(_row(value_or_rule=" "))))
    assert any("duplicate" in e for e in ch.validate_document(_doc(_row(), _row())))
    assert any("differs from the file name" in e for e in ch.validate_document(_doc(), file_stem="other"))
    assert ch.validate_document([]) and ch.validate_document({"source_id": "x"})


def test_validate_file_raises_with_every_problem(tmp_path) -> None:
    path = tmp_path / "toy.yaml"
    path.write_text(yaml.safe_dump(_doc(_row(provenance_class="guess", basis="hearsay"))), encoding="utf-8")
    with pytest.raises(ch.ProvenanceError, match="guess.*hearsay|hearsay.*guess"):
        ch.validate_file(path)
    with pytest.raises(ch.ProvenanceError, match="no provenance table"):
        ch.load_source("nope", tmp_path)


def test_coverage_fails_for_an_element_type_without_a_row() -> None:
    net = make_network("kerber_landnetz")
    table = ch.load_source("kerber_landnetz")
    assert ch.check_coverage(net, table) == []
    ch.require_coverage(net, table)
    pp.create_shunt(net, 1, q_mvar=-0.01, p_mw=0.0)                       # an element type the table does not describe
    assert ch.check_coverage(net, table) == ["shunt"]
    with pytest.raises(ch.ProvenanceError, match="shunt"):
        ch.require_coverage(net, table)
    thin = copy.deepcopy(table)
    thin["rows"] = [r for r in thin["rows"] if r["pandapower_element"] != "load"]
    assert "load" in ch.check_coverage(make_network("kerber_landnetz"), thin)
    assert "sgen" not in ch.elements_present(make_network("kerber_landnetz"))       # empty tables are not present


def test_every_loader_table_covers_its_networks() -> None:
    for key, (source_id, _) in cli.PANEL_SOURCES.items():
        net = make_network(key)
        assert ch.check_coverage(net, ch.load_source(source_id)) == [], key


def test_schema_file_is_generated_from_the_code() -> None:
    assert json.loads((ch.CHARACTERIZATION_DIR / "schema.json").read_text(encoding="utf-8")) == ch.SCHEMA
    assert cli.schema_text() == (ch.CHARACTERIZATION_DIR / "schema.json").read_text(encoding="utf-8")


def test_bdgd_table_flags_the_transformer_impedance_as_catalogue_to_verify() -> None:
    rows = ch.load_source("bdgd_converter")["rows"]
    eq = [r for r in rows if "TRANSFORMER_IMPEDANCE_FROM_EQUIPMENT" in r["value_or_rule"]]
    assert len(eq) == 1 and eq[0]["pandapower_element"] == "trafo"
    assert (eq[0]["provenance_class"], eq[0]["verification_status"]) == ("catalogue", "to_verify")


# ------------------------------------------------------------------------------------------ BDGD path
@pytest.fixture()
def bdgd_net(tmp_path):
    src = fx.write(tmp_path / "bdgd")
    net, report = build_lv_network(read_tables(src), "T1", OPT)
    path = tmp_path / "net.json"
    save_network(net, report, path, source_label="synthetic fixture")
    return net, path


def test_descriptors_run_on_a_bdgd_network_and_its_table_covers_it(bdgd_net) -> None:
    net, _ = bdgd_net
    assert ch.check_coverage(net, ch.load_source("bdgd_converter")) == []
    d = describe_network(net, {"origin": "bdgd_converter", "nominal_voltage_v": 380.0,
                               "consumer_basis": "consumer_unit", "source_setpoint_pu": 1.0})
    assert d["n_consumers"] == 5 and d["phase_origin"] == "registered"
    assert (d["phase_1_share_count"], d["phase_2_share_count"], d["phase_3_share_count"]) == (0.6, 0.2, 0.2)
    assert d["length_service_drops_km"] > 0 and d["service_drop_rule"] == "tag"
    assert d["length_main_km"] + d["length_service_drops_km"] == pytest.approx(d["length_total_km"])
    assert d["radial"] and d["transformer_kva"] == pytest.approx(net.trafo["sn_mva"].iloc[0] * 1000)


def test_cli_refuses_bdgd_output_outside_data_and_writes_inside(bdgd_net, tmp_path, monkeypatch) -> None:
    _, path = bdgd_net
    fake_root = tmp_path / "repo"
    (fake_root / "data").mkdir(parents=True)
    monkeypatch.setattr(cli, "ROOT", fake_root)
    args = ["--file", str(path), "--origin", "bdgd_converter", "--nominal-voltage-v", "380"]
    assert cli.main(args + ["--out", str(tmp_path / "elsewhere.json")]) == 2
    assert not (tmp_path / "elsewhere.json").exists()
    inside = fake_root / "data" / "characterization" / "bdgd.json"
    assert cli.main(args + ["--out", str(inside)]) == 0
    result = json.loads(inside.read_text(encoding="utf-8"))["results"][0]
    assert result["status"] == "ok" and result["descriptors"]["n_consumers"] == 5
    assert cli.main(["--file", str(path), "--origin", "bdgd_converter", "--nominal-voltage-v", "380"]) == 0
    assert (fake_root / "data" / "characterization").is_dir()            # the default output is under data/


def test_cli_panel_run_skips_multi_transformer_networks_and_validates(tmp_path, capsys) -> None:
    out = tmp_path / "panel.json"
    assert cli.main(["--networks", "cigre_lv", "kerber_landnetz", "--out", str(out)]) == 0
    status = {r["network"]: r["status"] for r in json.loads(out.read_text(encoding="utf-8"))["results"]}
    assert status == {"cigre_lv": "skipped", "kerber_landnetz": "ok"}
    assert cli.main(["--validate-provenance"]) == 0
    assert cli.main(["--networks", "case14"]) == 2
