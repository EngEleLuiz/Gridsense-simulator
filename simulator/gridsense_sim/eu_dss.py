"""Single-transformer LV networks from OpenDSS models (priorities 4 and 5).

* **Priority 4**: the OpenDSS system of Mendeley record 685vgp64sm (30 transformers, 4-wire). :func:`load_mendeley_median`
  partitions it by transformer and returns the one whose customer count is the median of the set.
* **Priority 5**: :func:`load_enwl` reads a **local** copy of an ENWL LV network model that the user placed under ``data/``
  and merges the feeders of one network into one transformer network. It has no download code, never opens a file for
  writing and keeps nothing: the licence of the ENWL models is ``pending_permission`` in its manifest, so the files stay the
  user's own copy.

The OpenDSS files are read with the OpenDSS engine itself (``opendssdirect.py``, extra ``validation``), so the DSS syntax is
not re-implemented here; the elements are then pulled out through the engine's API into plain dicts (:class:`DssModel`).

From OpenDSS to the balanced equivalent
---------------------------------------
* **Partition.** A transformer's LV network is the set of buses reached from its low-voltage winding bus through lines
  (never through a transformer). Two transformers whose LV networks touch are an error. Customers of a partition are
  the loads with positive kW on its buses.
* **Median.** With ``n`` transformers sorted by (customers, name), the one at index ``(n - 1) // 2`` is taken (the lower
  median when ``n`` is even); the median count and the choice are in the loader's return value of :func:`select_median`.
* **Neutral and phases.** The neutral is flattened the way the IEEE European LV loader is used in the balanced path:
  phase powers are summed into one ``load`` per OpenDSS load (``net.load["phases"]`` keeps the number of phase conductors),
  and every line becomes one positive-sequence line. For a 4-conductor line the neutral is eliminated first (Kron
  reduction, ``Z = Z_pp - Z_pn * Z_nn**-1 * Z_np``), then ``Z1 = mean(diag Z) - mean(off-diagonal Z)``; for a 1- or 2-conductor
  line the engine's ``R1, X1`` are used. Line capacitance is neglected, as in the BDGD converter.
* **Transformer.** ``vkr = %R(winding 1) + %R(winding 2)``, ``vk = hypot(vkr, %XHL)``, rated kVA of the model; the winding with
  the higher kV is the primary. No-load losses are taken from ``%noloadloss`` when the engine exposes it, else zero.
* **Source.** One MV bus at the primary kV, one external grid at the per-unit setting of the model's Vsource (the MV network
  between the source and this transformer is not represented: the voltage there is an assumption).
"""

from __future__ import annotations

import math
from collections import defaultdict, deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pandapower as pp

from . import eu_manifest as em
from .eu_loaders import EuLoaderError, check_contract

try:  # optional dependency
    import opendssdirect as dss
except ImportError:  # pragma: no cover - exercised only without the extra
    dss = None

MENDELEY_SOURCE = "mendeley_685vgp64sm"
MENDELEY_KEY = "eu_mendeley_median"
# OpenDSS length unit code -> km per unit
UNIT_KM = {1: 1.609344, 2: 0.3048, 3: 1.0, 4: 0.001, 5: 0.0003048, 6: 0.0000254, 7: 1e-5, 8: 1e-6}


@dataclass
class DssModel:
    lines: list[dict] = field(default_factory=list)
    loads: list[dict] = field(default_factory=list)
    transformers: list[dict] = field(default_factory=list)
    source: dict | None = None


def _bus(name: str) -> str:
    return name.split(".")[0].lower()


def _nodes(name: str) -> list[int]:
    return [int(n) for n in name.split(".")[1:] if n.isdigit() and int(n) > 0]


