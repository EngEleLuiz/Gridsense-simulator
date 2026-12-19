"""OpenDSS cross-check of the European single-transformer LV networks, at a fixed 1e-3 pu.

    python scripts/validate_eu_networks.py
    python scripts/validate_eu_networks.py --enwl data/enwl/network_1 --enwl-name eu_enwl_1

For every network (the six SimBench LV grids, and each data-backed source whose manifest and files check out) the
balanced pandapower solution is compared with OpenDSS (``gridsense_sim.validation.opendss.compare_power_flow``) at the
nominal state with the existing-PV policy of the panel (generation removed). The largest voltage difference is recorded.

The tolerance is a constant, 1e-3 pu, and there is no option to change it: a network above it is reported as ``FAIL`` and
the script exits 1; one the translation does not cover is ``UNSUPPORTED`` and one whose data is not there is ``SKIPPED``
with the reason (neither is a pass). Reports: ``data/validation/eu-opendss-<UTC date>.json`` (untracked) and
``reports/validation/eu_networks.md``.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "simulator"))

from gridsense_sim.eu_loaders import EuLoaderError, register_eu_networks  # noqa: E402
from gridsense_sim.networks import NETWORKS, make_network  # noqa: E402
from gridsense_sim.provenance import collect_provenance  # noqa: E402
from gridsense_sim.validation.opendss import (  # noqa: E402
    INSTALL_HINT,
    UnsupportedForOpenDss,
    compare_power_flow,
    opendss_available,
)

TOLERANCE_PU = 1e-3
EXISTING_SIMBENCH = ["simbench_lv_rural1", "simbench_lv_semiurb4", "simbench_lv_urban6"]


def check_one(key: str, net=None) -> dict:
    row: dict = {"network": key, "tolerance_pu": TOLERANCE_PU}
    try:
        net = net if net is not None else make_network(key)
        out = compare_power_flow(net)
    except UnsupportedForOpenDss as exc:
        return {**row, "status": "UNSUPPORTED", "reason": str(exc)}
    except (EuLoaderError, ImportError, FileNotFoundError, KeyError) as exc:
        return {**row, "status": "SKIPPED", "reason": str(exc)}
    row.update({k: out.get(k) for k in ("max_abs_dv_pu", "bus_of_max_dv", "max_abs_dline_percent",
                                        "max_abs_dtrafo_percent", "n_buses", "n_lines", "pandapower_converged",
                                        "opendss_converged")})
    dv = out["max_abs_dv_pu"]
    row["status"] = "PASS" if dv is not None and dv <= TOLERANCE_PU else "FAIL"
    return row


def render(rows: list[dict]) -> str:
    lines = ["# European LV networks against OpenDSS", "",
             f"Tolerance: {TOLERANCE_PU:g} pu on every bus voltage (fixed; a network above it fails).", "",
             "| network | status | max abs dV (pu) | buses | note |", "| --- | --- | --- | --- | --- |"]
    for r in rows:
        dv = f"{r['max_abs_dv_pu']:.2e}" if r.get("max_abs_dv_pu") is not None else "n/a"
        lines.append(f"| {r['network']} | {r['status']} | {dv} | {r.get('n_buses', '')} | {r.get('reason', '')} |")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--enwl", help="local ENWL network folder or master file under data/ (never downloaded)")
    p.add_argument("--enwl-name", default="eu_enwl")
    p.add_argument("--out", default=str(ROOT / "data" / "validation"))
    p.add_argument("--report", default=str(ROOT / "reports" / "validation" / "eu_networks.md"))
    args = p.parse_args(argv)
    if not opendss_available():
        print(INSTALL_HINT, file=sys.stderr)
        return 2
    keys = EXISTING_SIMBENCH + register_eu_networks()
    rows = [check_one(k) for k in dict.fromkeys(keys) if k in NETWORKS]
    if args.enwl:
        from gridsense_sim.eu_dss import load_enwl

        try:
            rows.append(check_one(args.enwl_name, load_enwl(args.enwl, name=args.enwl_name)))
        except EuLoaderError as exc:
            rows.append({"network": args.enwl_name, "tolerance_pu": TOLERANCE_PU, "status": "SKIPPED", "reason": str(exc)})
    stamp = datetime.now(timezone.utc)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"eu-opendss-{stamp:%Y-%m-%d}.json"
    path.write_text(json.dumps({"generated_at": stamp.isoformat(), "provenance": collect_provenance(ROOT).__dict__,
                                "tolerance_pu": TOLERANCE_PU, "rows": rows}, indent=1, default=str) + "\n", encoding="utf-8")
    report = Path(args.report)
    report.parent.mkdir(parents=True, exist_ok=True)
    text = render(rows)
    report.write_text(text, encoding="utf-8")
    print(text)
    print(f"wrote {path}")
    return 1 if any(r["status"] == "FAIL" for r in rows) else 0


if __name__ == "__main__":
    raise SystemExit(main())
