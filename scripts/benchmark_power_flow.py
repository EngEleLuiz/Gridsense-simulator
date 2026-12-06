"""Benchmark: pandapower vs the batched solver, per power flow (Phase 8.0).

    python scripts/benchmark_power_flow.py                       # panel, CPU and GPU if present
    python scripts/benchmark_power_flow.py --networks cigre_lv --batch-sizes 1 64 1008 8064
    python scripts/benchmark_power_flow.py --end-to-end cigre_lv # one PRODIST week, both backends

What is measured
----------------
* **pandapower**: mean wall time of ``runpp`` on random operating points of
  the network (the cost the pandapower backend pays per power flow). The reported value is the
  median of ``--runs`` such means (default 3, each after its own warm-up solve). Whether
  numba is installed is recorded, because it changes this number a lot.
* **OpenDSS**: the same measurement (mean over the points, median of ``--runs``) for the OpenDSS
  engine (``opendssdirect``) on the same operating points. The circuit is translated once (``to_opendss``); each point then
  sets the load and PV kW through the OpenDSS interface, solves and reads the voltages of
  the scope buses, which mirrors what the pandapower column pays. Translation is not
  counted. ``--no-opendss`` skips it.
* **batched solver**: wall time per operating point for each batch size,
  device and precision (median of ``--repeats`` runs after one warm-up run;
  the GPU is synchronised before the clock stops). Transfers to and from the
  device are included, since a study pays for them too. It needs PyTorch: without it the
  script still times pandapower and OpenDSS and reports the batched solver as "not measured"
  (``batched_not_measured`` in the JSON).
* **accuracy**: largest voltage difference to pandapower on the same points (batched solver
  and OpenDSS).

How to read it
--------------
The speed-up has two sources that should not be confused: the *algorithm*
(one matrix product for a whole batch instead of one sparse Newton solve per
point -- available on CPU) and the *hardware* (GPU instead of CPU for the
same algorithm). The table reports both, so a GPU number is always next to
the CPU number of the same method. The comparison is per power flow; the
effect on a whole study is measured with ``--end-to-end``.

Results go to ``data/benchmarks/`` (JSON, git-ignored) and to the terminal as
a Markdown table. A second, flat report ``data/validation/benchmark-<UTC date>.json``
has one row per network (and per end-to-end backend) with the git commit, the device
that actually ran, the accuracy (largest voltage difference) and the capacities, so
documentation can cite them with ``{{trace source=validation ...}}`` tags checked by
``scripts/check_traceability.py``. The timings are in the rows too but are measured,
machine-dependent figures, not results (``timing_is_result`` is false).
"""

from __future__ import annotations

import argparse
import importlib.metadata
import importlib.util
import json
import os
import platform
import statistics
import time
import warnings
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandapower as pp
from gridsense_sim.accel import UnsupportedNetworkError, build_model
from gridsense_sim.accel.solver import (
    BatchedSolver,
    device_info,
    resolve_device,
    torch,
    torch_available,
)
from gridsense_sim.hosting_capacity import (
    limits_for,
    proportional_to_load,
    voltage_scope_buses,
)
from gridsense_sim.hosting_capacity.allocation import HC_SGEN_PREFIX, apply_allocation
from gridsense_sim.networks import NETWORKS, make_network
from gridsense_sim.provenance import collect_provenance
from gridsense_sim.validation import opendss as od

DEFAULT_NETWORKS = ["cigre_lv", "kerber_landnetz", "kerber_vorstadt", "simbench_lv_rural1",
                    "simbench_lv_semiurb4", "simbench_lv_urban6", "lv_schutterwald"]


NO_TORCH_REASON = 'PyTorch not installed: pip install -e "simulator[gpu]"'


def operating_points(n: int, seed: int):
    rng = np.random.default_rng(seed)
    return rng.uniform(0.2, 1.0, n), rng.uniform(0.0, 1.0, n), rng.uniform(0.0, 2.0, n)


