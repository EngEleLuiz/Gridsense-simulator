"""A tiny synthetic BDGD export (no real data) for the converter tests.

Feeder T1 (380/220 V): L0 - L1 - L2 - L3 with a lateral L1 - L4 and a service
drop L3 - R1. Deliberate defects: a self-loop, an island (X1 - X2) and one
consumer on a node that is not in the network. Feeder T3 (220/127 V) is a
clean two-segment line. As in the real V11 releases, only the segment and
transformer layers are spatial; the other layers are plain tables, the
consumer node is ``PAC_1`` of its service drop, and voltages are in kV
(``TEN_LIN_SE``) or domain codes (``TEN_FORN``: 10 and 15 were seen in one
real V11 release; 6 for 127 V is an unverified inference from a secondary
code table, used here only to exercise the check).

``write(dir, fmt="csv")`` or ``"parquet"`` writes attribute tables;
``fmt="gdb"`` writes one OpenFileGDB with geometry, using ``pyogrio`` only
(hand-packed WKB, no shapely or geopandas). Blank cells become real nulls
there, and the segment ids in ``missing_geometry`` get a null geometry.

``defects`` injects named data defects on top of the clean tables (the default is
none, so every existing test sees the same data); see ``DEFECTS``.
"""

from __future__ import annotations

import struct
from pathlib import Path

import numpy as np
import pandas as pd

MONTHS = [f"ENE_{m:02d}" for m in range(1, 13)]
QUARTERS = [f"POT_{q:02d}" for q in range(1, 97)]


TEN_380_220 = {"AN": "10", "BN": "10", "CN": "10", "ABN": "15", "ABCN": "15"}   # phase-neutral / line-line codes
DEFECTS = {
    "zero_load_consumer": "U3 and U5 (T1) have 0 kWh in every month",
    "missing_phase": "FAS_CON is empty on consumer U2, segment S4 and service drop R1 (all in the T1 network)",
    "undecoded_rating": "UNTRMT.POT_NOM of T1 is a code, not a number of kVA",
    "curve_nan": "CRVCRG RES1 / DU has a blank POT_10",
    "curve_all_zero": "CRVCRG RES1 / DU is zero in every quarter hour",
    "curve_duplicate": "CRVCRG has two records for RES1 / DU",
    "unknown_curve_code": "consumer U4 (T1) has curve code NOCRV, which is not in CRVCRG",
}
SHAPE = 0.35 + 0.65 * np.exp(-0.5 * ((np.arange(96) - 78) / 8.0) ** 2)    # evening peak, load factor ~ 0.47
SPATIAL = {"SSDBT": "MultiLineString", "UNTRMT": "Point"}


def _consumer(cod: str, node: str, phases: str, kwh: float, curve: str, link: str = "T1",
              ten: str | None = None) -> dict:
    row = {"COD_ID": cod, "PAC": node, "FAS_CON": phases, "UNI_TR_MT": link, "TIP_CC": curve,
           "TEN_FORN": ten or TEN_380_220[phases]}
    row.update({m: f"{kwh:.1f}".replace(".", ",") for m in MONTHS})   # decimal comma, as in exports
    return row


def _inject(out: dict[str, pd.DataFrame], defects: tuple[str, ...]) -> None:
    unknown = set(defects) - set(DEFECTS)
    if unknown:
        raise ValueError(f"unknown defect(s) {sorted(unknown)}; choose from {sorted(DEFECTS)}")
    if "zero_load_consumer" in defects:
        con = out["UCBT_tab"]
        con.loc[con["COD_ID"].isin(["U3", "U5"]), MONTHS] = "0"
    if "missing_phase" in defects:
        for layer, cod in (("UCBT_tab", "U2"), ("SSDBT", "S4"), ("RAMLIG", "R1")):
            out[layer].loc[out[layer]["COD_ID"] == cod, "FAS_CON"] = ""
    if "undecoded_rating" in defects:
        out["UNTRMT"].loc[out["UNTRMT"]["COD_ID"] == "T1", "POT_NOM"] = "ZZ9"
    du = (out["CRVCRG"]["COD_ID"] == "RES1") & (out["CRVCRG"]["TIP_DIA"] == "DU") if "CRVCRG" in out else None
    if "curve_nan" in defects:
        out["CRVCRG"].loc[du, "POT_10"] = ""
    if "curve_all_zero" in defects:
        out["CRVCRG"].loc[du, QUARTERS] = "0"
    if "curve_duplicate" in defects:
        out["CRVCRG"] = pd.concat([out["CRVCRG"], out["CRVCRG"][du]], ignore_index=True)
    if "unknown_curve_code" in defects:
        out["UCBT_tab"].loc[out["UCBT_tab"]["COD_ID"] == "U4", "TIP_CC"] = "NOCRV"


