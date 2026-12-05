#!/usr/bin/env python3
"""Write the versioned results summary and the SHA-256 manifest of the result files (A2, A11).

``data/`` is never committed (it is git-ignored): it holds the Parquet result rows, the run markers
and logs written by ``scripts/run_protocol.py`` and the OpenDSS cross-check reports. This script
derives two small, non-raw artefacts from it that ARE committed, so a reader can see which numbers
exist and which exact files they came from::

    provenance/results-summary.csv      one row per (protocol, run, method): the headline fields plus the
                                        git commit, protocol SHA-256, device, run id/time, source file and its SHA-256
    provenance/validation-summary.csv   one row per (network, criterion) of every OpenDSS cross-check report
    provenance/results-manifest.sha256  ``sha256sum``-style line for every file under data/protocol-v*/ and
                                        data/validation/ (verify with ``sha256sum -c`` from the repository root)

Every value is copied from the result row or marker as is (floats with ``repr``, so they round trip);
nothing is computed, rounded or typed by hand. The row chosen per (protocol, run, method) is the one
with the latest ``run_timestamp``, the same rule as ``scripts/check_traceability.py``.

Regenerate after new results::

    python scripts/build_results_summary.py

Verify that the committed files still match the local ``data/`` (exit 1 on any difference)::

    python scripts/build_results_summary.py --check

The protocol files and ``protocol/frozen.sha256`` are not read or written here.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

SUMMARY_COLUMNS = [
    "protocol_id", "run", "group", "method", "network", "status", "framework", "load_scale",
    "source_vm_pu", "source_vm_pu_default", "pv_power_factor", "n_scenarios", "seed", "peak_load_mult",
    "total_steps", "lambda_max", "lambda_fail", "total_pv_mw", "hc_lambda_ci_low", "hc_lambda_ci_high",
    "hc_lambda_p50", "hc_mw_p50", "n_censored", "first_violating_step", "binding_constraint", "error",
    "git_commit", "git_dirty", "protocol_sha256", "device", "run_timestamp", "run_id",
    "result_file", "result_sha256",
]
VALIDATION_COLUMNS = [
    "report_file", "report_sha256", "generated_utc", "opendssdirect", "network", "criterion", "status",
    "load_scale", "lambda_pandapower", "lambda_opendss", "max_abs_dv_pu", "max_abs_dloading_percent",
    "binding", "git_commit", "git_dirty", "device", "protocol_id", "protocol_sha256",
]
SUMMARY_NAME = "results-summary.csv"
VALIDATION_NAME = "validation-summary.csv"
MANIFEST_NAME = "results-manifest.sha256"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def result_files(data_dir: Path) -> list[Path]:
    """Every file of the result directories (``protocol-v*`` and ``validation``), sorted by POSIX path."""
    roots = [d for d in sorted(data_dir.iterdir())
             if d.is_dir() and (d.name.startswith("protocol-v") or d.name == "validation")]
    files = [f for d in roots for f in d.rglob("*") if f.is_file() and not f.name.endswith(".part")]
    return sorted(files, key=lambda f: f.relative_to(data_dir).as_posix())


def _rel(path: Path, data_dir: Path) -> str:
    """Path as written in the manifest and the summary: ``data/<result dir>/...``."""
    return f"{data_dir.name}/{path.relative_to(data_dir).as_posix()}"


def manifest_text(data_dir: Path) -> str:
    return "".join(f"{sha256_file(f)}  {_rel(f, data_dir)}\n" for f in result_files(data_dir))


def _cell(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        return repr(value)
    return str(value)


def _first(*values: object) -> object:
    return next((v for v in values if v is not None), None)


def summary_rows(data_dir: Path) -> list[dict[str, str]]:
    """One row per (protocol id, run, method): the latest result row of each, sorted by that key."""
    import pyarrow.parquet as pq

    latest: dict[tuple[str, str, str], tuple[str, dict, Path]] = {}
    for directory in sorted(data_dir.glob("protocol-v*")):
        for path in sorted(directory.rglob("*.parquet")):
            for row in pq.read_table(path).to_pylist():
                payload = json.loads(row["raw_value"])
                label = (payload.get("params") or {}).get("run_label") or ""
                protocol, _, run = label.partition("/") if "/" in label else ("", "", label)
                if not run:
                    continue
                key = (protocol, run, row["method"])
                if key not in latest or row["run_timestamp"] > latest[key][0]:
                    latest[key] = (row["run_timestamp"], {**payload, "_run_id": row.get("run_id"),
                                                          "_network": row.get("network")}, path)
    out: list[dict[str, str]] = []
    for (protocol, run, method), (stamp, payload, path) in sorted(latest.items()):
        marker_path = path
        while marker_path.parent != data_dir and marker_path.parent != marker_path:
            marker_path = marker_path.parent
        marker_file = marker_path / "_runs" / f"{run}.json"
        marker = json.loads(marker_file.read_text(encoding="utf-8")) if marker_file.is_file() else {}
        params = payload.get("params") or {}
        prov = payload.get("provenance") or {}
        values = {
            "protocol_id": protocol, "run": run, "group": marker.get("group"), "method": method,
            "network": _first(payload.get("network_name"), payload.get("_network")),
            "status": payload.get("status"), "framework": params.get("framework"),
            "load_scale": params.get("load_scale"),
            "source_vm_pu": _first(payload.get("source_vm_pu"), params.get("source_vm_pu")),
            "source_vm_pu_default": payload.get("source_vm_pu_default"),
            "pv_power_factor": params.get("pv_power_factor"),
            "n_scenarios": _first(payload.get("n_scenarios"), params.get("n_scenarios")),
            "seed": _first(params.get("seed"), params.get("profile_seed")),
            "peak_load_mult": _first(payload.get("peak_load_mult"), params.get("peak_load_mult")),
            "total_steps": _first(payload.get("total_steps"), params.get("total_steps")),
            "lambda_max": payload.get("lambda_max"), "lambda_fail": payload.get("lambda_fail"),
            "total_pv_mw": payload.get("total_pv_mw"),
            "hc_lambda_ci_low": payload.get("hc_lambda_ci_low"),
            "hc_lambda_ci_high": payload.get("hc_lambda_ci_high"),
            "hc_lambda_p50": payload.get("hc_lambda_p50"), "hc_mw_p50": payload.get("hc_mw_p50"),
            "n_censored": payload.get("n_censored"),
            "first_violating_step": payload.get("first_violating_step"),
            "binding_constraint": payload.get("binding_constraint"), "error": payload.get("error"),
            "git_commit": prov.get("git_commit"), "git_dirty": prov.get("git_dirty"),
            "protocol_sha256": marker.get("protocol_sha256"), "device": payload.get("device"),
            "run_timestamp": stamp, "run_id": payload.get("_run_id"),
            "result_file": _rel(path, data_dir), "result_sha256": sha256_file(path),
        }
        out.append({c: _cell(values[c]) for c in SUMMARY_COLUMNS})
    return out


def validation_rows(data_dir: Path) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    for path in sorted((data_dir / "validation").glob("opendss-*.json")):
        report = json.loads(path.read_text(encoding="utf-8"))
        for row in report.get("rows", []):
            values = {"report_file": _rel(path, data_dir), "report_sha256": sha256_file(path),
                      "generated_utc": report.get("generated_utc"), "opendssdirect": report.get("opendssdirect"),
                      **row}
            out.append({c: _cell(values.get(c)) for c in VALIDATION_COLUMNS})
    return out


def to_csv(columns: list[str], rows: list[dict[str, str]]) -> str:
    buf = io.StringIO(newline="")
    writer = csv.DictWriter(buf, fieldnames=columns, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue()


def build(data_dir: Path) -> dict[str, str]:
    """File name -> content of the three committed artefacts."""
    if not data_dir.is_dir():
        raise FileNotFoundError(f"{data_dir} not found: run the protocols first (scripts/run_protocol.py) "
                                "or pass --data-dir")
    summary = summary_rows(data_dir)
    if not summary:
        raise ValueError(f"no result rows under {data_dir}/protocol-v*: nothing to summarise")
    return {SUMMARY_NAME: to_csv(SUMMARY_COLUMNS, summary),
            VALIDATION_NAME: to_csv(VALIDATION_COLUMNS, validation_rows(data_dir)),
            MANIFEST_NAME: manifest_text(data_dir)}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--data-dir", type=Path, default=ROOT / "data", help="Directory holding protocol-v*/ and validation/.")
    p.add_argument("--out-dir", type=Path, default=ROOT / "provenance", help="Where the committed artefacts live.")
    p.add_argument("--check", action="store_true", help="Compare with the files in --out-dir instead of writing.")
    args = p.parse_args(argv)
    try:
        built = build(args.data_dir)
    except (FileNotFoundError, ValueError) as exc:
        print(exc, file=sys.stderr)
        return 2
    if args.check:
        stale = [n for n, text in built.items()
                 if not (args.out_dir / n).is_file()
                 or (args.out_dir / n).read_bytes().decode("utf-8").replace("\r\n", "\n") != text]
        if stale:
            print(f"Out of date: {', '.join(stale)}. Re-run scripts/build_results_summary.py and commit.",
                  file=sys.stderr)
            return 1
        print(f"{len(built)} artefact(s) match {args.data_dir}.")
        return 0
    args.out_dir.mkdir(parents=True, exist_ok=True)
    for name, text in built.items():
        (args.out_dir / name).write_bytes(text.encode("utf-8"))
    print(f"Wrote {', '.join(built)} to {args.out_dir}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
