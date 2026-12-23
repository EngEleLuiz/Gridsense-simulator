"""scripts/check_traceability.py: cited numbers must map to a fully traced result row (A2)."""

from __future__ import annotations

import hashlib
import json
import re
import shlex
import sys
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

import check_traceability as ct

PROTOCOL = b'{"id": "protocol-t"}'


def _results(tmp_path: Path, *, device: str | None = "cpu", commit: str | None = "a" * 40,
             sha: str | None = None, marker_commit: str | None = "same", protocol: str = "protocol-t",
             lam: float = 1.574, stamp: str = "2026-01-01T00:00:00", extra: dict | None = None) -> tuple[Path, Path]:
    pdir = tmp_path / "protocol"
    pdir.mkdir(exist_ok=True)
    (pdir / f"{protocol}.json").write_bytes(PROTOCOL)
    out = tmp_path / f"out-{protocol}"
    (out / "_runs").mkdir(parents=True)
    payload = {"lambda_max": lam, "params": {"run_label": f"{protocol}/D-x"}, "provenance": {"git_commit": commit}}
    if device:
        payload["device"] = device
    payload.update(extra or {})
    pq.write_table(pa.Table.from_pylist([{"method": "deterministic", "run_timestamp": stamp,
                                          "raw_value": json.dumps(payload)}]), out / "rows.parquet")
    marker = {"protocol_id": protocol, "protocol_sha256": sha or hashlib.sha256(PROTOCOL).hexdigest()}
    if marker_commit is not None:
        marker["commit"] = commit if marker_commit == "same" else marker_commit
    (out / "_runs" / "D-x.json").write_text(json.dumps(marker), encoding="utf-8")
    return out, pdir


def _doc(tmp_path: Path, text: str) -> Path:
    doc = tmp_path / "doc.md"
    doc.write_text(text, encoding="utf-8")
    return doc


def _run(out: Path, pdir: Path, doc: Path, *extra: str) -> int:
    return ct.main(["--results", str(out), "--docs", str(doc), "--protocol-dir", str(pdir), *extra])


TAG = "{{trace protocol=protocol-t run=D-x method=deterministic field=lambda_max}}"


def test_traced_number_passes(tmp_path) -> None:
    out, pdir = _results(tmp_path)
    assert _run(out, pdir, _doc(tmp_path, f"Capacity is 1.57 per unit {TAG}.")) == 0


@pytest.mark.parametrize("kwargs, text, expected", [
    ({}, f"Capacity is 1.60 {TAG}.", "text says 1.60"),                       # hand-typed / stale number
    ({"device": None}, f"Capacity is 1.57 {TAG}.", "no device"),
    ({"commit": None}, f"Capacity is 1.57 {TAG}.", "no provenance.git_commit"),
    ({"sha": "f" * 64}, f"Capacity is 1.57 {TAG}.", "no longer matches"),      # protocol edited after the run
    ({}, "Capacity is 1.57 {{trace protocol=protocol-t run=D-y method=deterministic field=lambda_max}}.",
     "no result row"),
    ({}, "Capacity is 1.57 {{trace run=D-x method=deterministic field=lambda_max}}.", "needs protocol="),
    ({"marker_commit": None}, f"Capacity is 1.57 {TAG}.", "run marker has no commit"),   # nothing to match against
    ({"marker_commit": "b" * 40}, f"Capacity is 1.57 {TAG}.", "differs from the run marker"),
])
def test_untraceable_number_fails(tmp_path, capsys, kwargs, text, expected) -> None:
    out, pdir = _results(tmp_path, **kwargs)
    assert _run(out, pdir, _doc(tmp_path, text)) == 1
    assert expected in capsys.readouterr().err