def time_pandapower(key: str, alloc, scope, points: int, seed: int):
    load, pv, lam = operating_points(points, seed)
    net = make_network(key)
    base_p, base_q = net.load["p_mw"].to_numpy(copy=True), net.load["q_mvar"].to_numpy(copy=True)
    apply_allocation(net, alloc, 0.0)
    pp.runpp(net)                                   # warm-up (numba compilation, caches)
    vm = np.empty((points, len(scope)))
    start = time.perf_counter()
    for i in range(points):
        net.load["p_mw"], net.load["q_mvar"] = base_p * load[i], base_q * load[i]
        apply_allocation(net, alloc, lam[i] * pv[i])
        pp.runpp(net)
        vm[i] = net.res_bus.loc[list(scope), "vm_pu"].to_numpy()
    return (time.perf_counter() - start) / points, vm, (load, pv, lam)


def time_opendss(key: str, alloc, scope, points: int, seed: int):
    """Mean seconds per power flow of OpenDSS on the operating points of :func:`time_pandapower`.

    Returns ``(seconds_per_pf, vm)`` with ``vm`` in pu of the bus nominal voltage, shape
    ``(points, len(scope))``, comparable with the pandapower voltages.
    """
    if not od.opendss_available():
        raise ImportError(od.INSTALL_HINT)
    dss = od.dss
    load, pv, lam = operating_points(points, seed)
    net = make_network(key)
    base_p, base_q = net.load["p_mw"].to_numpy(copy=True), net.load["q_mvar"].to_numpy(copy=True)
    scaling = net.load["scaling"].to_numpy(copy=True) if "scaling" in net.load else np.ones(len(net.load))
    apply_allocation(net, alloc, 0.0)                 # creates the HC sgens, so they exist in the circuit
    sgen_of = {int(net.sgen.at[i, "bus"]): int(i) for i in net.sgen.index
               if str(net.sgen.at[i, "name"]).startswith(HC_SGEN_PREFIX)}
    group = od._bus_groups(net)
    load_names = [f"ld{i}" for i in net.load.index]
    for cmd in od.to_opendss(net):
        dss.Text.Command(cmd)
    scope = list(scope)
    scale = [od.SQRT3 / (float(net.bus.at[b, "vn_kv"]) * 1000.0) for b in scope]

    def one_point(i: int) -> list[float]:
        for name, p_mw, q_mvar, s in zip(load_names, base_p, base_q, scaling):
            dss.Loads.Name(name)
            dss.Loads.kW(1000.0 * p_mw * load[i] * s)
            dss.Loads.kvar(1000.0 * q_mvar * load[i] * s)
        for bus, mw in alloc.mw_at(lam[i] * pv[i]).items():
            dss.Loads.Name(f"sg{sgen_of[bus]}")
            dss.Loads.kW(-1000.0 * mw)
            dss.Loads.kvar(0.0)
        dss.Solution.Solve()
        out = []
        for b, k in zip(scope, scale):
            dss.Circuit.SetActiveBus(f"b{group[b]}")
            mags = dss.Bus.VMagAngle()[0::2]
            out.append(float(np.mean(mags)) * k)
        return out

    one_point(0)                                      # warm-up
    vm = np.empty((points, len(scope)))
    start = time.perf_counter()
    for i in range(points):
        vm[i] = one_point(i)
        if not dss.Solution.Converged():
            raise RuntimeError(f"OpenDSS did not converge on {key}, point {i}: check the translation "
                               "with scripts/validate_against_opendss.py or pass --no-opendss.")
    return (time.perf_counter() - start) / points, vm


def median_of_runs(measure, runs: int):
    """Call ``measure()`` ``runs`` times; return ``(median of the first item, first run's result)``.

    ``measure`` returns a tuple whose first item is the timing in seconds. The operating points
    are seeded, so the voltages of every run are identical and the first run's are kept for the
    accuracy check. ``runs`` must be at least 1.
    """
    if runs < 1:
        raise ValueError(f"runs must be at least 1, got {runs}.")
    first = measure()
    seconds = [first[0]] + [measure()[0] for _ in range(runs - 1)]
    return statistics.median(seconds), first


def time_batched(solver: BatchedSolver, batch: int, repeats: int, seed: int) -> float:
    load, pv, lam = operating_points(batch, seed)
    solver.solve(load, pv, lam)                     # warm-up
    times = []
    for _ in range(repeats):
        if solver.device.startswith("cuda"):
            torch.cuda.synchronize()
        start = time.perf_counter()
        solver.solve(load, pv, lam)
        if solver.device.startswith("cuda"):
            torch.cuda.synchronize()
        times.append(time.perf_counter() - start)
    return statistics.median(times) / batch


