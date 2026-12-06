"""BDGD command line error paths, schema files and voltage-base selection (synthetic fixture)."""

from __future__ import annotations

import json

import _bdgd_fixtures as fx
import pytest
from gridsense_sim.bdgd import BdgdSchema
from gridsense_sim.bdgd.cli import main as bdgd_main
from gridsense_sim.bdgd.voltage import LEVELS


def test_schema_file_overrides_known_keys_and_rejects_unknown_ones(tmp_path) -> None:
    good = tmp_path / "ok.json"
    good.write_text(json.dumps({"curve_day_type": "DIA"}), encoding="utf-8")
    assert BdgdSchema.from_json(good).curve_day_type == "DIA"
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"not_a_schema_key": 1}), encoding="utf-8")
    with pytest.raises(ValueError, match="Unknown schema key"):
        BdgdSchema.from_json(bad)


def test_voltage_level_picks_the_requested_base() -> None:
    level = LEVELS[0]
    assert level.criterion("phase_neutral") == level.criterion_phase_neutral
    assert level.criterion("line_line") == level.criterion_line_line == level.criterion()
    with pytest.raises(ValueError, match="base must be"):
        level.criterion("delta")


def test_inspect_flags_a_missing_required_layer_and_lists_columns(tmp_path, capsys) -> None:
    src = fx.write(tmp_path / "bdgd")
    assert bdgd_main(["inspect", str(src), "--columns"]) == 0
    full = capsys.readouterr().out
    assert "required" in full and "    " in full  # --columns prints the column names
    (src / "UNTRMT.csv").unlink()  # a required layer
    assert bdgd_main(["inspect", str(src)]) == 1
    assert "MISSING" in capsys.readouterr().out


def test_cli_reports_unreadable_sources_and_bad_schema_files(tmp_path, capsys) -> None:
    assert bdgd_main(["list", str(tmp_path / "does_not_exist")]) == 2
    assert capsys.readouterr().err.startswith("error:")
    src = fx.write(tmp_path / "bdgd")
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"nope": 1}), encoding="utf-8")
    assert bdgd_main(["inspect", str(src), "--schema", str(bad)]) == 2
    assert "Unknown schema key" in capsys.readouterr().err