def test_a_run_name_shared_by_two_protocols_traces_to_the_cited_protocol(tmp_path, capsys) -> None:
    old, pdir = _results(tmp_path, protocol="protocol-t", lam=1.574)
    new, _ = _results(tmp_path, protocol="protocol-u", lam=2.250, stamp="2026-06-01T00:00:00")   # the newest row
    doc = _doc(tmp_path, "Old 1.57 {{trace protocol=protocol-t run=D-x method=deterministic field=lambda_max}}, "
                         "new 2.25 {{trace protocol=protocol-u run=D-x method=deterministic field=lambda_max}}.")
    assert ct.main(["--results", str(old), str(new), "--docs", str(doc), "--protocol-dir", str(pdir)]) == 0
    wrong = _doc(tmp_path, "Old 1.57 {{trace protocol=protocol-u run=D-x method=deterministic field=lambda_max}}.")
    assert ct.main(["--results", str(old), str(new), "--docs", str(wrong), "--protocol-dir", str(pdir)]) == 1
    assert "text says 1.57 but the row has lambda_max = 2.25" in capsys.readouterr().err


def test_run_marker_protocol_must_match_the_cited_protocol(tmp_path, capsys) -> None:
    out, pdir = _results(tmp_path)
    doc = _doc(tmp_path, f"Capacity is 1.57 {TAG}.")
    assert _run(out, pdir, doc) == 0                      # marker says protocol-t, tag says protocol-t
    marker_path = out / "_runs" / "D-x.json"
    marker = json.loads(marker_path.read_text(encoding="utf-8"))
    marker["protocol_id"] = "protocol-u"                  # marker now belongs to another protocol
    marker_path.write_text(json.dumps(marker), encoding="utf-8")
    assert _run(out, pdir, doc) == 1
    assert "run marker is for protocol 'protocol-u', not 'protocol-t'" in capsys.readouterr().err


def test_require_tags_fails_without_any_tag(tmp_path) -> None:
    out, pdir = _results(tmp_path)
    doc = _doc(tmp_path, "No citations here, 42 only.")
    assert _run(out, pdir, doc) == 0
    assert _run(out, pdir, doc, "--require-tags") == 1


def test_docs_directory_is_expanded_to_its_markdown_files(tmp_path, capsys) -> None:
    out, pdir = _results(tmp_path)
    docs = tmp_path / "docs"
    (docs / "sub").mkdir(parents=True)
    (docs / "a.md").write_text(f"Capacity is 1.57 {TAG}.", encoding="utf-8")
    (docs / "sub" / "b.md").write_text(f"Stale 1.60 {TAG}.", encoding="utf-8")
    (docs / "ignored.txt").write_text(f"Stale 9.99 {TAG}.", encoding="utf-8")
    assert ct.main(["--results", str(out), "--docs", str(docs), "--protocol-dir", str(pdir)]) == 1
    captured = capsys.readouterr()
    assert "b.md" in captured.err and "ignored.txt" not in captured.err
    assert "2 cited number(s), 1 problem(s)." in captured.out


def test_missing_docs_path_is_a_usage_error(tmp_path) -> None:
    out, pdir = _results(tmp_path)
    assert ct.main(["--results", str(out), "--docs", str(tmp_path / "nope"), "--protocol-dir", str(pdir)]) == 2


def test_missing_results_directory_is_a_usage_error(tmp_path) -> None:
    assert ct.main(["--results", str(tmp_path / "nope"), "--docs", str(_doc(tmp_path, "x"))]) == 2


ERROR = "Baseline (PV = 0) already violates [0.92, 1.05] pu: undervoltage@bus_35 (0.9123 pu)."
ETAG = "{{trace protocol=protocol-t run=D-x method=deterministic field=error}}"


def test_a_number_inside_a_text_field_can_be_cited(tmp_path) -> None:
    out, pdir = _results(tmp_path, extra={"error": ERROR})
    assert _run(out, pdir, _doc(tmp_path, f"Bus 35 sits at 0.912 pu {ETAG} with no PV.")) == 0


@pytest.mark.parametrize("text", ["Bus 35 sits at 0.915 pu", "Bus 35 sits at 0.88 pu"])
def test_a_number_not_in_the_text_field_fails(tmp_path, capsys, text) -> None:
    out, pdir = _results(tmp_path, extra={"error": ERROR})
    assert _run(out, pdir, _doc(tmp_path, f"{text} {ETAG}.")) == 1
    assert "no number in error" in capsys.readouterr().err


# --- source=validation: the OpenDSS cross-check report ---------------------------------------------------

VTAG = "{{trace source=validation file=opendss-t.json network=net_a criterion=prodist_m8_bt field=%s}}"


