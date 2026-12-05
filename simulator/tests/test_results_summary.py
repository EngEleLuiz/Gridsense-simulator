"""scripts/build_results_summary.py and the committed results summary and SHA-256 manifest (A2).

The script is checked on small fixtures; the committed files under ``provenance/`` are checked for shape, not against ``data/``
(which is git-ignored): ``build_results_summary.py --check`` does that on the machine that has the data.
"""

from __future__ import annotations

import csv
import hashlib
import json
import re
import sys
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts"))

import build_results_summary as brs

COMMIT = "a" * 40
PSHA = "b" * 64


# ---------------------------------------------------------------- results summary and manifest

def _make_data(tmp: Path, *, lam: float = 1.5, commit: str = COMMIT) -> Path:
    data = tmp / "data"
    out = data / "protocol-v9"
    (out / "_runs").mkdir(parents=True)
    (out / "_logs").mkdir()
    (out / "_logs" / "A-x.log").write_bytes(b"log\n")
    payload = {"network_name": "net", "status": "ok", "lambda_max": lam, "total_pv_mw": 0.25,
               "binding_constraint": "overvoltage@bus_1 (1.05 pu)", "device": "cpu",
               "source_vm_pu_default": 1.0,
               "params": {"run_label": "protocol-v9/A-x", "framework": "prodist_m8_bt", "load_scale": 0.25},
               "provenance": {"git_commit": commit, "git_dirty": False}}
    part = out / "network=net" / "method=deterministic"
    part.mkdir(parents=True)
    pq.write_table(pa.Table.from_pylist([{"network": "net", "method": "deterministic", "run_id": "r1",
                                          "run_timestamp": "2026-01-01T00:00:00+00:00",
                                          "raw_value": json.dumps(payload)}]), part / "p.parquet")
    (out / "_runs" / "A-x.json").write_text(json.dumps(
        {"run": "A-x", "group": "G", "protocol_id": "protocol-v9", "protocol_sha256": PSHA, "commit": commit}),
        encoding="utf-8")
    val = data / "validation"
    val.mkdir()
    (val / "opendss-2026-01-01.json").write_text(json.dumps(
        {"generated_utc": "2026-01-01T00:00:00+00:00", "opendssdirect": "0.9.4",
         "rows": [{"network": "net", "criterion": "prodist_m8_bt", "status": "ok", "max_abs_dv_pu": 2e-08,
                   "git_commit": commit, "git_dirty": False, "device": "cpu",
                   "protocol_id": "protocol-v9", "protocol_sha256": PSHA}]}), encoding="utf-8")
    return data


def test_summary_row_copies_values_and_provenance(tmp_path: Path) -> None:
    data = _make_data(tmp_path)
    [row] = brs.summary_rows(data)
    assert (row["protocol_id"], row["run"], row["method"], row["network"]) == ("protocol-v9", "A-x", "deterministic", "net")
    assert row["lambda_max"] == "1.5" and row["load_scale"] == "0.25" and row["framework"] == "prodist_m8_bt"
    assert (row["git_commit"], row["protocol_sha256"], row["device"], row["git_dirty"]) == (COMMIT, PSHA, "cpu", "false")
    assert row["group"] == "G" and row["run_id"] == "r1"
    parquet = data / "protocol-v9" / "network=net" / "method=deterministic" / "p.parquet"
    assert row["result_file"] == "data/protocol-v9/network=net/method=deterministic/p.parquet"
    assert row["result_sha256"] == hashlib.sha256(parquet.read_bytes()).hexdigest()


def test_latest_row_per_run_wins(tmp_path: Path) -> None:
    data = _make_data(tmp_path)
    part = data / "protocol-v9" / "network=net" / "method=deterministic"
    payload = {"network_name": "net", "status": "ok", "lambda_max": 9.0, "device": "cpu",
               "params": {"run_label": "protocol-v9/A-x"}, "provenance": {"git_commit": COMMIT, "git_dirty": False}}
    pq.write_table(pa.Table.from_pylist([{"network": "net", "method": "deterministic", "run_id": "r2",
                                          "run_timestamp": "2026-02-01T00:00:00+00:00",
                                          "raw_value": json.dumps(payload)}]), part / "q.parquet")
    [row] = brs.summary_rows(data)
    assert row["lambda_max"] == "9.0" and row["run_id"] == "r2"


