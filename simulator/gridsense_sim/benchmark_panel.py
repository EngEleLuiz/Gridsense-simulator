"""The 20-network panel of the protocol v7 draft: manifest, substitution rule, network providers, v6 hash check.

Panel manifest (``data-manifests/panel-v7.json``)
------------------------------------------------
``decision_date``
    the freeze date the readiness is judged at (recorded in the draft, never read from the clock).
``protocol_v6_files``
    ``{path: sha256}`` of the v6 files that must stay byte-identical; :func:`verify_v6_files` runs before anything else.
``brazil``
    ten slots: four ``{"origin": "protocol-v6", "label"}`` (a feeder label of ``protocol/protocol-v6.json``) and six
    ``{"origin": "selection", "index"}`` (the n-th entry of ``selected`` in the R-BR-10 selection manifest named in
    ``selection_manifest`` with its sha256).
``europe``
    ten slots, each with a ``primary`` and a pre-declared ``fallback`` side ``{key, source_id, description}`` and a
    ``series`` declaration ``{"days", "resolution_minutes"}`` per side (``null``: no series, S2 not computed).

Substitution rule (:func:`decide_slot`)
---------------------------------------
Decided by readiness at the decision date only. A slot uses its **primary** when all three hold:

1. its loader exists: the key can be built now (:func:`available_networks`);
2. its licence manifest is complete: valid, no ``null`` in title, owner, url, retrieved_on, version and licence fields,
   every listed file hashed, and the licence status is not ``pending_permission``;
3. its OpenDSS cross-check at 1e-3 pu (``max_abs_dv_pu`` of :func:`gridsense_sim.validation.opendss.compare_power_flow`)
   passed on the network as built here.

Otherwise it uses its **fallback**, and the reasons are recorded. The rule reads no hosting-capacity value and no result
file: the only numbers it uses are the cross-check's pass/fail and maximum voltage difference.
"""

from __future__ import annotations

import copy
import hashlib
import json
from collections import deque
from functools import lru_cache
from pathlib import Path
from typing import Any

import pandapower as pp
import pandapower.networks as pn
import pandapower.toolbox as pt

from . import eu_manifest as em
from .pathutil import scrub_paths

CROSS_CHECK_TOLERANCE_PU = 1e-3
N_SLOTS = 10
SCHUTTERWALD_KEY = "schutterwald_median_substation"
KERBER_DORFNETZ_KEY = "kerber_dorfnetz"
FORBIDDEN_RESULT_KEYS = ("lambda_max", "lambda_fail", "hosting_capacity", "total_pv_mw", "capacity")
BRAZIL_ORIGINS = ("protocol-v6", "selection")
EXTRA_ARM_NAME = "prodist_m8_v6_band"
M8_CRITERIA_FILE = "criteria/jurisdictions/prodist_m8.json"
V6_PROTOCOL_FILE = "protocol/protocol-v6.json"
ROOT = Path(__file__).resolve().parents[2]


class PanelError(ValueError):
    """The panel manifest is invalid or a precondition of the draft is not met."""


