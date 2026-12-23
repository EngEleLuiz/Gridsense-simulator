"""Run the machine-readable protocol v7 draft once, resumably, with the one benchmark evaluator.

    python scripts/run_protocol_v7.py --list                         # run id, network, criterion, state (no capacities)
    python scripts/run_protocol_v7.py --only kerber_landnetz         # runs of one network (key prefix) or exact run ids
    python scripts/run_protocol_v7.py                                # every run that is not done at this commit
    python scripts/run_protocol_v7.py --timing --only RUN_ID         # durations only, nothing kept under data/

Layout (flat, so that a stale marker is visible and never reused): ``data/protocol-v7/<run id>.result.json`` and
``data/protocol-v7/<run id>.marker.json``, both git-ignored; every path inside them is relative to the repository root.

* result file: ``run_id``, ``network_key``, ``slot``, ``criterion`` (name), ``evaluator_version`` and ``evaluation`` (the
  evaluator output, written only by a run that succeeded; ``evaluation.limit_families`` holds the exploratory
  voltage-only and thermal-only capacities next to the combined one).
* marker: ``run_id``, ``network_key``, ``criterion``, ``status`` (``ok`` or ``failed``), ``exception`` (class name only, or
  null), ``commit``, ``dirty``, ``protocol`` (relative path), ``protocol_sha256`` (of the JSON bytes), ``duration_s``,
  ``evaluator_version``, ``evaluator_sha256``.

States: ``done`` (result and an ``ok`` marker exist and the marker's protocol SHA-256 and commit are the current ones),
``stale`` (a marker or result exists but for another protocol SHA-256 or commit, or is unreadable: re-run, announced),
``todo`` (nothing, a failed marker, or a result without its marker). Results are written atomically (temporary file, then
rename), the result before the marker, so an interrupted run is never reported as done.

Series (weekly duration runs): ``--series-dir DIR`` reads, for a run whose criterion declares ``series {days,
resolution_minutes}``, the file ``DIR/<network key>.parquet`` written by ``gridsense_sim.datasets.save_series`` (the format
of ``run_hosting_capacity_study.py --qsts-series`` and of ``gridsense-bdgd``). The file must hold exactly the declared number
of days at the declared resolution; otherwise that run fails with a message naming the folder relative to the repository.
Runs that declare no series read nothing from DIR.

Exit codes: 0 all selected runs ok or skipped; 1 at least one run failed; 2 invalid input (protocol, ``--only``) or a dirty
git tree (``git status --porcelain``, ignored files not counted; not required for ``--list`` and ``--timing``).
``--timing`` runs the selected runs into a temporary directory, ignores existing markers and prints durations only.
Networks are built by a resolver (default: the panel factories of ``gridsense_sim.benchmark_panel``, and
``<networks-dir>/<id>.json`` written by ``gridsense-bdgd build`` for ``br_<id>`` keys); a network is built only inside
the run that uses it. The evaluator is never given a key or an origin.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "simulator"))

from gridsense_sim import benchmark_runs as br  # noqa: E402
from gridsense_sim.benchmark_evaluator import evaluate_network  # noqa: E402
from gridsense_sim.pathutil import rel_path, scrub_paths  # noqa: E402

DEFAULT_PROTOCOL = ROOT / "docs" / "drafts" / "protocol-v7-draft.json"
DEFAULT_DATA_DIR = ROOT / "data" / "protocol-v7"
DEFAULT_NETWORKS_DIR = ROOT / "data" / "bdgd"
RESULT_SUFFIX = ".result.json"
MARKER_SUFFIX = ".marker.json"
SERIES_SUFFIX = ".parquet"

Resolver = Callable[[str], Any]
SeriesFactory = Callable[[dict[str, Any], str], Any]       # (declared {days, resolution_minutes}, network key) -> TimeSeries


class NetworkUnavailable(RuntimeError):
    """The network of a run cannot be built here (its data or loader is missing)."""


class UsageError(Exception):
    """Invalid input; the message tells what to do. Mapped to exit code 2."""


# ------------------------------------------------------------------------------------------------ helpers
def shown(path: Path, root: Path) -> str:
    """A path as printed or stored: relative to the repository root with forward slashes, never absolute."""
    return rel_path(path, root)


def _git(root: Path, *args: str) -> str | None:
    for exe in ("git", "git.exe"):
        try:
            out = subprocess.run([exe, *args], cwd=root, capture_output=True, text=True, check=True, timeout=60)
            return out.stdout.strip()
        except (OSError, subprocess.SubprocessError):
            continue
    return None


def git_state(root: Path) -> tuple[str | None, bool | None]:
    """(commit, dirty); ``None`` values when git cannot answer."""
    commit = _git(root, "rev-parse", "HEAD")
    status = _git(root, "status", "--porcelain")
    return commit, (None if status is None else bool(status))


def _jsonable(value: Any) -> Any:
    """JSON form of numpy scalars and arrays that an evaluator output may hold."""
    if hasattr(value, "item") and getattr(value, "ndim", 1) == 0:
        return value.item()
    if hasattr(value, "tolist"):
        return value.tolist()
    raise TypeError(f"{type(value).__name__} is not JSON serialisable")


def atomic_write(path: Path, doc: dict[str, Any]) -> None:
    """Write JSON to a temporary file in the same folder, then rename it over ``path``."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="ascii", newline="\n") as fh:
            json.dump(doc, fh, sort_keys=True, indent=1, default=_jsonable)
            fh.write("\n")
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return doc if isinstance(doc, dict) else None


