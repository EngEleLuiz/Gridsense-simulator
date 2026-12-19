"""Standardised descriptors of single-transformer LV networks, and their provenance tables.

    python scripts/describe_networks.py                                  # the registered LV panel
    python scripts/describe_networks.py --networks kerber_landnetz --crosscheck
    python scripts/describe_networks.py --file data/bdgd/net.json --origin bdgd_converter
    python scripts/describe_networks.py --validate-provenance            # every docs/characterization/*.yaml
    python scripts/describe_networks.py --write-schema                   # regenerate docs/characterization/schema.json

``--file`` reads a pandapower JSON written by ``gridsense-bdgd build``; the nominal voltage, consumer basis
and source setpoint default to what the network and its sidecar say (``<file>.meta.json``), and can be given
explicitly. Every network is also checked against the provenance table of its origin
(``docs/characterization/<origin>.yaml``): an element type without a row is an error (exit code 1).

Networks that are not single-transformer (CIGRE LV with three transformers, Schutterwald with 14) are listed
as ``skipped`` with the reason; they are not an error.

Output: one JSON file, ``data/characterization/descriptors-<UTC date>.json`` by default. Anything derived from
a BDGD network (``origin == "bdgd_converter"``) may only be written under ``data/`` (git-ignored; BDGD data is
manifest-only): any other ``--out`` is refused with exit code 2.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "simulator"))

import pandapower as pp  # noqa: E402

from gridsense_sim import characterization as ch  # noqa: E402
from gridsense_sim.descriptors import describe_network  # noqa: E402
from gridsense_sim.networks import NETWORKS, hc_panel, make_network, network_file_metadata  # noqa: E402
from gridsense_sim.provenance import collect_provenance  # noqa: E402

BDGD_ORIGIN = "bdgd_converter"
# registry key -> (provenance source id, nominal line-to-line voltage of the LV system, V)
PANEL_SOURCES = {
    "cigre_lv": ("cigre_lv", 400.0),
    "kerber_landnetz": ("kerber_landnetz", 400.0),
    "kerber_vorstadt": ("kerber_vorstadt", 400.0),
    "simbench_lv_rural1": ("simbench", 400.0),
    "simbench_lv_semiurb4": ("simbench", 400.0),
    "simbench_lv_urban6": ("simbench", 400.0),
    "lv_schutterwald": ("lv_schutterwald", 400.0),
    "ieee_european_lv_offpeak": ("ieee_european_lv", 416.0),
    "ieee_european_lv_onpeak": ("ieee_european_lv", 416.0),
}
SCHEMA_PATH = ch.CHARACTERIZATION_DIR / "schema.json"


def schema_text() -> str:
    return json.dumps(ch.SCHEMA, indent=2) + "\n"


def _under(path: Path, folder: Path) -> bool:
    try:
        path.resolve().relative_to(folder.resolve())
        return True
    except ValueError:
        return False


def _clean(value):
    """JSON-safe: numpy scalars to Python, NaN and inf to null."""
    if isinstance(value, dict):
        return {k: _clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_clean(v) for v in value]
    if hasattr(value, "item"):
        value = value.item()
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def _one(label: str, net: pp.pandapowerNet, meta: dict, source_id: str, crosscheck: bool) -> dict:
    row: dict = {"network": label, "origin": meta["origin"]}
    try:
        table = ch.load_source(source_id)
    except ch.ProvenanceError as exc:
        return {**row, "status": "error", "error": str(exc)}
    missing = ch.check_coverage(net, table)
    row["provenance"] = ch.summary(table)
    if missing:
        return {**row, "status": "error",
                "error": f"no provenance row for pandapower element(s) {missing} present in the network"}
    try:
        row["descriptors"] = describe_network(net, meta, crosscheck=crosscheck)
    except ValueError as exc:
        return {**row, "status": "skipped", "reason": str(exc)}
    return {**row, "status": "ok"}


def _file_meta(args, net: pp.pandapowerNet) -> dict:
    sidecar = network_file_metadata(args.file)
    origin = args.origin or (BDGD_ORIGIN if "build_report" in sidecar else None)
    if not origin:
        raise SystemExit("--origin is required (the file has no BDGD sidecar).")
    lv_kv = float(net.trafo.at[net.trafo.index[0], "vn_lv_kv"]) if len(net.trafo) == 1 else None
    un = args.nominal_voltage_v or (lv_kv * 1000.0 if lv_kv else None)
    if not un:
        raise SystemExit("--nominal-voltage-v is required.")
    setpoint = args.source_setpoint_pu or (float(net.ext_grid["vm_pu"].iloc[0]) if len(net.ext_grid) else 1.0)
    basis = args.consumer_basis or ("consumer_unit" if origin == BDGD_ORIGIN else "load_element")
    return {"origin": origin, "nominal_voltage_v": un, "consumer_basis": basis, "source_setpoint_pu": setpoint}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--networks", nargs="+", help=f"registry keys (default: the LV panel {sorted(PANEL_SOURCES)})")
    p.add_argument("--file", help="pandapower JSON file (for example a BDGD network)")
    p.add_argument("--origin", help="provenance source id of --file (docs/characterization/<origin>.yaml)")
    p.add_argument("--nominal-voltage-v", type=float, help="nominal line-to-line voltage of --file, V")
    p.add_argument("--consumer-basis", choices=["consumer_unit", "load_element", "declared_customers"])
    p.add_argument("--source-setpoint-pu", type=float)
    p.add_argument("--crosscheck", action="store_true", help="also run the pandapower IEC 60909 short-circuit")
    p.add_argument("--out", help="output JSON (default data/characterization/descriptors-<UTC date>.json)")
    p.add_argument("--validate-provenance", action="store_true", help="validate every provenance table and exit")
    p.add_argument("--write-schema", action="store_true", help="write docs/characterization/schema.json and exit")
    args = p.parse_args(argv)

    if args.write_schema:
        SCHEMA_PATH.write_text(schema_text(), encoding="utf-8")
        print(f"wrote {SCHEMA_PATH}")
        return 0
    if args.validate_provenance:
        failed = 0
        for path in ch.source_files():
            try:
                s = ch.summary(ch.validate_file(path))
                print(f"OK   {path.name}: {s['n_rows']} rows, {s['verification_status']}")
            except ch.ProvenanceError as exc:
                failed += 1
                print(f"FAIL {exc}")
        return 1 if failed else 0

    results: list[dict] = []
    if args.file:
        net = pp.from_json(args.file)
        meta = _file_meta(args, net)
        results.append(_one(Path(args.file).name, net, meta, meta["origin"], args.crosscheck))
    if args.networks or not args.file:
        for key in args.networks or [k for k in hc_panel() if k in PANEL_SOURCES]:
            if key not in NETWORKS or key not in PANEL_SOURCES:
                print(f"unknown or non-LV network {key!r}", file=sys.stderr)
                return 2
            source_id, un = PANEL_SOURCES[key]
            try:
                net = make_network(key)
            except ImportError as exc:
                results.append({"network": key, "origin": source_id, "status": "skipped", "reason": str(exc)})
                continue
            meta = {"origin": source_id, "nominal_voltage_v": un, "consumer_basis": "load_element",
                    "source_setpoint_pu": float(net.ext_grid["vm_pu"].iloc[0])}
            results.append(_one(key, net, meta, source_id, args.crosscheck))

    stamp = datetime.now(timezone.utc)
    out = Path(args.out) if args.out else ROOT / "data" / "characterization" / f"descriptors-{stamp:%Y-%m-%d}.json"
    if any(r["origin"] == BDGD_ORIGIN for r in results) and not _under(out, ROOT / "data"):
        print(f"refusing to write descriptors of a BDGD network to {out}: BDGD-derived output goes under "
              f"{ROOT / 'data'} only (git-ignored).", file=sys.stderr)
        return 2
    out.parent.mkdir(parents=True, exist_ok=True)
    report = {"generated_at": stamp.isoformat(), "provenance": collect_provenance(ROOT).__dict__,
              "results": results}
    out.write_text(json.dumps(_clean(report), indent=1, default=str) + "\n", encoding="utf-8")
    for r in results:
        detail = r.get("error") or r.get("reason") or f"{r['descriptors']['n_consumers']} consumers"
        print(f"{r['status']:8s} {r['network']}: {detail}")
    print(f"wrote {out}")
    return 1 if any(r["status"] == "error" for r in results) else 0


if __name__ == "__main__":
    raise SystemExit(main())
