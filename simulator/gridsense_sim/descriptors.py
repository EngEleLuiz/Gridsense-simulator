"""Origin-neutral characterisation of a single-transformer low-voltage network.

One entry point, :func:`describe_network`, takes a pandapower network with **exactly one
transformer** and a small metadata mapping, and returns a flat, JSON-serialisable dict of
descriptors. It runs unchanged on a network from the BDGD converter
(:mod:`gridsense_sim.bdgd.builder`) or from any other loader: nothing in it reads a column that
only one origin writes (optional columns are used when present and the fallback is recorded in
the output). It never changes the network passed in and never touches solver, converter or
evaluator code.

Metadata (``meta``)
-------------------
``origin`` (str)
    Data source id; matches a file ``docs/characterization/<origin>.yaml`` when one exists.
``nominal_voltage_v`` (float)
    Nominal **line-to-line** voltage of the LV system, V (``Un``).
``consumer_basis`` (str)
    What ``n_consumers`` counts: ``"consumer_unit"`` (each load element is one consumer unit, as
    in the BDGD converter), ``"load_element"`` (the loader gives no consumer information, the
    load elements are the best available proxy) or ``"declared_customers"`` (the number comes
    from the data source, passed as ``meta["n_consumers"]``).
``source_setpoint_pu`` (float)
    Voltage setpoint of the source at the MV bus, per unit of that bus's nominal voltage.

Graph
-----
The graph has the **LV buses only**: the buses reached from the LV busbar of the transformer
through in-service lines (a line with an open line switch is out). The MV-side bus, the external
grid and the transformer are not part of it; the root is the transformer LV busbar. Parallel
lines are parallel edges. With ``V`` buses, ``E`` edges and one connected component the
**cyclomatic number** is ``mu = E - V + 1``; ``radial = (mu == 0)``. If ``mu > 0`` the path
metrics are computed on the **minimum-impedance spanning tree** (Kruskal on ``|z_edge|``, ties
broken by line index, so relabelling buses does not change it); the other edges still count in
every network-wide total. The function never raises on a loop.

Path metrics, for a bus ``b`` and the tree path ``P(b)`` from the root::

    L(b) = sum_{e in P(b)} length_e                      [km]
    R(b) = sum_{e in P(b)} r_e,  X(b) = sum x_e          [ohm]   r_e = r_ohm_per_km * length / parallel
    Z(b) = hypot(R(b), X(b))                             [ohm]

* longest path: ``max_b L(b)`` and its farthest bus; highest-impedance path: ``max_b Z(b)``
  and its farthest bus; ``farthest_buses_differ`` is true when the two buses are not the same.
  Exact ties go to the lowest bus index.
* ``r_path_ohm``, ``x_path_ohm`` and ``rx_ratio_path = R/X`` belong to the highest-impedance path
  (ratio of the *sums*). ``rx_ratio_network = sum_e r_e / sum_e x_e`` over all edges: never a mean
  of per-segment ratios (that would weight a 1 m drop like a 300 m main).

Counts and sizes
----------------
* ``n_bus`` = number of LV buses in the graph. ``n_bus_reduced`` = ``n_bus`` minus the
  buses of degree 2 that carry no load, no generation (sgen, asymmetric_sgen, gen, storage) and
  are not the root: they only join two segments in series. Removing them does not change any other degree.
* ``n_load_elements`` = in-service ``load`` + ``asymmetric_load`` rows. ``n_consumers`` follows
  ``consumer_basis``; the flag is echoed so a reader cannot mistake a proxy for a count.
* ``transformer_kva = 1000 * sn_mva * parallel``;
  ``kva_per_consumer = transformer_kva / n_consumers``;
  ``peak_over_transformer = S_peak / transformer_kva`` with
  ``S_peak = hypot(sum P, sum Q)`` of the load elements at their nominal (peak) setting,
  scaled by ``scaling``: the loads are taken as coincident peak demand.
* lengths: ``length_total_km``, split into ``length_main_km`` and ``length_service_drops_km``.
  A line is a service drop when it carries the tag ``"service_drop"`` in ``net.line["role"]`` or, if
  there is no such column, in ``net.line["name"]`` (the BDGD converter writes ``segment`` and
  ``service_drop``); with a tag in use, ``service_drop_rule = "tag"``. Without tags the rule is
  ``"leaf_load_edge"``: the edge into a load-carrying leaf bus and the series chain of passive
  degree-2 buses behind it. ``length_per_consumer_km = length_total_km / n_consumers``;
  ``avg_length_to_consumer_km`` = mean over load elements of ``L(bus of the load)``;
  ``linear_load_density_kw_per_km = sum P_kw / length_total_km`` (a *linear* density: no area is
  involved, so it is not called a density of the area).
* topology: ``branching_rate`` = (reduced-graph nodes of degree >= 3) / ``n_bus_reduced``, root included;
  ``n_feeders`` = edges at the root; ``n_leaves`` = non-root buses of degree 1;
  ``n_branch_points`` = non-root buses of degree >= 3; ``branch_points_per_km_longest_path`` =
  ``n_branch_points / longest_path_km``.
* phases: ``phases`` comes from ``net.load["phases"]`` and from the non-zero phases of an
  ``asymmetric_load``; when every load element has one, ``phase_origin = "registered"``, otherwise every
  element is counted as three-phase and ``phase_origin = "imposed_balanced"``. Fractions
  ``phase_{1,2,3}_share_count`` and ``phase_{1,2,3}_share_power`` (by apparent power).
* voltages: ``un_line_line_v = Un``, ``un_line_neutral_v = Un / sqrt(3)``.
* conductors: ``length_share_<class>`` for the classes ``underground``, ``aerial_bundled``,
  ``bare_overhead``, ``overhead_unclassified``, ``unclassified``. An explicit ``net.line["conductor_class"]`` wins;
  otherwise ``type == "cs"`` is underground and an overhead line is bundled or bare by its ``std_type``/name
  (``nfa2x|bundl|twist|abc|aerial`` -> bundled; ``acsr|al/st|aaac|bare`` -> bare), else
  ``overhead_unclassified``: the label is a heuristic and the fraction says so.
  ``ampacity_min_a = min_e max_i_ka * df * parallel * 1000``; ``ampacity_busbar_over_transformer_current`` = sum of
  the ampacities of the edges at the root / ``I_n``, ``I_n = Sn / (sqrt(3) * vn_lv)``.

Transformer and short circuit
-----------------------------
With ``Sn = sn_mva * parallel`` (MVA) and ``vn_lv`` (kV), referred to the LV side::

    Z_T = vk/100 * vn_lv**2 / Sn,   R_T = vkr/100 * vn_lv**2 / Sn,   X_T = sqrt(Z_T**2 - R_T**2)
    trafo_rx_ratio = vkr / sqrt(vk**2 - vkr**2)

Thevenin impedance at the highest-impedance bus with an **infinite upstream bus** (no MV source
impedance) and voltage factor c = 1::

    R_K = R_T + R_path,  X_K = X_T + X_path,  Z_K = hypot(R_K, X_K)
    S_k = Un**2 / Z_K,   I_k3 = Un / (sqrt(3) * Z_K)
    dV/dP = R_K * 1000 / Un**2   [pu per kW injected at unity power factor]

The last line is the linearisation ``dV = (R P + X Q) / Un`` per unit of ``Un`` at ``Q = 0``: a
kW injected raises the voltage, a kW consumed lowers it by the same amount. Optionally
(:func:`describe_network` with ``crosscheck=True``) the three-phase maximum current of the
pandapower IEC 60909 module at the same bus is recorded with the ``c`` factor it used.

No-load voltage and base case
-----------------------------
``v_lv_noload_pu`` is the per-unit voltage at the LV busbar with no load, ignoring the
magnetising branch::

    v = v_source * (Vn_mv_bus / Vn_hv) * (Vn_lv / Vn_lv_bus) / (1 +/- tau)

with ``tau = (tap_pos - tap_neutral) * tap_step_percent / 100`` on the HV side (divide) or on the LV
side (multiply); ``headroom_to_105_pu = 1.05 - v_lv_noload_pu``. The base case is one pandapower
power flow of the network as given with every sgen, asymmetric_sgen, gen and storage switched off:
``base_vmin_pu``, ``base_vmax_pu`` over the LV buses, ``base_max_loading_percent`` over lines and
transformer (``None`` and a note if the power flow does not converge).
"""

