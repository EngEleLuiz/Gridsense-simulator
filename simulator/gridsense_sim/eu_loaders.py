"""Loaders for open European single-transformer LV networks (priorities 1 to 3; 4 and 5 are in :mod:`.eu_dss`).

Every loader returns a balanced pandapower network with **exactly one transformer, one in-service external grid and no open
switch** (:func:`check_contract`): the OpenDSS cross-check refuses anything else. A loader that cannot honour the contract,
or that is missing something the owner has to confirm, raises :class:`EuLoaderError` and builds nothing.

=========  ==========================================================  ==========================================
priority   source                                                      what the loader needs
=========  ==========================================================  ==========================================
1          SimBench ``1-LV-rural2/rural3/semiurb5--0-no_sw``           the installed ``simbench`` package
2          Porto 236-bus network, Zenodo 8274780 (XLSX)                the file under ``data/eu/`` + manifest
3          four Norwegian grids, Zenodo 14528192 (per-unit CSV)        the folders + manifest with the base
=========  ==========================================================  ==========================================

What is checked, not assumed
----------------------------
* **Porto**: the base voltage comes from the manifest field ``loader.nominal_voltage_ll_v``. The transformer's rated low-side
  voltage (420 V in the dataset description) is read from the sheet (or ``loader.transformer_lv_rated_v``); when it differs
  from the declared base by more than 1 percent the loader fails, unless ``loader.base_verified`` is true.
* **Norway**: the per-unit files do not say whether the stated 230 V is line-to-line or line-to-neutral. The loader refuses
  to run until the manifest sets ``nominal_voltage_ll_v`` and ``base_verified: true`` for that grid. Per-unit data are
  converted with ``Z_base = Un_ll**2 / S_base`` and ``I_base = S_base / (sqrt(3) * Un_ll)``; the files carry no line length,
  so each line gets ``length_km = 1`` and its whole impedance as ohm per km (length-based descriptors are then not
  meaningful). The transformer is not in the files either: ``loader.networks.<key>.transformer`` must give its data.
* **Layouts** (sheet and column names, file names) are defaults in this module and can be overridden by the manifest
  (``loader.layout``). They were written from the dataset descriptions, **not checked against the real files**, which are
  not in the repository: a missing sheet, column or file stops the loader with the list of what it expected.
* The hourly Norwegian loads become one nominal (peak) load per bus: the maximum of ``p_load`` over the year, with the
  ``q_load`` of that hour, as the BDGD converter takes the peak.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import numpy as np
import pandapower as pp
import pandas as pd

from . import eu_manifest as em
from .pathutil import rel_path

SQRT3 = math.sqrt(3.0)
SIMBENCH_EXTRA = {
    "simbench_lv_rural2": "1-LV-rural2--0-no_sw",
    "simbench_lv_rural3": "1-LV-rural3--0-no_sw",
    "simbench_lv_semiurb5": "1-LV-semiurb5--0-no_sw",
}
NORWAY_FOLDERS = {"eu_norway_39_semi_urban": "39_semi_urban", "eu_norway_56_semi_urban": "56_semi_urban",
                  "eu_norway_50_rural": "50_rural", "eu_norway_80_rural": "80_rural"}
PORTO_KEY = "eu_porto_236"
PORTO_SOURCE = "zenodo_8274780_porto"
NORWAY_SOURCE = "zenodo_14528192_norway"

DEFAULT_PORTO_LAYOUT: dict[str, dict[str, str]] = {
    "buses": {"sheet": "Buses", "id": "bus"},
    "cables": {"sheet": "Cables", "from": "from_bus", "to": "to_bus", "length_m": "length_m",
               "r_ohm_per_km": "r_ohm_per_km", "x_ohm_per_km": "x_ohm_per_km", "max_i_a": "max_i_a"},
    "loads": {"sheet": "Loads", "bus": "bus", "p_kw": "p_kw", "q_kvar": "q_kvar"},
    "transformer": {"sheet": "Transformer", "sn_kva": "sn_kva", "vk_percent": "vk_percent",
                    "vkr_percent": "vkr_percent", "vn_hv_kv": "vn_hv_kv", "vn_lv_v": "vn_lv_v", "lv_bus": "lv_bus"},
}
DEFAULT_NORWAY_FILES = {"bus": "bus.csv", "branch": "branch.csv", "p_load": "p_load.csv", "q_load": "q_load.csv"}
MATPOWER_BUS = ["bus_i", "type", "pd", "qd", "gs", "bs", "area", "vm", "va", "base_kv", "zone", "vmax", "vmin"]
MATPOWER_BRANCH = ["fbus", "tbus", "r", "x", "b", "rate_a", "rate_b", "rate_c", "ratio", "angle", "status"]


class EuLoaderError(RuntimeError):
    """A source cannot be loaded; the message says what is missing or wrong."""


def check_contract(net: pp.pandapowerNet, name: str) -> pp.pandapowerNet:
    """Exactly one transformer, one in-service external grid, no open switch, no out-of-service bus or line."""
    problems = []
    if len(net.trafo) != 1:
        problems.append(f"{len(net.trafo)} transformers (need exactly 1)")
    if int(net.ext_grid["in_service"].sum()) != 1 or len(net.ext_grid) != 1:
        problems.append("need exactly one external grid, in service")
    if len(net.switch) and (~net.switch["closed"].astype(bool)).any():
        problems.append("open switches")
    if not bool(net.bus["in_service"].all()) or not bool(net.line["in_service"].all()):
        problems.append("out-of-service buses or lines")
    if not len(net.load):
        problems.append("no loads")
    if problems:
        raise EuLoaderError(f"{name}: " + "; ".join(problems))
    return net


def _need(frame_columns, wanted: dict[str, str], where: str) -> None:
    missing = [v for k, v in wanted.items() if k != "sheet" and v not in frame_columns]
    if missing:
        raise EuLoaderError(f"{where}: missing column(s) {missing}; found {list(frame_columns)}")


def _merge_layout(default: dict, override: dict | None) -> dict:
    out = {k: dict(v) for k, v in default.items()}
    for k, v in (override or {}).items():
        out.setdefault(k, {}).update(v)
    return out


def _finish(net: pp.pandapowerNet, name: str, manifest: dict, key: str) -> pp.pandapowerNet:
    check_contract(net, name)
    diffs = em.check_counts(net, manifest, key)
    if diffs:
        raise EuLoaderError(f"{name}: the loaded network differs from the manifest: " + "; ".join(diffs))
    try:
        pp.runpp(net)
    except pp.LoadflowNotConverged as exc:
        raise EuLoaderError(f"{name}: the power flow does not converge at nominal load") from exc
    return net


# --------------------------------------------------------------------------------------------- priority 1
def simbench_factory(code: str):
    """Same pipeline as the loaded rural1, semiurb4 and urban6: ``simbench.get_simbench_net`` (scenario 0)."""
    from .networks import _simbench

    if not code.endswith("--0-no_sw"):
        raise EuLoaderError(f"only scenario 0, no-switch SimBench grids are loaded, got {code!r}")
    make = _simbench(code)

    def factory() -> pp.pandapowerNet:
        return check_contract(make(), code)
    return factory


# --------------------------------------------------------------------------------------------- priority 2
def load_porto(xlsx: str | Path, manifest: dict[str, Any]) -> pp.pandapowerNet:
    """The 236-bus Porto network from the XLSX of Zenodo record 8274780 (see the module docstring)."""
    cfg = manifest.get("loader") or {}
    declared = cfg.get("nominal_voltage_ll_v")
    if not isinstance(declared, (int, float)) or declared <= 0:
        raise EuLoaderError("Porto: the manifest field loader.nominal_voltage_ll_v (declared base voltage, V) is not set.")
    lay = _merge_layout(DEFAULT_PORTO_LAYOUT, cfg.get("layout"))
    path = Path(xlsx)
    if not path.is_file():
        raise EuLoaderError(f"Porto: {rel_path(path, em.ROOT)} not found (the file is placed there by the owner, never downloaded).")
    sheets = {}
    for part, spec in lay.items():
        try:
            sheets[part] = pd.read_excel(path, sheet_name=spec["sheet"])
        except ValueError as exc:
            raise EuLoaderError(f"Porto: sheet {spec['sheet']!r} not found in {path.name}: {exc}") from exc
        _need(sheets[part].columns, spec, f"Porto sheet {spec['sheet']!r}")
    t, tl = sheets["transformer"], lay["transformer"]
    if len(t) != 1:
        raise EuLoaderError(f"Porto: the transformer sheet has {len(t)} rows, expected 1.")
    row = t.iloc[0]
    rated_lv_v = float(row[tl["vn_lv_v"]]) if pd.notna(row[tl["vn_lv_v"]]) else cfg.get("transformer_lv_rated_v")
    if not rated_lv_v:
        raise EuLoaderError("Porto: the transformer rated low-side voltage is neither in the sheet nor in "
                            "loader.transformer_lv_rated_v.")
    gap = abs(rated_lv_v - declared) / declared
    if gap > 0.01 and cfg.get("base_verified") is not True:
        raise EuLoaderError(
            f"Porto: transformer rated low-side voltage {rated_lv_v:g} V differs from the declared base {declared:g} V "
            f"by {gap:.1%} (more than 1 percent). Confirm the base in the dataset and set loader.base_verified to true "
            "in the manifest, or correct loader.nominal_voltage_ll_v.")
    net = pp.create_empty_network(name="eu_porto_236")
    bl, cl, ll = lay["buses"], lay["cables"], lay["loads"]
    bus_of = {b: pp.create_bus(net, vn_kv=declared / 1000.0, name=str(b)) for b in sheets["buses"][bl["id"]]}
    cab = sheets["cables"]
    for need in (cl["from"], cl["to"]):
        unknown = set(cab[need]) - set(bus_of)
        if unknown:
            raise EuLoaderError(f"Porto: cables reference buses missing from the bus sheet: {sorted(unknown)[:5]}")
    for _, c in cab.iterrows():
        pp.create_line_from_parameters(
            net, bus_of[c[cl["from"]]], bus_of[c[cl["to"]]], length_km=float(c[cl["length_m"]]) / 1000.0,
            r_ohm_per_km=float(c[cl["r_ohm_per_km"]]), x_ohm_per_km=float(c[cl["x_ohm_per_km"]]), c_nf_per_km=0.0,
            max_i_ka=float(c[cl["max_i_a"]]) / 1000.0)
    for _, ld in sheets["loads"].iterrows():
        if ld[ll["bus"]] not in bus_of:
            raise EuLoaderError(f"Porto: load on unknown bus {ld[ll['bus']]!r}")
        pp.create_load(net, bus_of[ld[ll["bus"]]], p_mw=float(ld[ll["p_kw"]]) / 1000.0,
                       q_mvar=float(ld[ll["q_kvar"]]) / 1000.0)
    mv = pp.create_bus(net, vn_kv=float(row[tl["vn_hv_kv"]]), name="mv_source")
    pp.create_ext_grid(net, mv, vm_pu=float(cfg.get("source_vm_pu", 1.0)))
    pp.create_transformer_from_parameters(
        net, mv, bus_of[row[tl["lv_bus"]]], sn_mva=float(row[tl["sn_kva"]]) / 1000.0, vn_hv_kv=float(row[tl["vn_hv_kv"]]),
        vn_lv_kv=rated_lv_v / 1000.0, vk_percent=float(row[tl["vk_percent"]]), vkr_percent=float(row[tl["vkr_percent"]]),
        pfe_kw=0.0, i0_percent=0.0, name="distribution_transformer")
    return _finish(net, "Porto", manifest, PORTO_KEY)


# --------------------------------------------------------------------------------------------- priority 3
def _read_matpower(path: Path, names: list[str]) -> pd.DataFrame:
    """A MATPOWER-style CSV, with or without a header row (positional MATPOWER order when there is none)."""
    if not path.is_file():
        raise EuLoaderError(f"Norway: {rel_path(path, em.ROOT)} not found.")
    probe = pd.read_csv(path, header=None, nrows=1)
    numeric = all(isinstance(v, (int, float, np.number)) for v in probe.iloc[0])
    if numeric:
        frame = pd.read_csv(path, header=None)
        frame.columns = names[:frame.shape[1]] + [f"extra_{i}" for i in range(max(frame.shape[1] - len(names), 0))]
        return frame
    frame = pd.read_csv(path)
    frame.columns = [str(c).strip().lower() for c in frame.columns]
    return frame


def load_norway(folder: str | Path, manifest: dict[str, Any], key: str) -> pp.pandapowerNet:
    """One Norwegian grid of Zenodo record 14528192; refuses until the base voltage is confirmed in the manifest."""
    cfg = ((manifest.get("loader") or {}).get("networks") or {}).get(key)
    if cfg is None:
        raise EuLoaderError(f"Norway: the manifest has no loader.networks.{key} entry.")
    un = cfg.get("nominal_voltage_ll_v")
    if not isinstance(un, (int, float)) or isinstance(un, bool) or un <= 0 or cfg.get("base_verified") is not True:
        raise EuLoaderError(
            f"Norway {key}: refusing to run. The stated 230 V is not known to be line-to-line or line-to-neutral; set "
            "loader.networks." + key + ".nominal_voltage_ll_v (the line-to-line base, V) and base_verified to true in the "
            "manifest once the dataset documentation confirms it.")
    base_mva = cfg.get("base_mva")
    if not isinstance(base_mva, (int, float)) or base_mva <= 0:
        raise EuLoaderError(f"Norway {key}: loader.networks.{key}.base_mva (the S_base of the per-unit files) is not set.")
    trafo = cfg.get("transformer")
    if not isinstance(trafo, dict) or not {"sn_kva", "vk_percent", "vkr_percent", "vn_hv_kv"} <= set(trafo):
        raise EuLoaderError(f"Norway {key}: the files hold no transformer; give loader.networks.{key}.transformer "
                            "(sn_kva, vk_percent, vkr_percent, vn_hv_kv).")
    folder = Path(folder)
    files = {**DEFAULT_NORWAY_FILES, **(cfg.get("files") or {})}
    bus = _read_matpower(folder / files["bus"], MATPOWER_BUS)
    br = _read_matpower(folder / files["branch"], MATPOWER_BRANCH)
    for frame, cols, what in ((bus, ["bus_i", "type"], "bus"), (br, ["fbus", "tbus", "r", "x", "rate_a"], "branch")):
        missing = [c for c in cols if c not in frame]
        if missing:
            raise EuLoaderError(f"Norway {key}: {what} file lacks column(s) {missing}; has {list(frame.columns)}")
    if "ratio" in br and ((br["ratio"].fillna(0) != 0) & (br["ratio"].fillna(0) != 1)).any():
        raise EuLoaderError(f"Norway {key}: a branch has a tap ratio: the grid would have more than one transformer.")
    slack = bus.loc[bus["type"] == 3, "bus_i"]
    if len(slack) != 1:
        raise EuLoaderError(f"Norway {key}: expected one reference bus (type 3), found {len(slack)}.")
    z_base = un ** 2 / (base_mva * 1e6)
    i_base_ka = base_mva * 1e6 / (SQRT3 * un) / 1000.0
    net = pp.create_empty_network(name=key)
    bus_of = {int(b): pp.create_bus(net, vn_kv=un / 1000.0) for b in bus["bus_i"]}
    for _, b in br.iterrows():
        if "status" in br and b["status"] == 0:          # an open branch is left out, not built as an open element
            continue
        i_ka = float(b["rate_a"]) * i_base_ka if b["rate_a"] > 0 else cfg.get("default_max_i_ka")
        if not i_ka:
            raise EuLoaderError(f"Norway {key}: branch {int(b['fbus'])}-{int(b['tbus'])} has no rating (rate_a is 0); "
                                f"set loader.networks.{key}.default_max_i_ka.")
        pp.create_line_from_parameters(net, bus_of[int(b["fbus"])], bus_of[int(b["tbus"])], length_km=1.0,
                                       r_ohm_per_km=float(b["r"]) * z_base, x_ohm_per_km=float(b["x"]) * z_base,
                                       c_nf_per_km=0.0, max_i_ka=float(i_ka))
    p = pd.read_csv(folder / files["p_load"])
    q = pd.read_csv(folder / files["q_load"])
    if p.shape != q.shape or list(p.columns) != list(q.columns):
        raise EuLoaderError(f"Norway {key}: p_load and q_load differ in shape or columns.")
    for col in p.columns:
        try:
            node = int(col)
        except ValueError as exc:
            raise EuLoaderError(f"Norway {key}: load column {col!r} is not a bus number.") from exc
        if node not in bus_of:
            raise EuLoaderError(f"Norway {key}: load column {col!r} is not a bus of the grid.")
        hour = int(p[col].to_numpy().argmax())
        p_pu, q_pu = float(p[col].iloc[hour]), float(q[col].iloc[hour])
        if p_pu > 0:
            pp.create_load(net, bus_of[node], p_mw=p_pu * base_mva, q_mvar=q_pu * base_mva)
    mv = pp.create_bus(net, vn_kv=float(trafo["vn_hv_kv"]), name="mv_source")
    pp.create_ext_grid(net, mv, vm_pu=float(cfg.get("source_vm_pu", 1.0)))
    pp.create_transformer_from_parameters(
        net, mv, bus_of[int(slack.iloc[0])], sn_mva=float(trafo["sn_kva"]) / 1000.0, vn_hv_kv=float(trafo["vn_hv_kv"]),
        vn_lv_kv=un / 1000.0, vk_percent=float(trafo["vk_percent"]), vkr_percent=float(trafo["vkr_percent"]),
        pfe_kw=0.0, i0_percent=0.0, name="distribution_transformer")
    return _finish(net, f"Norway {key}", manifest, key)


# --------------------------------------------------------------------------------------------- registry
def register_eu_networks(data_root: str | Path | None = None, manifest_dir: str | Path | None = None) -> list[str]:
    """Register every EU network that can be loaded now and return their keys.

    The three SimBench grids are always registered. A data-backed source is registered only when its manifest is valid and
    its files are present with the recorded SHA-256; the others are skipped without error (a loader still fails loudly when
    called). Registered networks are not part of the hosting-capacity panel (``hc_panel=False``).
    """
    from .networks import NETWORKS, register_network

    root = Path(data_root or em.DATA_DIR)
    keys = []

    def add(key, factory, description, citation, source):
        if key not in NETWORKS:
            register_network(key, factory, default_framework="en50160_envelope", voltage_levels_kv=(0.4,),
                             country="Europe", kind="benchmark", description=description, citation=citation, source=source)
        keys.append(key)

    manifest = em.load_manifest("simbench", manifest_dir)
    for key, code in SIMBENCH_EXTRA.items():
        add(key, simbench_factory(code), f"SimBench {code}", manifest["attribution_text"], f"eu_loader:simbench:{code}")
    for source, keys_for in ((PORTO_SOURCE, [PORTO_KEY]), (NORWAY_SOURCE, list(NORWAY_FOLDERS))):
        try:
            m = em.load_manifest(source, manifest_dir)
            em.verify_files(m, root / source)
        except em.EuManifestError:
            continue
        for key in keys_for:
            if source == PORTO_SOURCE:
                xlsx = root / source / m["files"][0]["path"]
                add(key, lambda x=xlsx, mm=m: load_porto(x, mm), "Porto 236-bus LV network", m["attribution_text"],
                    f"eu_loader:{source}")
            else:
                folder = root / source / NORWAY_FOLDERS[key]
                add(key, lambda f=folder, mm=m, k=key: load_norway(f, mm, k), f"Norwegian LV grid {NORWAY_FOLDERS[key]}",
                    m["attribution_text"], f"eu_loader:{source}")
    try:
        from .eu_dss import MENDELEY_KEY, MENDELEY_SOURCE, load_mendeley_median

        m = em.load_manifest(MENDELEY_SOURCE, manifest_dir)
        em.verify_files(m, root / MENDELEY_SOURCE)
        master = root / MENDELEY_SOURCE / (m.get("loader") or {}).get("master", "master.dss")
        add(MENDELEY_KEY, lambda: load_mendeley_median(master, m)[0], "Median-customer transformer of the Mendeley "
            "685vgp64sm system", m["attribution_text"], f"eu_loader:{MENDELEY_SOURCE}")
    except em.EuManifestError:
        pass
    return keys


__all__ = ["EuLoaderError", "NORWAY_FOLDERS", "PORTO_KEY", "SIMBENCH_EXTRA", "check_contract", "load_norway", "load_porto",
           "register_eu_networks", "simbench_factory"]