def bench_network(key: str, args, devices: list[str]) -> dict:
    net = make_network(key)
    scope = voltage_scope_buses(net, limits_for(key))
    alloc = proportional_to_load(net)
    row: dict = {"network": key, "buses": len(net.bus), "loads": len(net.load)}
    runs = getattr(args, "runs", 1)                   # absent when a caller builds args by hand
    pp_time, (_, pp_vm, (load, pv, lam)) = median_of_runs(
        lambda: time_pandapower(key, alloc, scope, args.pandapower_points, args.seed), runs)
    row["pandapower_ms_per_pf"] = pp_time * 1e3
    row["runs"] = runs
    if getattr(args, "opendss", False):               # absent when a caller builds args by hand
        try:
            od_time, (_, od_vm) = median_of_runs(
                lambda: time_opendss(key, alloc, scope, args.pandapower_points, args.seed), runs)
            row["opendss_ms_per_pf"] = od_time * 1e3
            row["opendss_max_abs_dv_pu"] = float(np.nanmax(np.abs(od_vm - pp_vm)))
        except od.UnsupportedForOpenDss as exc:       # e.g. several external grids: say so, do not guess
            row["opendss_unsupported"] = str(exc)
    if not devices:                                   # no PyTorch: the batched solver is not measured
        row["batched"] = []
        row["batched_not_measured"] = NO_TORCH_REASON
        return row
    try:
        t0 = time.perf_counter()
        model = build_model(net, scope, alloc.base_mw_per_bus)
        row["model_build_s"] = time.perf_counter() - t0
    except UnsupportedNetworkError as exc:
        row["unsupported"] = str(exc)
        return row
    row["injection_buses"] = model.n_inj
    row["batched"] = []
    for device in devices:
        for dtype in args.dtypes:
            solver = BatchedSolver(model, device=device, dtype=dtype, memory_mb=args.memory_mb)
            check = solver.solve(load, pv, lam)
            dv = float(np.nanmax(np.abs(check.vm - pp_vm)))
            for batch in args.batch_sizes:
                per_pf = time_batched(solver, batch, args.repeats, args.seed + 1)
                row["batched"].append({
                    "device": solver.device, "dtype": dtype, "batch": batch, "us_per_pf": per_pf * 1e6,
                    "speedup_vs_pandapower": pp_time / per_pf, "max_abs_dv_pu": dv})
    return row


def end_to_end(key: str, args, devices: list[str]) -> dict:
    """One PRODIST week (1008 ten-minute readings, synthetic profile) with both backends."""
    from gridsense_sim.hosting_capacity.qsts_batched import (
        find_hosting_capacity_duration_batched,
    )
    from gridsense_sim.hosting_capacity.qsts_duration import (
        find_hosting_capacity_duration,
    )
    from gridsense_sim.hosting_capacity.timeseries import build_synthetic_series

    ts = build_synthetic_series(1008, 144, seed=args.seed, peak_load_mult=1.0)
    out: dict = {"network": key, "criterion": "prodist_m8_drp_drc", "readings": 1008, "runs": []}
    t0 = time.perf_counter()
    ref = find_hosting_capacity_duration(make_network(key), key, ts)
    out["runs"].append({"backend": "pandapower", "seconds": time.perf_counter() - t0,
                        "lambda_max": ref.lambda_max, "power_flows": ref.power_flows})
    for device in devices:
        t0 = time.perf_counter()
        r = find_hosting_capacity_duration_batched(make_network(key), key, ts, device=device)
        out["runs"].append({"backend": f"torch/{resolve_device(device)}", "seconds": time.perf_counter() - t0,
                            "lambda_max": r.lambda_max, "power_flows": r.power_flows,
                            "abs_diff_lambda": abs(r.lambda_max - ref.lambda_max)})
    return out


