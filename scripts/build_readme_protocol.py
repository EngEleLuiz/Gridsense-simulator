"""Build protocol v4: the README cases that no frozen group covers.

    python scripts/build_readme_protocol.py            # writes protocol/protocol-v4.json

The README table "Current numbers" (``cigre_lv``, synthetic profiles) cites
nine results. Protocol v2 (group A) covers the two deterministic x0.25 rows;
the other four have no run in v2 or v3, so a reader could not trace them to a
result row. This addendum states them as runs, exactly as the README
describes them, and changes nothing in v2 or v3:

``K_readme_deterministic``  x1.0 load (the snapshot as is): EN 50160 envelope
                            (the old published number) and PRODIST M8 BT (a
                            baseline-infeasible case, recorded as a status).
``L_readme_stochastic``     Stochastic p10, PRODIST M8 BT, x0.25, 40 scenarios,
                            seed 42 (v2 group C uses 60 scenarios).
``M_readme_qsts``           QSTS, 60 days at 5 min, synthetic profile with peak
                            load 1.0, EN 50160 envelope, zero-tolerance criterion.

Results go to ``data/protocol-v4``. Like v3, the file records the SHA-256 of
protocol v2 it was derived from.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

NETWORK = "cigre_lv"
SEED = 42
STOCHASTIC_SCENARIOS = 40
QSTS_STEPS_PER_DAY = 288                 # 5 min
QSTS_DAYS = 60


def _run(group: str, name: str, args: list[str], estimate: int, readme_case: str, note: str | None = None) -> dict:
    run = {"group": group, "name": name, "args": args, "estimate_min": estimate, "backend": "pandapower",
           "readme_case": readme_case}
    if note:
        run["note"] = note
    return run


def build(base: dict, base_sha256: str, new_id: str = "protocol-v4") -> dict:
    """The README-cases protocol derived from ``base`` (a parsed protocol-v2)."""
    det = ["--network", NETWORK, "--methods", "deterministic", "--load-scale", "1.0"]
    runs = [
        _run("K_readme_deterministic", f"K-{NETWORK}-en50160_envelope-x1.0",
             [*det, "--framework", "en50160_envelope"], 1, "deterministic, EN 50160 envelope, x1.0"),
        _run("K_readme_deterministic", f"K-{NETWORK}-prodist_m8_bt-x1.0",
             [*det, "--framework", "prodist_m8_bt"], 1, "deterministic, PRODIST M8 BT, x1.0",
             "expected to be baseline_infeasible (bus 35 below the lower limit with no PV)"),
        _run("L_readme_stochastic", f"L-{NETWORK}-prodist-n{STOCHASTIC_SCENARIOS}",
             ["--network", NETWORK, "--methods", "stochastic", "--framework", "prodist_m8_bt",
              "--load-scale", "0.25", "--mc-n-scenarios", str(STOCHASTIC_SCENARIOS), "--seed", str(SEED)],
             2, "stochastic p10, PRODIST M8 BT, x0.25, n = 40, seed 42"),
        _run("M_readme_qsts", f"M-{NETWORK}-en50160-60d-peak1.0",
             ["--network", NETWORK, "--methods", "qsts", "--framework", "en50160_envelope",
              "--qsts-total-steps", str(QSTS_STEPS_PER_DAY * QSTS_DAYS),
              "--qsts-steps-per-day", str(QSTS_STEPS_PER_DAY), "--qsts-peak-load", "1.0",
              "--seed", str(SEED)],
             35, "QSTS, 60 days at 5 min, EN 50160 envelope, profile peak 1.0, zero-tolerance criterion"),
    ]
    return {
        "id": new_id,
        "description": (f"Addendum to {base['id']}: the four README 'Current numbers' cases that no run of "
                        f"{base['id']} or protocol-v3 covers (x1.0 deterministic EN 50160 and PRODIST M8 BT, "
                        "stochastic p10 with 40 scenarios, 60-day synthetic QSTS). Nothing in the base "
                        "protocols is repeated or modified."),
        "output_dir": f"data/{new_id}",
        "base_protocol": {"id": base["id"], "sha256": base_sha256, "output_dir": base["output_dir"]},
        "fixed_parameters": {
            **base["fixed_parameters"],
            "network": NETWORK,
            "seed": SEED,
            "stochastic_scenarios": STOCHASTIC_SCENARIOS,
            "qsts_days": QSTS_DAYS,
            "qsts_steps_per_day": QSTS_STEPS_PER_DAY,
            "qsts_peak_load": 1.0,
        },
        "runs": runs,
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--base", default=str(ROOT / "protocol" / "protocol-v2.json"))
    p.add_argument("--id", default="protocol-v4")
    p.add_argument("--out", default=None, help="Default: protocol/<id>.json")
    args = p.parse_args(argv)
    raw = Path(args.base).read_bytes()
    protocol = build(json.loads(raw), hashlib.sha256(raw).hexdigest(), args.id)
    out = Path(args.out or ROOT / "protocol" / f"{args.id}.json")
    # LF bytes on every platform: the protocol file is hashed into each run marker.
    out.write_bytes((json.dumps(protocol, indent=1) + "\n").encode("utf-8"))
    groups: dict[str, int] = {}
    for r in protocol["runs"]:
        groups[r["group"]] = groups.get(r["group"], 0) + 1
    total = sum(r["estimate_min"] for r in protocol["runs"])
    print(f"wrote {out}: {len(protocol['runs'])} run(s) {groups}, about {total / 60:.1f} h")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
