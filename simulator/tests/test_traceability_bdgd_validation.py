"""source=bdgd-validation trace tags and the provenance of the BDGD cross-check report (item A2).

OpenDSS is never solved here: the report is assembled from a fake comparison, and the script is imported with
a stand-in ``opendssdirect`` module so the native library is not loaded.
"""

from __future__ import annotations

import json
import sys
import types
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
sys.path.insert(0, str(SCRIPTS))

import check_traceability as ct  # noqa: E402

from gridsense_sim.provenance import Provenance  # noqa: E402

COMMIT = "b" * 40
FEEDER = {"feeder": "bdgd_x", "n_buses": 47, "n_lines": 45, "n_trafos": 1, "n_loads": 311, "status": "ok",
          "max_abs_dv_pu": 1.93e-05, "bus_of_max_dv": 3, "state_of_max_dv": "no_pv",
          "hosting_capacity": {"percent_difference": 0.0, "status_pandapower": "ok", "status_opendss": "ok"},
          "batched_vs_opendss": {"max_abs_dv_pu": 2.0e-05}}
SETTINGS = {"framework": None, "nominal_pair": "127/220", "load_scale": 0.25, "search_tolerance": 0.01,
            "states": ["no_pv"], "opendssdirect": "x", "pandapower": "y"}


@pytest.fixture(scope="module")
def script():
    """The script module, imported with a fake ``opendssdirect`` and without leaving it behind in sys.modules."""
    before = set(sys.modules)
    saved = sys.modules.get("opendssdirect")
    sys.modules["opendssdirect"] = types.ModuleType("opendssdirect")
    try:
        import validate_bdgd_against_opendss as module
    finally:
        if saved is None:
            sys.modules.pop("opendssdirect", None)
        else:
            sys.modules["opendssdirect"] = saved
        for name in set(sys.modules) - before:       # modules that bound the fake: let the next importer load its own
            if name.startswith(("gridsense_sim.validation", "validate_bdgd_against_opendss", "validate_against_opendss")):
                del sys.modules[name]
    return module


def _prov(commit: str | None = COMMIT, dirty: bool | None = False, at: str = "2026-12-23T10:00:00+00:00") -> Provenance:
    return Provenance(git_commit=commit, git_dirty=dirty, git_untracked_files=0, python="3.12.0", platform="test",
                      packages={"pandapower": "3.5.6"}, collected_at=at)


def _report(script, prov: Provenance | None = None, **feeder_overrides) -> dict:
    feeder = {**FEEDER, **feeder_overrides, "hosting_capacity": {**FEEDER["hosting_capacity"]}}
    return script.add_provenance(script.build_report([feeder], dict(SETTINGS), 1e-3), prov or _prov())