def read_dss(master: str | Path) -> DssModel:
    """Compile one DSS master file with the OpenDSS engine and extract lines, loads, transformers and the source."""
    if dss is None:
        raise EuLoaderError('Reading OpenDSS models needs opendssdirect.py: pip install -e "simulator[validation]".')
    master = Path(master)
    if not master.is_file():
        raise EuLoaderError(f"{master} not found.")
    dss.Command("Clear")
    dss.Command(f'Redirect "{master.as_posix()}"')
    dss.Command("Calcvoltagebases")                       # builds the bus list when the file did not
    if dss.Circuit.NumBuses() == 0:
        raise EuLoaderError(f"{master.name}: OpenDSS compiled no circuit.")
    model = DssModel()
    flag = dss.Lines.First()
    while flag:
        names = dss.CktElement.BusNames()
        unit = int(dss.Lines.Units())
        if unit not in UNIT_KM:
            raise EuLoaderError(f"line {dss.Lines.Name()}: length unit code {unit} is not supported (need mi, kft, km, m, ft, in, cm or mm).")
        model.lines.append({
            "name": dss.Lines.Name().lower(), "bus1": _bus(names[0]), "bus2": _bus(names[1]),
            "phases": int(dss.Lines.Phases()), "length": float(dss.Lines.Length()), "unit_km": UNIT_KM[unit],
            "rmatrix": list(dss.Lines.RMatrix()), "xmatrix": list(dss.Lines.XMatrix()),
            "r1": float(dss.Lines.R1()), "x1": float(dss.Lines.X1()), "amps": float(dss.Lines.NormAmps())})
        flag = dss.Lines.Next()
    flag = dss.Loads.First()
    while flag:
        bus = dss.CktElement.BusNames()[0]
        nodes = _nodes(bus)
        model.loads.append({"name": dss.Loads.Name().lower(), "bus": _bus(bus), "kw": float(dss.Loads.kW()),
                            "kvar": float(dss.Loads.kvar()), "phases": len(nodes) if nodes else 3})
        flag = dss.Loads.Next()
    flag = dss.Transformers.First()
    while flag:
        if int(dss.Transformers.NumWindings()) != 2:
            raise EuLoaderError(f"transformer {dss.Transformers.Name()}: only two-winding transformers are supported.")
        names = dss.CktElement.BusNames()
        wdg = []
        for i in (1, 2):
            dss.Transformers.Wdg(i)
            wdg.append({"bus": _bus(names[i - 1]), "kv": float(dss.Transformers.kV()), "r": float(dss.Transformers.R())})
        try:
            noload = float(dss.Properties.Value("%noloadloss") or 0.0)
        except Exception:  # noqa: BLE001 -- the property is optional and engine versions differ
            noload = 0.0
        model.transformers.append({"name": dss.Transformers.Name().lower(), "kva": float(dss.Transformers.kVA()),
                                   "xhl": float(dss.Transformers.Xhl()), "windings": wdg, "noload_percent": noload})
        flag = dss.Transformers.Next()
    if dss.Vsources.First():
        bus = dss.CktElement.BusNames()[0]
        model.source = {"bus": _bus(bus), "pu": float(dss.Vsources.PU()), "basekv": float(dss.Vsources.BasekV())}
    return model


def merge_models(models: list[DssModel]) -> DssModel:
    """Union of models read from several feeder files: the same element (name and buses) is kept once."""
    out = DssModel(source=next((m.source for m in models if m.source), None))
    seen: set[tuple] = set()
    for m in models:
        for kind, rows, key in (("lines", m.lines, lambda r: (r["name"], r["bus1"], r["bus2"])),
                                ("loads", m.loads, lambda r: (r["name"], r["bus"])),
                                ("transformers", m.transformers, lambda r: (r["name"], r["windings"][0]["bus"],
                                                                            r["windings"][1]["bus"]))):
            for r in rows:
                k = (kind, key(r))
                if k not in seen:
                    seen.add(k)
                    getattr(out, kind).append(r)
    return out


def _sides(t: dict) -> tuple[dict, dict]:
    """(primary, secondary) windings: the higher kV is the primary."""
    a, b = t["windings"]
    return (a, b) if a["kv"] >= b["kv"] else (b, a)