def run_state(run: dict[str, Any], data_dir: Path, protocol_sha: str, commit: str | None) -> tuple[str, str]:
    """(state, note): ``done``, ``stale`` or ``todo``; the note says why, never a result value."""
    res = data_dir / f"{run['run_id']}{RESULT_SUFFIX}"
    mark = data_dir / f"{run['run_id']}{MARKER_SUFFIX}"
    if not mark.exists() and not res.exists():
        return "todo", ""
    marker = _read_json(mark)
    if marker is None:
        return ("stale", "marker missing or unreadable") if mark.exists() else ("todo", "result without marker")
    if marker.get("protocol_sha256") != protocol_sha:
        return "stale", "marker is for another protocol sha256"
    if commit is None or marker.get("commit") != commit:
        return "stale", "marker is for another commit"
    if marker.get("status") != "ok":
        return "todo", f"last attempt failed ({marker.get('exception')})"
    if not res.exists():
        return "todo", "marker without result"
    return "done", ""


def select_runs(runs: list[dict[str, Any]], only: list[str] | None) -> list[dict[str, Any]]:
    """All runs, or those whose run id equals a token or whose network key starts with it; unknown token: UsageError."""
    if not only:
        return runs
    tokens = [t for part in only for t in part.split(",") if t]
    unknown = [t for t in tokens if not any(r["run_id"] == t or r["network_key"].startswith(t) for r in runs)]
    if unknown:
        raise UsageError(f"--only: no run id or network key prefix matches: {', '.join(unknown)} (see --list)")
    return [r for r in runs if any(r["run_id"] == t or r["network_key"].startswith(t) for t in tokens)]


def default_resolver(root: Path, *, networks_dir: Path | None = None, data_root: Path | None = None,
                     enwl_path: Path | None = None) -> Resolver:
    """Build a network from its key. Factories are collected lazily; a network is built only when its run executes."""
    factories: dict[str, Any] | None = None
    nets_dir = networks_dir if networks_dir is not None else DEFAULT_NETWORKS_DIR

    def build(key: str):
        nonlocal factories
        if key.startswith(br.BRAZIL_KEY_PREFIX):
            path = nets_dir / f"{key[len(br.BRAZIL_KEY_PREFIX):]}.json"
            if not path.is_file():
                raise NetworkUnavailable(f"{shown(path, root)} not found: build it with gridsense-bdgd build "
                                         "(BDGD data is never committed).")
            import pandapower as pp

            from gridsense_sim import benchmark_panel as bp

            return bp.balanced_equivalent(pp.from_json(str(path)))
        if factories is None:
            from gridsense_sim import benchmark_panel as bp

            factories = bp.available_networks(data_root, enwl_path)
        if key not in factories:
            raise NetworkUnavailable(f"no loader can build '{key}' here (data or loader missing).")
        return factories[key]()

    return build