from __future__ import annotations

import copy
import math
import re
from collections import defaultdict
from collections.abc import Mapping
from typing import Any

import networkx as nx
import numpy as np
import pandapower as pp

CONSUMER_BASES = ("consumer_unit", "load_element", "declared_customers")
PHASE_ORIGINS = ("registered", "imposed_balanced")
CONDUCTOR_CLASSES = ("underground", "aerial_bundled", "bare_overhead", "overhead_unclassified", "unclassified")
META_KEYS = ("origin", "nominal_voltage_v", "consumer_basis", "source_setpoint_pu")
VOLTAGE_CEILING_PU = 1.05
SQRT3 = math.sqrt(3.0)

_GENERATION = ("sgen", "asymmetric_sgen", "gen", "storage")
_BUNDLED = re.compile(r"nfa2x|bundl|twist|abc|aerial", re.I)
_BARE = re.compile(r"acsr|al/st|aaac|bare", re.I)
_MAIN_TAGS = {"segment", "main"}
_DROP_TAGS = {"service_drop"}


def _num(value: float | None) -> float | None:
    """A finite float or ``None`` (JSON has no NaN)."""
    if value is None:
        return None
    value = float(value)
    return value if math.isfinite(value) else None


def _check_meta(meta: Mapping[str, Any]) -> dict[str, Any]:
    missing = [k for k in META_KEYS if k not in meta]
    if missing:
        raise ValueError(f"meta is missing {missing}; required: {list(META_KEYS)}.")
    out = {k: meta[k] for k in META_KEYS}
    out["nominal_voltage_v"] = float(out["nominal_voltage_v"])
    out["source_setpoint_pu"] = float(out["source_setpoint_pu"])
    if out["nominal_voltage_v"] <= 0 or out["source_setpoint_pu"] <= 0:
        raise ValueError("nominal_voltage_v and source_setpoint_pu must be positive.")
    if out["consumer_basis"] not in CONSUMER_BASES:
        raise ValueError(f"consumer_basis must be one of {CONSUMER_BASES}, got {out['consumer_basis']!r}.")
    if out["consumer_basis"] == "declared_customers":
        n = meta.get("n_consumers")
        if n is None or int(n) <= 0:
            raise ValueError("consumer_basis 'declared_customers' needs a positive meta['n_consumers'].")
        out["n_consumers"] = int(n)
    return out