def sha256_file(path: str | Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


# ------------------------------------------------------------------------------------------------ manifest
def validate_panel(doc: Any) -> list[str]:
    """Problems of a parsed panel manifest (empty when valid)."""
    if not isinstance(doc, dict):
        return ["the panel manifest is not a JSON object"]
    errors = [f"missing field '{k}'" for k in ("panel_id", "decision_date", "protocol_v6_files", "selection_manifest",
                                               "brazil", "europe") if k not in doc]
    if errors:
        return errors
    v6 = doc["protocol_v6_files"]
    if not isinstance(v6, dict) or not v6 or not all(isinstance(h, str) and len(h) == 64 for h in v6.values()):
        errors.append("protocol_v6_files must map paths to 64-hex sha256")
    sel = doc["selection_manifest"]
    sha = sel.get("sha256") if isinstance(sel, dict) else None
    if not (isinstance(sel, dict) and isinstance(sel.get("path"), str)
            and (sha is None or (isinstance(sha, str) and len(sha) == 64))):
        errors.append("selection_manifest needs a path and a sha256 (64 hex, or null while the selection is pending)")
    br = doc["brazil"].get("slots") if isinstance(doc["brazil"], dict) else None
    if not isinstance(br, list) or len(br) != N_SLOTS:
        errors.append(f"brazil.slots must list exactly {N_SLOTS} slots")
    else:
        n6 = sum(1 for s in br if s.get("origin") == "protocol-v6")
        ns = sum(1 for s in br if s.get("origin") == "selection")
        if (n6, ns) != (4, 6):
            errors.append(f"brazil needs 4 protocol-v6 slots and 6 selection slots, found {n6} and {ns}")
        if sorted(s.get("index") for s in br if s.get("origin") == "selection") != list(range(6)):
            errors.append("selection slots must use index 0 to 5 once each")
        if len({s.get("slot") for s in br}) != N_SLOTS:
            errors.append("brazil slot ids must be unique")
    eu = doc["europe"].get("slots") if isinstance(doc["europe"], dict) else None
    if not isinstance(eu, list) or len(eu) != N_SLOTS:
        errors.append(f"europe.slots must list exactly {N_SLOTS} slots")
    else:
        if len({s.get("slot") for s in eu}) != N_SLOTS:
            errors.append("europe slot ids must be unique")
        for s in eu:
            for side in ("primary", "fallback"):
                d = s.get(side)
                if not (isinstance(d, dict) and d.get("key") and d.get("source_id") is not None and d.get("description")):
                    errors.append(f"{s.get('slot')}: {side} needs key, source_id and description")
            for side in ("primary", "fallback"):
                ser = (s.get(side) or {}).get("series")
                if ser is not None and not (isinstance(ser, dict) and set(ser) == {"days", "resolution_minutes"}):
                    errors.append(f"{s.get('slot')}: {side}.series must be null or {{days, resolution_minutes}}")
    return errors


def load_panel(path: str | Path) -> dict[str, Any]:
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    errors = validate_panel(doc)
    if errors:
        raise PanelError(f"{Path(path).name}: " + "; ".join(errors))
    return doc


def verify_v6_files(expected: dict[str, str], root: str | Path = ROOT) -> dict[str, str]:
    """The v6 files exist and have the recorded SHA-256; returns the verified hashes. Runs before anything else."""
    bad = []
    got = {}
    for rel, sha in expected.items():
        p = Path(root) / rel
        got[rel] = sha256_file(p) if p.is_file() else "missing"
        if got[rel] != sha:
            bad.append(f"{rel}: expected {sha[:12]}..., found {got[rel][:12]}")
    if bad:
        raise PanelError("protocol v6 files are not byte-identical to the recorded hashes: " + "; ".join(bad))
    return got


def resolve_brazil(panel: dict[str, Any], root: str | Path = ROOT, *, allow_pending: bool = False) -> list[dict]:
    """The ten Brazilian slots with identifiers (no BDGD value). ``selection`` slots need the R-BR-10 manifest."""
    root = Path(root)
    v6 = json.loads((root / "protocol" / "protocol-v6.json").read_text(encoding="utf-8"))
    feeders = {f["label"]: f for f in v6["feeders"]["list"]}
    sel_cfg = panel["selection_manifest"]
    selected, state = [], "present"
    sel_path = root / sel_cfg["path"]
    if not sel_path.is_file():
        if not allow_pending:
            raise PanelError(f"the R-BR-10 selection manifest {sel_cfg['path']} is not present (use --allow-pending-selection "
                             "to draft with the six selection slots pending).")
        state = "pending"
    else:
        if sel_cfg["sha256"] != sha256_file(sel_path):
            raise PanelError(f"{sel_cfg['path']}: sha256 differs from the panel manifest.")
        doc = json.loads(sel_path.read_text(encoding="utf-8"))
        if not doc.get("complete"):
            raise PanelError("the selection manifest is not complete (quota shortfall or unmet deficit).")
        selected = doc["selected"]
        if len(selected) != 6:
            raise PanelError(f"the selection manifest lists {len(selected)} selected networks, expected 6.")
    out = []
    for s in panel["brazil"]["slots"]:
        if s["origin"] == "protocol-v6":
            f = feeders.get(s["label"])
            if f is None:
                raise PanelError(f"{s['slot']}: label {s['label']!r} is not a feeder of protocol-v6.json")
            out.append({"slot": s["slot"], "origin": "protocol-v6", "id": f["transformer_id"], "label": f["label"],
                        "lv_kv": f["lv_kv"], "state": "fixed"})
        elif state == "pending":
            out.append({"slot": s["slot"], "origin": "selection", "id": None, "label": None, "lv_kv": None,
                        "state": "PENDING: selection manifest not present"})
        else:
            p = selected[s["index"]]
            out.append({"slot": s["slot"], "origin": "selection", "id": p.get("cod_id"), "label": p.get("distributor"),
                        "lv_kv": p.get("lv_kv"), "cell": p.get("cell"), "state": "selected"})
    return out


# ------------------------------------------------------------------------------------------------ networks
def balanced_equivalent(net: pp.pandapowerNet) -> pp.pandapowerNet:
    """Sum the phases of every asymmetric load into one ``load`` (``phases`` keeps the number of loaded phases)."""
    out = copy.deepcopy(net)
    if "asymmetric_load" in out and len(out.asymmetric_load):
        for _, al in out.asymmetric_load.iterrows():
            if not bool(al["in_service"]):
                continue
            p = sum(float(al[f"p_{ph}_mw"]) for ph in "abc") * float(al.get("scaling", 1.0))
            q = sum(float(al[f"q_{ph}_mvar"]) for ph in "abc") * float(al.get("scaling", 1.0))
            n = sum(1 for ph in "abc" if float(al[f"p_{ph}_mw"]) != 0 or float(al[f"q_{ph}_mvar"]) != 0)
            idx = pp.create_load(out, int(al["bus"]), p_mw=p, q_mvar=q)
            out.load.loc[idx, "phases"] = n
        out.asymmetric_load.drop(out.asymmetric_load.index, inplace=True)
    return out


def single_substation(net: pp.pandapowerNet, trafo_index: int) -> pp.pandapowerNet:
    """The network behind one transformer: its LV buses (closed lines only), its MV bus and external grid.

    Lines with an open line switch are left out, the switch table is dropped, so the result has no open switch.
    """
    closed_open = set()
    if len(net.switch):
        sw = net.switch
        closed_open = {int(e) for e in sw.loc[(sw["et"] == "l") & ~sw["closed"].astype(bool), "element"]}
    lines = [(int(r.from_bus), int(r.to_bus)) for i, r in net.line.iterrows()
             if bool(r.in_service) and int(i) not in closed_open]
    adj: dict[int, list[int]] = {}
    for a, b in lines:
        adj.setdefault(a, []).append(b)
        adj.setdefault(b, []).append(a)
    root = int(net.trafo.at[trafo_index, "lv_bus"])
    seen, queue = {root}, deque([root])
    while queue:
        for nxt in adj.get(queue.popleft(), ()):
            if nxt not in seen:
                seen.add(nxt)
                queue.append(nxt)
    keep = seen | {int(net.trafo.at[trafo_index, "hv_bus"])}
    sub = pt.select_subnet(net, keep, include_results=False)
    sub.line.drop([i for i in sub.line.index if int(i) in closed_open], inplace=True)
    for tbl in ("trafo",):
        sub[tbl].drop([i for i in sub[tbl].index if int(i) != trafo_index], inplace=True)
    if len(sub.switch):
        sub.switch.drop(sub.switch.index, inplace=True)
    return sub


def median_kva_trafo(net: pp.pandapowerNet) -> int:
    """Index of the transformer closest to the median rating; ties go to the lowest transformer index."""
    kva = sorted(float(v) for v in net.trafo["sn_mva"])
    n = len(kva)
    median = (kva[(n - 1) // 2] + kva[n // 2]) / 2.0
    return int(min(net.trafo.index, key=lambda i: (abs(float(net.trafo.at[i, "sn_mva"]) - median), int(i))))


def schutterwald_median_substation() -> pp.pandapowerNet:
    net = pn.lv_schutterwald()
    return single_substation(net, median_kva_trafo(net))


def available_networks(data_root: str | Path | None = None, enwl_path: str | Path | None = None) -> dict[str, Any]:
    """Network key -> factory for everything that can be built now (the loader exists)."""
    from .eu_loaders import register_eu_networks
    from .networks import NETWORKS, make_network

    out: dict[str, Any] = {}
    registered = set(register_eu_networks(data_root))
    for key in ("kerber_landnetz", "kerber_vorstadt", "simbench_lv_rural1", "simbench_lv_semiurb4", "simbench_lv_urban6",
                *registered):
        if key in NETWORKS:
            out[key] = (lambda k=key: balanced_equivalent(make_network(k)))
    out["ieee_european_lv_offpeak"] = lambda: balanced_equivalent(make_network("ieee_european_lv_offpeak"))
    out[SCHUTTERWALD_KEY] = schutterwald_median_substation
    out[KERBER_DORFNETZ_KEY] = lambda: pn.create_kerber_dorfnetz()
    if enwl_path is not None:
        from .eu_dss import load_enwl
        out["eu_enwl"] = lambda: load_enwl(enwl_path, name="eu_enwl")
    return out


# ------------------------------------------------------------------------------------------------ rule
def licence_complete(source_id: str | None, manifest_dir: str | Path | None = None) -> tuple[bool, list[str]]:
    """The licence manifest of ``source_id`` is complete (see the module docstring)."""
    if not source_id:
        return False, ["no licence manifest for this source"]
    try:
        m = em.load_manifest(source_id, manifest_dir)
    except em.EuManifestError as exc:
        return False, [str(exc)]
    why = [f"{k} is not recorded" for k in ("title", "owner", "url", "retrieved_on", "version", "licence_name",
                                            "licence_url") if m[k] is None]
    why += [f"sha256 of {f['path']} is not recorded" for f in m["files"] if f["sha256"] is None]
    if m["licence_status"] == "pending_permission":
        why.append("licence_status is pending_permission")
    return not why, why


def cross_check(factory) -> dict[str, Any]:
    """OpenDSS cross-check at the nominal state; only status and ``max_abs_dv_pu`` leave this function."""
    from .validation.opendss import UnsupportedForOpenDss, compare_power_flow

    try:
        out = compare_power_flow(factory())
    except UnsupportedForOpenDss as exc:
        return {"status": "UNSUPPORTED", "max_abs_dv_pu": None, "reason": scrub_paths(str(exc), ROOT)}
    except Exception as exc:  # a loader that cannot build the network at this date: not ready, with the reason kept
        return {"status": "ERROR", "max_abs_dv_pu": None, "reason": scrub_paths(f"{type(exc).__name__}: {exc}", ROOT)}
    dv = out["max_abs_dv_pu"]
    return {"status": "PASS" if dv is not None and dv <= CROSS_CHECK_TOLERANCE_PU else "FAIL", "max_abs_dv_pu": dv}


def loader_code_exists(key: str) -> bool:
    """Whether code that can build ``key`` exists in the repository (the data may still be missing)."""
    from . import eu_loaders as el
    from .networks import NETWORKS

    return (key in NETWORKS or key in el.SIMBENCH_EXTRA or key in el.NORWAY_FOLDERS or key == el.PORTO_KEY
            or key in ("eu_enwl", "eu_mendeley_median", SCHUTTERWALD_KEY, KERBER_DORFNETZ_KEY))


def side_readiness(side: dict, factories: dict[str, Any], manifest_dir: str | Path | None = None) -> dict[str, Any]:
    key = side["key"]
    ready: dict[str, Any] = {"key": key, "loader_exists": key in factories, "loader_code": loader_code_exists(key)}
    why = [] if ready["loader_exists"] else [
        "no loader can build this network at the decision date (" + (
            "loader code exists but its data files are not available or not verified" if ready["loader_code"]
            else "no loader code") + ")"]
    ready["licence_complete"], lic_why = licence_complete(side["source_id"], manifest_dir)
    why += [f"licence manifest: {w}" for w in lic_why]
    if ready["loader_exists"]:
        ready["cross_check"] = cross_check(factories[key])
        if ready["cross_check"]["status"] != "PASS":
            why.append(f"OpenDSS cross-check {ready['cross_check']['status']} (max_abs_dv_pu "
                       f"{ready['cross_check']['max_abs_dv_pu']})")
    else:
        ready["cross_check"] = {"status": "NOT_RUN", "max_abs_dv_pu": None}
    ready["ready"] = not why
    ready["why_not"] = why
    return ready


def decide_slot(slot: dict, factories: dict[str, Any], manifest_dir: str | Path | None = None) -> dict[str, Any]:
    """Primary when ready, otherwise the fallback (its readiness is then recorded too; ``slot_filled`` says if it is ready)."""
    primary = side_readiness(slot["primary"], factories, manifest_dir)
    if primary["ready"]:
        fallback, used, side = None, "primary", slot["primary"]
        filled, reason = True, "primary ready: loader exists, licence manifest complete, cross-check passed"
    else:
        same = slot["fallback"]["key"] == slot["primary"]["key"]
        fallback = primary if same else side_readiness(slot["fallback"], factories, manifest_dir)
        used, side, filled = "fallback", slot["fallback"], fallback["ready"]
        reason = "primary not ready: " + "; ".join(primary["why_not"])
        if not filled:
            reason += " | fallback not ready either: " + "; ".join(fallback["why_not"])
    return {"slot": slot["slot"], "used": used, "used_key": side["key"], "used_source_id": side["source_id"],
            "slot_filled": filled, "primary": primary, "fallback": fallback, "reason": reason,
            "series": side.get("series")}


# ------------------------------------------------------------------------------------------------ extra arms
@lru_cache(maxsize=4)
def _m8_arm(root: str) -> tuple[str, float, float]:
    """``(criterion id, band_min_pu, band_max_pu)`` of the protocol v6 Brazilian reading of PRODIST Module 8.

    The band is the adequate band of ``criteria/jurisdictions/prodist_m8.json`` (``adequate_lo_pu``, ``adequate_hi_pu``),
    which that file states to be the framework band ``prodist_m8_bt`` that v6 declares in ``fixed_parameters``. The
    criterion id is the duration criterion that every v6 Brazilian group on the common arm names: the one shared by
    group Q (voltage base) and group R (QSTS duration) of ``protocol/protocol-v6.json``. Nothing is typed in here.
    """
    base = Path(root)
    m8 = json.loads((base / M8_CRITERIA_FILE).read_text(encoding="utf-8"))
    v6 = json.loads((base / V6_PROTOCOL_FILE).read_text(encoding="utf-8"))
    if v6["fixed_parameters"]["voltage_framework"] != "prodist_m8_bt":
        raise PanelError(f"{V6_PROTOCOL_FILE}: voltage_framework is no longer prodist_m8_bt; review the extra arm.")
    by_group: dict[str, set[str]] = {}
    for run in v6["runs"]:
        if run.get("criterion"):
            by_group.setdefault(run["group"], set()).add(run["criterion"])
    shared = by_group.get("Q_br_voltage_base", set()) & by_group.get("R_br_qsts_duration", set())
    if len(shared) != 1:
        raise PanelError(f"{V6_PROTOCOL_FILE}: expected one criterion shared by groups Q and R, found {sorted(shared)}.")
    return next(iter(shared)), float(m8["adequate_lo_pu"]), float(m8["adequate_hi_pu"])


def extra_arms(decision: dict[str, Any], root: str | Path = ROOT) -> list[dict[str, Any]]:
    """Extra (non-common) criterion arms of one slot: the PRODIST Module 8 arm for a Brazilian network, else none.

    A Brazilian slot is an entry of :func:`resolve_brazil` (``origin`` is ``protocol-v6`` or ``selection``); a decision of
    :func:`decide_slot` (European side) has no such key and gets ``[]``. Only that key of ``decision`` is read.

    The arm reuses the reading of protocol v6: criterion id and band come from ``protocol/protocol-v6.json`` and
    ``criteria/jurisdictions/prodist_m8.json`` (see :func:`_m8_arm`). It is an extra arm, reported next to the common
    0.95 to 1.05 pu main criterion that applies to every network, and it never replaces or modifies that criterion.
    """
    if decision.get("origin") not in BRAZIL_ORIGINS:
        return []
    criterion, lo, hi = _m8_arm(str(Path(root).resolve()))
    return [{"name": EXTRA_ARM_NAME, "criterion": criterion, "band_min_pu": lo, "band_max_pu": hi,
             "rationale": "Same band as protocol v6, a Brazilian regulatory reading (PRODIST Module 8) that is not part of "
                          "the common criterion.",
             "kind": "extra", "sources": [M8_CRITERIA_FILE, V6_PROTOCOL_FILE]}]


def assert_no_result_keys(obj: Any, path: str = "$") -> None:
    """The rule's inputs carry no hosting-capacity value: raise if a key looks like one."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            if str(k) in FORBIDDEN_RESULT_KEYS:
                raise PanelError(f"{path}.{k}: a hosting-capacity value must not reach the substitution rule")
            assert_no_result_keys(v, f"{path}.{k}")
    elif isinstance(obj, (list, tuple)):
        for i, v in enumerate(obj):
            assert_no_result_keys(v, f"{path}[{i}]")


__all__ = ["BRAZIL_ORIGINS", "CROSS_CHECK_TOLERANCE_PU", "EXTRA_ARM_NAME", "KERBER_DORFNETZ_KEY", "PanelError", "SCHUTTERWALD_KEY", "assert_no_result_keys",
           "available_networks", "balanced_equivalent", "cross_check", "decide_slot", "extra_arms", "licence_complete", "load_panel",
           "median_kva_trafo", "resolve_brazil", "schutterwald_median_substation", "side_readiness", "single_substation",
           "loader_code_exists", "validate_panel", "verify_v6_files"]