def _validation(tmp_path: Path, **row_overrides) -> tuple[Path, Path]:
    pdir = tmp_path / "protocol"
    pdir.mkdir(exist_ok=True)
    (pdir / "protocol-t.json").write_bytes(PROTOCOL)
    out = tmp_path / "validation"
    out.mkdir(exist_ok=True)
    row = {"network": "net_a", "criterion": "prodist_m8_bt", "status": "ok", "lambda_opendss": 1.16406,
           "max_abs_dv_pu": 2.04e-08, "max_abs_dloading_percent": 5.3e-05, "git_commit": "a" * 40, "git_dirty": False,
           "device": "cpu", "protocol_id": "protocol-t", "protocol_sha256": hashlib.sha256(PROTOCOL).hexdigest()}
    other = {**row, "network": "net_b", "max_abs_dv_pu": 9.9e-05}
    (out / "opendss-t.json").write_text(json.dumps({"rows": [{**row, **row_overrides}, other]}), encoding="utf-8")
    return out, pdir


def test_validation_value_is_compared_at_its_printed_precision(tmp_path, capsys) -> None:
    out, pdir = _validation(tmp_path)
    ok = _doc(tmp_path, f"dV 2.0e-08 {VTAG % 'max_abs_dv_pu'}, loading 5.3e-05 {VTAG % 'max_abs_dloading_percent'}, "
                        f"lambda 1.1641 {VTAG % 'lambda_opendss'}.")
    assert _run(out, pdir, ok) == 0
    assert "3 cited number(s), 0 problem(s)." in capsys.readouterr().out


@pytest.mark.parametrize("text, expected", [
    (f"dV 2.1e-08 {VTAG % 'max_abs_dv_pu'}", "text says 2.1e-08 but the row has max_abs_dv_pu"),   # off in the last digit
    (f"dV 2.0e-07 {VTAG % 'max_abs_dv_pu'}", "text says 2.0e-07"),                                 # wrong exponent
    (f"dV 2.0 {VTAG % 'max_abs_dv_pu'}", "text says 2.0 but"),
    (f"x 1.0 {VTAG % 'no_such_field'}", "is not a number"),
    ("x 1.0 {{trace source=validation file=opendss-t.json network=net_z criterion=prodist_m8_bt field=lambda_opendss}}",
     "0 rows for network 'net_z'"),
    ("x 1.0 {{trace source=validation file=missing.json network=net_a criterion=prodist_m8_bt field=lambda_opendss}}",
     "not found in the result directories"),
    ("x 1.0 {{trace source=validation file=opendss-t.json network=net_a field=lambda_opendss}}", "needs file="),
])
def test_untraceable_validation_number_fails(tmp_path, capsys, text, expected) -> None:
    out, pdir = _validation(tmp_path)
    assert _run(out, pdir, _doc(tmp_path, text + ".")) == 1
    assert expected in capsys.readouterr().err


@pytest.mark.parametrize("override, expected", [
    ({"git_commit": None}, "row has no git_commit"),
    ({"device": None}, "row has no device"),
    ({"protocol_sha256": None}, "row has no protocol_sha256"),
    ({"protocol_sha256": "f" * 64}, "no longer matches the hash the report recorded"),   # protocol edited after the run
])
def test_validation_row_without_provenance_fails(tmp_path, capsys, override, expected) -> None:
    out, pdir = _validation(tmp_path, **override)
    assert _run(out, pdir, _doc(tmp_path, f"dV 2.0e-08 {VTAG % 'max_abs_dv_pu'}.")) == 1
    assert expected in capsys.readouterr().err


def test_documented_gate_commands_include_the_validation_report_directory() -> None:
    """--docs picks up docs/VALIDATION.md, whose source=validation tags need data/validation."""
    root = Path(__file__).resolve().parents[2]
    needed = {"data/protocol-v2", "data/protocol-v3", "data/protocol-v4", "data/validation"}
    seen = 0
    for name in ("docs/EXPERIMENT_PROTOCOL.md", "CHANGELOG.md"):
        text = (root / name).read_text(encoding="utf-8")
        for m in re.finditer(r"check_traceability\.py --results ([^`\n]*)", text):
            tokens = shlex.split(m.group(1))
            assert needed <= set(tokens[:tokens.index("--docs")]), f"{name}: {m.group(0)}"
            seen += 1
    assert seen == 2