def partition(model: DssModel) -> list[dict]:
    """One entry per transformer: its LV buses, lines, loads and customer count."""
    adj: dict[str, list[str]] = defaultdict(list)
    for ln in model.lines:
        adj[ln["bus1"]].append(ln["bus2"])
        adj[ln["bus2"]].append(ln["bus1"])
    lv_roots = {t["name"]: _sides(t)[1]["bus"] for t in model.transformers}
    parts = []
    for t in model.transformers:
        root = lv_roots[t["name"]]
        seen, queue = {root}, deque([root])
        while queue:
            for nxt in adj[queue.popleft()]:
                if nxt not in seen:
                    seen.add(nxt)
                    queue.append(nxt)
        clash = [n for n, r in lv_roots.items() if n != t["name"] and r in seen]
        if clash:
            raise EuLoaderError(f"transformers {t['name']} and {clash[0]} share an LV network; cannot partition.")
        loads = [ld for ld in model.loads if ld["bus"] in seen and ld["kw"] > 0]
        parts.append({"transformer": t, "buses": seen, "lines": [ln for ln in model.lines if ln["bus1"] in seen],
                      "loads": loads, "customers": len(loads)})
    return parts


def select_median(parts: list[dict]) -> tuple[dict, dict]:
    """The partition at the lower median of the customer counts, and a record of the choice."""
    if not parts:
        raise EuLoaderError("the model has no transformer.")
    ranked = sorted(parts, key=lambda p: (p["customers"], p["transformer"]["name"]))
    pick = ranked[(len(ranked) - 1) // 2]
    counts = [p["customers"] for p in ranked]
    return pick, {"n_transformers": len(ranked), "customers_sorted": counts, "median_customers": float(np.median(counts)),
                  "selected_transformer": pick["transformer"]["name"], "selected_customers": pick["customers"]}


def _z1(line: dict) -> complex:
    """Positive-sequence impedance per length unit of the line (neutral eliminated, see the module docstring)."""
    n = line["phases"]
    if n >= 3 and len(line["rmatrix"]) == n * n:
        z = (np.array(line["rmatrix"]) + 1j * np.array(line["xmatrix"])).reshape(n, n)
        if n == 4:
            z = z[:3, :3] - np.outer(z[:3, 3], z[3, :3]) / z[3, 3]
        return complex(np.mean(np.diag(z)) - (z.sum() - np.trace(z)) / (z.shape[0] * (z.shape[0] - 1)))
    return complex(line["r1"], line["x1"])


def to_pandapower(part: dict, model: DssModel, *, name: str, default_max_i_a: float | None = None) -> pp.pandapowerNet:
    """The balanced equivalent of one partition (see the module docstring)."""
    t = part["transformer"]
    hv, lv = _sides(t)
    if model.source is None:
        raise EuLoaderError("the model has no Vsource: the external grid has no setpoint.")
    vkr = t["windings"][0]["r"] + t["windings"][1]["r"]
    net = pp.create_empty_network(name=name)
    bus_of = {b: pp.create_bus(net, vn_kv=lv["kv"], name=b) for b in sorted(part["buses"])}
    for ln in part["lines"]:
        z = _z1(ln)
        length_km = ln["length"] * ln["unit_km"]
        amps = ln["amps"] or default_max_i_a
        if length_km <= 0 or not amps:
            raise EuLoaderError(f"line {ln['name']}: needs a positive length and a rating (normamps).")
        pp.create_line_from_parameters(
            net, bus_of[ln["bus1"]], bus_of[ln["bus2"]], length_km=length_km,
            r_ohm_per_km=z.real * ln["length"] / length_km, x_ohm_per_km=z.imag * ln["length"] / length_km,
            c_nf_per_km=0.0, max_i_ka=amps / 1000.0, name=ln["name"])
    for ld in part["loads"]:
        pp.create_load(net, bus_of[ld["bus"]], p_mw=ld["kw"] / 1000.0, q_mvar=ld["kvar"] / 1000.0, name=ld["name"])
    net.load["phases"] = [ld["phases"] for ld in part["loads"]]
    mv = pp.create_bus(net, vn_kv=hv["kv"], name="mv_source")
    pp.create_ext_grid(net, mv, vm_pu=model.source["pu"])
    vk = math.hypot(vkr, t["xhl"])
    pp.create_transformer_from_parameters(
        net, mv, bus_of[lv["bus"]], sn_mva=t["kva"] / 1000.0, vn_hv_kv=hv["kv"], vn_lv_kv=lv["kv"], vk_percent=vk,
        vkr_percent=vkr, pfe_kw=t["noload_percent"] / 100.0 * t["kva"], i0_percent=0.0, name=t["name"])
    return net


def _solved(net: pp.pandapowerNet, name: str) -> pp.pandapowerNet:
    check_contract(net, name)
    try:
        pp.runpp(net)
    except pp.LoadflowNotConverged as exc:
        raise EuLoaderError(f"{name}: the power flow does not converge at nominal load") from exc
    return net


def load_mendeley_median(master: str | Path, manifest: dict[str, Any] | None = None
                         ) -> tuple[pp.pandapowerNet, dict]:
    """Median-customer transformer of the Mendeley 685vgp64sm system; returns the network and the selection record."""
    model = read_dss(master)
    pick, record = select_median(partition(model))
    cfg = (manifest or {}).get("loader") or {}
    net = to_pandapower(pick, model, name=MENDELEY_KEY, default_max_i_a=cfg.get("default_max_i_a"))
    net = _solved(net, MENDELEY_KEY)
    if manifest is not None:
        diffs = em.check_counts(net, manifest, MENDELEY_KEY)
        if diffs:
            raise EuLoaderError(f"{MENDELEY_KEY}: the loaded network differs from the manifest: " + "; ".join(diffs))
    return net, record


def _enwl_masters(path: Path) -> list[Path]:
    if path.is_file():
        return [path]
    feeders = sorted(p for pat in ("Feeder*/[Mm]aster*", "feeder*/[Mm]aster*") for p in path.glob(pat) if p.is_file())
    own = sorted(p for p in path.glob("[Mm]aster*") if p.is_file())
    found = feeders or own
    if not found:
        raise EuLoaderError(f"ENWL: no master file (Master*.dss or Master*.txt) in {path} or its Feeder* folders.")
    return found


def load_enwl(path: str | Path, *, name: str = "eu_enwl", data_root: str | Path | None = None,
              default_max_i_a: float | None = None) -> pp.pandapowerNet:
    """One ENWL LV network from a local copy under ``data/``; the feeders found are merged into one transformer network.

    Nothing is downloaded, copied or stored. The copy must be below ``data_root`` (default: the repository's ``data/``,
    which git ignores), so a file of a source whose licence is pending permission cannot end up in a tracked folder.
    """
    path = Path(path).resolve()
    root = Path(data_root or em.ROOT / "data").resolve()
    try:
        path.relative_to(root)
    except ValueError as exc:
        raise EuLoaderError(f"ENWL: {path} is not under {root}; place your own copy there (it is git-ignored).") from exc
    if not path.exists():
        raise EuLoaderError(f"ENWL: {path} does not exist; the loader never downloads anything.")
    model = merge_models([read_dss(m) for m in _enwl_masters(path)])
    parts = partition(model)
    if len(parts) != 1:
        raise EuLoaderError(f"ENWL: the merged network has {len(parts)} transformers; expected exactly one.")
    return _solved(to_pandapower(parts[0], model, name=name, default_max_i_a=default_max_i_a), name)


__all__ = ["DssModel", "MENDELEY_KEY", "MENDELEY_SOURCE", "load_enwl", "load_mendeley_median", "merge_models",
           "partition", "read_dss", "select_median", "to_pandapower"]