def series_dir_factory(series_dir: Path, root: Path) -> SeriesFactory:
    """A series provider that reads ``<series_dir>/<network key>.parquet`` and checks it against the declaration.

    The series must have the declared resolution and exactly the declared number of days. Every failure is a
    :class:`NetworkUnavailable` whose message names the folder relative to the repository root.
    """
    where = shown(series_dir, root)

    def provide(declaration: dict[str, Any], network_key: str) -> Any:
        if not network_key or Path(network_key).name != network_key:
            raise NetworkUnavailable(f"network key {network_key!r} is not a valid series file name.")
        path = series_dir / f"{network_key}{SERIES_SUFFIX}"
        if not path.is_file():
            raise NetworkUnavailable(f"no series for {network_key} in {where} (expected {network_key}{SERIES_SUFFIX}, "
                                     "written by gridsense_sim.datasets.save_series).")
        from gridsense_sim.datasets import load_series      # needs pyarrow; imported only when a series is read

        try:
            ts = load_series(path).series
        except Exception as exc:
            raise NetworkUnavailable(f"series for {network_key} in {where} cannot be read "
                                     f"({type(exc).__name__}): {scrub_paths(str(exc), root)}") from exc
        minutes = 1440.0 / ts.steps_per_day
        days = ts.n_steps / ts.steps_per_day
        want_min, want_days = float(declaration["resolution_minutes"]), float(declaration["days"])
        if abs(minutes - want_min) > 1e-9 or abs(days - want_days) > 1.0 / ts.steps_per_day:
            raise NetworkUnavailable(f"series for {network_key} in {where} has {days:g} days at {minutes:g} min but the run "
                                     f"declares {want_days:g} days at {want_min:g} min.")
        return ts

    return provide


def execute_run(run: dict[str, Any], resolver: Resolver, evaluate: Callable[..., dict[str, Any]],
                series_factory: SeriesFactory | None) -> dict[str, Any]:
    """Build the network, evaluate it under the run's criterion; returns the evaluator output.

    A run whose criterion declares a series (a weekly duration criterion) gets it from ``series_factory(declaration)``, which
    receives ``({"days", "resolution_minutes"}, network_key)`` and returns the series object; without one the run fails (it is never run
    with the series silently missing).
    """
    c = run["criterion"]
    series = None
    if c["series"] is not None:
        if series_factory is None:
            raise NetworkUnavailable(f"this run needs a series of {c['series']['days']} days at "
                                     f"{c['series']['resolution_minutes']} min and no series provider is available here.")
        series = series_factory(c["series"], run["network_key"])
    config = br.criterion_from_dict(c, series)
    return evaluate(resolver(run["network_key"]), config)


def _marker(run: dict[str, Any], status: str, exc: str | None, commit: str | None, dirty: bool | None, protocol: str,
            sha: str, duration: float) -> dict[str, Any]:
    return {"run_id": run["run_id"], "network_key": run["network_key"], "criterion": run["criterion"]["name"],
            "status": status, "exception": exc, "commit": commit, "dirty": dirty, "protocol": protocol,
            "protocol_sha256": sha, "duration_s": round(duration, 3), "evaluator_version": run["evaluator_version"],
            "evaluator_sha256": run["evaluator_sha256"]}


def _failure(exc_name: str, message: str, duration: float) -> str:
    """Console text of a failed run: class name, then the scrubbed message when it may be shown."""
    return f"failed ({exc_name}): {message} (after {duration:.2f} s)" if message else f"failed ({exc_name}) after {duration:.2f} s"