# --- rows of a benchmark that belongs to no frozen protocol -----------------------------------------------

BENCH = {"protocol_applicable": False, "protocol_id": None, "protocol_sha256": None}


def test_benchmark_row_without_a_protocol_traces_when_it_says_so(tmp_path, capsys) -> None:
    out, pdir = _validation(tmp_path, **BENCH)
    assert _run(out, pdir, _doc(tmp_path, f"dV 2.0e-08 {VTAG % 'max_abs_dv_pu'}.")) == 0
    assert "1 cited number(s), 0 problem(s)." in capsys.readouterr().out


@pytest.mark.parametrize("override, expected", [
    ({"git_commit": None}, "row has no git_commit"),            # commit and device are still required
    ({"device": None}, "row has no device"),
])
def test_benchmark_row_still_needs_commit_and_device(tmp_path, capsys, override, expected) -> None:
    out, pdir = _validation(tmp_path, **BENCH, **override)
    assert _run(out, pdir, _doc(tmp_path, f"dV 2.0e-08 {VTAG % 'max_abs_dv_pu'}.")) == 1
    assert expected in capsys.readouterr().err


def test_a_row_that_does_not_declare_protocol_applicable_false_still_needs_a_protocol(tmp_path, capsys) -> None:
    out, pdir = _validation(tmp_path, protocol_id=None, protocol_sha256=None)
    assert _run(out, pdir, _doc(tmp_path, f"dV 2.0e-08 {VTAG % 'max_abs_dv_pu'}.")) == 1
    assert "row has no protocol_id" in capsys.readouterr().err


# --- --strict-tables: every decimal in a table row needs a trace tag -------------------------------------

TABLE_TAG = "{{trace protocol=protocol-t run=D-x method=deterministic field=lambda_max}}"
TABLE = ("| Case | lambda | note |\n|---|---|---|\n"
         f"| a | 1.574 {TABLE_TAG} | ok |\n")


_CASE = iter(range(1000))


def _strict(tmp_path: Path, text: str, name: str = "doc.md") -> int:
    """Run the checker with --strict-tables on one document (its own folder per call)."""
    base = tmp_path / f"case{next(_CASE)}"
    base.mkdir()
    out, pdir = _results(base)
    doc = base / name
    doc.write_text(text + f"\nCapacity is 1.57 {TAG}.\n", encoding="utf-8")        # a tag, so --require-tags passes
    return _run(out, pdir, doc, "--strict-tables")


def test_strict_tables_passes_when_every_table_decimal_is_tagged(tmp_path) -> None:
    assert _strict(tmp_path, TABLE) == 0


def test_strict_tables_flags_an_untagged_decimal_and_scientific_number(tmp_path, capsys) -> None:
    text = TABLE + "| b | 2.25 | max dV 3.1e-09 |\n| c | 4 | 1.1e-3 |\n"
    assert _strict(tmp_path, text) == 1
    err = capsys.readouterr().err
    assert "2.25 [table]" in err and "3.1e-09 [table]" in err and "1.1e-3 [table]" in err
    assert "1.574" not in err and ": 4 " not in err                       # tagged number and a plain integer pass


def test_strict_tables_ignores_prose_and_decimals_inside_a_trace_tag(tmp_path) -> None:
    noted = TABLE.replace("field=lambda_max}}", "field=lambda_max note=v1.5}}")
    assert _strict(tmp_path, "Prose with 9.99 outside any table.\n\n" + noted) == 0


def test_strict_tables_honours_the_allowlist_marker(tmp_path) -> None:
    text = "<!-- trace: parameters -->\n\n| p | value |\n|---|---|\n| tolerance | 0.01 |\n"
    assert _strict(tmp_path, text) == 0
    assert _strict(tmp_path, "<!-- trace: timing -->\n| t | s |\n|---|---|\n| run | 0.5 |\n") == 0
    assert _strict(tmp_path, "<!-- trace: whatever -->\n\n| p | value |\n|---|---|\n| tolerance | 0.01 |\n") == 1


