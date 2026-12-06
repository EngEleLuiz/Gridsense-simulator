"""Read BDGD layers into pandas DataFrames (attributes only, never coordinates).

Accepted inputs:

* a directory with one ``<LAYER>.csv`` or ``<LAYER>.parquet`` per layer
  (export them from the geodatabase with QGIS or ogr2ogr); CSV separators
  ``;`` and ``,`` and decimal commas are handled;
* a geodatabase / GeoPackage (``.gdb``, ``.gpkg``) when ``pyogrio`` is
  installed -- coordinates are not kept. For a spatial layer the geometry is
  read in pages only to decide, per row, whether it is null or empty; the
  answer is the extra column :data:`GEOMETRY_MISSING` (``"1"`` or ``"0"``)
  and the coordinates are discarded. Plain tables and CSV/Parquet exports
  have no such column, so "missing geometry" is not checkable there.

Identifiers are read as strings: BDGD codes are not numbers, and reading them
as numbers silently drops leading zeros.
"""

from __future__ import annotations

import math
import struct
from pathlib import Path

import numpy as np
import pandas as pd

from .schema import BdgdSchema

GEOMETRY_MISSING = "_GEOMETRY_MISSING"     # "1" when the row's geometry is null or empty, else "0"
_GEOMETRY_PAGE = 100_000                    # rows of geometry held in memory at once


class BdgdReadError(ValueError):
    """A required layer or column is missing."""


def _wkb_is_empty(wkb: bytes | None) -> bool:
    """True for a null geometry, an empty collection/line/polygon or a point with NaN coordinates."""
    if wkb is None or len(wkb) < 9:
        return True
    order = "<" if wkb[0] == 1 else ">"
    gtype = struct.unpack(order + "I", wkb[1:5])[0]
    offset = 9 if gtype & 0x20000000 else 5                  # EWKB: a 4-byte SRID follows the type
    if (gtype & 0x0FFFFFFF) % 1000 == 1:                     # point
        if len(wkb) < offset + 16:
            return True
        x, y = struct.unpack(order + "dd", wkb[offset:offset + 16])
        return math.isnan(x) and math.isnan(y)
    return struct.unpack(order + "I", wkb[offset:offset + 4])[0] == 0


def _missing_geometry(source: Path, layer: str) -> np.ndarray | None:
    """Per row (file order): geometry null or empty. ``None`` for a layer without geometry."""
    from pyogrio import read_info
    from pyogrio.raw import read

    total = int(read_info(source, layer=layer)["features"])
    flags: list[bool] = []
    skip = 0
    while total < 0 or skip < total:
        meta, _, geometry, _ = read(source, layer=layer, columns=[], read_geometry=True,
                                    skip_features=skip, max_features=_GEOMETRY_PAGE)
        if meta.get("geometry_type") is None or geometry is None:
            return None
        flags.extend(_wkb_is_empty(g) for g in geometry)
        if len(geometry) < _GEOMETRY_PAGE:
            break
        skip += _GEOMETRY_PAGE
    return np.asarray(flags, dtype=bool)


def _read_ogr_attributes(source: Path, layer: str) -> pd.DataFrame:
    """Attribute table of one OGR layer, without geometry.

    ``pyogrio.raw.read`` is used instead of the DataFrame helper of pyogrio because that one imports geopandas,
    which is not a dependency. Columns keep the layer's field order; dtypes follow the field types.
    """
    from pyogrio.raw import read

    meta, _, _, field_data = read(source, layer=layer, read_geometry=False)
    return pd.DataFrame(dict(zip((str(f) for f in meta["fields"]), field_data)))


def _read_csv(path: Path) -> pd.DataFrame:
    with open(path, encoding="utf-8-sig", errors="replace") as fh:
        head = fh.readline()
    sep = ";" if head.count(";") > head.count(",") else ","
    return pd.read_csv(path, sep=sep, dtype=str, encoding="utf-8-sig", encoding_errors="replace",
                       keep_default_na=False)