def _open_line_switches(net: pp.pandapowerNet) -> set[int]:
    if "switch" not in net or not len(net.switch):
        return set()
    sw = net.switch
    return {int(e) for e in sw.loc[(sw["et"] == "l") & ~sw["closed"].astype(bool), "element"]}


def _conductor_class(net: pp.pandapowerNet, idx: int) -> str:
    line = net.line
    if "conductor_class" in line and isinstance(line.at[idx, "conductor_class"], str):
        value = line.at[idx, "conductor_class"]
        return value if value in CONDUCTOR_CLASSES else "unclassified"
    kind = line.at[idx, "type"] if "type" in line else None
    if kind == "cs":
        return "underground"
    if kind == "ol":
        label = f"{line.at[idx, 'std_type'] if 'std_type' in line else ''} {line.at[idx, 'name']}"
        if _BUNDLED.search(label):
            return "aerial_bundled"
        if _BARE.search(label):
            return "bare_overhead"
        return "overhead_unclassified"
    return "unclassified"


def _line_table(net: pp.pandapowerNet) -> list[dict]:
    """In-service lines with the quantities the descriptors need (one dict per line)."""
    out_of_service = _open_line_switches(net)
    tag_col = "role" if "role" in net.line else "name"
    rows = []
    for idx in net.line.index:
        if not bool(net.line.at[idx, "in_service"]) or int(idx) in out_of_service:
            continue
        par = float(net.line.at[idx, "parallel"]) if "parallel" in net.line else 1.0
        length = float(net.line.at[idx, "length_km"])
        df = float(net.line.at[idx, "df"]) if "df" in net.line else 1.0
        imax = float(net.line.at[idx, "max_i_ka"]) * 1000.0 * df * par
        r = float(net.line.at[idx, "r_ohm_per_km"]) * length / par
        x = float(net.line.at[idx, "x_ohm_per_km"]) * length / par
        rows.append({"idx": int(idx), "a": int(net.line.at[idx, "from_bus"]), "b": int(net.line.at[idx, "to_bus"]),
                     "length": length, "r": r, "x": x, "z": math.hypot(r, x), "ampacity": imax,
                     "cls": _conductor_class(net, idx), "tag": str(net.line.at[idx, tag_col])})
    return rows