def flat_rows(report: dict, batch: int) -> list[dict]:
    """One row per (network, study) for ``source=validation`` trace tags.

    ``criterion`` names the study (``per_power_flow_<device>_<dtype>_batch<N>``, or
    ``end_to_end_prodist_week_<backend>[_<device>]``, so the cpu and cuda rows of one network
    do not collide). The device is the one that ran, not the one requested. These benchmarks belong to no frozen protocol, so ``protocol_applicable``
    is false and the checker does not ask for a protocol hash.
    """
    common = {"git_commit": report["provenance"]["git_commit"], "git_dirty": report["provenance"]["git_dirty"],
              "protocol_applicable": False,
              "protocol_id": None, "protocol_sha256": None, "timing_is_result": False}
    rows: list[dict] = []
    for r in report["per_power_flow"]:
        if "unsupported" in r:
            continue
        if "batched_not_measured" in r:                  # engines timed, batched solver absent
            rows.append({**common, "network": r["network"], "criterion": "per_power_flow_engines",
                         "buses": r["buses"], "runs": r.get("runs"),
                         "pandapower_ms_per_pf": r["pandapower_ms_per_pf"],
                         "batched_not_measured": r["batched_not_measured"],
                         **({"opendss_ms_per_pf": r["opendss_ms_per_pf"],
                             "opendss_max_abs_dv_pu": r["opendss_max_abs_dv_pu"]} if "opendss_ms_per_pf" in r else {})})
            continue
        for b in r["batched"]:
            if b["batch"] != batch:
                continue
            crit = f"per_power_flow_{b['device']}_{b['dtype']}_batch{batch}"
            rows.append({**common, "network": r["network"], "criterion": crit,
                         "device": b["device"], "dtype": b["dtype"], "batch": batch, "buses": r["buses"],
                         "max_abs_dv_pu": b["max_abs_dv_pu"], "pandapower_ms_per_pf": r["pandapower_ms_per_pf"],
                         "batched_us_per_pf": b["us_per_pf"], "speedup_vs_pandapower": b["speedup_vs_pandapower"],
                         **({"opendss_ms_per_pf": r["opendss_ms_per_pf"],
                             "opendss_max_abs_dv_pu": r["opendss_max_abs_dv_pu"]} if "opendss_ms_per_pf" in r else {})})
    for e in report["end_to_end"]:
        for r in e["runs"]:
            backend, _, dev = r["backend"].partition("/")
            rows.append({**common, "network": e["network"], "criterion": f"end_to_end_prodist_week_{backend}" + (f"_{dev}" if dev else ""),
                         "device": dev or "cpu", "readings": e["readings"], "lambda_max": r["lambda_max"],
                         "power_flows": r["power_flows"], "seconds": r["seconds"],
                         **({"abs_diff_lambda": r["abs_diff_lambda"]} if "abs_diff_lambda" in r else {})})
    return rows


def write_validation_report(report: dict, batch: int, directory: Path) -> Path:
    """``<directory>/benchmark-<UTC date>.json`` (flat rows, see :func:`flat_rows`)."""
    directory.mkdir(parents=True, exist_ok=True)
    day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    path = directory / f"benchmark-{day}.json"
    flat = {"created_utc": report["created_utc"], "settings": report["settings"],
            "provenance": report["provenance"], "rows": flat_rows(report, batch)}
    path.write_bytes((json.dumps(flat, indent=2) + "\n").encode("utf-8"))      # LF on every platform
    return path


def markdown(rows: list[dict], batch: int) -> str:
    lines = ["| network | buses | pandapower ms/PF | OpenDSS ms/PF | device | dtype | batched us/PF | speed-up | max dV (pu) |",
             "|---|---:|---:|---:|---|---|---:|---:|---:|"]
    for row in rows:
        od_ms = (f"{row['opendss_ms_per_pf']:.1f}" if "opendss_ms_per_pf" in row
                 else "not supported" if "opendss_unsupported" in row else "-")
        if "unsupported" in row:
            lines.append(f"| {row['network']} | {row['buses']} | {row['pandapower_ms_per_pf']:.1f} | {od_ms} | "
                         "- | - | not supported | - | - |")
            continue
        if "batched_not_measured" in row:
            lines.append(f"| {row['network']} | {row['buses']} | {row['pandapower_ms_per_pf']:.1f} | {od_ms} | "
                         "- | - | not measured | - | - |")
            continue
        for b in row["batched"]:
            if b["batch"] != batch:
                continue
            lines.append(f"| {row['network']} | {row['buses']} | {row['pandapower_ms_per_pf']:.1f} | {od_ms} | "
                         f"{b['device']} | {b['dtype']} | {b['us_per_pf']:.1f} | "
                         f"{b['speedup_vs_pandapower']:.0f}x | {b['max_abs_dv_pu']:.1e} |")
    return "\n".join(lines)


