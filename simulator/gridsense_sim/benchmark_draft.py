"""Text of the protocol v7 draft and of the freeze checklist, built from the panel decisions.

Everything here is deterministic: no clock, no result file, no hosting-capacity value. The same inputs give the same bytes.
The functions only format; the decisions come from :mod:`gridsense_sim.benchmark_panel` and the checks from the builder.
"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from .benchmark_evaluator import EVALUATOR_VERSION, MAIN, MIN_SERIES_DAYS, S1, S2
from .benchmark_panel import CROSS_CHECK_TOLERANCE_PU

DRAFT_VERSION = 1
LIMIT_FAMILY_DATE = "2026-12-23"      # the day the limit-family metric was added, after the v6 results
DESCRIPTOR_COLUMNS = (
    ("n_consumers", "consumers"), ("transformer_kva", "kVA"), ("kva_per_consumer", "kVA/cons."),
    ("length_total_km", "length km"), ("longest_path_km", "longest km"), ("rx_ratio_path", "R/X path"),
    ("s_k_mva", "S_k MVA"), ("voltage_sensitivity_pu_per_kw", "dV pu/kW"), ("v_lv_noload_pu", "V no-load pu"),
)
DELIMITATIONS = (
    "One transformer per unit: every network of the panel is one distribution transformer with its low-voltage segments, "
    "service drops and consumer units.",
    "No reticulated or meshed network: the panel is radial (a network with a loop is reported, not hidden), and the "
    "results say nothing about reticulated or meshed low-voltage systems.",
    "The positive-sequence model is optimistic for networks with 72 to 99 percent single-phase and two-phase loads: "
    "phase unbalance is not represented, so the voltage rise it causes on the most loaded phase is not captured and the "
    "capacities are upper bounds for those networks.",
    "The descriptors are descriptive and not predictors: they locate each network, they are not used to explain or to "
    "forecast a result, and no hypothesis of this draft is confirmatory.",
    "Brazilian data enter as identifiers and hashes only: no BDGD file is committed and data/ is git-ignored.",
)
SUBSTITUTION_TEXT = (
    "A European slot uses its primary network when, at the decision date, (1) its loader exists, that is, the network can "
    "be built; (2) its licence manifest is complete (title, owner, url, retrieval date, version, licence name and url "
    "recorded, every listed file hashed, licence status not pending permission); and (3) its OpenDSS cross-check at 1e-3 pu "
    "has passed. Otherwise it uses its pre-declared fallback. The builder records which network was used and why. The "
    "decision reads no hosting-capacity result: the only numbers it reads are the pass or fail of the cross-check and its "
    "maximum voltage difference."
)


def _cell(v: Any, fmt: str = "{:.4g}") -> str:
    if v is None:
        return "n/a"
    if isinstance(v, float):
        return fmt.format(v)
    return str(v)


def _table(header: Sequence[str], rows: Sequence[Sequence[Any]]) -> str:
    out = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    out += ["| " + " | ".join(str(c).replace("|", "/") for c in r) + " |" for r in rows]
    return "\n".join(out)


def deviation_rows(panel_id: str, decision_date: str, seed: str) -> list[tuple[str, str]]:
    """Draft rows of the deviation log: (subject, row text). The owner assigns the DEV numbers."""
    tail = "No frozen protocol file changes: the draft lives in docs/drafts/ and v6 stays byte-identical."
    return [
        ("panel", f"| DEV-<n> | {decision_date} | The benchmark panel is ten Brazilian and ten European single-transformer "
                  f"low-voltage networks ({panel_id}): the four networks of protocol v6 plus six selected by R-BR-10, and ten "
                  "European slots, each with a primary network and a pre-declared fallback. | One panel for both origins, "
                  f"fixed before any result of the added networks exists. | {tail} |"),
        ("selection rule", f"| DEV-<n> | {decision_date} | Selection rule R-BR-10 (seed {seed}) for the six added Brazilian "
                           "networks: the full row is drafted in docs/drafts/deviation-row-br-selection.md and is not "
                           f"repeated here. | Result-blind selection by hash order within size and distributor cells. | {tail} |"),
        ("EN 50160 sensitivity", f"| DEV-<n> | {decision_date} | Sensitivity S2 applies the weekly EN 50160 rule (95 percent of "
                                 "10-minute values within +-10 percent, all within +10 and -15 percent), flagged to_verify: "
                                 "the text of the standard was not read, and it is computed only for networks with a series of "
                                 "at least 7 days. | A sensitivity, never a main criterion, until the text is checked. | "
                                 f"{tail} |"),
        ("substitution rule", f"| DEV-<n> | {decision_date} | A European slot uses its primary network when its loader exists, "
                              "its licence manifest is complete and its OpenDSS cross-check at 1e-3 pu has passed, otherwise "
                              "its pre-declared fallback; the builder records which one and why, and never reads a "
                              f"hosting-capacity result. | Readiness-only substitution cannot depend on outcomes. | {tail} |"),
        ("limit-family metric", f"| DEV-<n> | {LIMIT_FAMILY_DATE} | Secondary metric added to the benchmark evaluator: for every "
                                "network and criterion, the capacity with only the voltage limits and with only the thermal "
                                "limits enforced, next to the combined capacity, which stays the main result and unchanged. "
                                "It was added after the protocol v6 results were seen (every group R row was bound by "
                                "overload), so it is post hoc and exploratory for the four v6 feeders. No new hypothesis and "
                                f"no new threshold. | Shows the voltage headroom that an overload limit hides. | {tail} |"),
    ]


def render_draft(ctx: Mapping[str, Any]) -> str:
    """The protocol v7 draft. ``ctx`` is built by ``scripts/build_protocol_v7_draft.py``."""
    p = ctx["panel"]
    L: list[str] = []
    add = L.append
    add("# Protocol v7 draft (not frozen)")
    add("")
    add(f"Status: DRAFT {DRAFT_VERSION}, generated by `scripts/build_protocol_v7_draft.py`. This file is not in `protocol/`: "
        "the owner moves, commits and tags it. Nothing here is a result.")
    add("")
    add(_table(("Item", "Value"), [
        ("panel manifest", f"`data-manifests/panel-v7.json`, sha256 `{ctx['panel_sha256']}`"),
        ("decision date (readiness)", p["decision_date"]),
        ("evaluator", f"`benchmark_evaluator.evaluate_network`, version {EVALUATOR_VERSION}, sha256 `{ctx['evaluator_sha256']}`"),
        ("protocol v6 files verified byte-identical before building",
         "; ".join(f"`{k}` `{v[:12]}...`" for k, v in sorted(ctx["v6_hashes"].items()))),
        ("selection manifest (R-BR-10)", ctx["selection_line"]),
    ]))
    add("")
    add("## 1. Scope and delimitations")
    add("")
    add("Benchmark of 10 Brazilian and 10 European single-transformer low-voltage networks, evaluated by the same code.")
    add("")
    add("\n".join(f"- {d}" for d in DELIMITATIONS))
    add("")
    add("## 2. Panel")
    add("")
    add("### 2.1 Brazil (identifiers only)")
    add("")
    add(_table(("Slot", "Origin", "Transformer id", "Distributor or label", "LV kV", "State"),
               [(b["slot"], b["origin"], _cell(b["id"]), _cell(b["label"]), _cell(b["lv_kv"]), b["state"]) for b in ctx["brazil"]]))
    add("")
    add("### 2.2 Europe (primary, fallback and the one used)")
    add("")
    rows = []
    for d, s in zip(ctx["europe"], ctx["europe_slots"]):
        rows.append((d["slot"], f"`{s['primary']['key']}`", f"`{s['fallback']['key']}`",
                     f"`{d['used_key']}` ({d['used']})" + ("" if d["slot_filled"] else " NOT READY"), d["reason"]))
    add(_table(("Slot", "Primary", "Fallback", "Used", "Why"), rows))
    add("")
    add("## 3. Substitution rule")
    add("")
    add(SUBSTITUTION_TEXT)
    add("")
    add("## 4. Evaluator and criteria")
    add("")
    add("One function, `evaluate_network(net, config)`, receives only a pandapower network and a criterion configuration, for "
        "both origins. A test fails if any code path of the evaluator branches on origin. Every result carries, as header "
        "items, the control mode (unity power factor) and the source voltage setpoint (the external grid `vm_pu`).")
    add("")
    add(_table(("Criterion", "Role", "Definition", "Status"), [
        (MAIN.name, "main", f"voltage band {MAIN.v_min_pu} to {MAIN.v_max_pu} pu on the declared per-unit base "
                            "(nominal voltage of the transformer low-voltage busbar)", "confirmed"),
        (S1.name, "sensitivity S1", f"hard upper limit {S1.v_max_pu} pu, lower edge {S1.v_min_pu} pu unchanged", "confirmed"),
        (S2.name, "sensitivity S2", "EN 50160 weekly rule: 95 percent of 10-minute values within +-10 percent and all values "
                                    "within +10 percent and -15 percent; computed only for networks with a series of at "
                                    f"least {MIN_SERIES_DAYS} days", "to_verify"),
    ]))
    add("")
    add("Secondary exploratory metric, for every network and criterion: the capacity with only the voltage limits enforced "
        "and with only the thermal limits enforced (`limit_families`), each with its binding constraint and its own "
        "`baseline_infeasible` status. The combined capacity stays the main result. In weekly (duration) runs the baseline is "
        "relieved as in the combined run, so a family is `baseline_infeasible` only when the baseline has no solution. It was "
        "added after the protocol v6 results were seen, so it is post hoc and exploratory for the four v6 feeders; it has no "
        "hypothesis and no threshold.")
    add("")
    add("The thermal limits (100 percent of line and transformer rating) are the engineering assumption already used in v6; "
        "the series resolution is declared per network and the existing flag `resolution_matches_criterion` is reported "
        "next to every S2 value (a 15-minute series does not match the 10-minute reading of the criterion).")
    add("")
    add(_table(("Slot", "Network used", "Series declared", "S2 computed", "Resolution matches"),
               [(d["slot"], f"`{d['used_key']}`", _series_text(d["series"]), _s2_text(d["series"]), _match_text(d["series"]))
                for d in ctx["europe"]]))
    add("")
    add("Brazilian slots: series declared by the owner with the BDGD run; S2 follows the same rule.")
    add("")
    add("## 5. OpenDSS cross-check at 1e-3 pu")
    add("")
    add(f"Every network of both origins is cross-checked at {CROSS_CHECK_TOLERANCE_PU:g} pu (maximum absolute voltage difference "
        "between pandapower and OpenDSS, all buses, nominal state). European networks below were checked by the builder; "
        "Brazilian networks need the BDGD data and are checked by the owner.")
    add("")
    add(_table(("Slot", "Network", "Status", "Max abs dV pu"),
               [(d["slot"], f"`{d['used_key']}`", c["status"], _cell(c["max_abs_dv_pu"], "{:.2e}"))
                for d, c in zip(ctx["europe"], ctx["europe_checks"])]
               + [(b["slot"], _cell(b["id"]), ctx["br_checks"].get(b["slot"], "OWNER STEP"), "n/a") for b in ctx["brazil"]]))
    add("")
    add("## 6. Descriptor table (context)")
    add("")
    add("The descriptors come from `gridsense_sim.descriptors` and are attached for context only. They are descriptive and not "
        "predictors. Provenance tables: `docs/characterization/`.")
    add("")
    add(_table(("Network",) + tuple(c[1] for c in DESCRIPTOR_COLUMNS),
               [(f"`{k}`",) + tuple(_cell(d.get(c[0])) for c in DESCRIPTOR_COLUMNS) for k, d in ctx["descriptors"]]
               + [(f"`{k}`", *["n/a"] * len(DESCRIPTOR_COLUMNS)) for k in ctx["descriptors_missing"]]))
    add("")
    add("## 7. Hypotheses")
    add("")
    add("No confirmatory hypothesis. The benchmark reports the capacity of each network under the main criterion and the two "
        "sensitivities, side by side for the two origins, and states no expected difference between them. The voltage-only and thermal-only capacities are descriptive.")
    add("")
    add("## 8. Seeds and thresholds")
    add("")
    add(_table(("Item", "Value"), ctx["parameters"]))
    add("")
    add("## 9. Deviation-log rows (draft, DEV numbers assigned by the owner)")
    add("")
    for subject, row in ctx["deviation_rows"]:
        add(f"{subject}:")
        add("")
        add(row)
        add("")
    add("## 10. What this draft does not do")
    add("")
    add("It runs no hosting-capacity study, reads no result file and touches no protocol file. Freezing is the owner's step, "
        "after the checklist in `docs/drafts/v7-freeze-checklist.md` is closed.")
    return "\n".join(L) + "\n"


def _series_text(s: Mapping | None) -> str:
    return "none" if not s else f"{s['days']:g} days at {s['resolution_minutes']:g} min"


def _s2_text(s: Mapping | None) -> str:
    return "no (no series)" if not s else ("yes" if s["days"] >= MIN_SERIES_DAYS else f"no (under {MIN_SERIES_DAYS} days)")


def _match_text(s: Mapping | None) -> str:
    return "n/a" if not s else ("true" if abs(s["resolution_minutes"] - 10.0) < 1e-9 else "false (counts are per step)")


def render_checklist(items: Sequence[Mapping[str, Any]], header: Mapping[str, str]) -> str:
    """The freeze checklist. Each item: ``status`` (DONE, OPEN or FAILED), ``text``, ``evidence``."""
    mark = {"DONE": "[x]", "OPEN": "[ ]", "FAILED": "[!]"}
    L = ["# Protocol v7 freeze checklist (draft)", "",
         "Generated by `scripts/build_protocol_v7_draft.py` together with `docs/drafts/protocol-v7-draft.md`. "
         "`[x]` was verified by the builder, `[ ]` is an owner step or could not be verified here, `[!]` failed. "
         "The owner moves, commits and tags; this file is never in `protocol/`.", "",
         _table(("Item", "Value"), list(header.items())), ""]
    for i, it in enumerate(items, 1):
        L.append(f"{i}. {mark[it['status']]} **{it['text']}**")
        for e in it["evidence"]:
            L.append(f"   - {e}")
    n = {k: sum(1 for it in items if it["status"] == k) for k in mark}
    L += ["", f"Summary: {n['DONE']} done, {n['OPEN']} open, {n['FAILED']} failed."]
    return "\n".join(L) + "\n"