def _find(directory: Path, layer: str) -> Path | None:
    for candidate in directory.iterdir():
        if candidate.stem.lower() == layer.lower() and candidate.suffix.lower() in (".csv", ".parquet"):
            return candidate
    return None


def read_layer(source: Path, layer: str) -> pd.DataFrame | None:
    """One layer as strings, or ``None`` when the source does not have it."""
    missing_geometry = None
    if source.is_dir() and source.suffix.lower() != ".gdb":
        path = _find(source, layer)
        if path is None:
            return None
        df = pd.read_parquet(path) if path.suffix.lower() == ".parquet" else _read_csv(path)
    else:
        try:
            import pyogrio
        except ImportError as exc:
            raise BdgdReadError(
                f"Reading {source.suffix} needs pyogrio (pip install pyogrio); or export the layers "
                "to CSV/Parquet and pass the directory.") from exc
        layers = {name.lower(): name for name, _ in pyogrio.list_layers(source)}
        if layer.lower() not in layers:
            return None
        df = _read_ogr_attributes(source, layers[layer.lower()])
        missing_geometry = _missing_geometry(source, layers[layer.lower()])
    df = df.drop(columns=[c for c in df.columns if c.lower() in ("geometry", "shape", "geom")], errors="ignore")
    df.columns = [str(c).strip().upper() for c in df.columns]
    # A null must stay empty: astype(str) alone turns it into the node called 'None' / 'nan'.
    df = df.astype(object).where(df.notna(), "")
    df = df.astype(str).apply(lambda col: col.str.strip())
    if missing_geometry is not None:
        if len(missing_geometry) != len(df):
            raise BdgdReadError(f"Layer {layer}: {len(df)} rows but {len(missing_geometry)} geometries.")
        df[GEOMETRY_MISSING] = np.where(missing_geometry, "1", "0")
    return df


def read_tables(source: str | Path, schema: BdgdSchema | None = None) -> dict[str, pd.DataFrame]:
    """Read every layer the converter uses. Required layers and columns are checked."""
    schema = schema or BdgdSchema()
    source = Path(source)
    if not source.exists():
        raise BdgdReadError(f"BDGD source {source} does not exist.")
    tables: dict[str, pd.DataFrame] = {}
    problems: list[str] = []
    for layer, columns in schema.required_columns().items():
        df = read_layer(source, layer)
        if df is None:
            problems.append(f"layer {layer} not found")
            continue
        missing = [c for c in columns if c.upper() not in df.columns]
        if missing:
            problems.append(f"layer {layer}: missing column(s) {missing}")
        tables[layer] = df
    for layer in schema.optional_layers():
        df = read_layer(source, layer)
        if df is not None:
            tables[layer] = df
    if problems:
        raise BdgdReadError(
            "BDGD source does not match the expected schema: " + "; ".join(problems)
            + ". Check the names with 'gridsense-bdgd inspect' and override them with --schema.")
    return tables


def inspect(source: str | Path, schema: BdgdSchema | None = None) -> list[dict]:
    """Per layer: found or not, rows, and which expected columns are missing."""
    schema = schema or BdgdSchema()
    source = Path(source)
    out = []
    required = schema.required_columns()
    for layer in [*required, *schema.optional_layers()]:
        df = read_layer(source, layer)
        row = {"layer": layer, "required": layer in required, "found": df is not None, "rows": 0, "missing": []}
        if df is not None:
            row["rows"] = len(df)
            row["missing"] = [c for c in required.get(layer, []) if c.upper() not in df.columns]
            row["columns"] = list(df.columns)
        out.append(row)
    return out


def to_number(series: pd.Series) -> pd.Series:
    """Numbers written with a decimal point or a decimal comma; blanks become NaN."""
    text = series.astype(str).str.strip()
    comma = text.str.contains(",", regex=False) & ~text.str.contains(".", regex=False)
    text = text.where(~comma, text.str.replace(",", ".", regex=False))
    return pd.to_numeric(text, errors="coerce")


__all__ = ["GEOMETRY_MISSING", "BdgdReadError", "inspect", "read_layer", "read_tables", "to_number"]