def test_the_allowlist_marker_covers_only_the_table_that_follows_it(tmp_path, capsys) -> None:
    text = "<!-- trace: parameters -->\n\n| p | v |\n|---|---|\n| a | 0.01 |\n\nText.\n\n| q | v |\n|---|---|\n| b | 0.02 |\n"
    assert _strict(tmp_path, text) == 1
    assert "0.02 [table]" in capsys.readouterr().err


def test_strict_tables_skips_code_fences_and_changes_notes(tmp_path) -> None:
    assert _strict(tmp_path, "```\n| a | 1.25 |\n```\n") == 0
    assert _strict(tmp_path, "| a | 1.25 |\n|---|---|\n", name="CHANGES_phase9.md") == 0   # owner exemption
    assert _strict(tmp_path, "| a | 1.25 |\n|---|---|\n", name="CODE_REVIEW_x.md") == 1  # not exempt (undecided)


def test_strict_tables_ignores_version_numbers(tmp_path) -> None:
    assert _strict(tmp_path, "| tool | version |\n|---|---|\n| pandapower | 3.5.6 |\n| release | v0.1.0 |\n") == 0


def test_a_citation_to_a_row_from_a_dirty_tree_fails(tmp_path, capsys) -> None:
    out, pdir = _validation(tmp_path, git_dirty=True)
    assert _run(out, pdir, _doc(tmp_path, f"dV 2.0e-08 {VTAG % 'max_abs_dv_pu'}.")) == 1
    assert "dirty tree" in capsys.readouterr().err


def test_a_validation_row_without_git_dirty_fails(tmp_path, capsys) -> None:
    out, pdir = _validation(tmp_path)
    report = out / "opendss-t.json"
    data = json.loads(report.read_text(encoding="utf-8"))
    for row in data["rows"]:
        del row["git_dirty"]
    report.write_text(json.dumps(data), encoding="utf-8")
    assert _run(out, pdir, _doc(tmp_path, f"dV 2.0e-08 {VTAG % 'max_abs_dv_pu'}.")) == 1
    assert "row has no git_dirty" in capsys.readouterr().err


def test_strict_tables_flags_a_decimal_glued_to_its_unit(tmp_path, capsys) -> None:
    text = "| a | b |\n|---|---|\n| 2.168MW | 5.8us / flow |\n| x0.25 | 3.5 |\n"
    assert _strict(tmp_path, text) == 1
    err = capsys.readouterr().err
    for number in ("2.168 [table]", "5.8 [table]", "0.25 [table]", "3.5 [table]"):
        assert number in err


def test_strict_tables_does_not_flag_names_versions_and_file_names(tmp_path) -> None:
    """False positives kept low: a number inside an identifier is not a result."""
    text = ("| name | note |\n|---|---|\n| v2.1a | bus_1.5 and A1e5 |\n"
            "| file2.1.txt | pandapower 3.5.6, release v0.1.0, ip 10.0.0.1 |\n")
    assert _strict(tmp_path, text) == 0


@pytest.mark.parametrize("cell", [
    "`67221e7873" + "a" * 54 + "`",           # a SHA-256 whose digits look like an exponent
    "`V-elektro-a-prodist-x0.35`", "`T-mux-b-prodist-adopt0.1-0.4`",
])
def test_strict_tables_skips_hashes_and_run_names_in_code_spans(tmp_path, cell) -> None:
    doc = tmp_path / "d.md"
    doc.write_text(f"| run |\n|---|\n| {cell} |\n", encoding="utf-8")
    assert ct.untagged_table_decimals(doc) == []


@pytest.mark.parametrize("cell", ["`1.555`", "`lambda-1.5`", "`V-a-b 1.5`", "`67221e7873`", "V-elektro-a-prodist-x0.35",
                                  "`V-elektro-a-prodist-x0.35` 1.555"])
def test_strict_tables_still_flags_numbers_outside_identifiers(tmp_path, cell) -> None:
    doc = tmp_path / "d.md"
    doc.write_text(f"| run |\n|---|\n| {cell} |\n", encoding="utf-8")
    assert ct.untagged_table_decimals(doc)