def software_versions() -> dict[str, str | None]:
    """Installed versions of the engines being compared (``None`` when not installed)."""
    out: dict[str, str | None] = {}
    for dist in ("numpy", "scipy", "pandapower", "numba", "torch", "opendssdirect.py", "dss-python"):
        try:
            out[dist] = importlib.metadata.version(dist)
        except importlib.metadata.PackageNotFoundError:
            out[dist] = None
    return out


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--networks", nargs="+", default=DEFAULT_NETWORKS, choices=sorted(NETWORKS))
    p.add_argument("--batch-sizes", type=int, nargs="+", default=[1, 64, 1008, 8064])
    p.add_argument("--devices", nargs="+", default=None, help="Default: cpu, plus cuda when available.")
    p.add_argument("--dtypes", nargs="+", default=["float64"], choices=["float64", "float32"])
    p.add_argument("--pandapower-points", type=int, default=30)
    p.add_argument("--repeats", type=int, default=5, help="Timed repeats of each batched solve (median).")
    p.add_argument("--runs", type=int, default=3,
                   help="Independent timing runs of pandapower and of OpenDSS; the median is reported.")
    p.add_argument("--no-opendss", dest="opendss", action="store_false",
                   help="Do not time OpenDSS (needs opendssdirect.py: pip install -e \"simulator[validation]\").")
    p.add_argument("--memory-mb", type=int, default=1024)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--end-to-end", nargs="*", default=None, metavar="NETWORK",
                   help="Also time one PRODIST week per given network with both backends (slow: minutes; needs PyTorch).")
    p.add_argument("--output-dir", default="data/benchmarks")
    p.add_argument("--validation-dir", default="data/validation",
                   help="Where the flat, citable report benchmark-<UTC date>.json is written.")
    args = p.parse_args(argv)
    if args.runs < 1:
        p.error("--runs must be at least 1.")
    if args.end_to_end and not torch_available():
        p.error("--end-to-end compares the two backends and needs " + NO_TORCH_REASON)
    if args.opendss and not od.opendss_available():
        p.error(od.INSTALL_HINT + " Or pass --no-opendss.")
    warnings.filterwarnings("ignore")
    if not torch_available():
        print(f"{NO_TORCH_REASON}; the batched solver will be reported as not measured.", flush=True)
        devices: list[str] = []
    else:
        devices = args.devices or (["cpu", "cuda"] if torch.cuda.is_available() else ["cpu"])
    report = {
        "created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "machine": {"platform": platform.platform(), "processor": platform.processor(),
                    "python": platform.python_version(), "cpu_count": os.cpu_count(),
                    "versions": software_versions()},
        "numba": importlib.util.find_spec("numba") is not None,
        "devices": {d: device_info(d) for d in devices},
        "provenance": collect_provenance().to_dict(),
        "settings": {k: v for k, v in vars(args).items() if k not in ("output_dir", "validation_dir")},
        "per_power_flow": [], "end_to_end": [],
    }
    for key in args.networks:
        print(f"benchmarking {key} ...", flush=True)
        report["per_power_flow"].append(bench_network(key, args, devices))
    for key in args.end_to_end or []:
        print(f"end-to-end week on {key} ...", flush=True)
        report["end_to_end"].append(end_to_end(key, args, devices))
    out = Path(args.output_dir)
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"power_flow_{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}.json"
    path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    table_batch = 1008 if 1008 in args.batch_sizes else max(args.batch_sizes)
    flat_path = write_validation_report(report, table_batch, Path(args.validation_dir))
    print(f"\nnumba installed: {report['numba']}; devices: {report['devices']}\n")
    print(f"Per power flow, batch = {table_batch}\n")
    print(markdown(report["per_power_flow"], table_batch))
    for e in report["end_to_end"]:
        print(f"\nOne PRODIST week on {e['network']}:")
        for r in e["runs"]:
            extra = f", |d lambda| = {r['abs_diff_lambda']:.4f}" if "abs_diff_lambda" in r else ""
            print(f"  {r['backend']:14s} {r['seconds']:8.1f} s  lambda = {r['lambda_max']:.4f}  "
                  f"({r['power_flows']} power flows{extra})")
    print(f"\nwrote {path} and {flat_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