def _write(tmp_path: Path, report: dict, name: str = "bdgd_t.json") -> Path:
    out = tmp_path / "validation"
    out.mkdir(exist_ok=True)
    (out / name).write_text(json.dumps(report, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    return out


def _check(tmp_path: Path, out: Path, text: str, capsys) -> tuple[int, str]:
    doc = tmp_path / "doc.md"
    doc.write_text(text + "\n", encoding="utf-8")
    code = ct.main(["--results", str(out), "--docs", str(doc), "--protocol-dir", str(tmp_path / "none")])
    return code, capsys.readouterr().err


def _tag(field: str, name: str = "bdgd_t.json") -> str:
    return "{{trace source=bdgd-validation file=%s field=%s}}" % (name, field)


# --- the report writer ------------------------------------------------------------------------------------

def test_report_keeps_its_body_and_adds_the_provenance_block(script) -> None:
    body = script.build_report([dict(FEEDER)], dict(SETTINGS), 1e-3)
    report = _report(script)
    assert {k: v for k, v in report.items() if k != "provenance"} == body
    prov = report["provenance"]
    assert prov["git_commit"] == COMMIT and prov["git_dirty"] is False and prov["device"] == "cpu"
    assert prov["generated_utc"] == "2026-12-23T10:00:00+00:00" and "collected_at" not in prov
    assert prov["tool"].endswith("validate_bdgd_against_opendss.py") and prov["tool_version"]
    assert prov["report_sha256"] == script.report_body_sha256(body)


def test_report_hash_is_reproducible_and_ignores_the_provenance_block(script) -> None:
    a = _report(script, _prov(at="2026-12-23T10:00:00+00:00"))
    b = _report(script, _prov(commit="c" * 40, dirty=True, at="2027-01-01T00:00:00+00:00"))
    assert a["provenance"] != b["provenance"]
    assert a["provenance"]["report_sha256"] == b["provenance"]["report_sha256"]
    assert len(a["provenance"]["report_sha256"]) == 64


def test_report_hash_changes_with_a_value_of_the_body(script) -> None:
    a = _report(script)
    b = _report(script, max_abs_dv_pu=1.94e-05)
    assert a["provenance"]["report_sha256"] != b["provenance"]["report_sha256"]


def test_script_and_checker_define_the_hash_alike(script) -> None:
    report = _report(script)
    assert ct.report_body_sha256(report) == script.report_body_sha256(report) == report["provenance"]["report_sha256"]
    reread = json.loads(json.dumps(report, indent=1, sort_keys=True))        # the file round trip keeps the hash
    assert ct.report_body_sha256(reread) == report["provenance"]["report_sha256"]


def test_main_writes_the_provenance_into_the_json_file(script, tmp_path, monkeypatch, capsys) -> None:
    """The file layout: every existing top-level key stays, ``provenance`` is added; exit code 0."""
    report = _report(script)
    monkeypatch.setattr(script, "run", lambda args: (report, "text\n"))
    out = tmp_path / "r" / "out.json"
    assert script.main(["--out", str(out)]) == 0
    written = json.loads(out.read_text(encoding="utf-8"))
    assert set(written) == {"schema", "limitation", "settings", "feeders", "summary", "provenance"}
    assert written["provenance"]["git_commit"] == COMMIT
    assert "feeders" in written and written["feeders"][0]["max_abs_dv_pu"] == FEEDER["max_abs_dv_pu"]
    assert capsys.readouterr().out.strip() == "text"


# --- the resolver -----------------------------------------------------------------------------------------

def test_values_of_a_report_resolve(script, tmp_path, capsys) -> None:
    out = _write(tmp_path, _report(script))
    text = (f"dV 1.9e-05 {_tag('feeders.0.max_abs_dv_pu')}, difference 0.0 "
            f"{_tag('feeders.0.hosting_capacity.percent_difference')}, worst 1.9e-05 "
            f"{_tag('summary.worst_max_abs_dv_pu')}.")
    code, err = _check(tmp_path, out, text, capsys)
    assert code == 0 and err == ""


def test_a_report_written_by_the_script_resolves(script, tmp_path, monkeypatch, capsys) -> None:
    monkeypatch.setattr(script, "run", lambda args: (_report(script), "text\n"))
    out = tmp_path / "validation" / "bdgd_t.json"
    assert script.main(["--out", str(out)]) == 0
    code, err = _check(tmp_path, out.parent, f"dV 1.9e-05 {_tag('feeders.0.max_abs_dv_pu')}.", capsys)
    assert code == 0, err


@pytest.mark.parametrize("text, expected", [
    (f"dV 2.0e-05 {_tag('feeders.0.max_abs_dv_pu')}", "text says 2.0e-05 but the report has feeders.0.max_abs_dv_pu"),
    (f"dV 1.9e-04 {_tag('feeders.0.max_abs_dv_pu')}", "text says 1.9e-04"),
    (f"x 0.1 {_tag('feeders.0.hosting_capacity.percent_difference')}", "text says 0.1 but"),
])
def test_a_value_that_differs_from_the_report_fails(script, tmp_path, capsys, text, expected) -> None:
    out = _write(tmp_path, _report(script))
    code, err = _check(tmp_path, out, text + ".", capsys)
    assert code == 1 and expected in err


def test_a_missing_report_file_fails(script, tmp_path, capsys) -> None:
    out = _write(tmp_path, _report(script))
    code, err = _check(tmp_path, out, f"dV 1.9e-05 {_tag('feeders.0.max_abs_dv_pu', 'nope.json')}.", capsys)
    assert code == 1 and "'nope.json' not found in the result directories" in err


@pytest.mark.parametrize("field", ["feeders.0.no_such_field", "feeders.3.max_abs_dv_pu", "feeders.max_abs_dv_pu",
                                   "feeders.0.status", "feeders.0.bus_of_max_dv.x"])
def test_a_missing_or_non_numeric_field_fails(script, tmp_path, capsys, field) -> None:
    out = _write(tmp_path, _report(script))
    code, err = _check(tmp_path, out, f"dV 1.9e-05 {_tag(field)}.", capsys)
    assert code == 1 and "is not a number in the report" in err


def test_a_tag_without_file_or_field_fails(script, tmp_path, capsys) -> None:
    out = _write(tmp_path, _report(script))
    code, err = _check(tmp_path, out, "dV 1.9e-05 {{trace source=bdgd-validation file=bdgd_t.json}}.", capsys)
    assert code == 1 and "needs file= and field=" in err


def test_a_file_name_with_a_path_fails(script, tmp_path, capsys) -> None:
    out = _write(tmp_path, _report(script))
    code, err = _check(tmp_path, out, f"dV 1.9e-05 {_tag('feeders.0.max_abs_dv_pu', '../validation/bdgd_t.json')}.", capsys)
    assert code == 1 and "bare file name" in err


def _without(report: dict, key: str) -> dict:
    return {**report, "provenance": {k: v for k, v in report["provenance"].items() if k != key}}


@pytest.mark.parametrize("key, expected", [
    ("git_commit", "report has no provenance.git_commit"),
    ("device", "report has no provenance.device"),
    ("report_sha256", "report has no provenance.report_sha256"),
    ("git_dirty", "report has no provenance.git_dirty"),
])
def test_a_report_without_provenance_fields_fails(script, tmp_path, capsys, key, expected) -> None:
    out = _write(tmp_path, _without(_report(script), key))
    code, err = _check(tmp_path, out, f"dV 1.9e-05 {_tag('feeders.0.max_abs_dv_pu')}.", capsys)
    assert code == 1 and expected in err


def test_a_report_with_a_null_commit_fails(script, tmp_path, capsys) -> None:
    out = _write(tmp_path, _report(script, _prov(commit=None, dirty=None)))      # git missing at the run: no trace
    code, err = _check(tmp_path, out, f"dV 1.9e-05 {_tag('feeders.0.max_abs_dv_pu')}.", capsys)
    assert code == 1 and "provenance.git_commit" in err and "dirty tree" in err


def test_a_report_without_the_provenance_block_fails(script, tmp_path, capsys) -> None:
    report = {k: v for k, v in _report(script).items() if k != "provenance"}      # a report of the old script
    out = _write(tmp_path, report)
    code, err = _check(tmp_path, out, f"dV 1.9e-05 {_tag('feeders.0.max_abs_dv_pu')}.", capsys)
    assert code == 1 and "provenance.git_commit" in err and "provenance.report_sha256" in err


def test_a_report_from_a_dirty_tree_fails(script, tmp_path, capsys) -> None:
    out = _write(tmp_path, _report(script, _prov(dirty=True)))
    code, err = _check(tmp_path, out, f"dV 1.9e-05 {_tag('feeders.0.max_abs_dv_pu')}.", capsys)
    assert code == 1 and "dirty tree (git_dirty = True)" in err


def test_a_report_edited_after_the_run_fails(script, tmp_path, capsys) -> None:
    report = _report(script)
    report["feeders"][0]["max_abs_dv_pu"] = 2.0e-05                     # the text below then agrees with the edit
    out = _write(tmp_path, report)
    code, err = _check(tmp_path, out, f"dV 2.0e-05 {_tag('feeders.0.max_abs_dv_pu')}.", capsys)
    assert code == 1 and "no longer matches provenance.report_sha256" in err


def test_a_report_that_is_not_json_fails(tmp_path, capsys) -> None:
    out = tmp_path / "validation"
    out.mkdir()
    (out / "bdgd_t.json").write_text("{not json", encoding="utf-8")
    code, err = _check(tmp_path, out, f"dV 1.9e-05 {_tag('feeders.0.max_abs_dv_pu')}.", capsys)
    assert code == 1 and "is not valid JSON" in err


# --- the run-to-run comparison used by test_validation_bdgd_opendss.py (exercised here without OpenDSS) -------

def _pair(script) -> tuple[dict, dict]:
    return _report(script, _prov(at="2026-12-23T10:00:00+00:00")), _report(script, _prov(at="2026-12-23T10:05:00+00:00"))


def test_two_runs_with_equal_bodies_and_different_timestamps_agree(script) -> None:
    from _bdgd_report_compare import assert_runs_agree

    a, b = _pair(script)
    assert a["provenance"]["generated_utc"] != b["provenance"]["generated_utc"]
    assert_runs_agree(a, b)


def test_two_runs_with_different_bodies_do_not_agree(script) -> None:
    from _bdgd_report_compare import assert_runs_agree

    a = _report(script)
    b = _report(script, max_abs_dv_pu=1.94e-05)          # hash recomputed by the writer: only the body comparison fails
    with pytest.raises(AssertionError, match="bodies differ"):
        assert_runs_agree(a, b)


def test_a_run_without_provenance_does_not_agree(script) -> None:
    from _bdgd_report_compare import assert_runs_agree

    a, b = _pair(script)
    with pytest.raises(AssertionError, match="no provenance block"):
        assert_runs_agree(a, {k: v for k, v in b.items() if k != "provenance"})
    with pytest.raises(AssertionError, match="provenance lacks"):
        assert_runs_agree(a, _without(b, "tool_version"))


def test_a_stale_hash_or_another_provenance_difference_does_not_agree(script) -> None:
    from _bdgd_report_compare import assert_runs_agree

    a, b = _pair(script)
    stale = {**b, "provenance": {**b["provenance"], "report_sha256": "0" * 64}}
    with pytest.raises(AssertionError, match="not the hash of the body"):
        assert_runs_agree(a, stale)
    other_commit = {**b, "provenance": {**b["provenance"], "git_commit": "c" * 40}}
    with pytest.raises(AssertionError, match="git_commit"):
        assert_runs_agree(a, other_commit)


def test_a_timestamp_in_the_body_does_not_agree(script) -> None:
    from _bdgd_report_compare import assert_runs_agree

    a, b = (script.add_provenance({**script.build_report([dict(FEEDER)], dict(SETTINGS), None), "generated_at": "x"},
                                  _prov()) for _ in range(2))
    with pytest.raises(AssertionError, match="timestamp or commit"):
        assert_runs_agree(a, b)