def test_manifest_lists_every_result_file_with_its_hash(tmp_path: Path) -> None:
    data = _make_data(tmp_path)
    lines = brs.manifest_text(data).splitlines()
    names = [ln.split("  ", 1)[1] for ln in lines]
    assert names == sorted(names)
    assert "data/protocol-v9/_logs/A-x.log" in names and "data/validation/opendss-2026-01-01.json" in names
    assert "data/protocol-v9/_runs/A-x.json" in names
    by_name = {ln.split("  ", 1)[1]: ln.split("  ", 1)[0] for ln in lines}
    assert by_name["data/protocol-v9/_logs/A-x.log"] == hashlib.sha256(b"log\n").hexdigest()


def test_manifest_ignores_other_data_directories(tmp_path: Path) -> None:
    data = _make_data(tmp_path)
    (data / "raw").mkdir()
    (data / "raw" / "licensed.csv").write_text("secret\n", encoding="utf-8")
    assert "raw" not in brs.manifest_text(data)


def test_validation_rows(tmp_path: Path) -> None:
    [row] = brs.validation_rows(_make_data(tmp_path))
    assert row["max_abs_dv_pu"] == "2e-08" and row["opendssdirect"] == "0.9.4" and row["protocol_sha256"] == PSHA
    assert row["report_file"] == "data/validation/opendss-2026-01-01.json"


def test_write_then_check_then_detect_a_changed_result(tmp_path: Path) -> None:
    data, out = _make_data(tmp_path), tmp_path / "provenance"
    assert brs.main(["--data-dir", str(data), "--out-dir", str(out)]) == 0
    assert sorted(p.name for p in out.iterdir()) == sorted([brs.SUMMARY_NAME, brs.VALIDATION_NAME, brs.MANIFEST_NAME])
    assert brs.main(["--data-dir", str(data), "--out-dir", str(out), "--check"]) == 0
    (data / "protocol-v9" / "_logs" / "A-x.log").write_text("edited\n", encoding="utf-8")
    assert brs.main(["--data-dir", str(data), "--out-dir", str(out), "--check"]) == 1


def test_missing_data_dir_and_empty_data_dir_are_clear_errors(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert brs.main(["--data-dir", str(tmp_path / "nope"), "--out-dir", str(tmp_path / "o")]) == 2
    assert "run the protocols first" in capsys.readouterr().err
    (tmp_path / "empty").mkdir()
    assert brs.main(["--data-dir", str(tmp_path / "empty"), "--out-dir", str(tmp_path / "o")]) == 2


def test_committed_summary_rows_are_fully_traced_and_listed_in_the_manifest() -> None:
    prov = REPO / "provenance"
    manifest = {}
    for ln in (prov / brs.MANIFEST_NAME).read_text(encoding="utf-8").splitlines():
        digest, name = ln.split("  ", 1)
        assert re.fullmatch(r"[0-9a-f]{64}", digest) and name.startswith("data/")
        manifest[name] = digest
    with (prov / brs.SUMMARY_NAME).open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert rows and list(rows[0]) == brs.SUMMARY_COLUMNS
    for r in rows:
        assert re.fullmatch(r"[0-9a-f]{40}", r["git_commit"]), r["run"]
        assert re.fullmatch(r"[0-9a-f]{64}", r["protocol_sha256"]), r["run"]
        assert r["device"] and r["protocol_id"].startswith("protocol-v")
        assert manifest[r["result_file"]] == r["result_sha256"], r["run"]
    with (prov / brs.VALIDATION_NAME).open(encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh):
            assert manifest[r["report_file"]] == r["report_sha256"]
            assert re.fullmatch(r"[0-9a-f]{40}", r["git_commit"]) and r["device"] and r["protocol_sha256"]
