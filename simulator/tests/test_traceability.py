"""scripts/check_traceability.py: cited numbers must map to a fully traced result row (A2)."""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

import check_traceability as ct  # noqa: E402

PROTOCOL = b'{"id": "protocol-t"}'


def _results(tmp_path: Path, *, device: str | None = "cpu", commit: str | None = "a" * 40,
             sha: str | None = None) -> tuple[Path, Path]:
    pdir = tmp_path / "protocol"
    pdir.mkdir()
    (pdir / "protocol-t.json").write_bytes(PROTOCOL)
    out = tmp_path / "out"
    (out / "_runs").mkdir(parents=True)
    payload = {"lambda_max": 1.574, "params": {"run_label": "protocol-t/D-x"}, "provenance": {"git_commit": commit}}
    if device:
        payload["device"] = device
    pq.write_table(pa.Table.from_pylist([{"method": "deterministic", "run_timestamp": "2026-01-01T00:00:00",
                                          "raw_value": json.dumps(payload)}]), out / "rows.parquet")
    (out / "_runs" / "D-x.json").write_text(json.dumps({
        "protocol_id": "protocol-t", "commit": commit,
        "protocol_sha256": sha or hashlib.sha256(PROTOCOL).hexdigest()}), encoding="utf-8")
    return out, pdir


def _doc(tmp_path: Path, text: str) -> Path:
    doc = tmp_path / "doc.md"
    doc.write_text(text, encoding="utf-8")
    return doc


def _run(out: Path, pdir: Path, doc: Path, *extra: str) -> int:
    return ct.main(["--results", str(out), "--docs", str(doc), "--protocol-dir", str(pdir), *extra])


TAG = "{{trace run=D-x method=deterministic field=lambda_max}}"


def test_traced_number_passes(tmp_path) -> None:
    out, pdir = _results(tmp_path)
    assert _run(out, pdir, _doc(tmp_path, f"Capacity is 1.57 per unit {TAG}.")) == 0


@pytest.mark.parametrize("kwargs, text, expected", [
    ({}, f"Capacity is 1.60 {TAG}.", "text says 1.60"),                       # hand-typed / stale number
    ({"device": None}, f"Capacity is 1.57 {TAG}.", "no device"),
    ({"commit": None}, f"Capacity is 1.57 {TAG}.", "no provenance.git_commit"),
    ({"sha": "f" * 64}, f"Capacity is 1.57 {TAG}.", "no longer matches"),      # protocol edited after the run
    ({}, "Capacity is 1.57 {{trace run=D-y method=deterministic field=lambda_max}}.", "no result row"),
])
def test_untraceable_number_fails(tmp_path, capsys, kwargs, text, expected) -> None:
    out, pdir = _results(tmp_path, **kwargs)
    assert _run(out, pdir, _doc(tmp_path, text)) == 1
    assert expected in capsys.readouterr().err


def test_require_tags_fails_without_any_tag(tmp_path) -> None:
    out, pdir = _results(tmp_path)
    doc = _doc(tmp_path, "No citations here, 42 only.")
    assert _run(out, pdir, doc) == 0
    assert _run(out, pdir, doc, "--require-tags") == 1


def test_missing_results_directory_is_a_usage_error(tmp_path) -> None:
    assert ct.main(["--results", str(tmp_path / "nope"), "--docs", str(_doc(tmp_path, "x"))]) == 2
