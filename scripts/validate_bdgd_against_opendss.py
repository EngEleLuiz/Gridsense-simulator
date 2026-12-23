"""Cross-check the solvers against OpenDSS on feeders converted from a BDGD export.

    python scripts/validate_bdgd_against_opendss.py --bdgd-source data/raw/bdgd --bdgd-mv-kv 13.8 \\
        --bdgd-transformer 123456 --bdgd-load-factor 0.45 --bdgd-vk-percent 4.5 --out reports/bdgd-opendss.json

Each selected transformer is converted with the BDGD loader (the same ``--bdgd-*`` options as
``scripts/run_hosting_capacity_study.py``) and the resulting balanced network is solved twice, with
pandapower and with OpenDSS (``gridsense_sim.validation.opendss``). Two numbers are reported per feeder:

1. ``max_abs_dv_pu``: the largest absolute difference of a bus voltage magnitude, in per unit of the
   bus nominal voltage, over every bus and over three states of the critical operating point (no PV,
   PV at the pandapower capacity, PV 20 % above it; load multiplier ``--load-scale``), with the bus and
   the state where it occurs. The batched solver (NumPy reference) is also compared with OpenDSS at the
   no-PV state, as a secondary line.
2. ``hosting_capacity.percent_difference``: ``100 * |lambda_OpenDSS - lambda_pandapower| / lambda_pandapower``,
   where each lambda is the deterministic hosting capacity found by the same bisection
   (``find_hosting_capacity_deterministic`` for pandapower, ``hosting_capacity_with_opendss`` for OpenDSS),
   with the same limits, voltage scope, allocation, load multiplier and search tolerance. The criterion is
   ``--framework`` (default: the network's own, ``prodist_m8_bt``) with the Module 8 band of
   ``--nominal-pair`` when given; both are written to the report.

LIMITATION. The BDGD converter builds a balanced positive-sequence equivalent of the feeder. This check
therefore validates the solver on that equivalent network; it does NOT validate the unbalanced real
feeder. Both sides also solve the same network object, so agreement does not validate the BDGD data or
the converter either.

The tool reports; it does not decide. Exit code 0 when the report was produced, 2 on invalid input
(missing or unreadable source, unknown transformer, bad option). ``--tolerance-pu`` only adds a
within / outside line on ``max_abs_dv_pu``; it has no default. The report body holds counts and the two
metrics per feeder and no BDGD values, so on the same input and the same code it is identical from run to
run. The JSON file also carries a ``provenance`` block (``git_commit``, ``git_dirty``, ``device``,
``generated_utc``, ``tool``, ``tool_version``, the Python and package versions) so a number cited in the
documentation can be traced to a run. That block holds a timestamp and the commit, so two files of the
same input differ there and only there: compare or hash the report without it. ``provenance.report_sha256``
is the SHA-256 of the report body: every top-level key except ``provenance``, serialised as
``json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=True)`` and encoded as UTF-8
(:func:`report_body_sha256`); it excludes the timestamp, so it is reproducible, and
``scripts/check_traceability.py`` (``source=bdgd-validation`` tags) recomputes it from the file. Without ``opendssdirect.py`` the script stops with the same install hint as
``scripts/validate_against_opendss.py``.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import math
import sys
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "simulator"))
sys.path.insert(0, str(ROOT / "scripts"))

import numpy as np  # noqa: E402
import pandapower as pp  # noqa: E402
from validate_against_opendss import STATES, _family  # noqa: E402

from gridsense_sim import __version__ as TOOL_VERSION  # noqa: E402
from gridsense_sim.accel import UnsupportedNetworkError, build_model  # noqa: E402
from gridsense_sim.accel.model import solve_reference  # noqa: E402
from gridsense_sim.bdgd import BdgdSchema, build_lv_network, list_transformers, read_tables, save_network  # noqa: E402
from gridsense_sim.bdgd.cli_options import add_bdgd_source_arguments, build_options_from_args  # noqa: E402
from gridsense_sim.hosting_capacity import HostingCapacityError, find_hosting_capacity_deterministic  # noqa: E402
from gridsense_sim.hosting_capacity.allocation import apply_allocation, proportional_to_load  # noqa: E402
from gridsense_sim.hosting_capacity.conditions import DEFAULT_CRITICAL_LOAD_SCALE, apply_load_scale  # noqa: E402
from gridsense_sim.hosting_capacity.limits import PRODIST_M8_BT_BY_NOMINAL, limits_for  # noqa: E402
from gridsense_sim.hosting_capacity.search import SEARCH_DEFAULTS  # noqa: E402
from gridsense_sim.networks import register_network_file, unregister_network  # noqa: E402
from gridsense_sim.provenance import Provenance, collect_provenance  # noqa: E402
from gridsense_sim.validation.opendss import (  # noqa: E402
    INSTALL_HINT,
    UnsupportedForOpenDss,
    hosting_capacity_with_opendss,
    opendss_available,
    solve_with_opendss,
)

SCHEMA = "bdgd_opendss_validation/1"
TOOL = "scripts/validate_bdgd_against_opendss.py"
DEVICE = "cpu"     # pandapower, OpenDSS and the NumPy reference of the batched solver: no accelerator is involved
NOMINAL_PAIRS: tuple[str, ...] = tuple(f"{pn}/{ll}" for pn, ll in sorted(PRODIST_M8_BT_BY_NOMINAL))
LIMITATION = (
    "The BDGD converter builds a balanced positive-sequence equivalent, so this comparison validates the "
    "solver on that equivalent network, NOT the unbalanced real feeder. Both sides solve the same network "
    "construction, so agreement does not validate the BDGD data or the converter.")
SOURCE_HELP = ("BDGD export (directory of CSV/Parquet layers, or .gdb/.gpkg). Required. Each --bdgd-transformer "
               "(default: every transformer) is converted and compared.")


class InvalidInput(ValueError):
    """The command-line input cannot be used; the message says what to change."""


def _finite(value: float | None) -> float | None:
    return None if value is None or not math.isfinite(value) else float(value)


def voltage_difference(net: pp.pandapowerNet, opendss_net: pp.pandapowerNet | None = None) -> dict:
    """Largest bus-voltage difference between pandapower on ``net`` and OpenDSS on ``opendss_net``.

    ``opendss_net`` defaults to ``net``; passing another network is a hook to inject a known difference.
    Voltages are magnitudes in per unit of each bus nominal voltage, over every bus energised on both sides.
    """
    ref = copy.deepcopy(net)
    try:
        pp.runpp(ref)
    except pp.LoadflowNotConverged:
        return {"converged": False, "max_abs_dv_pu": None, "bus_of_max_dv": None}
    sol = solve_with_opendss(opendss_net if opendss_net is not None else net)
    buses = [int(b) for b in net.bus.index]
    dv = np.array([abs(sol.vm_pu[b] - float(ref.res_bus.at[b, "vm_pu"])) for b in buses])
    if not sol.converged or not np.isfinite(dv).any():
        return {"converged": False, "max_abs_dv_pu": None, "bus_of_max_dv": None}
    worst = int(np.nanargmax(dv))
    return {"converged": True, "max_abs_dv_pu": _finite(dv[worst]), "bus_of_max_dv": buses[worst]}


def _state_network(net: pp.pandapowerNet, load_scale: float, lam: float) -> pp.pandapowerNet:
    work = copy.deepcopy(net)
    allocation = proportional_to_load(work)
    apply_load_scale(work, load_scale)
    apply_allocation(work, allocation, lam)
    return work


def _batched_difference(net: pp.pandapowerNet, opendss_net: pp.pandapowerNet, load_scale: float) -> dict:
    """Batched solver (NumPy reference) vs OpenDSS at the no-PV state, over every bus."""
    scaled = _state_network(opendss_net, load_scale, 0.0)
    try:
        model = build_model(net, [int(b) for b in net.bus.index], {})
    except UnsupportedNetworkError as exc:
        return {"status": "unsupported", "reason": str(exc), "max_abs_dv_pu": None, "bus_of_max_dv": None}
    s = model.injections(np.array([load_scale]), np.zeros(1), 0.0)[0]
    vm, _, _ = solve_reference(model, s)
    sol = solve_with_opendss(scaled)
    dv = np.array([abs(sol.vm_pu[b] - v) for b, v in zip(model.scope_buses, vm)])
    if not sol.converged or not np.isfinite(dv).any():
        return {"status": "not_converged", "max_abs_dv_pu": None, "bus_of_max_dv": None}
    worst = int(np.nanargmax(dv))
    return {"status": "ok", "max_abs_dv_pu": _finite(dv[worst]), "bus_of_max_dv": int(model.scope_buses[worst])}


def compare_feeder(net: pp.pandapowerNet, name: str, *, framework: str | None = None,
                   nominal_pair: tuple[int, int] | None = None, load_scale: float = DEFAULT_CRITICAL_LOAD_SCALE,
                   search_tolerance: float = SEARCH_DEFAULTS.tolerance,
                   opendss_net: pp.pandapowerNet | None = None) -> dict:
    """Both metrics for one feeder; ``name`` must be a registered network (see :func:`registered_feeder`).

    ``opendss_net`` is a test hook: when given, OpenDSS solves it instead of ``net``.
    """
    dss_net = opendss_net if opendss_net is not None else net
    limits = limits_for(name, framework, nominal_pair)
    row: dict = {"feeder": name, "n_buses": len(net.bus), "n_lines": len(net.line), "n_trafos": len(net.trafo),
                 "n_loads": len(net.load)}
    try:
        dss_hc = hosting_capacity_with_opendss(dss_net, name, framework=framework, load_scale=load_scale,
                                               tolerance=search_tolerance, nominal_pair=nominal_pair)
    except UnsupportedForOpenDss as exc:
        return {**row, "status": "unsupported", "reason": str(exc)}
    try:
        ref = find_hosting_capacity_deterministic(net, name, framework=framework, load_scale=load_scale,
                                                  tolerance=search_tolerance, nominal_pair=nominal_pair)
        pp_hc = {"status": "ok", "lambda_max": ref.lambda_max if ref.bounded else None, "bounded": bool(ref.bounded),
                 "binding_constraint": ref.binding_constraint}
    except HostingCapacityError as exc:
        pp_hc = {"status": exc.status, "lambda_max": None, "bounded": None, "binding_constraint": None}
    # hosting_capacity_with_opendss returns lambda_max even for an unbounded search: no capacity then, as in pandapower
    lam_pp = pp_hc["lambda_max"]
    lam_dss = None if dss_hc.get("bounded") is False else dss_hc["lambda_max"]
    percent = (100.0 * abs(lam_dss - lam_pp) / lam_pp) if lam_pp and lam_dss is not None else None
    hosting = {"status_pandapower": pp_hc["status"], "status_opendss": dss_hc["status"],
               "bounded_pandapower": pp_hc["bounded"], "bounded_opendss": dss_hc.get("bounded"),
               "percent_difference": _finite(percent),
               "same_binding_family": (_family(pp_hc["binding_constraint"]) == _family(dss_hc["binding_constraint"]))
               if lam_pp is not None and lam_dss is not None else None,
               "criterion": {"framework": limits.framework, "v_min_pu": limits.v_min_pu, "v_max_pu": limits.v_max_pu,
                             "max_trafo_loading_percent": limits.max_trafo_loading_percent,
                             "max_line_loading_percent": limits.max_line_loading_percent}}
    states: dict[str, dict] = {}
    for state, factor in STATES:
        if factor and lam_pp is None:
            continue                                   # no capacity to place the PV at: only the no-PV state exists
        lam = factor * (lam_pp or 0.0)
        states[state] = voltage_difference(_state_network(net, load_scale, lam),
                                           _state_network(dss_net, load_scale, lam))
    solved = {k: v for k, v in states.items() if v["max_abs_dv_pu"] is not None}
    row.update({"states": states, "hosting_capacity": hosting,
                "batched_vs_opendss": _batched_difference(net, dss_net, load_scale)})
    if len(solved) < len(states) or not solved:
        return {**row, "status": "not_converged", "max_abs_dv_pu": None, "bus_of_max_dv": None,
                "state_of_max_dv": None}
    top = max(solved, key=lambda k: solved[k]["max_abs_dv_pu"])
    return {**row, "status": "ok", "max_abs_dv_pu": solved[top]["max_abs_dv_pu"],
            "bus_of_max_dv": solved[top]["bus_of_max_dv"], "state_of_max_dv": top}


@contextmanager
def registered_feeder(net: pp.pandapowerNet, built, source_label: str) -> Iterator[str]:
    """Register ``net`` as ``bdgd_<id>`` (as the study runner does) so the limits and the sidecar apply."""
    name = f"bdgd_{built.transformer_id}"
    with tempfile.TemporaryDirectory(prefix="gridsense_bdgd_") as tmp:
        path = Path(tmp) / f"{name}.json"
        save_network(net, built, path, source_label=source_label)
        register_network_file(name, path)
        try:
            yield name
        finally:
            unregister_network(name)


def build_report(feeders: list[dict], settings: dict, tolerance_pu: float | None) -> dict:
    """Assemble the JSON report; ``tolerance_pu`` only adds the within / outside flags."""
    for f in feeders:
        dv = f.get("max_abs_dv_pu")
        f["within_tolerance"] = None if tolerance_pu is None or dv is None else bool(dv <= tolerance_pu)
    dvs = [f["max_abs_dv_pu"] for f in feeders if f.get("max_abs_dv_pu") is not None]
    pcts = [f["hosting_capacity"]["percent_difference"] for f in feeders
            if f.get("hosting_capacity", {}).get("percent_difference") is not None]
    summary = {"n_feeders": len(feeders), "n_compared": len(dvs), "worst_max_abs_dv_pu": max(dvs, default=None),
               "worst_percent_difference": max(pcts, default=None)}
    if tolerance_pu is not None:
        summary["n_outside_tolerance"] = sum(f["within_tolerance"] is False for f in feeders)
    return {"schema": SCHEMA, "limitation": LIMITATION, "settings": {**settings, "tolerance_pu": tolerance_pu},
            "feeders": feeders, "summary": summary}


def report_body_sha256(report: dict) -> str:
    """SHA-256 of the report without its ``provenance`` block (the canonical form is in the module docstring).

    Keep this definition identical to ``report_body_sha256`` in ``scripts/check_traceability.py``, which
    recomputes it to detect a report edited after it was written.
    """
    body = {k: v for k, v in report.items() if k != "provenance"}
    text = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def add_provenance(report: dict, collected: Provenance | None = None) -> dict:
    """``report`` plus a ``provenance`` block: commit, dirty flag, device, time, tool, versions and the body hash.

    ``collected`` defaults to :func:`collect_provenance` of this checkout (``collected_at`` becomes
    ``generated_utc``); the block is the only part of the report that changes between two runs of the same input.
    """
    info = (collected or collect_provenance(ROOT)).to_dict()
    generated = info.pop("collected_at")
    return {**report, "provenance": {**info, "device": DEVICE, "generated_utc": generated, "tool": TOOL,
                                     "tool_version": TOOL_VERSION, "report_sha256": report_body_sha256(report)}}


def _fmt(value: float | None, spec: str = ".3e") -> str:
    return "n/a" if value is None else format(value, spec)


def render(report: dict) -> str:
    s = report["settings"]
    lines = ["BDGD feeders: pandapower and batched solver vs OpenDSS (balanced positive-sequence equivalent)", "",
             f"Limitation: {report['limitation']}", "",
             (f"Criterion: framework {s['framework'] or 'network default'}, nominal pair {s['nominal_pair'] or 'none'}; "
              f"load multiplier {s['load_scale']:g}, search tolerance {s['search_tolerance']:g}; "
              f"states {', '.join(s['states'])}."),
             f"Engines: opendssdirect.py {s['opendssdirect']}, pandapower {s['pandapower']}.", ""]
    for f in report["feeders"]:
        lines.append(f"Feeder {f['feeder']}: {f['n_buses']} buses, {f['n_lines']} lines, {f['n_trafos']} transformers, "
                     f"{f['n_loads']} loads")
        if f["status"] in ("unsupported", "not_converged"):
            lines.append(f"  {f['status']}" + (f": {f['reason']}" if f.get("reason") else ""))
        if f["status"] == "ok":
            lines.append(f"  max |dV| = {_fmt(f['max_abs_dv_pu'])} pu at bus {f['bus_of_max_dv']} "
                         f"(state {f['state_of_max_dv']})")
        if f["status"] != "unsupported":
            hc, b = f["hosting_capacity"], f["batched_vs_opendss"]
            lines.append(f"  hosting capacity: pandapower {hc['status_pandapower']} (bounded {hc['bounded_pandapower']}), "
                         f"OpenDSS {hc['status_opendss']} (bounded {hc['bounded_opendss']}), "
                         f"difference {_fmt(hc['percent_difference'], '.3f')} %")
            lines.append(f"  batched solver vs OpenDSS (no PV): max |dV| = {_fmt(b['max_abs_dv_pu'])} pu")
        if f.get("within_tolerance") is not None:
            lines.append(f"  tolerance {s['tolerance_pu']:g} pu: {'within' if f['within_tolerance'] else 'outside'}")
        elif s["tolerance_pu"] is not None:
            lines.append(f"  tolerance {s['tolerance_pu']:g} pu: not evaluated")
    sm = report["summary"]
    lines += ["", (f"{sm['n_feeders']} feeder(s), {sm['n_compared']} compared; worst max |dV| "
                   f"{_fmt(sm['worst_max_abs_dv_pu'])} pu, worst hosting-capacity difference "
                   f"{_fmt(sm['worst_percent_difference'], '.3f')} %.")]
    if s["tolerance_pu"] is not None:
        lines.append(f"{sm['n_outside_tolerance']} feeder(s) outside the {s['tolerance_pu']:g} pu tolerance "
                     "(reported only: this tool does not decide pass or fail).")
    return "\n".join(lines) + "\n"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    add_bdgd_source_arguments(p, source_help=SOURCE_HELP)
    p.add_argument("--framework", default=None,
                   help="Voltage framework of the hosting-capacity criterion; default: the network's (prodist_m8_bt).")
    p.add_argument("--nominal-pair", default=None, choices=NOMINAL_PAIRS, metavar="PN/LL",
                   help="With prodist_m8_bt: Module 8 Annex 8.A band of this nominal pair. Choices: "
                        + ", ".join(NOMINAL_PAIRS) + ". Default: the framework's own band.")
    p.add_argument("--load-scale", type=float, default=DEFAULT_CRITICAL_LOAD_SCALE,
                   help="Load multiplier of the critical operating point.")
    p.add_argument("--search-tolerance", type=float, default=SEARCH_DEFAULTS.tolerance,
                   help="Tolerance of both hosting-capacity searches (lambda).")
    p.add_argument("--tolerance-pu", type=float, default=None,
                   help="Optional: add a within / outside line on the maximum voltage difference. No default.")
    p.add_argument("--out", default=None, metavar="JSON", help="Write the JSON report here.")
    p.add_argument("--report", default=None, metavar="TXT", help="Also write the text report here.")
    return p.parse_args(argv)


def _check_args(args: argparse.Namespace) -> None:
    if not args.bdgd_source:
        raise InvalidInput("--bdgd-source is required (BDGD export: directory of CSV/Parquet layers, or .gdb/.gpkg)")
    if not Path(args.bdgd_source).exists():
        raise InvalidInput(f"--bdgd-source {args.bdgd_source} does not exist")
    if args.bdgd_mv_kv is None:
        raise InvalidInput("--bdgd-mv-kv is required (primary voltage, kV line-to-line)")
    if args.tolerance_pu is not None and not args.tolerance_pu > 0:
        raise InvalidInput("--tolerance-pu must be positive")
    if not args.search_tolerance > 0 or not args.load_scale > 0:
        raise InvalidInput("--search-tolerance and --load-scale must be positive")
    if args.nominal_pair is not None and args.framework not in (None, "prodist_m8_bt"):
        raise InvalidInput("--nominal-pair applies only to --framework prodist_m8_bt")


def _build(tables: dict, tid: str, options, schema: BdgdSchema):
    try:
        return build_lv_network(tables, tid, options, schema)
    except ValueError as exc:
        raise InvalidInput(f"BDGD transformer {tid!r}: {exc}") from None


def run(args: argparse.Namespace) -> tuple[dict, str]:
    """Build every selected feeder and compare it; returns the report and its text."""
    from importlib import metadata

    _check_args(args)
    schema = BdgdSchema()
    try:
        options = build_options_from_args(args)
        tables = read_tables(args.bdgd_source, schema)
        available = [str(t) for t in list_transformers(tables, schema)["transformer_id"]]
    except ValueError as exc:
        raise InvalidInput(f"--bdgd-source {args.bdgd_source}: {exc}") from None
    ids = list(dict.fromkeys(args.bdgd_transformer or available))
    unknown = [t for t in ids if t not in available]
    if unknown:
        raise InvalidInput(f"unknown BDGD transformer id(s) {unknown!r} (choose with --bdgd-transformer, "
                           "see 'gridsense-bdgd list')")
    if not opendss_available():
        for tid in ids:                      # invalid input is still exit 2; valid input stops with the install hint
            _build(tables, tid, options, schema)
        raise SystemExit(INSTALL_HINT)
    pair = tuple(int(v) for v in args.nominal_pair.split("/")) if args.nominal_pair else None
    feeders: list[dict] = []
    for tid in ids:
        net, built = _build(tables, tid, options, schema)
        with registered_feeder(net, built, args.bdgd_source_label) as name:
            feeders.append(compare_feeder(net, name, framework=args.framework, nominal_pair=pair,
                                          load_scale=args.load_scale, search_tolerance=args.search_tolerance))
    settings = {"framework": args.framework, "nominal_pair": args.nominal_pair, "load_scale": args.load_scale,
                "search_tolerance": args.search_tolerance, "states": [name for name, _ in STATES],
                "opendssdirect": metadata.version("opendssdirect.py"), "pandapower": metadata.version("pandapower")}
    report = build_report(feeders, settings, args.tolerance_pu)
    return add_provenance(report), render(report)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        report, text = run(args)
    except InvalidInput as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    if args.report:
        Path(args.report).parent.mkdir(parents=True, exist_ok=True)
        Path(args.report).write_text(text, encoding="utf-8", newline="\n")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
