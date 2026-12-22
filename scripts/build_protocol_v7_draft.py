"""Build the protocol v7 draft and its freeze checklist (docs/drafts/ only, never protocol/).

    python scripts/build_protocol_v7_draft.py                       # data-manifests/panel-v7.json -> docs/drafts/
    python scripts/build_protocol_v7_draft.py --allow-pending-selection   # draft while R-BR-10 is not yet run
    python scripts/build_protocol_v7_draft.py --run-tests --enwl-path data/enwl/<network>

Besides the two markdown documents it writes ``protocol-v7-draft.json`` (one explicit run per network and criterion, no
result value; schema in ``gridsense_sim.benchmark_runs``), which ``scripts/run_protocol_v7.py`` executes.

Order of work: (1) the SHA-256 of every protocol v6 file listed in the panel manifest is verified, and nothing else runs
if one differs; (2) the panel manifest is validated; (3) the Brazilian slots are resolved to identifiers; (4) each
European slot is decided by readiness only (loader, licence manifest, OpenDSS cross-check at 1e-3 pu); (5) the three
documents are written. The builder reads no hosting-capacity result and never writes under protocol/, provenance/ or
data-manifests/. The output is deterministic: the same inputs give the same bytes.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "simulator"))

from gridsense_sim import benchmark_panel as bp  # noqa: E402
from gridsense_sim import benchmark_runs as br  # noqa: E402
from gridsense_sim import characterization as ch  # noqa: E402
from gridsense_sim.bdgd import panel_selection as ps  # noqa: E402
from gridsense_sim.benchmark_draft import DELIMITATIONS, deviation_rows, render_checklist, render_draft  # noqa: E402
from gridsense_sim.benchmark_evaluator import EVALUATOR_VERSION, MAIN, MIN_SERIES_DAYS, S1  # noqa: E402
from gridsense_sim.descriptors import describe_network  # noqa: E402

DEFAULT_PANEL = ROOT / "data-manifests" / "panel-v7.json"
DEFAULT_OUT = ROOT / "docs" / "drafts"
DRAFT_NAME = "protocol-v7-draft.md"
CHECKLIST_NAME = "v7-freeze-checklist.md"
RUNS_NAME = "protocol-v7-draft.json"
EVALUATOR_FILES = (
    "simulator/gridsense_sim/benchmark_evaluator.py",
    "simulator/gridsense_sim/hosting_capacity/allocation.py",
    "simulator/gridsense_sim/hosting_capacity/baseline.py",
    "simulator/gridsense_sim/hosting_capacity/conditions.py",
    "simulator/gridsense_sim/hosting_capacity/duration.py",
    "simulator/gridsense_sim/hosting_capacity/qsts_duration.py",
    "simulator/gridsense_sim/hosting_capacity/scope.py",
    "simulator/gridsense_sim/hosting_capacity/search.py",
    "simulator/gridsense_sim/hosting_capacity/violations.py",
)
BDGD_SUFFIXES = (".gdb", ".gpkg", ".parquet", ".shp", ".dbf", ".fgb")


def evaluator_hash(root: Path) -> tuple[str, dict[str, str]]:
    """One hash over the evaluator and the modules it composes (file names and contents, sorted)."""
    parts = {f: bp.sha256_file(root / f) for f in EVALUATOR_FILES}
    h = hashlib.sha256("".join(f"{k}:{v}\n" for k, v in sorted(parts.items())).encode()).hexdigest()
    return h, parts


def git_index(root: Path) -> list[str] | None:
    for exe in ("git", "git.exe"):
        try:
            out = subprocess.run([exe, "ls-files", "-z"], cwd=root, capture_output=True, check=True, timeout=60)
            return [p for p in out.stdout.decode("utf-8", "replace").split("\0") if p]
        except (OSError, subprocess.SubprocessError):
            continue
    return None


def bdgd_in_index(files: list[str]) -> list[str]:
    return [f for f in files if f.startswith("data/") or ".gdb" in f.lower() or f.lower().endswith(BDGD_SUFFIXES)]


def descriptors_for(decisions: list[dict], factories: dict) -> tuple[list[tuple[str, dict]], list[str]]:
    done, missing = [], []
    for d in decisions:
        key = d["used_key"]
        if key not in factories:
            missing.append(key)
            continue
        try:
            net = factories[key]()
            un = float(net.bus.at[int(net.trafo["lv_bus"].iloc[0]), "vn_kv"]) * 1000.0
            origin = key if key.startswith("kerber_") else d["used_source_id"]
            meta = {"origin": origin, "nominal_voltage_v": un, "consumer_basis": "load_element",
                    "source_setpoint_pu": float(net.ext_grid["vm_pu"].iloc[0])}
            done.append((key, describe_network(net, meta)))
        except Exception:  # a network that cannot be described is listed as missing, not hidden
            missing.append(key)
    return done, missing


def parameter_rows(seed: str) -> list[tuple[str, str]]:
    return [
        ("R-BR-10 seed", f"`{seed}`"), ("R-BR-10 hash", ps.HASH_ALGORITHM),
        ("R-BR-10 quotas", "A-S 2, A-M 2, A-L 1, B-S 2, B-M 2, B-L 1 (size classes S up to 45 kVA, M up to 75 kVA, L above)"),
        ("R-BR-10 admission", f"at least {ps.MIN_CONSUMER_UNITS} consumer units, longest path at least "
                              f"{ps.MIN_LONGEST_PATH_M:g} m, voltage-code mismatch share at most "
                              f"{ps.MAX_VOLTAGE_CODE_MISMATCH_SHARE:g}"),
        ("main criterion", f"{MAIN.v_min_pu} to {MAIN.v_max_pu} pu"),
        ("S1", f"upper limit {S1.v_max_pu} pu"),
        ("S2", f"en50160_weekly, to_verify, series of at least {MIN_SERIES_DAYS} days"),
        ("critical load scale", f"{MAIN.load_scale}"), ("search tolerance (lambda)", f"{MAIN.tolerance}"),
        ("thermal limits", f"line {MAIN.max_line_loading_percent:g} %, transformer {MAIN.max_trafo_loading_percent:g} % "
                           "(engineering assumption)"),
        ("PV control", "unity power factor"), ("OpenDSS cross-check tolerance", f"{bp.CROSS_CHECK_TOLERANCE_PU:g} pu"),
    ]


def build_documents(panel_path: Path, root: Path, *, allow_pending: bool, data_root: Path | None,
                    enwl_path: Path | None, run_tests: bool, manifest_dir: Path | None = None) -> tuple[str, str, dict]:
    panel = bp.load_panel(panel_path)
    v6_hashes = bp.verify_v6_files(panel["protocol_v6_files"], root)      # (1) before anything else
    brazil = bp.resolve_brazil(panel, root, allow_pending=allow_pending)   # (3)
    factories = bp.available_networks(data_root, enwl_path)
    slots = panel["europe"]["slots"]
    decisions = [bp.decide_slot(s, factories, manifest_dir) for s in slots]  # (4)
    bp.assert_no_result_keys(decisions)
    used_checks = [(d["primary"] if d["used"] == "primary" else d["fallback"])["cross_check"] for d in decisions]
    descriptors, missing = descriptors_for(decisions, factories)
    sel_path = root / panel["selection_manifest"]["path"]
    sel = json.loads(sel_path.read_text(encoding="utf-8")) if sel_path.is_file() else None
    seed = sel["seed"] if sel else ps.DEFAULT_SEED
    ev_hash, ev_parts = evaluator_hash(root)
    panel_sha = bp.sha256_file(panel_path)
    rows = deviation_rows(panel["panel_id"], panel["decision_date"], seed)
    br_checks = {}
    if sel:
        cc = sel.get("cross_check") or {}
        for b in brazil:
            if b["origin"] == "selection":
                br_checks[b["slot"]] = "see selection manifest" if cc else "OWNER STEP"
    ctx = {
        "panel": panel, "panel_sha256": panel_sha, "evaluator_sha256": ev_hash, "v6_hashes": v6_hashes,
        "selection_line": (f"`{panel['selection_manifest']['path']}` sha256 `{panel['selection_manifest']['sha256']}`" if sel
                           else f"`{panel['selection_manifest']['path']}` NOT PRESENT: six Brazilian slots pending"),
        "brazil": brazil, "europe": decisions, "europe_slots": slots, "europe_checks": used_checks, "br_checks": br_checks,
        "descriptors": descriptors, "descriptors_missing": missing, "parameters": parameter_rows(seed),
        "deviation_rows": rows,
    }
    draft = render_draft(ctx)

    # ---- checklist --------------------------------------------------------------------------------------------
    files = git_index(root)
    items = []
    pending_sel = sel is None
    manifest_ok = not bp.validate_panel(panel)
    items.append({"status": "DONE" if manifest_ok and not pending_sel and panel["selection_manifest"]["sha256"] else "OPEN",
                  "text": "Panel manifest complete and hashed",
                  "evidence": [f"panel manifest sha256 `{panel_sha}`", f"20 slots listed: {len(brazil)} Brazilian, {len(slots)} European",
                               "R-BR-10 selection manifest " + ("present and hash recorded" if sel else
                                                                "NOT present: run scripts/select_br_panel.py on the BDGD "
                                                                "releases, then record its sha256 in the panel manifest")]})
    items.append({"status": "DONE", "text": "Evaluator version hash recorded",
                  "evidence": [f"version {EVALUATOR_VERSION}, combined sha256 `{ev_hash}`"]
                  + [f"`{f}` `{h[:12]}...`" for f, h in ev_parts.items()]})
    eu_fail = [d["slot"] for d, c in zip(decisions, used_checks) if c["status"] != "PASS"]
    eu_dv = [c["max_abs_dv_pu"] for c in used_checks if c["max_abs_dv_pu"] is not None]
    items.append({"status": "FAILED" if eu_fail else "OPEN",
                  "text": "All 20 networks pass the OpenDSS cross-check at 1e-3 pu, with the maximum voltage difference recorded",
                  "evidence": [f"European: {len(decisions) - len(eu_fail)} of {len(decisions)} pass; largest max |dV| "
                               f"{max(eu_dv):.2e} pu" if eu_dv else "European: no value recorded",
                               "failing or unchecked European slots: " + (", ".join(eu_fail) or "none"),
                               "Brazilian: 10 networks need the BDGD data (scripts/validate_bdgd_against_opendss.py); record "
                               "each maximum difference here"]})
    lic_bad = []
    for d in decisions:
        side = d["primary"] if d["used"] == "primary" else d["fallback"]
        if not side["licence_complete"]:
            lic_bad.append(f"{d['slot']} ({d['used_key']}): " + "; ".join(w for w in side["why_not"] if w.startswith("licence")))
    tracked = []
    if files is not None:
        for f in files:
            if f.startswith("data/") or f.startswith("data-manifests/eu/") and f.lower().endswith((".csv", ".xlsx", ".dss", ".zip")):
                tracked.append(f)
    items.append({"status": "OPEN" if lic_bad or files is None else ("FAILED" if tracked else "DONE"),
                  "text": "Licence manifests complete and no third-party network file committed",
                  "evidence": (["every network used has a complete licence manifest"] if not lic_bad else
                               ["licence manifest incomplete for the network used (complete it before the freeze):"] +
                               [f"{x}" for x in lic_bad]) +
                  ["tracked third-party or data files: " + (", ".join(tracked) if tracked else "none") if files is not None
                   else "git index not readable here: run `git ls-files data data-manifests/eu`"]})
    char_ok, char_note = True, []
    for path in ch.source_files():
        try:
            ch.validate_file(path)
        except ch.ProvenanceError as exc:
            char_ok = False
            char_note.append(str(exc))
    items.append({"status": "DONE" if char_ok and descriptors else "OPEN", "text": "Characterization table generated",
                  "evidence": [f"{len(descriptors)} European descriptor rows in the draft, {len(missing)} not available: "
                               + (", ".join(missing) or "none"), "provenance tables valid" if char_ok else "; ".join(char_note),
                               "Brazilian rows: `scripts/describe_networks.py --file ...` into data/ (BDGD-derived output stays under data/)"]})
    items.append({"status": "DONE", "text": "Deviation-log rows drafted for the panel, the selection rule, the EN 50160 sensitivity "
                                            "(to_verify) and the substitution rule",
                  "evidence": [f"section 9 of {DRAFT_NAME}: " + ", ".join(s for s, _ in rows),
                               "the owner assigns the DEV numbers and pastes the rows into docs/HYPOTHESES.md (not edited here)"]})
    items.append({"status": "DONE", "text": "Seeds and thresholds listed",
                  "evidence": [f"{k}: {v}" for k, v in ctx["parameters"]]})
    items.append({"status": "DONE", "text": "Protocol v6 hash check passed",
                  "evidence": [f"`{k}` `{v}`" for k, v in sorted(v6_hashes.items())]})
    if run_tests:
        r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-x", "tests/test_benchmark_evaluator.py",
                            "tests/test_benchmark_panel.py", "tests/test_benchmark_draft.py"],
                           cwd=root / "simulator", capture_output=True, text=True)
        tests = {"status": "DONE" if r.returncode == 0 else "FAILED", "evidence": [re.sub(r"(, \d+ warnings?)? in [\d.]+s.*$", "", r.stdout.strip().splitlines()[-1]) + " (simulator/tests/test_benchmark_*.py)"]}
    else:
        tests = {"status": "OPEN", "evidence": ["not run by the builder (use --run-tests): "
                                                "`python -m pytest simulator/tests -q`"]}
    items.append({"text": "Tests green", **tests})
    if files is None:
        items.append({"status": "OPEN", "text": "No BDGD file in the git index",
                      "evidence": ["git index not readable here: run `git ls-files | grep -i -E 'gdb|^data/'`"]})
    else:
        bad = bdgd_in_index(files)
        items.append({"status": "FAILED" if bad else "DONE", "text": "No BDGD file in the git index",
                      "evidence": ["offending paths: " + (", ".join(bad) if bad else "none")]})
    items.append({"status": "DONE" if all(d in draft for d in DELIMITATIONS) else "FAILED", "text": "Delimitations stated",
                  "evidence": ["one transformer per unit", "no reticulated or meshed networks",
                               "positive-sequence model optimistic for networks with 72 to 99 percent single and two-phase loads"]})
    header = {"panel manifest": f"`{panel['panel_id']}` `{panel_sha[:16]}...`", "decision date": panel["decision_date"],
              "evaluator": f"{EVALUATOR_VERSION} `{ev_hash[:16]}...`", "draft": f"`docs/drafts/{DRAFT_NAME}`"}
    checklist = render_checklist(items, header)
    runs_doc = br.assemble_draft(panel, panel_sha, seed, ev_hash, decisions, brazil)
    state = {"decisions": decisions, "items": items, "v6_hashes": v6_hashes, "runs_doc": runs_doc}
    return draft, checklist, state


def _shown(path: Path) -> str:
    """A path as shown to the owner: relative to the repository root when inside it, else only its last part."""
    try:
        return path.resolve().relative_to(ROOT).as_posix() or "."
    except ValueError:
        return f"<outside the repository>/{path.name}"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--panel", type=Path, default=DEFAULT_PANEL)
    ap.add_argument("--out-dir", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--allow-pending-selection", action="store_true",
                    help="draft with the six selection slots pending when data-manifests/br-panel-selection.json is absent")
    ap.add_argument("--data-root", type=Path, help="root of the European data copies (default data/eu)")
    ap.add_argument("--enwl-path", type=Path, help="local ENWL copy under data/")
    ap.add_argument("--run-tests", action="store_true")
    args = ap.parse_args(argv)
    out_dir = args.out_dir.resolve()
    for forbidden in ("protocol", "provenance"):
        if (ROOT / forbidden).resolve() in (out_dir, *out_dir.parents):
            print(f"refusing to write under {forbidden}/: the owner moves the draft there.", file=sys.stderr)
            return 2
    try:
        draft, checklist, state = build_documents(args.panel, ROOT, allow_pending=args.allow_pending_selection,
                                                  data_root=args.data_root, enwl_path=args.enwl_path, run_tests=args.run_tests)
    except bp.PanelError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / DRAFT_NAME).write_text(draft, encoding="utf-8", newline="\n")
    (out_dir / CHECKLIST_NAME).write_text(checklist, encoding="utf-8", newline="\n")
    br.write_draft(out_dir / RUNS_NAME, state["runs_doc"])      # validated, deterministic bytes, no result value
    for d in state["decisions"]:
        print(f"{d['slot']:16s} {d['used']:8s} {d['used_key']}")
    n_runs = len(state["runs_doc"]["runs"])
    print(f"wrote {DRAFT_NAME}, {CHECKLIST_NAME} and {RUNS_NAME} ({n_runs} runs) to {_shown(out_dir)}")
    return 1 if any(i["status"] == "FAILED" for i in state["items"]) else 0


if __name__ == "__main__":
    raise SystemExit(main())