def _load_table(net: pp.pandapowerNet) -> list[dict]:
    """One dict per in-service load element: bus, P [kW], Q [kvar], S [kVA], phases (or None)."""
    rows = []
    if "load" in net and len(net.load):
        has_phases = "phases" in net.load
        for idx in net.load.index:
            if not bool(net.load.at[idx, "in_service"]):
                continue
            s = float(net.load.at[idx, "scaling"]) if "scaling" in net.load else 1.0
            p, q = net.load.at[idx, "p_mw"] * 1000.0 * s, net.load.at[idx, "q_mvar"] * 1000.0 * s
            ph = net.load.at[idx, "phases"] if has_phases else None
            ph = int(ph) if ph is not None and np.isfinite(ph) and int(ph) in (1, 2, 3) else None
            rows.append({"bus": int(net.load.at[idx, "bus"]), "p": float(p), "q": float(q), "phases": ph})
    if "asymmetric_load" in net and len(net.asymmetric_load):
        al = net.asymmetric_load
        for idx in al.index:
            if not bool(al.at[idx, "in_service"]):
                continue
            s = float(al.at[idx, "scaling"]) if "scaling" in al else 1.0
            pa, pb, pc = (float(al.at[idx, f"p_{ph}_mw"]) for ph in "abc")
            qa, qb, qc = (float(al.at[idx, f"q_{ph}_mvar"]) for ph in "abc")
            n_ph = sum(1 for a, b in zip((pa, pb, pc), (qa, qb, qc)) if a != 0 or b != 0)
            rows.append({"bus": int(al.at[idx, "bus"]), "p": (pa + pb + pc) * 1000.0 * s,
                         "q": (qa + qb + qc) * 1000.0 * s, "phases": n_ph if n_ph in (1, 2, 3) else None})
    return rows


def _generation_buses(net: pp.pandapowerNet) -> set[int]:
    buses: set[int] = set()
    for el in _GENERATION:
        if el in net and len(net[el]):
            tbl = net[el]
            mask = tbl["in_service"].astype(bool) if "in_service" in tbl else slice(None)
            buses |= {int(b) for b in tbl.loc[mask, "bus"]}
    return buses


def _spanning_tree(nodes: set[int], edges: list[dict]) -> list[dict]:
    """Kruskal on ``z`` (ties by line index): the minimum-impedance spanning forest of ``edges``."""
    parent = {n: n for n in nodes}

    def find(n: int) -> int:
        while parent[n] != n:
            parent[n] = parent[parent[n]]
            n = parent[n]
        return n

    tree = []
    for e in sorted(edges, key=lambda e: (e["z"], e["idx"])):
        ra, rb = find(e["a"]), find(e["b"])
        if ra != rb:
            parent[ra] = rb
            tree.append(e)
    return tree


