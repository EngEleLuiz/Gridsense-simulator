"""Ausgrid input handling: ZIP archives, alternative date formats and every rejection path."""

from __future__ import annotations

import zipfile

import _dataset_fixtures as fx
import pytest
from gridsense_sim.datasets import DatasetError, ausgrid


def _zip(path, member: str, payload: bytes):
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr(member, payload)
    return path


def test_zip_archive_is_read_like_the_csv(tmp_path) -> None:
    csv = fx.write_ausgrid(tmp_path / "a.csv", days=10)
    zipped = _zip(tmp_path / "a.zip", "inner/a.csv", csv.read_bytes())
    plain = ausgrid.load("load", source_file=csv)
    assert ausgrid.load("load", source_file=zipped).data.equals(plain.data)


def test_broken_or_empty_zip_is_reported_with_the_file_name(tmp_path) -> None:
    (tmp_path / "bad.zip").write_bytes(b"not a zip")
    with pytest.raises(DatasetError, match="bad.zip"):
        ausgrid.load("load", source_file=tmp_path / "bad.zip")
    empty = _zip(tmp_path / "nocsv.zip", "readme.txt", b"hello")
    with pytest.raises(DatasetError, match="no CSV inside nocsv.zip"):
        ausgrid.load("load", source_file=empty)


def test_header_row_and_columns_are_required(tmp_path) -> None:
    with pytest.raises(DatasetError, match="header row"):
        ausgrid.parse_ausgrid(b"a,b\n1,2\n")
    with pytest.raises(DatasetError, match="missing columns"):
        ausgrid.parse_ausgrid(b"Customer,date\n1,1/7/2012\n")
    labels = ",".join(fx.ausgrid_slot_labels()[:47])
    head = "Customer,Generator Capacity,Postcode,Consumption Category,date," + labels
    with pytest.raises(DatasetError, match="expected 48 half-hour columns, found 47"):
        ausgrid.parse_ausgrid((head + "\n").encode())


def test_unparseable_dates_and_slot_labels_are_rejected(tmp_path) -> None:
    csv = fx.write_ausgrid(tmp_path / "a.csv", days=2)
    text = csv.read_text(encoding="utf-8")
    bad_date = text.replace("1/07/2012", "someday", 1)
    with pytest.raises(DatasetError, match="unparseable dates"):
        ausgrid.parse_ausgrid(bad_date.encode())
    with pytest.raises(DatasetError, match="unexpected slot label"):
        ausgrid._slot_start_minutes("noon")


def test_alternative_date_formats_are_accepted(tmp_path) -> None:
    csv = fx.write_ausgrid(tmp_path / "a.csv", start="2012-07-01", days=2)
    text = csv.read_text(encoding="utf-8").replace("1/07/2012", "1-Jul-12").replace("2/07/2012", "2-Jul-12")
    long, _ = ausgrid.parse_ausgrid(text.encode())
    assert long["utc"].dt.tz is not None and len(long) > 0


def test_year_and_kind_are_validated(tmp_path) -> None:
    csv = fx.write_ausgrid(tmp_path / "a.csv", days=10)
    with pytest.raises(ValueError, match="year must be one of"):
        ausgrid.load("load", year="1999-2000", source_file=csv)
    long, meta = ausgrid.parse_ausgrid(csv)
    with pytest.raises(ValueError, match="kind must be"):
        ausgrid.build_profile_sets(long, meta, "wind")