def tables(with_equipment: bool = True, with_curves: bool = True,
           defects: tuple[str, ...] = (), day_shapes: dict[str, np.ndarray] | None = None) -> dict[str, pd.DataFrame]:
    """``day_shapes`` maps a day type to the 96 values of its RES1 curve (default: ``SHAPE`` for DU, SA, DO)."""
    out = {
        "UNTRMT": pd.DataFrame([
            {"COD_ID": "T1", "PAC_1": "M1", "PAC_2": "L0", "POT_NOM": "75", "PER_FER": "300", "PER_TOT": "1400",
             "TEN_LIN_SE": "0,38", "FAS_CON_S": "ABCN", "TIP_TRAFO": "T"},
            {"COD_ID": "T2", "PAC_1": "M2", "PAC_2": "K0", "POT_NOM": "45", "PER_FER": "200", "PER_TOT": "900",
             "TEN_LIN_SE": "0.38", "FAS_CON_S": "ABCN", "TIP_TRAFO": "T"},
            {"COD_ID": "T3", "PAC_1": "M3", "PAC_2": "H0", "POT_NOM": "30", "PER_FER": "150", "PER_TOT": "700",
             "TEN_LIN_SE": "0.22", "FAS_CON_S": "ABCN", "TIP_TRAFO": "T"},
        ]),
        "SEGCON": pd.DataFrame([
            {"COD_ID": "C1", "R1": "0,60", "X1": "0,10", "CNOM": "150"},
            {"COD_ID": "C2", "R1": "1.20", "X1": "0.11", "CNOM": "90"},
        ]),
        "SSDBT": pd.DataFrame([
            {"COD_ID": "S1", "PAC_1": "L0", "PAC_2": "L1", "TIP_CND": "C1", "COMP": "60", "UNI_TR_MT": "T1", "FAS_CON": "ABCN"},
            {"COD_ID": "S2", "PAC_1": "L1", "PAC_2": "L2", "TIP_CND": "C1", "COMP": "80", "UNI_TR_MT": "T1", "FAS_CON": "ABCN"},
            {"COD_ID": "S3", "PAC_1": "L2", "PAC_2": "L3", "TIP_CND": "C2", "COMP": "70", "UNI_TR_MT": "T1", "FAS_CON": "ABCN"},
            {"COD_ID": "S4", "PAC_1": "L1", "PAC_2": "L4", "TIP_CND": "C2", "COMP": "50", "UNI_TR_MT": "T1", "FAS_CON": "ABN"},
            {"COD_ID": "S5", "PAC_1": "L2", "PAC_2": "L2", "TIP_CND": "C1", "COMP": "5", "UNI_TR_MT": "T1", "FAS_CON": "ABCN"},
            {"COD_ID": "S6", "PAC_1": "X1", "PAC_2": "X2", "TIP_CND": "C1", "COMP": "30", "UNI_TR_MT": "T1", "FAS_CON": "ABCN"},
            {"COD_ID": "S7", "PAC_1": "K0", "PAC_2": "K1", "TIP_CND": "C1", "COMP": "40", "UNI_TR_MT": "T2", "FAS_CON": "ABCN"},
            {"COD_ID": "S8", "PAC_1": "H0", "PAC_2": "H1", "TIP_CND": "C1", "COMP": "40", "UNI_TR_MT": "T3", "FAS_CON": "ABCN"},
            {"COD_ID": "S9", "PAC_1": "H1", "PAC_2": "H2", "TIP_CND": "C1", "COMP": "35", "UNI_TR_MT": "T3", "FAS_CON": "ABCN"},
        ]),
        "RAMLIG": pd.DataFrame([
            {"COD_ID": "R1", "PAC_1": "R1", "PAC_2": "L3", "TIP_CND": "C2", "COMP": "15", "UNI_TR_MT": "T1", "FAS_CON": "AN"},
        ]),
        "UCBT_tab": pd.DataFrame([
            _consumer("U1", "L1", "ABCN", 900, "RES1"),
            _consumer("U2", "L2", "AN", 300, "RES1"),
            _consumer("U3", "L3", "BN", 250, ""),
            _consumer("U4", "L4", "ABN", 400, "RES1"),
            _consumer("U5", "R1", "CN", 200, ""),
            _consumer("U6", "Q9", "AN", 20, ""),       # node not in the network
            _consumer("U7", "X2", "AN", 15, ""),       # on the island
            _consumer("U8", "K1", "ABCN", 500, "RES1", link="T2"),
            _consumer("U9", "H1", "AN", 300, "RES1", link="T3", ten="6"),        # 6 = 127 V (unverified code)
            _consumer("U10", "H2", "ABCN", 600, "RES1", link="T3", ten="10"),    # 220 V line-line
        ]),
        "UGBT_tab": pd.DataFrame([
            {"COD_ID": "G1", "PAC": "L2", "UNI_TR_MT": "T1", "POT_INST": "3,0"},
        ]),
    }
    if with_equipment:
        out["EQTRMT"] = pd.DataFrame([{"COD_ID": "E1", "UNI_TR_MT": "T1", "R": "1,5", "XHL": "3,2"}])
    if with_curves:
        shapes = {"DU": SHAPE, "SA": SHAPE, "DO": SHAPE, **(day_shapes or {})}
        rows = []
        for day, shape in shapes.items():
            row = {"COD_ID": "RES1", "TIP_DIA": day}
            row.update({q: f"{v:.4f}" for q, v in zip(QUARTERS, shape)})
            rows.append(row)
        out["CRVCRG"] = pd.DataFrame(rows)
    _inject(out, tuple(defects))
    return out