def _walk(root: int, tree: list[dict]) -> dict[int, tuple[float, float, float]]:
    """(L, R, X) of the tree path from ``root`` to every bus."""
    adj: dict[int, list[tuple[int, dict]]] = defaultdict(list)
    for e in tree:
        adj[e["a"]].append((e["b"], e))
        adj[e["b"]].append((e["a"], e))
    acc = {root: (0.0, 0.0, 0.0)}
    stack = [root]
    while stack:
        n = stack.pop()
        for m, e in adj[n]:
            if m not in acc:
                acc[m] = (acc[n][0] + e["length"], acc[n][1] + e["r"], acc[n][2] + e["x"])
                stack.append(m)
    return acc


def _service_drops(edges: list[dict], degree: dict[int, int], root: int, load_buses: set[int],
                   passive: set[int]) -> tuple[set[int], str]:
    """Line indices that are service drops, and the rule that found them."""
    tags = {e["tag"].lower() for e in edges}
    if tags & (_DROP_TAGS | _MAIN_TAGS):
        return {e["idx"] for e in edges if e["tag"].lower() in _DROP_TAGS}, "tag"
    at: dict[int, list[dict]] = defaultdict(list)
    for e in edges:
        if e["a"] != e["b"]:
            at[e["a"]].append(e)
            at[e["b"]].append(e)
    drops: set[int] = set()
    for leaf in sorted(b for b in load_buses if b != root and degree.get(b, 0) == 1):
        bus, last = leaf, None
        while True:
            nxt = [e for e in at[bus] if e["idx"] != last]
            if not nxt:
                break
            e = nxt[0]
            drops.add(e["idx"])
            last = e["idx"]
            bus = e["b"] if e["a"] == bus else e["a"]
            if bus not in passive:
                break
    return drops, "leaf_load_edge"


def _noload_voltage(net: pp.pandapowerNet, ti: int, source_pu: float) -> float:
    t = net.trafo.loc[ti]
    v_mv_bus = float(net.bus.at[int(t["hv_bus"]), "vn_kv"])
    v_lv_bus = float(net.bus.at[int(t["lv_bus"]), "vn_kv"])
    tau = 0.0
    if "tap_pos" in net.trafo and np.isfinite(t.get("tap_pos", np.nan)):
        step = float(t.get("tap_step_percent", 0.0) or 0.0)
        neutral = t.get("tap_neutral", 0.0)
        neutral = float(neutral) if np.isfinite(neutral) else 0.0
        tau = (float(t["tap_pos"]) - neutral) * (step if np.isfinite(step) else 0.0) / 100.0
    side = str(t.get("tap_side", "hv")).lower() if "tap_side" in net.trafo else "hv"
    ratio = (v_mv_bus / float(t["vn_hv_kv"])) * (float(t["vn_lv_kv"]) / v_lv_bus)
    ratio = ratio * (1.0 + tau) if side == "lv" else ratio / (1.0 + tau)
    return source_pu * ratio


def _base_case(net: pp.pandapowerNet, lv_buses: list[int], notes: list[str]) -> dict[str, float | None]:
    work = copy.deepcopy(net)
    for el in _GENERATION:
        if el in work and len(work[el]):
            work[el]["in_service"] = False
    empty = {"base_vmin_pu": None, "base_vmax_pu": None, "base_max_loading_percent": None}
    try:
        pp.runpp(work)
    except Exception as exc:  # noqa: BLE001 -- a descriptor run must not die on a solver failure
        notes.append(f"base-case power flow failed ({type(exc).__name__}); base_* are null")
        return empty
    vm = work.res_bus.loc[lv_buses, "vm_pu"].to_numpy(dtype=float)
    loading = np.concatenate([work.res_line["loading_percent"].to_numpy(dtype=float),
                              work.res_trafo["loading_percent"].to_numpy(dtype=float)])
    loading = loading[np.isfinite(loading)]
    return {"base_vmin_pu": _num(vm.min()), "base_vmax_pu": _num(vm.max()),
            "base_max_loading_percent": _num(loading.max()) if loading.size else None}