# ------------------------------------------------------------------------------------------------ main
def main(argv: list[str] | None = None, *, root: Path = ROOT, resolver: Resolver | None = None,
         evaluate: Callable[..., dict[str, Any]] = evaluate_network,
         series_factory: SeriesFactory | None = None, out: Callable[[str], None] = print) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--protocol", type=Path, default=None, help="protocol draft JSON (default docs/drafts/protocol-v7-draft.json)")
    ap.add_argument("--data-dir", type=Path, default=None, help="folder of results and markers (default data/protocol-v7)")
    ap.add_argument("--only", action="append", default=None, metavar="RUNID[,RUNID...]",
                    help="run ids or network key prefixes, comma separated; may be repeated")
    ap.add_argument("--list", action="store_true", help="print run id, network, criterion and state, then exit")
    ap.add_argument("--timing", action="store_true", help="run into a temporary folder and print durations only")
    ap.add_argument("--series-dir", type=Path, default=None, metavar="DIR",
                    help="folder of <network key>.parquet series for runs that declare one (see the module help)")
    ap.add_argument("--networks-dir", type=Path, default=None, help="folder of BDGD pandapower JSON files (default data/bdgd)")
    args = ap.parse_args(argv)
    root = Path(root)
    protocol_path = args.protocol if args.protocol is not None else root / "docs" / "drafts" / "protocol-v7-draft.json"
    data_dir = args.data_dir if args.data_dir is not None else root / "data" / "protocol-v7"
    try:
        if not protocol_path.is_file():
            raise UsageError(f"protocol draft {shown(protocol_path, root)} not found: run scripts/build_protocol_v7_draft.py.")
        try:
            doc, sha = br.load_draft(protocol_path)
        except br.DraftError as exc:
            raise UsageError(str(exc)) from exc
        runs = select_runs(doc["runs"], args.only)
        if args.series_dir is not None:
            if not args.series_dir.is_dir():
                raise UsageError(f"--series-dir: {shown(args.series_dir, root)} is not a folder.")
            series_factory = series_dir_factory(args.series_dir, root)
        commit, dirty = git_state(root)
        if not args.list and not args.timing:
            if dirty is None:
                raise UsageError("git cannot report the state of the working tree here: run from a git checkout.")
            if dirty:
                raise UsageError("the git working tree is dirty: commit or discard the changes first (a result must be "
                                 "reproducible from its commit).")
    except UsageError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    if args.list:
        for r in runs:
            state, note = run_state(r, data_dir, sha, commit)
            out(f"{r['run_id']:60s} {r['network_key']:28s} {r['criterion']['name']:22s} {state}" + (f"  ({note})" if note else ""))
        out(f"{len(runs)} run(s); protocol {shown(protocol_path, root)} sha256 {sha[:12]}")
        return 0

    resolve = resolver if resolver is not None else default_resolver(root, networks_dir=args.networks_dir)
    tmp = tempfile.TemporaryDirectory(prefix="protocol-v7-timing-") if args.timing else None
    target = Path(tmp.name) if tmp is not None else data_dir
    failed = 0
    total = 0.0
    try:
        for i, r in enumerate(runs, 1):
            tag = f"[{i}/{len(runs)}] {r['run_id']}"
            if not args.timing:
                state, note = run_state(r, data_dir, sha, commit)
                if state == "done":
                    out(f"{tag}: skipped (done)")
                    continue
                if state == "stale":
                    out(f"{tag}: stale ({note}); running again")
            t0 = time.perf_counter()
            exc_name, message, duration = None, "", None
            res_path = target / f"{r['run_id']}{RESULT_SUFFIX}"
            try:
                evaluation = execute_run(r, resolve, evaluate, series_factory)
                duration = time.perf_counter() - t0
                if not args.timing:
                    atomic_write(res_path, {"run_id": r["run_id"], "network_key": r["network_key"], "slot": r["slot"],
                                            "criterion": r["criterion"]["name"],
                                            "evaluator_version": r["evaluator_version"], "evaluation": evaluation})
            except Exception as exc:  # one failed run never stops the others; the marker keeps only the class name
                exc_name = type(exc).__name__
                # Console only. In timing mode only the runner's own messages are shown, never an evaluator's.
                if not args.timing or isinstance(exc, NetworkUnavailable):
                    message = scrub_paths(str(exc), root)
            if duration is None:
                duration = time.perf_counter() - t0
            total += duration
            if exc_name is not None:
                failed += 1
            if args.timing:
                out(f"{tag}: " + (_failure(exc_name, message, duration) if exc_name else f"{duration:.2f} s"))
                continue
            if exc_name is not None and res_path.exists():
                res_path.unlink()          # a failed attempt must not leave an older result looking current
            atomic_write(target / f"{r['run_id']}{MARKER_SUFFIX}",
                         _marker(r, "ok" if exc_name is None else "failed", exc_name, commit, dirty,
                                 shown(protocol_path, root), sha, duration))
            out(f"{tag}: " + (_failure(exc_name, message, duration) if exc_name else f"ok in {duration:.2f} s"))
    finally:
        if tmp is not None:
            tmp.cleanup()
    out(f"{len(runs)} run(s), {failed} failed, {total:.2f} s in the runs"
        + ("; timing mode: nothing kept" if args.timing else f"; results in {shown(data_dir, root)}"))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