def _wkb_point(x: float, y: float) -> bytes:
    return struct.pack("<BIdd", 1, 1, x, y)


def _wkb_multiline(coords: list[tuple[float, float]]) -> bytes:
    line = struct.pack("<BII", 1, 2, len(coords)) + b"".join(struct.pack("<dd", *c) for c in coords)
    return struct.pack("<BII", 1, 5, 1) + line


def _write_gdb(path: Path, missing_geometry: tuple[str, ...], **kw) -> None:
    from pyogrio.raw import write

    for name, df in tables(**kw).items():
        fields = list(df.columns)
        data = [np.array([None if v == "" else v for v in df[c]], dtype=object) for c in fields]
        geometry = None
        if name in SPATIAL:
            ids = df["COD_ID"].tolist()
            geometry = np.array([
                None if cod in missing_geometry else
                _wkb_point(-52.0 + i * 1e-3, -28.1) if name == "UNTRMT" else
                _wkb_multiline([(-52.0 + i * 1e-3, -28.1), (-52.0 + i * 1e-3 + 5e-4, -28.1)])
                for i, cod in enumerate(ids)], dtype=object)
        write(str(path), geometry, data, fields, geometry_type=SPATIAL.get(name), crs="EPSG:4674",
              layer=name, driver="OpenFileGDB", append=path.exists())


def write(directory: Path, fmt: str = "csv", missing_geometry: tuple[str, ...] = ("S4",), **kw) -> Path:
    """Write the fixture; returns the directory (csv, parquet) or the ``.gdb`` path (gdb)."""
    directory.mkdir(parents=True, exist_ok=True)
    if fmt == "gdb":
        path = directory / "synthetic.gdb"
        _write_gdb(path, missing_geometry, **kw)
        return path
    for name, df in tables(**kw).items():
        if fmt == "csv":
            df.to_csv(directory / f"{name}.csv", sep=";", index=False)
        else:
            df.to_parquet(directory / f"{name}.parquet", index=False)
    return directory