def iec60909_crosscheck(net: pp.pandapowerNet, bus: int, *, ik3_descriptor_ka: float,
                        un_v: float) -> dict[str, Any]:
    """Three-phase maximum short-circuit current of pandapower IEC 60909 at ``bus``.

    The upstream is made practically infinite (``s_sc_max_mva = 1e9``); pandapower applies its own voltage factor
    ``c_max`` (1.05 for LV with a 6 % tolerance) and the transformer correction factor ``K_T``; generation is removed from the copy. Both are recorded,
    and ``ik3_pp_over_c_ka / ik3_descriptor_ka`` removes ``c`` so the remaining gap is ``K_T`` and the bus nominal
    voltage if it differs from ``Un``.
    """
    import pandapower.shortcircuit as sc

    work = copy.deepcopy(net)
    for el in _GENERATION:                      # the descriptors are "without generation"; sgen also needs a k factor
        if el in work and len(work[el]):
            work[el].drop(work[el].index, inplace=True)
    work.ext_grid["s_sc_max_mva"] = 1.0e9
    work.ext_grid["rx_max"] = 0.1
    c_max = 1.05
    sc.calc_sc(work, fault="3ph", case="max", lv_tol_percent=6, bus=[bus], branch_results=False)
    ik_pp = float(work.res_bus_sc.at[bus, "ikss_ka"])
    vn_bus_v = float(work.bus.at[bus, "vn_kv"]) * 1000.0
    return {"c_factor_used": c_max, "lv_tol_percent": 6, "bus_vn_v": vn_bus_v,
            "ik3_pp_ka": ik_pp, "ik3_pp_over_c_ka": ik_pp / c_max,
            "ik3_descriptor_ka": ik3_descriptor_ka,
            "ratio_pp_over_c_to_descriptor": (ik_pp / c_max) / (ik3_descriptor_ka * vn_bus_v / un_v)}


