"""Build the protocol-v5 SKELETON: the sweeps of checklist item A5 that no frozen protocol has.

    python scripts/build_protocol_v5.py            # writes protocol/protocol-v5.skeleton.json
    python scripts/build_protocol_v5.py --check    # regenerate in memory, compare with the committed file

This is a draft, not a protocol. The output says ``"status": "skeleton / not frozen"``, holds no
results and claims no frozen hash. It is never written to ``protocol/protocol-v5.json`` (nor to any
``protocol-v<N>.json``): freezing it is a decision of the owner / judge, taken before any run, and
the frozen files and ``protocol/frozen.sha256`` are not read or written here.

A5 asks for sweeps of four dominant assumptions. What exists and what is new:

* Power factor: exists, protocol v3 group G (0.95 and 0.92; unity is the v2 base run). Referenced.
* Source voltage 1.00 to 1.05 pu: partly exists, protocol v3 group H (0.98, 1.00, 1.02, 1.04 pu).
  The upper end of the A5 range, 1.05 pu, has no run: new group ``P_source_voltage_gap``.
* Transformer loading limit 100 to 180 %: no run anywhere; new group ``N_trafo_limit``. The study
  script has no option to set the limit yet (``NetworkLimits.max_trafo_loading_percent`` is 100.0 and
  fixed), so each run names the option it needs (``requires_option``); it must be added and tested
  before the freeze.
* Operating point (load scale) 0.10 to 0.50: no run anywhere (v2 uses 0.25, v4 adds 1.0); new group
  ``O_operating_point``, through the existing ``--load-scale``.

Group letters continue those of v2 (A-F), v3 (G-J) and v4 (K-M). Every run is a one-factor change of
a protocol-v2 group A run (deterministic, PRODIST M8 BT, seven-network panel) and names it
(``baseline``) and the factor, as in v3. Runs of v3 are not repeated. Only the deterministic panel is
swept: a ranking of networks by capacity needs one number per network, and one run is about a minute.
The base level of each factor is the v2 run itself, so it is not listed as a new run.

Results would go to ``data/protocol-v5``; nothing here runs a power flow.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

from build_sensitivity_protocol import PANEL, _base_run  # noqa: E402  (same panel and base-run lookup as v3)

PROTOCOL_ID = "protocol-v5"
STATUS = "skeleton / not frozen"
SKELETON_PATH = ROOT / "protocol" / "protocol-v5.skeleton.json"
BASE_PATHS = {"protocol-v2": ROOT / "protocol" / "protocol-v2.json",
              "protocol-v3": ROOT / "protocol" / "protocol-v3.json",
              "protocol-v4": ROOT / "protocol" / "protocol-v4.json"}
FROZEN_NAME = re.compile(r"protocol-v\d+\.json$")        # names this script refuses to write

# --- Sweep definitions (A5). Integers avoid float drift in names and levels. --------------------
# Transformer loading limit, percent. 100 is the model's value (v2 base); 20-point steps give five
# levels (100, 120, 140, 160, 180): coarse enough for a one-minute run each, fine enough to see where
# the thermal limit stops binding.
TRAFO_LIMIT_RANGE_PCT = (100, 180)
TRAFO_LIMIT_STEP_PCT = 20
TRAFO_LIMIT_BASE_PCT = 100
TRAFO_LIMIT_OPTION = "--max-trafo-loading-percent"      # does not exist yet in run_hosting_capacity_study.py

# Operating point = load multiplier at the critical point (--load-scale). The v2 base is 0.25 (the
# literature point, read from the base protocol). 0.05 steps give nine levels from 0.10 to 0.50.
OPERATING_POINT_RANGE_HUNDREDTHS = (10, 50)
OPERATING_POINT_STEP_HUNDREDTHS = 5

# Source voltage, pu. A5 range 1.00-1.05. Levels are the v3 grid (step 0.02) plus the upper end of the
# A5 range; those already in v3 group H are referenced, the rest are run here.
SOURCE_VOLTAGE_RANGE_PU = (1.00, 1.05)
SOURCE_VOLTAGE_GRID_PU = (1.00, 1.02, 1.04, 1.05)
SOURCE_VOLTAGE_V3_GROUP = "H_source_voltage"

POWER_FACTOR_V3_GROUP = "G_power_factor"
ESTIMATE_MIN = 1                                          # one deterministic run, as in v2 group A


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _levels(group: str, protocol: dict) -> list[float]:
    """Sorted distinct factor values of a group of ``protocol`` (read, not typed)."""
    values = sorted({r["factor"]["value"] for r in protocol["runs"] if r["group"] == group})
    if not values:
        raise KeyError(f"{protocol['id']} has no runs in group {group!r}; the A5 coverage cannot be stated. "
                       "Regenerate protocol/protocol-v3.json or fix the group name in build_protocol_v5.py.")
    return values


def trafo_limit_levels() -> list[int]:
    lo, hi = TRAFO_LIMIT_RANGE_PCT
    return list(range(lo, hi + 1, TRAFO_LIMIT_STEP_PCT))


def operating_point_levels() -> list[float]:
    lo, hi = OPERATING_POINT_RANGE_HUNDREDTHS
    return [h / 100 for h in range(lo, hi + 1, OPERATING_POINT_STEP_HUNDREDTHS)]


def _run(group: str, name: str, args: list[str], factor: dict, baseline: dict, **extra: object) -> dict:
    return {"group": group, "name": name, "args": args, "estimate_min": ESTIMATE_MIN, "backend": "pandapower",
            "factor": factor, "baseline": baseline, **extra}


def build(v2: dict, v3: dict, hashes: dict[str, str]) -> dict:
    """The skeleton, derived from protocol v2 (base runs) with v3 and v4 referenced by SHA-256."""
    base_scale = v2["fixed_parameters"]["literature_load_scale"]
    covered_v = _levels(SOURCE_VOLTAGE_V3_GROUP, v3)
    missing_v = [v for v in SOURCE_VOLTAGE_GRID_PU if v not in covered_v]
    covered_pf = _levels(POWER_FACTOR_V3_GROUP, v3)
    runs: list[dict] = []

    def det(net: str) -> dict:
        return _base_run(v2, f"A-{net}-prodist_m8_bt")

    def baseline(net: str) -> dict:
        return {"protocol": v2["id"], "run": det(net)["name"], "method": "deterministic"}

    for net in PANEL:
        for pct in (p for p in trafo_limit_levels() if p != TRAFO_LIMIT_BASE_PCT):
            runs.append(_run("N_trafo_limit", f"N-{net}-prodist-trafo{pct}",
                             [*det(net)["args"], TRAFO_LIMIT_OPTION, str(pct)],
                             {"name": "max_trafo_loading_percent", "value": pct, "base_value": TRAFO_LIMIT_BASE_PCT},
                             baseline(net), requires_option=TRAFO_LIMIT_OPTION))
    for net in PANEL:
        for scale in (s for s in operating_point_levels() if s != base_scale):
            runs.append(_run("O_operating_point", f"O-{net}-prodist-x{scale:.2f}",
                             [*det(net)["args"], "--load-scale", f"{scale:.2f}"],
                             {"name": "load_scale", "value": scale, "base_value": base_scale}, baseline(net)))
    for net in PANEL:
        for v in missing_v:
            runs.append(_run("P_source_voltage_gap", f"P-{net}-prodist-src{v:.2f}",
                             [*det(net)["args"], "--source-vm-pu", f"{v:.2f}"],
                             {"name": "source_vm_pu", "value": v, "base_value": "network default"}, baseline(net)))

    return {
        "id": PROTOCOL_ID,
        "status": STATUS,
        "frozen": False,
        "description": ("Skeleton for checklist item A5 (sensitivity of dominant assumptions): transformer "
                        "limit, operating point and the missing upper end of the source-voltage range, each a "
                        f"one-factor change of a {v2['id']} deterministic run. Power factor and the source "
                        "voltages 1.00 to 1.04 pu are runs of protocol-v3 and are referenced, not repeated. "
                        "Not frozen: no results, no frozen hash. The owner / judge freezes it before any run."),
        "output_dir": f"data/{PROTOCOL_ID}",
        "base_protocol": {"id": v2["id"], "sha256": hashes[v2["id"]], "output_dir": v2["output_dir"]},
        "referenced_protocols": [{"id": pid, "sha256": hashes[pid]} for pid in ("protocol-v3", "protocol-v4")],
        "freeze_checklist": [
            f"add and test the study option {TRAFO_LIMIT_OPTION} (default 100, recorded in the result conditions)",
            "write the hypotheses or qualification rules of these sweeps in docs/HYPOTHESES.md before the freeze",
            "copy this file to protocol/protocol-v5.json, record its SHA-256, and only then run it",
        ],
        "a5_sweeps": {
            "transformer_limit_percent": {
                "range": list(TRAFO_LIMIT_RANGE_PCT), "step": TRAFO_LIMIT_STEP_PCT,
                "levels": trafo_limit_levels(), "base_level": TRAFO_LIMIT_BASE_PCT,
                "status": "new", "group": "N_trafo_limit", "requires_option": TRAFO_LIMIT_OPTION},
            "operating_point_load_scale": {
                "range": [v / 100 for v in OPERATING_POINT_RANGE_HUNDREDTHS],
                "step": OPERATING_POINT_STEP_HUNDREDTHS / 100, "levels": operating_point_levels(),
                "base_level": base_scale, "status": "new", "group": "O_operating_point"},
            "source_voltage_pu": {
                "range": list(SOURCE_VOLTAGE_RANGE_PU), "levels": list(SOURCE_VOLTAGE_GRID_PU),
                "status": "partly in protocol-v3 group H; the rest is new",
                "referenced": {"protocol": "protocol-v3", "group": SOURCE_VOLTAGE_V3_GROUP,
                               "levels": [v for v in covered_v if SOURCE_VOLTAGE_RANGE_PU[0] <= v <= SOURCE_VOLTAGE_RANGE_PU[1]]},
                "new_levels": missing_v, "group": "P_source_voltage_gap"},
            "power_factor": {
                "status": "exists in protocol-v3, not repeated",
                "referenced": {"protocol": "protocol-v3", "group": POWER_FACTOR_V3_GROUP, "levels": covered_pf,
                               "base_level": 1.0, "base_protocol": "protocol-v2"}},
        },
        "fixed_parameters": {**v2["fixed_parameters"], "panel": list(PANEL),
                             "base_method": "deterministic, prodist_m8_bt (protocol-v2 group A)"},
        "runs": runs,
    }


def render(protocol: dict) -> bytes:
    """Deterministic bytes: sorted keys, one-space indent, LF, ASCII."""
    return (json.dumps(protocol, indent=1, sort_keys=True, ensure_ascii=True) + "\n").encode("ascii")


def generate(paths: dict[str, Path] | None = None) -> bytes:
    paths = paths or BASE_PATHS
    parsed = {pid: json.loads(p.read_bytes()) for pid, p in paths.items()}
    hashes = {pid: _sha256(p) for pid, p in paths.items()}
    return render(build(parsed["protocol-v2"], parsed["protocol-v3"], hashes))


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--check", action="store_true", help="Compare an in-memory build with the committed file; write nothing.")
    p.add_argument("--out", type=Path, default=SKELETON_PATH, help="Default: protocol/protocol-v5.skeleton.json")
    args = p.parse_args(argv)
    if FROZEN_NAME.search(args.out.name):
        raise SystemExit(f"refusing to write {args.out.name}: protocol-v<N>.json names are frozen protocols. "
                         "Freezing the skeleton is the owner's decision; write protocol-v5.skeleton.json.")
    data = generate()
    if args.check:
        if not args.out.exists() or args.out.read_bytes() != data:
            print(f"{args.out} differs from the generated skeleton: run python scripts/build_protocol_v5.py", file=sys.stderr)
            return 1
        print(f"{args.out} is up to date")
        return 0
    args.out.write_bytes(data)
    runs = json.loads(data)["runs"]
    groups: dict[str, int] = {}
    for r in runs:
        groups[r["group"]] = groups.get(r["group"], 0) + 1
    print(f"wrote {args.out} ({STATUS}): {len(runs)} run(s) {groups}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