def describe_network(net: pp.pandapowerNet, meta: Mapping[str, Any], *, crosscheck: bool = False) -> dict[str, Any]:
    """Descriptors of a single-transformer LV network (see the module docstring for every formula).

    Raises ``ValueError`` for bad metadata or when the network does not have exactly one transformer.
    A loop in the LV graph is not an error: it is reported (``cyclomatic_number``, ``radial = False``).
    """
    meta = _check_meta(meta)
    if len(net.trafo) != 1:
        raise ValueError(f"need exactly one transformer, the network has {len(net.trafo)}.")
    notes: list[str] = []
    ti = int(net.trafo.index[0])
    trafo = net.trafo.loc[ti]
    root = int(trafo["lv_bus"])
    un = meta["nominal_voltage_v"]

    # --- graph on the LV buses ----------------------------------------------------------------------------
    all_edges = _line_table(net)
    g = nx.MultiGraph()
    g.add_node(root)
    for e in all_edges:
        g.add_edge(e["a"], e["b"], key=e["idx"])
    nodes = set(nx.node_connected_component(g, root))
    edges = [e for e in all_edges if e["a"] in nodes]
    n_bus = len(nodes)
    mv_bus = int(trafo["hv_bus"])
    n_isolated = int(sum(1 for b in net.bus.index
                         if b not in nodes and net.bus.at[b, "vn_kv"] < net.bus.at[mv_bus, "vn_kv"]))
    if n_isolated:
        notes.append(f"{n_isolated} bus(es) below the MV level are not connected to the LV busbar and are left out")
    degree: dict[int, int] = defaultdict(int)
    for e in edges:
        if e["a"] != e["b"]:
            degree[e["a"]] += 1
            degree[e["b"]] += 1
    cyclomatic = len(edges) - n_bus + 1
    tree = _spanning_tree(nodes, edges)
    reach = _walk(root, tree)

    loads = _load_table(net)
    load_buses = {ld["bus"] for ld in loads} & nodes
    carrying = load_buses | (_generation_buses(net) & nodes)
    passive = {b for b in nodes if b != root and degree[b] == 2 and b not in carrying}
    n_reduced = n_bus - len(passive)
    reduced_degree = {b: degree[b] for b in nodes if b not in passive}

    # --- path metrics ---------------------------------------------------------------------------------------
    order = sorted(reach)
    far_len = max(order, key=lambda b: (reach[b][0], -b))
    far_z = max(order, key=lambda b: (math.hypot(reach[b][1], reach[b][2]), -b))
    longest_km = reach[far_len][0]
    r_path, x_path = reach[far_z][1], reach[far_z][2]
    sum_r, sum_x = sum(e["r"] for e in edges), sum(e["x"] for e in edges)

    # --- counts, sizes ---------------------------------------------------------------------------------------
    kva = 1000.0 * float(trafo["sn_mva"]) * float(trafo["parallel"] if "parallel" in net.trafo else 1)
    n_load = len(loads)
    n_cons = meta.get("n_consumers", n_load)
    p_kw = sum(ld["p"] for ld in loads)
    q_kvar = sum(ld["q"] for ld in loads)
    s_peak = math.hypot(p_kw, q_kvar)
    total_km = sum(e["length"] for e in edges)
    drops, rule = _service_drops(edges, degree, root, load_buses, passive)
    drop_km = sum(e["length"] for e in edges if e["idx"] in drops)
    reached_loads = [ld for ld in loads if ld["bus"] in reach]
    if len(reached_loads) < n_load:
        notes.append(f"{n_load - len(reached_loads)} load element(s) sit on buses not connected to the LV busbar")
    avg_len = (sum(reach[ld["bus"]][0] for ld in reached_loads) / len(reached_loads)) if reached_loads else None

    registered = bool(loads) and all(ld["phases"] is not None for ld in loads)
    phase_count = {1: 0, 2: 0, 3: 0}
    phase_power = {1: 0.0, 2: 0.0, 3: 0.0}
    for ld in loads:
        ph = ld["phases"] if registered else 3
        phase_count[ph] += 1
        phase_power[ph] += math.hypot(ld["p"], ld["q"])
    s_sum = sum(phase_power.values())

    length_by_class = {c: 0.0 for c in CONDUCTOR_CLASSES}
    for e in edges:
        length_by_class[e["cls"]] += e["length"]

    # --- transformer and short circuit -------------------------------------------------------------------------
    vk, vkr = float(trafo["vk_percent"]), float(trafo["vkr_percent"])
    sn_mva = kva / 1000.0
    vn_lv = float(trafo["vn_lv_kv"])
    z_t = vk / 100.0 * vn_lv ** 2 / sn_mva
    r_t = vkr / 100.0 * vn_lv ** 2 / sn_mva
    x_t = math.sqrt(max(z_t ** 2 - r_t ** 2, 0.0))
    x_pct = math.sqrt(max(vk ** 2 - vkr ** 2, 0.0))
    if abs(vn_lv * 1000.0 - un) / un > 0.01:
        notes.append(f"transformer vn_lv_kv ({vn_lv:g}) differs from the nominal voltage in meta ({un:g} V): "
                     "Z_T uses the transformer rating, S_k and I_k3 use Un")
    r_k, x_k = r_t + r_path, x_t + x_path
    z_k = math.hypot(r_k, x_k)
    ik3_ka = un / (SQRT3 * z_k) / 1000.0 if z_k > 0 else None
    i_n = kva / (SQRT3 * vn_lv)
    at_root = [e["ampacity"] for e in edges if e["a"] != e["b"] and root in (e["a"], e["b"])]
    v_noload = _noload_voltage(net, ti, meta["source_setpoint_pu"])

    out: dict[str, Any] = {
        "origin": meta["origin"], "consumer_basis": meta["consumer_basis"], "phase_origin":
            "registered" if registered else "imposed_balanced",
        "root_bus": root, "cyclomatic_number": int(cyclomatic), "radial": cyclomatic == 0,
        "n_bus": n_bus, "n_bus_reduced": n_reduced,
        "n_load_elements": n_load, "n_consumers": n_cons,
        "transformer_kva": kva, "kva_per_consumer": _num(kva / n_cons) if n_cons else None,
        "peak_apparent_kva": s_peak, "peak_over_transformer": s_peak / kva,
        "length_total_km": total_km, "length_main_km": total_km - drop_km, "length_service_drops_km": drop_km,
        "service_drop_rule": rule, "length_per_consumer_km": _num(total_km / n_cons) if n_cons else None,
        "longest_path_km": longest_km, "longest_path_bus": far_len,
        "highest_impedance_bus": far_z, "z_path_ohm": math.hypot(r_path, x_path),
        "highest_impedance_bus_length_km": reach[far_z][0], "farthest_buses_differ": far_len != far_z,
        "r_path_ohm": r_path, "x_path_ohm": x_path,
        "rx_ratio_path": _num(r_path / x_path) if x_path > 0 else None,
        "rx_ratio_network": _num(sum_r / sum_x) if sum_x > 0 else None,
        "trafo_rx_ratio": _num(vkr / x_pct) if x_pct > 0 else None,
        "trafo_r_ohm": r_t, "trafo_x_ohm": x_t,
        "thevenin_bus": far_z, "r_k_ohm": r_k, "x_k_ohm": x_k, "z_k_ohm": z_k,
        "s_k_mva": _num(un ** 2 / z_k / 1e6) if z_k > 0 else None, "i_k3_ka": _num(ik3_ka),
        "voltage_sensitivity_pu_per_kw": _num(r_k * 1000.0 / un ** 2),
        "avg_length_to_consumer_km": _num(avg_len),
        "branching_rate": sum(1 for d in reduced_degree.values() if d >= 3) / len(reduced_degree),
        "n_feeders": len(at_root),
        "n_leaves": sum(1 for b in nodes if b != root and degree[b] == 1),
        "n_branch_points": sum(1 for b in nodes if b != root and b not in passive and degree[b] >= 3),
        "un_line_line_v": un, "un_line_neutral_v": un / SQRT3,
        "ampacity_min_a": _num(min((e["ampacity"] for e in edges), default=None)),
        "ampacity_busbar_over_transformer_current": _num(sum(at_root) / i_n),
        "v_lv_noload_pu": v_noload, "headroom_to_105_pu": VOLTAGE_CEILING_PU - v_noload,
        "linear_load_density_kw_per_km": _num(p_kw / total_km) if total_km > 0 else None,
        "peak_active_kw": p_kw,
    }
    out["branch_points_per_km_longest_path"] = (
        _num(out["n_branch_points"] / longest_km) if longest_km > 0 else None)
    for ph in (1, 2, 3):
        out[f"phase_{ph}_share_count"] = phase_count[ph] / n_load if n_load else None
        out[f"phase_{ph}_share_power"] = phase_power[ph] / s_sum if s_sum > 0 else None
    for cls in CONDUCTOR_CLASSES:
        out[f"length_share_{cls}"] = length_by_class[cls] / total_km if total_km > 0 else None
    out.update(_base_case(net, sorted(nodes), notes))
    if crosscheck and ik3_ka is not None:
        try:
            out["iec60909_crosscheck"] = iec60909_crosscheck(net, far_z, ik3_descriptor_ka=ik3_ka, un_v=un)
        except Exception as exc:  # noqa: BLE001 -- the cross-check is optional and must not hide the descriptors
            notes.append(f"IEC 60909 cross-check failed ({type(exc).__name__}: {exc})")
    if cyclomatic > 0:
        notes.append(f"{cyclomatic} independent loop(s): path metrics use the minimum-impedance spanning tree")
    out["notes"] = notes
    return out


__all__ = ["CONDUCTOR_CLASSES", "CONSUMER_BASES", "META_KEYS", "PHASE_ORIGINS", "describe_network",
           "iec60909_crosscheck"]
