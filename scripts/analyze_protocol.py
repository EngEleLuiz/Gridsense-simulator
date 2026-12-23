"""Turn protocol results into the tables and figures of the results chapter.

    python scripts/analyze_protocol.py data/protocol-v2 --out reports/protocol-v2
    python scripts/analyze_protocol.py data/protocol-v2 --sensitivity data/protocol-v3 --figures

One command regenerates everything, so no number or figure is typed by hand:

``results.csv``    every (run, method) row, flat, with its commit and flags
``tables.md``      inventory, panel, method comparison, weekly distributions,
                   hypothesis checks and (with ``--sensitivity``) the
                   sensitivity effects, each with its resolution
``analysis.json``  the same content, machine-readable, with the SHA-256 of
                   every result file read
``fig_*.pdf/png``  with ``--figures`` (needs matplotlib: ``pip install -e
                   "simulator[plots]"``); every figure carries the protocol
                   id and the commits of the rows it shows
``convergence.csv`` the p10 and the width of its bootstrap interval versus the
                   number of scenarios (checklist A6), when a run has at least
                   8 scenario or weekly capacities

Statistical reporting (checklist A6)
------------------------------------
Every reported capacity gets a row with n, what n counts, the run seed, the
interval method, the number of resamples and the bootstrap seed. ``--check-n``
turns the sample-size floors into an exit code: n < 100 flags a group,
n < 500 flags a headline group (a group cited in the README table "Current
numbers"), and n < 30 additionally needs the caveat string that the report
writes next to the value. The per-scenario capacities of a stochastic run are
not in the stored payload (only its order-statistic CI), so the bootstrap
interval of a stochastic row appears only when the payload carries
``scenario_lambdas``; the report says so instead of inventing an interval.

Brazilian hypotheses (protocol v6)
----------------------------------
With a protocol that names the groups Q to X (``Q_br_voltage_base`` ... ``X_br_power_factor``), the
report adds the H-BR section: per hypothesis a decision (``supported``, ``not supported``, ``no result``
when a needed run is missing, ``indeterminate`` where the frozen text leaves the case open, ``untested``
for H-BR6) with the numbers behind it, in ``tables.md``, in ``analysis.json`` under
``hypotheses_br`` and as one line per hypothesis on stdout. H-BR2 (DEV-24) is g = (lambda[DRP/DRC] -
lambda[tau = 0]) / lambda[tau = 0] per feeder, from the group R runs ``R-{feeder}-drp-drc`` and
``R-{feeder}-tau0``; the series are typical curves, not measurements. The transformer rating that H-BR3
needs is read from ``params.transformer_rating_kva`` of the S-group rows.

Reading the output
------------------
* A capacity is the lower end of a bracket of width ``tolerance``; differences
  at or below it are printed as ties (``~``).
* Rows that should not be cited are listed first with the reason: failed or
  censored searches, results produced on a dirty tree, criteria still marked
  ``to_verify``, a series resolution that differs from the criterion's reading.
* The hypothesis section is a *check against thresholds written before the
  runs* (``docs/HYPOTHESES.md``); it does not choose them.

Missing runs are reported as missing and never fail the script: a protocol
may be run in parts.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "simulator"))

from gridsense_sim.analysis import (  # noqa: E402
    BOOTSTRAP_METHOD,
    ResultRecord,
    block_bootstrap_quantile,
    bootstrap_quantile_ci,
    competition_ranks,
    convergence_curve,
    kendall_tau_b,
    load_results,
    paired_summary,
    relative_effect,
    weekly_summary,
)

Records = dict[tuple[str, str], ResultRecord]
PRIMARY, TAU0, CONTRAST = "prodist_m8_drp_drc", "prodist_m8_zero_tolerance", "en50160_weekly"
PANEL_PRIMARY, PANEL_CONTRAST = "prodist_m8_bt", "en50160_envelope"
MIN_WEEKS_FOR_BOOTSTRAP = 8
FLOOR_CAVEAT, FLOOR_ANY, FLOOR_HEADLINE = 30, 100, 500    # n below which a caveat / a flag is required
BLOCK_METHOD = "percentile bootstrap, circular block resampling of weeks (block 4)"
WEEKLY_CONVERGENCE_METHOD = ("percentile bootstrap, iid resampling of weeks "
                             "(width understated: weeks are autocorrelated)")
ORDER_STAT_METHOD = "distribution-free order-statistic interval (stored in the result)"


# --------------------------------------------------------------------------- helpers
def fmt(x: float | None, digits: int = 3) -> str:
    return "-" if x is None else f"{x:.{digits}f}"


def pct(x: float | None) -> str:
    return "-" if x is None else f"{100 * x:+.1f} %"


def lam(rec: ResultRecord | None) -> float | None:
    """The capacity of a record, or None when it has none (failed or censored search)."""
    if rec is None or rec.status != "ok" or not rec.bounded or rec.lambda_max is None:
        return None
    return float(rec.lambda_max)


def binding_family(binding: str | None) -> str:
    """Collapse a binding constraint to voltage / thermal for cross-run comparison."""
    if not binding:
        return "-"
    b = binding.lower()
    if "trafo" in b or "line" in b or "overload" in b or "thermal" in b or "loading" in b:
        return "thermal"
    if "volt" in b:
        return "voltage"
    return b.split("@")[0]


def groups_of(protocol: dict | None) -> dict[str, str]:
    return {r["name"]: r["group"] for r in (protocol or {}).get("runs", [])}


def in_group(records: Records, groups: dict[str, str], prefix: str) -> list[ResultRecord]:
    return [rec for (run, _), rec in sorted(records.items()) if groups.get(run, "").startswith(prefix)]


def not_citable_reason(rec: ResultRecord) -> str | None:
    if rec.status != "ok":
        return f"status {rec.status}"
    if not rec.bounded or rec.lambda_max is None:
        return "censored (no violation up to the search cap)"
    if rec.resolved is False:
        return "bracket not closed within the tolerance"
    if rec.git_dirty is None:
        return "no git provenance"
    if rec.git_dirty:
        return "produced on a dirty git tree"
    return None


def caveats(rec: ResultRecord) -> list[str]:
    out = []
    if rec.criterion_to_verify:
        out.append("criterion to_verify")
    if rec.resolution_matches_criterion is False:
        out.append("resolution differs from the criterion's reading")
    return out


def effect_cell(a: float | None, b: float | None, tolerance: float) -> tuple[str, dict | None]:
    if a is None or b is None:
        return "-", None
    e = relative_effect(a, b, tolerance)
    return (pct(e.relative) if e.distinguishable else f"~ ({pct(e.relative)})"), e.to_dict()


# --------------------------------------------------------------------------- sections
def inventory(records: Records) -> dict:
    rows = list(records.values())
    blocked = [{"run": r.run, "method": r.method, "reason": not_citable_reason(r)}
               for r in rows if not_citable_reason(r)]
    flagged = [{"run": r.run, "method": r.method, "caveats": caveats(r)} for r in rows if caveats(r)]
    out = {
        "n_rows": len(rows),
        "protocols": sorted({r.protocol for r in rows}),
        "commits": sorted({r.git_commit for r in rows if r.git_commit}),
        "n_citable": sum(not_citable_reason(r) is None for r in rows),
        "not_citable": blocked,
        "with_caveats": flagged,
    }
    # A '<name>@<pair>' criterion is not the named criterion (its band was replaced by a nominal pair), so the
    # tables that match on the exact name do not take it in. List it instead of leaving it out unseen.
    replaced = [{"run": r.run, "method": r.method, "criterion": r.criterion}
                for r in rows if r.criterion and "@" in r.criterion]
    if replaced:
        out["replaced_band"] = replaced
    return out


def panel_table(records: Records, groups: dict[str, str], tolerance: float) -> list[dict]:
    by_net: dict[str, dict[str, ResultRecord]] = {}
    for rec in in_group(records, groups, "A_"):
        if rec.method == "deterministic" and rec.criterion:
            by_net.setdefault(rec.network, {})[rec.criterion] = rec
    out = []
    for net, d in sorted(by_net.items()):
        p, c = d.get(PANEL_PRIMARY), d.get(PANEL_CONTRAST)
        cell, eff = effect_cell(lam(c), lam(p), tolerance)
        out.append({
            "network": net,
            "lambda_primary": lam(p), "status_primary": p.status if p else "missing",
            "binding_primary": p.binding if p else None,
            "lambda_contrast": lam(c), "status_contrast": c.status if c else "missing",
            "binding_contrast": c.binding if c else None,
            "contrast_vs_primary": cell, "effect": eff,
            "binding_changes": (binding_family(p.binding) != binding_family(c.binding))
            if p and c and lam(p) is not None and lam(c) is not None else None,
        })
    return out


def method_table(records: Records, groups: dict[str, str], tolerance: float) -> list[dict]:
    by_net: dict[str, dict[str, ResultRecord]] = {}
    for rec in in_group(records, groups, "D_"):
        key = rec.method if rec.method != "qsts" else f"qsts:{rec.criterion}"
        by_net.setdefault(rec.network, {})[key] = rec
    out = []
    for net, d in sorted(by_net.items()):
        det, sto = d.get("deterministic"), d.get("stochastic")
        tau0, drp, en = d.get(f"qsts:{TAU0}"), d.get(f"qsts:{PRIMARY}"), d.get(f"qsts:{CONTRAST}")
        gain_cell, gain = effect_cell(lam(drp), lam(tau0), tolerance)
        sto_cell, sto_eff = effect_cell(lam(sto), lam(det), tolerance)
        proxy_cell, proxy = effect_cell(lam(det), lam(tau0), tolerance)
        out.append({
            "network": net,
            "deterministic": lam(det), "stochastic": lam(sto),
            "stochastic_ci": [sto.ci_low, sto.ci_high] if sto else None,
            "qsts_tau0": lam(tau0), "qsts_drp_drc": lam(drp), "qsts_en50160": lam(en),
            "binding_drp_drc": drp.binding if drp else None,
            "duration_gain": gain_cell, "duration_gain_effect": gain,
            "stochastic_vs_deterministic": sto_cell, "stochastic_effect": sto_eff,
            "deterministic_vs_tau0": proxy_cell, "proxy_effect": proxy,
            "caveats": sorted({c for r in (tau0, drp, en) if r for c in caveats(r)}),
        })
    return out


def weekly_table(records: Records, seed: int) -> list[dict]:
    out = []
    for (run, method), rec in sorted(records.items()):
        if method != "qsts" or not rec.weekly_lambdas:
            continue
        s = weekly_summary(rec.weekly_lambdas, rec.weekly_censored)
        row = {"run": run, "network": rec.network, "criterion": rec.criterion, **s.to_dict(), "p10_ci": None}
        if s.n_weeks >= MIN_WEEKS_FOR_BOOTSTRAP:
            row["p10_ci"] = block_bootstrap_quantile(rec.weekly_lambdas, 0.10, seed=seed)
        out.append(row)
    return out


def _pairs(table: list[dict], a: str, b: str) -> tuple[dict[str, float], dict[str, float]]:
    xa = {r["network"]: r[a] for r in table if r.get(a) is not None and r.get(b) is not None}
    xb = {r["network"]: r[b] for r in table if r.get(a) is not None and r.get(b) is not None}
    return xa, xb


def hypotheses(panel: list[dict], methods: list[dict], records: Records, groups: dict[str, str],
               tolerance: float) -> list[dict]:
    """Evaluate H1-H5 of docs/HYPOTHESES.md on whatever has been run."""
    out = []

    def paired(hid: str, statement: str, a: str, b: str, table: list[dict], expect: str) -> None:
        xa, xb = _pairs(table, a, b)
        if not xa:
            out.append({"id": hid, "statement": statement, "status": "not run", "n": 0})
            return
        s = paired_summary(xa, xb, tolerance)
        holds = (s.n_positive if expect == "positive" else s.n_negative)
        out.append({"id": hid, "statement": statement, "status": "evaluated", "n": s.n,
                    "n_supporting": holds, "n_against": s.n_negative if expect == "positive" else s.n_positive,
                    "n_ties": s.n_ties, "median_relative": s.median_relative,
                    "range_relative": [s.min_relative, s.max_relative],
                    "wilcoxon_p": s.wilcoxon_p, "smallest_attainable_p": s.smallest_attainable_p,
                    "per_network": s.relative})

    paired("H1", "The duration allowance raises the QSTS capacity above the zero-tolerance capacity by "
                 "more than the search resolution", "qsts_drp_drc", "qsts_tau0", methods, "positive")
    # H2: the literature operating point (panel, load x0.25) vs the series-derived point (group D)
    lit = {r["network"]: r["lambda_primary"] for r in panel if r["lambda_primary"] is not None}
    ser = {r["network"]: r["deterministic"] for r in methods if r["deterministic"] is not None}
    common = sorted(set(lit) & set(ser))
    if common:
        s = paired_summary({k: lit[k] for k in common}, {k: ser[k] for k in common}, tolerance)
        out.append({"id": "H2", "statement": "The literature operating point and the series-derived point give "
                                             "different deterministic capacities",
                    "status": "evaluated", "n": s.n, "n_supporting": s.n_positive + s.n_negative,
                    "n_against": 0, "n_ties": s.n_ties, "median_relative": s.median_relative,
                    "range_relative": [s.min_relative, s.max_relative], "wilcoxon_p": s.wilcoxon_p,
                    "smallest_attainable_p": s.smallest_attainable_p, "per_network": s.relative})
    else:
        out.append({"id": "H2", "statement": "The literature operating point and the series-derived point give "
                                             "different deterministic capacities", "status": "not run", "n": 0})
    paired("H3", "Uncoordinated adoption (stochastic p10) hosts less than load-proportional allocation "
                 "(deterministic) at the same operating point", "stochastic", "deterministic", methods, "negative")
    # H4: hourly blocks vs the native series, same network and criterion
    native = {r.network: lam(r) for r in in_group(records, groups, "D_")
              if r.method == "qsts" and r.criterion == PRIMARY and lam(r) is not None}
    hourly = {r.network: lam(r) for r in in_group(records, groups, "E_")
              if r.method == "qsts" and r.block_average_min == 60 and lam(r) is not None}
    common = sorted(set(native) & set(hourly))
    if common:
        s = paired_summary({k: hourly[k] for k in common}, {k: native[k] for k in common}, tolerance)
        out.append({"id": "H4", "statement": "Hourly data overstate the capacity under a duration criterion",
                    "status": "evaluated", "n": s.n, "n_supporting": s.n_positive, "n_against": s.n_negative,
                    "n_ties": s.n_ties, "median_relative": s.median_relative,
                    "range_relative": [s.min_relative, s.max_relative], "wilcoxon_p": s.wilcoxon_p,
                    "smallest_attainable_p": s.smallest_attainable_p, "per_network": s.relative})
    else:
        out.append({"id": "H4", "statement": "Hourly data overstate the capacity under a duration criterion",
                    "status": "not run", "n": 0})
    known = [r for r in panel if r["binding_changes"] is not None]
    out.append({"id": "H5", "statement": "The binding constraint changes between PRODIST and EN 50160",
                "status": "evaluated" if known else "not run", "n": len(known),
                "n_supporting": sum(r["binding_changes"] for r in known),
                "n_against": sum(not r["binding_changes"] for r in known), "n_ties": 0,
                "per_network": {r["network"]: bool(r["binding_changes"]) for r in known}})
    return out


def sensitivity_table(protocol: dict, sens: Records, base: Records, tolerance: float) -> list[dict]:
    out = []
    for run in protocol.get("runs", []):
        ref = run.get("baseline")
        if not ref:
            continue
        method = ref["method"]
        rec = sens.get((run["name"], method))
        pool = sens if ref["protocol"] == protocol["id"] else base
        base_rec = pool.get((ref["run"], method))
        cell, eff = effect_cell(lam(rec), lam(base_rec), tolerance)
        out.append({
            "group": run["group"], "run": run["name"], "network": rec.network if rec else None,
            "method": method, "factor": run["factor"]["name"], "value": run["factor"]["value"],
            "base_value": run["factor"]["base_value"], "baseline_run": ref["run"],
            "lambda": lam(rec), "status": rec.status if rec else "missing",
            "lambda_baseline": lam(base_rec), "status_baseline": base_rec.status if base_rec else "missing",
            "binding": rec.binding if rec else None, "binding_baseline": base_rec.binding if base_rec else None,
            "effect_cell": cell, "effect": eff,
            "lower_side_compliant": (rec.extra["verification"].get("lower_side_compliant") if rec else None),
        })
    return out



# --------------------------------------------------------------------------- statistical reporting (A6)
def headline_runs(readme_text: str) -> set[tuple[str, str]]:
    """``(protocol id, run)`` pairs cited in the README table "Current numbers".

    The scan stops at the "Provisional rows" paragraph (not headline) and reads the trace tags
    of the table, so the set follows the README instead of a list kept by hand.
    """
    start = readme_text.find("**Current numbers**")
    if start < 0:
        return set()
    end = readme_text.find("**Provisional rows", start)
    block = readme_text[start:end if end > start else len(readme_text)]
    return set(re.findall(r"\{\{trace protocol=(\S+) run=(\S+) method=", block))


def small_n_caveat(n: int, unit: str) -> str:
    """The sentence that must accompany any value resting on fewer than 30 units."""
    return (f"CAVEAT n = {n} {unit} (< {FLOOR_CAVEAT}): too few for a conclusion about a distribution; "
            "read the value as one case, with the interval as indicative only.")


def floor_flags(n: int | None, headline: bool) -> list[str]:
    """Floor flags of a sample size: ``SMALL_N`` (< 30), ``BELOW_100`` and ``HEADLINE_BELOW_500``."""
    if n is None:
        return ["N_UNKNOWN"]
    out = []
    if n < FLOOR_CAVEAT:
        out.append("SMALL_N")
    if n < FLOOR_ANY:
        out.append("BELOW_100")
    if headline and n < FLOOR_HEADLINE:
        out.append("HEADLINE_BELOW_500")
    return out


def _interval(d: dict | None, method: str, seed: int) -> dict | None:
    """Interval of a bootstrap result; ``seed`` is the analysis seed when the result does not carry one."""
    if not d:
        return None
    return {"method": method, "low": d["low"], "high": d["high"], "confidence": d["confidence"],
            "n_boot": d.get("n_boot"), "seed": d.get("seed", seed)}


def statistical_units(records: Records, groups: dict[str, str], weekly: list[dict], seed: int, n_boot: int,
                      headline: set[tuple[str, str]], tolerance: float) -> list[dict]:
    """One row per reported capacity: n, run seed, interval method, resamples, bootstrap seed, interval."""
    weekly_by_run = {w["run"]: w for w in weekly}
    out = []
    for (run, method), rec in sorted(records.items()):
        base = {"group": groups.get(run, "(ungrouped)"), "run": run, "network": rec.network, "method": method,
                "headline": (rec.protocol, run) in headline, "status": rec.status,
                "run_seed": rec.extra.get("seed")}
        if rec.status != "ok":
            continue
        rows: list[dict] = []
        if method == "stochastic":
            q = rec.alpha or 0.10
            samples = rec.extra.get("scenario_lambdas")
            boot = reason = None
            if samples and len(samples) >= MIN_WEEKS_FOR_BOOTSTRAP:
                boot = bootstrap_quantile_ci(samples, q, n_boot=n_boot, seed=seed)
            elif samples:
                reason = f"fewer than {MIN_WEEKS_FOR_BOOTSTRAP} scenario capacities"
            else:
                reason = "per-scenario capacities are not stored in the result payload"
            stored = ({"method": ORDER_STAT_METHOD, "low": rec.ci_low, "high": rec.ci_high,
                       "confidence": 0.95, "n_boot": None, "seed": None}
                      if rec.ci_low is not None and rec.ci_high is not None else None)
            rows.append({**base, "statistic": f"p{100 * q:g} of scenario capacities", "kind": "scenarios",
                         "n": rec.n_scenarios, "n_unit": "scenarios", "value": lam(rec),
                         "bootstrap": _interval(boot, BOOTSTRAP_METHOD, seed),
                         "bootstrap_unavailable": reason, "stored_interval": stored, "interval_note": None})
        elif method == "qsts" and rec.weekly_lambdas:
            n_windows = len(rec.weekly_lambdas) + rec.weekly_censored
            w = weekly_by_run.get(run) or {}
            ci = w.get("p10_ci")
            rows.append({**base, "statistic": "p10 of weekly capacities", "kind": "windows", "n": n_windows,
                         "n_unit": "weeks", "value": w.get("p10"),
                         "bootstrap": _interval(ci, BLOCK_METHOD, seed) if ci else None,
                         "bootstrap_unavailable": None if ci else
                         f"fewer than {MIN_WEEKS_FOR_BOOTSTRAP} weeks with an exceedance",
                         "stored_interval": None, "interval_note": None})
            rows.append({**base, "statistic": "annual capacity (minimum over weeks)", "kind": "windows",
                         "n": n_windows, "n_unit": "weeks", "value": lam(rec), "bootstrap": None,
                         "bootstrap_unavailable": "a bootstrap is not valid for an extreme order statistic; "
                                                  "read `gap` in the weekly table",
                         "stored_interval": None, "interval_note": None})
        elif method == "qsts":
            rows.append({**base, "statistic": "annual capacity (one profile series)", "kind": "series", "n": 1,
                         "n_unit": "profile series", "value": lam(rec), "bootstrap": None,
                         "bootstrap_unavailable": "one profile realization: no weekly capacities to resample",
                         "stored_interval": None, "interval_note": None})
        else:
            note = f"none: exact for this network, resolution {tolerance:g} (bisection bracket)"
            rows.append({**base, "statistic": "capacity", "kind": "deterministic", "n": 1, "n_unit": "solve",
                         "value": lam(rec), "bootstrap": None, "bootstrap_unavailable": None,
                         "stored_interval": None, "interval_note": note})
        for r in rows:
            if r["kind"] == "deterministic":
                r["flags"], r["caveat"] = [], None
            else:
                r["flags"] = floor_flags(r["n"], r["headline"])
                r["caveat"] = small_n_caveat(r["n"], r["n_unit"]) if "SMALL_N" in r["flags"] else None
            out.append(r)
    return out


def group_floors(units: list[dict], headline_groups: set[str] | None = None) -> list[dict]:
    """Per protocol group: the smallest n among its sampled rows, the floor flags and the caveat."""
    by_group: dict[str, list[dict]] = {}
    for u in units:
        by_group.setdefault(u["group"], []).append(u)
    out = []
    for group, rows in sorted(by_group.items()):
        sampled = [u for u in rows if u["kind"] != "deterministic"]
        headline = group in (headline_groups or set()) or any(u["headline"] for u in rows)
        if not sampled:
            out.append({"group": group, "kind": "deterministic", "n": 1, "n_unit": "solve", "headline": headline,
                        "runs": sorted({u["run"] for u in rows}), "flags": [], "caveat": None,
                        "note": "exempt: deterministic, one solve per row (no sampling); a claim across networks "
                                "is judged by the hypothesis checks"})
            continue
        known = [u["n"] for u in sampled if u["n"] is not None]
        n = min(known) if known else None
        unit = next((u["n_unit"] for u in sampled if u["n"] == n), sampled[0]["n_unit"])
        flags = floor_flags(n, headline)
        out.append({"group": group, "kind": "sampled", "n": n, "n_unit": unit, "headline": headline,
                    "runs": sorted({u["run"] for u in sampled}), "flags": flags,
                    "caveat": small_n_caveat(n, unit) if "SMALL_N" in flags else None, "note": None})
    return out


def hypothesis_caveats(hypotheses_: list[dict]) -> list[dict]:
    """The n < 30 caveat of every evaluated hypothesis check (n is a number of networks)."""
    out = []
    for h in hypotheses_:
        if h["status"] != "evaluated":
            continue
        caveat = None
        if h["n"] < FLOOR_CAVEAT:
            caveat = small_n_caveat(h["n"], "networks")
            if h.get("smallest_attainable_p") is not None:
                caveat += f" Smallest attainable Wilcoxon p: {h['smallest_attainable_p']:.3f}."
        out.append({"id": h["id"], "n": h["n"], "n_unit": "networks", "caveat": caveat})
    return out


def check_n_failures(groups_: list[dict], hyp: list[dict]) -> list[str]:
    """The FAIL lines of ``--check-n``: floors not met, and n < 30 without its caveat string."""
    fails = []
    for g in groups_:
        if g["n"] is None and g["kind"] != "deterministic":
            fails.append(f"FAIL {g['group']}: the number of scenarios is not recorded in the result")
            continue
        tags = []
        if "BELOW_100" in g["flags"]:
            tags.append(f"n = {g['n']} {g['n_unit']} < {FLOOR_ANY}")
        if "HEADLINE_BELOW_500" in g["flags"]:
            tags.append(f"headline group, n = {g['n']} {g['n_unit']} < {FLOOR_HEADLINE}")
        if "SMALL_N" in g["flags"] and not g["caveat"]:
            tags.append(f"n < {FLOOR_CAVEAT} without a caveat string")
        if tags:
            fails.append(f"FAIL {g['group']}: " + "; ".join(tags)
                         + " -- do not draw a conclusion from this group; raise n in a new protocol")
    for h in hyp:
        if h["n"] < FLOOR_CAVEAT and not h["caveat"]:
            fails.append(f"FAIL {h['id']}: n = {h['n']} {h['n_unit']} < {FLOOR_CAVEAT} without a caveat string")
    return fails


def check_n_preconditions(headline: set[tuple[str, str]], groups_: list[dict]) -> list[str]:
    """``--check-n`` must not pass on nothing: without a headline set only the 100 floor would apply."""
    fails = []
    if not headline:
        fails.append("FAIL headline set is empty: the README is missing, has no '**Current numbers**' table or no "
                     "trace tags in it, so the 500 floor of headline groups cannot be applied "
                     "(pass --readme with the file that holds the table)")
    if not any(g["kind"] == "sampled" for g in groups_):
        fails.append("FAIL no sampled group (stochastic or QSTS) was found in the results directory: "
                     "nothing was checked against the floors")
    return fails


def convergence_rows(records: Records, seed: int, n_boot: int) -> list[dict]:
    """p-quantile and bootstrap width versus n, for every run with at least 8 capacities to resample."""
    out = []
    for (run, method), rec in sorted(records.items()):
        if rec.status != "ok":
            continue
        if method == "stochastic" and rec.extra.get("scenario_lambdas"):
            values, q, label = rec.extra["scenario_lambdas"], rec.alpha or 0.10, "scenarios"
            interval_method = BOOTSTRAP_METHOD
        elif method == "qsts" and len(rec.weekly_lambdas) >= MIN_WEEKS_FOR_BOOTSTRAP:
            values, q, label = list(rec.weekly_lambdas), 0.10, "weeks"
            interval_method = WEEKLY_CONVERGENCE_METHOD
        else:
            continue
        if len(values) < MIN_WEEKS_FOR_BOOTSTRAP:
            continue
        for r in convergence_curve(values, q, n_boot=n_boot, seed=seed):
            out.append({"run": run, "method": method, "statistic": f"p{100 * q:g}", "n_counts": label,
                        "interval_method": interval_method, **r})
    return out


def statistical_reporting(records: Records, groups: dict[str, str], weekly: list[dict], hyp: list[dict],
                          seed: int, n_boot: int, headline: set[tuple[str, str]], tolerance: float) -> dict:
    units = statistical_units(records, groups, weekly, seed, n_boot, headline, tolerance)
    headline_groups = {groups.get(r.run, "(ungrouped)") for r in records.values() if (r.protocol, r.run) in headline}
    grp = group_floors(units, headline_groups)
    hcav = hypothesis_caveats(hyp)
    return {"floors": {"caveat_below": FLOOR_CAVEAT, "flag_below": FLOOR_ANY, "headline_below": FLOOR_HEADLINE},
            "bootstrap_seed": seed, "n_boot": n_boot, "headline_runs": sorted(f"{p}/{r}" for p, r in headline),
            "units": units, "groups": grp, "hypotheses": hcav, "convergence": convergence_rows(records, seed, n_boot),
            "check_n_failures": check_n_failures(grp, hcav)}


# --------------------------------------------------------------------------- ranking stability (A5)
NOT_FROZEN = "stability rule not frozen"
_TAU_RULE = re.compile(r"rank[-_ ]tau[-_ ]threshold\s*[:=]\s*(-?\d*\.?\d+)", re.IGNORECASE)


def read_rank_tau_threshold(path: Path) -> float | None:
    """The frozen rule ``rank_tau_threshold: <number>`` of ``docs/HYPOTHESES.md``, or None when it states none.

    The document currently states the rule only in words (a change of rank is reported), so the
    default is no threshold; writing the line there freezes one without editing this script.
    """
    if not path.is_file():
        return None
    found = {float(m) for m in _TAU_RULE.findall(path.read_text(encoding="utf-8"))}
    if len(found) > 1:
        raise ValueError(f"{path} states more than one rank_tau_threshold ({sorted(found)}); keep one.")
    value = found.pop() if found else None
    if value is not None and not -1.0 <= value <= 1.0:
        raise ValueError(f"{path} states rank_tau_threshold {value:g}, outside [-1, 1] (Kendall tau-b range); "
                         "fix the line.")
    return value


def _level_key(r: dict) -> tuple[str, str, str, str]:
    return r["group"], r["factor"], r["method"], json.dumps(r["value"])


def ranking_stability(sens_rows: list[dict], threshold: float | None, source: str | None = None) -> dict:
    """Per factor level: ranking of the networks by capacity against the ranking at the base level.

    A level compares the networks that have a capacity at that level *and* at the base level;
    the others are listed as missing. Rank 1 is the largest capacity, equal capacities share a
    rank, and Kendall tau-b handles the ties. The verdict compares tau with ``threshold``; with no
    threshold there is no verdict.
    """
    levels: dict[tuple[str, str, str, str], list[dict]] = {}
    for r in sens_rows:
        levels.setdefault(_level_key(r), []).append(r)
    out = []
    for key in sorted(levels):
        rows = levels[key]
        def net_of(r: dict) -> str:
            return r["network"] or r["run"]          # a run without a result has no network: name the run

        counts: dict[str, int] = {}
        for r in rows:
            counts[net_of(r)] = counts.get(net_of(r), 0) + 1

        def label(r: dict) -> str:
            return net_of(r) if counts[net_of(r)] == 1 else f"{net_of(r)}/{r['run']}"

        both = [r for r in rows if r["lambda"] is not None and r["lambda_baseline"] is not None]
        base = {label(r): r["lambda_baseline"] for r in both}
        lvl = {label(r): r["lambda"] for r in both}
        k = kendall_tau_b(base, lvl)
        rb, rl = competition_ranks(base), competition_ranks(lvl)
        n = k["n"]
        if n < 2 or k["tau"] is None:
            caveat = small_n_caveat(n, "networks") + " Kendall tau-b is undefined here (fewer than 2 networks, or " \
                "all capacities equal in one ranking)."
        else:
            caveat = small_n_caveat(n, "networks") + f" Kendall tau-b on {n} networks is indicative only." \
                if n < FLOOR_CAVEAT else None
        if threshold is None:
            verdict = NOT_FROZEN
        elif k["tau"] is None:
            verdict = "undefined"
        else:
            verdict = "stable" if k["tau"] >= threshold else "not stable"
        out.append({"group": key[0], "factor": key[1], "method": key[2], "value": rows[0]["value"],
                    "base_value": rows[0]["base_value"], "n": n, "tau": k["tau"], "variant": k["variant"],
                    "tied_pairs_base": k["tied_pairs_a"], "tied_pairs_level": k["tied_pairs_b"],
                    "rank_base": rb, "rank_level": rl,
                    "changed_rank": {x: [rb[x], rl[x]] for x in sorted(rb) if rb[x] != rl[x]},
                    "missing": sorted(label(r) for r in rows if r not in both), "caveat": caveat,
                    "verdict": verdict})
    factors = []
    by_factor: dict[tuple[str, str, str], list[dict]] = {}
    for lv in out:
        by_factor.setdefault((lv["group"], lv["factor"], lv["method"]), []).append(lv)
    for (group, factor, method), lvs in sorted(by_factor.items()):
        taus = [lv["tau"] for lv in lvs if lv["tau"] is not None]
        verdicts = {lv["verdict"] for lv in lvs}
        if NOT_FROZEN in verdicts:
            verdict = NOT_FROZEN
        elif not taus:
            verdict = "undefined"
        else:
            verdict = "stable" if verdicts == {"stable"} else "not stable" if "not stable" in verdicts else "undefined"
        factors.append({"group": group, "factor": factor, "method": method, "n_levels": len(lvs),
                        "min_tau": min(taus) if taus else None, "verdict": verdict})
    return {"threshold": threshold, "threshold_source": source if threshold is not None else None,
            "rule": ("verdict = stable when tau >= threshold" if threshold is not None else NOT_FROZEN),
            "levels": out, "factors": factors}


# --------------------------------------------------------------------------- H-BR (protocol v6)
# The Brazilian hypotheses H-BR1 to H-BR6 of docs/HYPOTHESES.md (frozen 2026-12-06, DEV-18). The metric and the
# decision rule of each are quoted below by id and implemented as written; where the frozen text leaves a case
# open, the result is "indeterminate" with the numbers, never a guess. A missing result is "no result".
BR_GROUPS = {"Q": "Q_br_voltage_base", "R": "R_br_qsts_duration", "S": "S_br_binding_constraint",
             "T": "T_br_allocation", "U": "U_br_trafo_limit", "V": "V_br_operating_point",
             "W": "W_br_source_voltage", "X": "X_br_power_factor"}
BR_SWEEP_GROUPS = ("U_br_trafo_limit", "V_br_operating_point", "W_br_source_voltage", "X_br_power_factor")
# Run-name templates of protocol/protocol-v6.json (name_template of each group); a test compares them.
BR_RUN_TEMPLATES: dict[str, dict[str, str]] = {
    "Q_br_voltage_base": {"phase_neutral": "Q-{feeder}-m8-phase-neutral", "line_line": "Q-{feeder}-m8-line-line"},
    "R_br_qsts_duration": {"drp_drc": "R-{feeder}-drp-drc", "tau0": "R-{feeder}-tau0"},
    "S_br_binding_constraint": {"base": "S-{feeder}-prodist"},
    "T_br_allocation": {"det": "T-{feeder}-prodist-det", "stoch": "T-{feeder}-prodist-stoch",
                        "adopt0.1-0.4": "T-{feeder}-prodist-adopt0.1-0.4",
                        "adopt0.7-1.0": "T-{feeder}-prodist-adopt0.7-1.0", "n200": "T-{feeder}-prodist-n200"},
    "U_br_trafo_limit": {"sweep": "U-{feeder}-prodist-{level}"},
    "V_br_operating_point": {"sweep": "V-{feeder}-prodist-x{level}"},
    "W_br_source_voltage": {"sweep": "W-{feeder}-prodist-{level}"},
    "X_br_power_factor": {"sweep": "X-{feeder}-prodist-{level}"},
}
BR_ADOPTION_VARIANTS = ("adopt0.1-0.4", "adopt0.7-1.0", "n200")
H3_ALPHA = 0.10                      # "alpha equal to the H3 value": H3 is the stochastic p10
LV_380_220, LV_220_127 = "380/220 V", "127/220 V"
BR_FROZEN = {
    "H-BR1": {"statement": "On a 380/220 V feeder, reading the Module 8 band on the 220 V phase-neutral base "
                           "instead of the 380 V line-line base changes the deterministic capacity",
              "metric": "difference of the capacity under `prodist_m8_drp_drc` and `prodist_m8_drp_drc_380v`, "
                        "per feeder",
              "rule": "supported if the difference exceeds the resolution in every 380/220 V feeder; "
                      "reported with its sign",
              "run_groups": ["Q_br_voltage_base"]},
    "H-BR2": {"statement": "Allowing DRP and DRC within the Module 8 limits raises the QSTS capacity above the "
                           "zero-tolerance capacity on Brazilian feeders, as H1 states for the SimBench grids",
              "metric": "g as defined in H1, per feeder, on the documented series",
              "rule": "supported if g exceeds the resolution in every feeder; if in some feeders only, those "
                      "are named",
              "run_groups": ["R_br_qsts_duration"]},
    "H-BR3": {"statement": "The binding constraint depends on the transformer rating: the feeder with the "
                           "smallest transformer is thermally bound and the feeder with the largest is voltage "
                           "bound",
              "metric": "kind of binding constraint of the deterministic run, against transformer rating, "
                        "per feeder",
              "rule": "supported only if both ends of the ordering hold; any other pattern is reported as not "
                      "supported, with the rating and constraint of every feeder",
              "run_groups": ["S_br_binding_constraint"]},
    "H-BR4": {"statement": "Load-proportional allocation is not conservative on Brazilian feeders either: the "
                           "stochastic capacity at alpha equal to the H3 value is below the deterministic one at "
                           "the same operating point",
              "metric": "as H3: relative difference of both rows, and the upper end of the 95 % interval of the "
                        "stochastic one",
              "rule": "supported if the stochastic capacity is lower by more than the resolution and the upper "
                      "end of its interval is below the deterministic capacity, in every feeder",
              "run_groups": ["T_br_allocation"]},
    "H-BR5": {"statement": "The ranking of the Brazilian feeders by capacity is stable under the sensitivities "
                           "of checklist A5",
              "metric": "rank of each feeder under the transformer-limit, operating-point, source-voltage and "
                        "power-factor sweeps",
              "rule": "the conclusion is qualified if the ranking changes in any sweep; a change of level alone "
                      "is reported as the cost of the assumption",
              "run_groups": list(BR_SWEEP_GROUPS)},
    "H-BR6": {"statement": "Single-phase and two-phase connections change the capacity relative to the balanced "
                           "equivalent",
              "metric": "capacity of an unbalanced build against the balanced equivalent",
              "rule": "not testable with the current loader; kept so that it is not added after seeing a result",
              "run_groups": []},
}
BR_H2_CAVEAT = ("the series of group R are built from the BDGD typical curves (DEV-22, DEV-24), not measured: the "
                "decision is about those series")
BR_H6_REASON = ("untested: capacity of an unbalanced build against the balanced equivalent needs an unbalanced "
                "BDGD build, which does not exist")
BR_H1_CAVEAT = ("the assignment of the Table 5 columns to line-line and phase-neutral is inferred from the nominal "
                "designation (DEV-08, DEV-13), and the two arms differ through --nominal-pair (DEV-20)")
BR_GENERAL_CAVEAT = ("balanced equivalent of each feeder; BDGD holds registers and typical curves, not "
                     "measurements; three feeders give a count, not a significance level")


def _template_regex(template: str) -> re.Pattern[str]:
    out = []
    for part in re.split(r"(\{feeder\}|\{level\})", template):
        out.append({"{feeder}": r"(?P<feeder>.+)", "{level}": r"(?P<level>[^-]+)"}.get(part, re.escape(part)))
    return re.compile("^" + "".join(out) + "$")


_BR_PATTERNS = [(g, role, _template_regex(t)) for g, roles in BR_RUN_TEMPLATES.items() for role, t in roles.items()]


def match_br_run(run: str) -> tuple[str, str, str, str | None] | None:
    """``(group, role, feeder, level text)`` of a protocol v6 run name, or None when it is not one."""
    for group, role, pattern in _BR_PATTERNS:
        m = pattern.match(run)
        if m:
            return group, role, m.group("feeder"), m.groupdict().get("level")
    return None


def is_br_protocol(protocol: dict | None) -> bool:
    return any(str(g.get("hypothesis", "")).startswith("H-BR") or g.get("group") in BR_GROUPS.values()
               for g in (protocol or {}).get("groups", []))


def load_transformer_ratings(directory: str | Path) -> dict[tuple[str, str], float]:
    """``(run name, method) -> transformer_rating_kva`` of the latest row of each run (same rule as ``load_results``).

    The rating is written by ``scripts/run_hosting_capacity_study.py`` into the ``params`` of each row; a
    row without it (an older row) has no entry.
    """
    import pyarrow.parquet as pq

    latest: dict[tuple[str, str], tuple[str, float | None]] = {}
    for path in sorted(Path(directory).rglob("*.parquet")):
        for row in pq.read_table(path).to_pylist():
            params = json.loads(row["raw_value"]).get("params") or {}
            label = params.get("run_label") or ""
            run = label.partition("/")[2] if "/" in label else label
            key = (run or f"<unlabelled:{row['network']}>", row["method"])
            stamp = row.get("run_timestamp", "")
            value = params.get("transformer_rating_kva")
            ok = isinstance(value, (int, float)) and not isinstance(value, bool) and 0 < value < float("inf")
            if key not in latest or stamp > latest[key][0]:
                latest[key] = (stamp, float(value) if ok else None)
    return {k: v for k, (_, v) in latest.items() if v is not None}


def _lv_class(lv_kv) -> str | None:
    """Secondary voltage class of a feeder from its recorded kV (line-to-line); None when not recorded."""
    if isinstance(lv_kv, bool) or not isinstance(lv_kv, (int, float)):
        return None
    for kv, label in ((0.38, LV_380_220), (0.22, LV_220_127)):
        if abs(lv_kv - kv) < 1e-6:
            return label
    return None


def _br_feeders(protocol: dict | None, records: Records) -> list[dict]:
    """Feeders of the protocol (list order) followed by feeders that only appear in the results or the run list."""
    out: dict[str, dict] = {}
    for f in ((protocol or {}).get("feeders") or {}).get("list", []):
        label = str(f.get("label") or "")
        key = label if label and not label.startswith("<OWNER") else str(f.get("transformer_id") or "")
        if key:
            out[key] = {"feeder": key, "lv_kv": f.get("lv_kv"), "secondary": _lv_class(f.get("lv_kv"))}
    seen = {m[2] for m in (match_br_run(run) for run, _ in records) if m}
    seen |= {m[2] for m in (match_br_run(r.get("name", "")) for r in (protocol or {}).get("runs", [])) if m}
    for key in sorted(seen - set(out)):
        out[key] = {"feeder": key, "lv_kv": None, "secondary": None}
    return list(out.values())


def _br_level_key(text: str) -> float | str:
    try:
        return float(text)
    except ValueError:
        return text


def _capacity_of(records: Records, run: str, method: str, used: dict[str, str]) -> tuple[float | None, str | None]:
    """The capacity of a run and, when there is none, why (missing, failed or censored). Records caveats of used rows."""
    rec = records.get((run, method))
    if rec is None:
        return None, f"no result for run {run} ({method})"
    value = lam(rec)
    if value is None:
        return None, f"run {run} ({method}) has no capacity: {not_citable_reason(rec) or 'no capacity recorded'}"
    notes = [r for r in (not_citable_reason(rec), *caveats(rec)) if r]
    if notes:
        used[run] = "; ".join(notes)
    return value, None


def _combine(statuses: list[str]) -> str:
    """Decision over feeders (or levels) for a rule of the form 'in every ...': nothing definite while any is open."""
    if not statuses or "no_result" in statuses:
        return "no result"
    if "indeterminate" in statuses:
        return "indeterminate"
    return "not supported" if "against" in statuses else "supported"


def _br1(records: Records, feeders: list[dict], tol: float, used: dict[str, str]) -> dict:
    # H-BR1 metric: difference of the capacity under prodist_m8_drp_drc (phase-neutral arm) and
    # prodist_m8_drp_drc_380v (line-line arm), per feeder; sign = phase-neutral minus line-line.
    # H-BR1 rule: supported if the difference exceeds the resolution in every 380/220 V feeder.
    rows = []
    for f in feeders:
        arms = {role: t.format(feeder=f["feeder"]) for role, t in BR_RUN_TEMPLATES["Q_br_voltage_base"].items()}
        has_q = any((run, "deterministic") in records for run in arms.values())
        row = {"feeder": f["feeder"], "secondary": f["secondary"] or "not recorded"}
        if f["secondary"] == LV_220_127:
            rows.append({**row, "status": "not_applicable", "reason": "not a 380/220 V feeder"})
            continue
        if f["secondary"] is None and not has_q:
            rows.append({**row, "status": "indeterminate", "reason": "secondary voltage of the feeder is not "
                         "recorded and it has no group Q run, so whether H-BR1 covers it cannot be decided"})
            continue
        pn, why_pn = _capacity_of(records, arms["phase_neutral"], "deterministic", used)
        ll, why_ll = _capacity_of(records, arms["line_line"], "deterministic", used)
        if pn is None or ll is None:
            rows.append({**row, "status": "no_result", "reason": "; ".join(w for w in (why_pn, why_ll) if w)})
            continue
        diff = pn - ll
        exceeds = abs(diff) > tol + 1e-12
        rows.append({**row, "status": "supports" if exceeds else "against", "lambda_phase_neutral": pn,
                     "lambda_line_line": ll, "difference": diff, "relative_difference": diff / ll if ll > 0 else None,
                     "sign": "positive" if diff > 0 else "negative" if diff < 0 else "zero",
                     "exceeds_resolution": exceeds})
    scoped = [r for r in rows if r["status"] != "not_applicable"]
    decision = _combine([r["status"] for r in scoped]) if scoped else "indeterminate"
    reason = None if scoped else "no 380/220 V feeder in the protocol"
    return {"decision": decision, "reason": reason, "feeders": rows, "caveats": [BR_H1_CAVEAT]}


def _br2(records: Records, feeders: list[dict], tol: float, used: dict[str, str]) -> dict:
    # H-BR2 metric: g = (lambda[DRP/DRC] - lambda[tau = 0]) / lambda[tau = 0] as defined in H1, per feeder.
    # H-BR2 rule: supported if g exceeds the resolution in every feeder; if in some feeders only, those are named.
    # "Exceeds the resolution": a difference of capacities at or below it is a tie and counts as no support (frozen
    # "Limits that hold for all of H-BR"). The resolution is a width in lambda and g is a ratio, so when the
    # difference exceeds it but g itself does not, the frozen text does not decide the case: indeterminate.
    rows = []
    for f in feeders:
        arms = {role: t.format(feeder=f["feeder"]) for role, t in BR_RUN_TEMPLATES["R_br_qsts_duration"].items()}
        drp, why_drp = _capacity_of(records, arms["drp_drc"], "qsts", used)
        zero, why_zero = _capacity_of(records, arms["tau0"], "qsts", used)
        row = {"feeder": f["feeder"]}
        if drp is None or zero is None:
            rows.append({**row, "status": "no_result", "reason": "; ".join(w for w in (why_drp, why_zero) if w)})
            continue
        diff = drp - zero
        row.update(lambda_drp_drc=drp, lambda_tau0=zero, difference=diff, g=diff / zero if zero > 0 else None)
        exceeds = diff > tol + 1e-12
        if not exceeds:
            rows.append({**row, "status": "against", "exceeds_resolution": False})
        elif row["g"] is None:
            rows.append({**row, "status": "indeterminate", "reason": "the zero-tolerance capacity is 0, so g is "
                         "not defined"})
        elif row["g"] <= tol + 1e-12:
            rows.append({**row, "status": "indeterminate", "reason": "the difference of the capacities exceeds the "
                         "resolution but g does not"})
        else:
            rows.append({**row, "status": "supports", "exceeds_resolution": True})
    decision = _combine([r["status"] for r in rows])
    supporting = [r["feeder"] for r in rows if r["status"] == "supports"]
    reason = (f"g exceeds the resolution in {', '.join(supporting)} only" if decision == "not supported" and supporting
              else None)
    return {"decision": decision, "reason": reason, "feeders": rows, "feeders_supporting": supporting,
            "caveats": [BR_H2_CAVEAT]}


def _br3(records: Records, ratings: dict[tuple[str, str], float], feeders: list[dict], used: dict[str, str]) -> dict:
    # H-BR3 metric: kind of binding constraint of the deterministic run (group S), against transformer rating.
    # H-BR3 rule: supported only if both ends of the ordering hold (smallest transformer thermally bound, largest
    # voltage bound); any other pattern is not supported, with the rating and constraint of every feeder.
    rows = []
    for f in feeders:
        run = BR_RUN_TEMPLATES["S_br_binding_constraint"]["base"].format(feeder=f["feeder"])
        cap, why = _capacity_of(records, run, "deterministic", used)
        rating = ratings.get((run, "deterministic"))
        rec = records.get((run, "deterministic"))
        row = {"feeder": f["feeder"], "run": run, "rating_kva": rating, "lambda": cap,
               "binding": rec.binding if rec else None, "constraint": binding_family(rec.binding) if rec else None}
        if cap is None:
            rows.append({**row, "status": "no_result", "reason": why})
        elif rating is None:
            rows.append({**row, "status": "no_result", "reason": f"row of run {run} carries no "
                         "transformer_rating_kva (rows written before the field was added)"})
        else:
            rows.append({**row, "status": "ok"})
    status = [r["status"] for r in rows]
    if not rows or "no_result" in status:
        return {"decision": "no result", "reason": "; ".join(r["reason"] for r in rows if r.get("reason")) or
                "no feeder", "feeders": rows, "caveats": []}
    ordered = sorted(rows, key=lambda r: r["rating_kva"])
    lo, hi = ordered[0], ordered[-1]
    base = {"feeders": rows, "caveats": []}
    if len(rows) < 3:
        return {**base, "decision": "indeterminate", "reason": f"{len(rows)} feeder(s) with a rating and a constraint: "
                "the frozen text speaks of the smallest and the largest transformer of the feeders and withdraws the "
                "section below three feeders, so no ordering is decided"}
    ties = [r["feeder"] for r in rows if r["rating_kva"] in (lo["rating_kva"], hi["rating_kva"])]
    if lo["rating_kva"] == hi["rating_kva"] or len(ties) > 2:
        return {**base, "decision": "indeterminate", "reason": "the smallest or the largest rating is shared by "
                f"several feeders ({', '.join(ties)}): 'the feeder with the smallest/largest transformer' is not "
                "unique"}
    other = [r["feeder"] for r in (lo, hi) if r["constraint"] not in ("thermal", "voltage")]
    if other:
        return {**base, "decision": "indeterminate", "reason": "the binding constraint of the end feeder(s) "
                f"{', '.join(other)} is neither thermal nor voltage"}
    holds = lo["constraint"] == "thermal" and hi["constraint"] == "voltage"
    return {**base, "decision": "supported" if holds else "not supported", "reason": None,
            "smallest": lo["feeder"], "largest": hi["feeder"]}


def _br4(records: Records, feeders: list[dict], tol: float, alpha: float, used: dict[str, str]) -> dict:
    # H-BR4 metric: as H3, the relative difference of the stochastic and the deterministic row, and the upper end of
    # the 95 % interval of the stochastic one. H-BR4 rule: supported if the stochastic capacity is lower by more than
    # the resolution and the upper end of its interval is below the deterministic capacity, in every feeder.
    t = BR_RUN_TEMPLATES["T_br_allocation"]
    rows = []
    for f in feeders:
        det_run, sto_run = t["det"].format(feeder=f["feeder"]), t["stoch"].format(feeder=f["feeder"])
        det, why_d = _capacity_of(records, det_run, "deterministic", used)
        sto, why_s = _capacity_of(records, sto_run, "stochastic", used)
        row = {"feeder": f["feeder"]}
        if det is None or sto is None:
            rows.append({**row, "status": "no_result", "reason": "; ".join(w for w in (why_d, why_s) if w)})
            continue
        rec = records[(sto_run, "stochastic")]
        row.update({"lambda_deterministic": det, "lambda_stochastic": sto, "alpha": rec.alpha,
                    "stochastic_ci": [rec.ci_low, rec.ci_high],
                    "relative_difference": (sto - det) / det if det > 0 else None})
        if rec.alpha is None or abs(rec.alpha - alpha) > 1e-9:
            rows.append({**row, "status": "indeterminate", "reason": f"the stochastic row has alpha {rec.alpha}, "
                         f"not the H3 value {alpha:g}"})
        elif rec.ci_high is None:
            rows.append({**row, "status": "indeterminate", "reason": "the stochastic row stores no upper end of "
                         "its interval"})
        else:
            lower = det - sto > tol + 1e-12
            below = rec.ci_high < det
            rows.append({**row, "status": "supports" if lower and below else "against",
                         "lower_by_more_than_resolution": lower, "ci_high_below_deterministic": below})
        check = {}                              # adoption-range check of group J, repeated: reported, not decided on
        for variant in BR_ADOPTION_VARIANTS:
            run = t[variant].format(feeder=f["feeder"])
            v, _ = _capacity_of(records, run, "stochastic", used)
            vrec = records.get((run, "stochastic"))
            ci_high = vrec.ci_high if vrec else None
            holds = None if v is None or ci_high is None else (det - v > tol + 1e-12 and ci_high < det)
            check[variant] = {"lambda_stochastic": v, "ci_high": ci_high, "direction_holds": holds}
        rows[-1]["adoption_check"] = check
    return {"decision": _combine([r["status"] for r in rows]),
            "reason": "; ".join(r["reason"] for r in rows if r.get("reason")) or None,
            "feeders": rows, "caveats": []}


def _rank_comparison(base: dict[str, float], level: dict[str, float], tol: float) -> tuple[str, list[str], list[str]]:
    """``changed`` when two feeders swap order by more than the resolution in both rankings; ``indeterminate`` when
    the only differences are a pair that is a tie (at or below the resolution) in one ranking and ordered in the
    other; ``unchanged`` otherwise. Returns the state and the pairs behind it."""
    swapped: list[str] = []
    tie_moved: list[str] = []
    names = sorted(base)
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            ob = 0 if abs(base[a] - base[b]) <= tol + 1e-12 else (1 if base[a] > base[b] else -1)
            ol = 0 if abs(level[a] - level[b]) <= tol + 1e-12 else (1 if level[a] > level[b] else -1)
            if ob * ol == -1:
                swapped.append(f"{a}/{b}")
            elif ob != ol:
                tie_moved.append(f"{a}/{b}")
    return ("changed" if swapped else "indeterminate" if tie_moved else "unchanged"), swapped, tie_moved


def _br5(records: Records, protocol: dict | None, feeders: list[dict], tol: float, used: dict[str, str]) -> dict:
    # H-BR5 metric: rank of each feeder under the transformer-limit (U), operating-point (V), source-voltage (W)
    # and power-factor (X) sweeps, against its rank at the base level (the run of group S).
    # H-BR5 rule: the conclusion is qualified if the ranking changes in any sweep; a change of level alone is
    # reported as the cost of the assumption.
    names = [f["feeder"] for f in feeders]
    base_run = BR_RUN_TEMPLATES["S_br_binding_constraint"]["base"]
    base: dict[str, float] = {}
    base_missing: list[str] = []
    for n in names:
        v, why = _capacity_of(records, base_run.format(feeder=n), "deterministic", used)
        if v is None:
            base_missing.append(why or n)
        else:
            base[n] = v
    expected: dict[str, dict[float | str, str]] = {g: {} for g in BR_SWEEP_GROUPS}   # from an expanded run list
    for r in (protocol or {}).get("runs", []):
        m = match_br_run(r.get("name", ""))
        if m and m[0] in expected and m[3] is not None:
            expected[m[0]].setdefault(_br_level_key(m[3]), m[3])
    groups = []
    for group in BR_SWEEP_GROUPS:
        template = BR_RUN_TEMPLATES[group]["sweep"]
        levels = dict(expected[group])
        runs: dict[tuple[str, float | str], str] = {}
        for run, method in records:
            m = match_br_run(run)
            if m and m[0] == group and method == "deterministic":
                levels.setdefault(_br_level_key(m[3]), m[3])
                runs[(m[2], _br_level_key(m[3]))] = run
        level_rows = []
        for key in sorted(levels, key=lambda k: (isinstance(k, str), k)):
            lvl: dict[str, float] = {}
            problems: list[str] = list(base_missing)
            for n in names:
                run = runs.get((n, key)) or template.format(feeder=n, level=levels[key])
                v, why = _capacity_of(records, run, "deterministic", used)
                if v is None:
                    problems.append(why or run)
                else:
                    lvl[n] = v
            row = {"level": key, "capacities": lvl, "capacities_base": dict(base)}
            common = sorted(set(lvl) & set(base))
            if problems:
                row.update(status="no_result", reason="; ".join(problems))
            elif len(common) < 2:
                row.update(status="indeterminate", reason="fewer than two feeders: no ranking")
            else:
                state, swapped, tie_moved = _rank_comparison(base, lvl, tol)
                b, lv = {n: base[n] for n in common}, {n: lvl[n] for n in common}
                row.update(status={"changed": "against", "unchanged": "supports", "indeterminate":
                                   "indeterminate"}[state], ranking=state, swapped_pairs=swapped,
                           tie_moved_pairs=tie_moved, rank_base=competition_ranks(b), rank_level=competition_ranks(lv),
                           capacity_change={n: (lv[n] - b[n]) / b[n] if b[n] > 0 else None for n in common})
                if state == "indeterminate":
                    row["reason"] = ("a pair of feeders is a tie (difference at or below the resolution) in one "
                                     f"ranking and ordered in the other: {', '.join(tie_moved)}")
            level_rows.append(row)
        statuses = [r["status"] for r in level_rows]
        groups.append({"group": group, "decision": "no result" if not level_rows else _combine(statuses),
                       "levels": level_rows,
                       "reason": "no run of this group has a result" if not level_rows else None})
    decisions = [g["decision"] for g in groups]
    if "no result" in decisions:
        decision = "no result"
    elif "indeterminate" in decisions:
        decision = "indeterminate"
    else:
        decision = "not supported" if "not supported" in decisions else "supported"
    note = ("'supported' means the ranking is unchanged in every sweep; 'not supported' means it changes in at "
            "least one, so the conclusion is qualified. A change of capacity without a change of ranking is the "
            "cost of the assumption and is listed per level (capacity_change).")
    return {"decision": decision, "reason": None, "groups": groups, "caveats": [note]}


def hypotheses_br(records: Records, protocol: dict | None, tolerance: float,
                  ratings: dict[tuple[str, str], float] | None = None) -> dict:
    """Evaluate H-BR1 to H-BR6 of docs/HYPOTHESES.md on whatever protocol v6 runs exist.

    Every hypothesis gets a ``decision``: ``supported``, ``not supported``, ``no result`` (a needed run is
    missing or has no capacity: nothing is claimed), ``indeterminate`` (the frozen text leaves the case open; the
    numbers are listed) or ``untested`` (H-BR6). Over feeders a definite decision needs every feeder to be
    definite.
    """
    fixed = (protocol or {}).get("fixed_parameters") or {}
    alpha = float(fixed.get("stochastic_alpha", H3_ALPHA))
    feeders = _br_feeders(protocol, records)
    used: dict[str, str] = {}
    results = {
        "H-BR1": _br1(records, feeders, tolerance, used),
        "H-BR2": _br2(records, feeders, tolerance, used),
        "H-BR3": _br3(records, ratings or {}, feeders, used),
        "H-BR4": _br4(records, feeders, tolerance, alpha, used),
        "H-BR5": _br5(records, protocol, feeders, tolerance, used),
        "H-BR6": {"decision": "untested", "reason": BR_H6_REASON, "caveats": []},
    }
    for item in (protocol or {}).get("untested", []):
        if item.get("hypothesis") == "H-BR6" and item.get("reason"):
            results["H-BR6"]["reason"] = f"untested: {item['reason']}"
    out = []
    for hid, r in results.items():
        out.append({"id": hid, **BR_FROZEN[hid], **r})
    n_listed = len(feeders)
    return {"protocol": (protocol or {}).get("id"), "tolerance": tolerance, "alpha_h3": alpha,
            "n_feeders": n_listed, "feeders": [{k: f[k] for k in ("feeder", "lv_kv", "secondary")} for f in feeders],
            "fewer_than_three_feeders": n_listed < 3,
            "notes": [BR_GENERAL_CAVEAT] + (["fewer than three feeders: the frozen section is withdrawn when fewer "
                                              "than three remain after the exclusions (docs/HYPOTHESES.md)"]
                                             if n_listed < 3 else []),
            "rows_with_caveats": dict(sorted(used.items())), "hypotheses": out}


# --------------------------------------------------------------------------- output
def md_table(headers: list[str], rows: list[list[str]]) -> str:
    lines = ["| " + " | ".join(headers) + " |", "|" + "|".join("---" for _ in headers) + "|"]
    lines += ["| " + " | ".join(str(c) for c in row) + " |" for row in rows]
    return "\n".join(lines)


def render_markdown(a: dict) -> str:
    inv = a["inventory"]
    out = [f"# Results of {', '.join(inv['protocols']) or 'unlabelled runs'}", "",
           f"{inv['n_rows']} row(s), {inv['n_citable']} citable. Commits: "
           f"{', '.join(c[:10] for c in inv['commits']) or 'none recorded'}. "
           f"Search resolution: {a['tolerance']} (differences at or below it are shown as `~`).", ""]
    if inv["not_citable"]:
        out += ["## Rows that must not be cited", "",
                md_table(["run", "method", "reason"],
                         [[r["run"], r["method"], r["reason"]] for r in inv["not_citable"]]), ""]
    if inv.get("replaced_band"):
        out += ["## Criterion with a replaced band", "",
                "These rows ran with the voltage band of a nominal pair in place of the band of the named criterion "
                "(`<name>@<pair>`). The tables below match on the exact criterion name and do not include them.", "",
                md_table(["run", "method", "criterion"],
                         [[r["run"], r["method"], r["criterion"]] for r in inv["replaced_band"]]), ""]
    if inv["with_caveats"]:
        kinds: dict[str, int] = {}
        for r in inv["with_caveats"]:
            for c in r["caveats"]:
                kinds[c] = kinds.get(c, 0) + 1
        out += ["## Caveats that go with the numbers", ""]
        out += [f"* {k}: {n} row(s)" for k, n in sorted(kinds.items())] + [""]
    if a["panel"]:
        out += ["## Deterministic panel (literature operating point)", "",
                md_table(["network", "PRODIST", "binding", "EN 50160", "binding", "EN vs PRODIST", "binding changes"],
                         [[r["network"], fmt(r["lambda_primary"]) if r["lambda_primary"] is not None
                           else r["status_primary"], r["binding_primary"] or "-",
                           fmt(r["lambda_contrast"]) if r["lambda_contrast"] is not None else r["status_contrast"],
                           r["binding_contrast"] or "-", r["contrast_vs_primary"],
                           "-" if r["binding_changes"] is None else ("yes" if r["binding_changes"] else "no")]
                          for r in a["panel"]]), ""]
    if a["methods"]:
        def ci(r: dict) -> str:
            c = r["stochastic_ci"]
            return "" if not c or c[0] is None or c[1] is None else f" [{fmt(c[0])}, {fmt(c[1])}]"
        out += ["## Methods on the same data (series-derived operating point)", "",
                md_table(["network", "deterministic", "stochastic p10 [95 % CI]", "QSTS tau = 0", "QSTS DRP/DRC",
                          "QSTS EN 50160", "duration gain", "stochastic vs deterministic"],
                         [[r["network"], fmt(r["deterministic"]), fmt(r["stochastic"]) + ci(r), fmt(r["qsts_tau0"]),
                           fmt(r["qsts_drp_drc"]), fmt(r["qsts_en50160"]), r["duration_gain"],
                           r["stochastic_vs_deterministic"]] for r in a["methods"]]), ""]
    if a["weekly"]:
        def p10(r: dict) -> str:
            c = r["p10_ci"]
            return fmt(r["p10"]) + (f" [{fmt(c['low'])}, {fmt(c['high'])}]" if c else "")
        out += ["## Weekly capacities (QSTS)", "",
                "The annual capacity is the minimum over weeks. `gap` is the distance to the second-lowest "
                "week: how much the result depends on one week. The p10 interval is a circular block "
                "bootstrap over weeks (within-year variability only).", "",
                md_table(["run", "weeks", "censored", "min", "gap", "gap / min", "p10 [95 %]", "p50"],
                         [[r["run"], r["n_weeks"], r["n_censored"], fmt(r["minimum"]), fmt(r["gap_to_second"]),
                           pct(r["relative_gap"]), p10(r), fmt(r["p50"])] for r in a["weekly"]]), ""]
    if a["hypotheses"]:
        rows = []
        for h in a["hypotheses"]:
            if h["status"] != "evaluated":
                rows.append([h["id"], h["statement"], "not run", "-", "-", "-"])
                continue
            med = pct(h["median_relative"]) if "median_relative" in h else "-"
            rng = (f"{pct(h['range_relative'][0])} to {pct(h['range_relative'][1])}"
                   if "range_relative" in h else "-")
            p = h.get("wilcoxon_p")
            ptxt = "-" if p is None else f"{p:.3f} (min attainable {h['smallest_attainable_p']:.3f})"
            rows.append([h["id"], h["statement"],
                         f"{h['n_supporting']} of {h['n']} (against {h['n_against']}, ties {h['n_ties']})",
                         med, rng, ptxt])
        out += ["## Hypothesis checks", "",
                "Counts are networks whose difference exceeds the search resolution in the stated direction. "
                "Thresholds and decision rules are those of `docs/HYPOTHESES.md`.", "",
                md_table(["id", "statement", "networks supporting", "median effect", "range", "Wilcoxon p"],
                         rows), ""]
        small = [h for h in a.get("statistical_reporting", {}).get("hypotheses", []) if h["caveat"]]
        if small:
            out += [f"* {h['id']}: {h['caveat']}" for h in small] + [""]
    if a.get("sensitivity"):
        out += ["## Sensitivities (one assumption varied per run)", "",
                md_table(["run", "factor", "value", "lambda", "baseline", "effect", "binding"],
                         [[r["run"], r["factor"], r["value"],
                           fmt(r["lambda"]) if r["lambda"] is not None else r["status"],
                           fmt(r["lambda_baseline"]) if r["lambda_baseline"] is not None else r["status_baseline"],
                           r["effect_cell"], r["binding"] or "-"] for r in a["sensitivity"]]), ""]
    out += render_hbr(a.get("hypotheses_br"))
    out += render_ranking_stability(a.get("ranking_stability"))
    out += render_statistical_reporting(a.get("statistical_reporting"))
    return "\n".join(out) + "\n"


def _br_numbers(h: dict) -> str:
    """One line of the numbers behind the decision of an H-BR hypothesis."""
    if h["decision"] == "untested":
        return h["reason"]
    parts: list[str] = []
    if h["id"] == "H-BR1":
        for r in h["feeders"]:
            if "difference" in r:
                parts.append(f"{r['feeder']} ({r['secondary']}): phase-neutral {fmt(r['lambda_phase_neutral'])} - "
                             f"line-line {fmt(r['lambda_line_line'])} = {r['difference']:+.3f} ({r['sign']}), "
                             f"{'exceeds' if r['exceeds_resolution'] else 'within'} the resolution")
            else:
                parts.append(f"{r['feeder']} ({r['secondary']}): {r['status'].replace('_', ' ')}"
                             + (f" ({r['reason']})" if r.get("reason") else ""))
    elif h["id"] == "H-BR2":
        for r in h["feeders"]:
            if "difference" in r:
                parts.append(f"{r['feeder']}: DRP/DRC {fmt(r['lambda_drp_drc'])} - tau = 0 {fmt(r['lambda_tau0'])} = "
                             f"{r['difference']:+.3f}, g = {pct(r['g'])}, {r['status'].replace('_', ' ')}"
                             + (f" ({r['reason']})" if r.get("reason") else ""))
            else:
                parts.append(f"{r['feeder']}: no result ({r['reason']})")
        if h.get("reason"):
            parts.append(h["reason"])
    elif h["id"] == "H-BR3":
        for r in h["feeders"]:
            parts.append(f"{r['feeder']}: {fmt(r['rating_kva'], 1)} kVA, "
                         f"{r['constraint'] or 'no constraint'} ({r['binding'] or '-'})"
                         + (f" [{r['reason']}]" if r.get("reason") else ""))
    elif h["id"] == "H-BR4":
        for r in h["feeders"]:
            if "lambda_stochastic" in r:
                parts.append(f"{r['feeder']}: stochastic {fmt(r['lambda_stochastic'])} vs deterministic "
                             f"{fmt(r['lambda_deterministic'])} ({pct(r['relative_difference'])}), "
                             f"upper end of the interval {fmt(r['stochastic_ci'][1])}"
                             + (f" [{r['reason']}]" if r.get("reason") else ""))
            else:
                parts.append(f"{r['feeder']}: no result ({r['reason']})")
    else:
        for g in h["groups"]:
            changed = [str(lv["level"]) for lv in g["levels"] if lv["status"] == "against"]
            parts.append(f"{g['group']}: {g['decision']}" + (f", ranking changes at {', '.join(changed)}"
                                                             if changed else "")
                         + ("" if g["levels"] else " (no results)"))
    return "; ".join(parts) or (h.get("reason") or "-")


def render_hbr(h: dict | None) -> list[str]:
    if not h:
        return []
    out = ["## H-BR checks (protocol v6)", "",
           "Metric and decision rule are those of the frozen H-BR section of `docs/HYPOTHESES.md`, quoted per row "
           f"in `analysis.json`. Search resolution {h['tolerance']}: a difference at or below it is a tie and counts "
           "as no support. `no result` means a needed run is missing or has no capacity, so nothing is claimed; "
           "`indeterminate` means the frozen text leaves the case open. Feeders: "
           + (", ".join(f"{f['feeder']} ({f['secondary'] or 'secondary not recorded'})" for f in h["feeders"])
              or "none") + ".", "",
           md_table(["id", "decision", "numbers"],
                    [[x["id"], x["decision"], _br_numbers(x)] for x in h["hypotheses"]]), ""]
    for x in h["hypotheses"]:
        if x["decision"] in ("indeterminate", "no result") and x.get("reason"):
            out.append(f"* {x['id']} ({x['decision']}): {x['reason']}")
        for c in x["caveats"]:
            out.append(f"* {x['id']}: {c}")
    out += [f"* {n}" for n in h["notes"]]
    if h["rows_with_caveats"]:
        out.append("* Rows used above that carry a caveat or are not citable: "
                   + "; ".join(f"{k} ({v})" for k, v in h["rows_with_caveats"].items()) + ".")
    return out + [""]


def render_ranking_stability(rs: dict | None) -> list[str]:
    if not rs or not rs["levels"]:
        return []
    rule = (f"Stable means tau-b >= {rs['threshold']:g} (source: {rs['threshold_source']})."
            if rs["threshold"] is not None else
            f"{NOT_FROZEN}: no tau threshold is set (`--rank-tau-threshold`, or a line `rank_tau_threshold: <number>` "
            "in `docs/HYPOTHESES.md`), so no verdict is given.")
    out = ["## Ranking stability under the sensitivities", "",
           "Networks are ranked by capacity (rank 1 is the largest; equal capacities share a rank) at each level "
           "of each factor and compared with their ranking at the base level, over the networks that have a "
           "capacity at both. Kendall tau-b handles the ties. " + rule, "",
           md_table(["group", "factor", "method", "level", "n networks", "tau-b", "networks that change rank",
                     "verdict"],
                    [[lv["group"], lv["factor"], lv["method"], lv["value"], lv["n"], fmt(lv["tau"]),
                      ", ".join(f"{x} {a}->{b}" for x, (a, b) in lv["changed_rank"].items()) or "none",
                      lv["verdict"]] for lv in rs["levels"]]), ""]
    out += ["By factor (smallest tau over its levels):", "",
            md_table(["group", "factor", "method", "levels", "min tau-b", "verdict"],
                     [[f["group"], f["factor"], f["method"], f["n_levels"], fmt(f["min_tau"]), f["verdict"]]
                      for f in rs["factors"]]), ""]
    notes = sorted({lv["caveat"] for lv in rs["levels"] if lv["caveat"]})
    out += [f"* {c}" for c in notes]
    miss = [f"{lv['group']} {lv['factor']}={lv['value']}: {', '.join(lv['missing'])}" for lv in rs["levels"]
            if lv["missing"]]
    if miss:
        out += ["* Left out of a comparison for lack of a capacity at that level or at the base level: "
                + "; ".join(miss) + "."]
    return out + [""]


def render_statistical_reporting(sr: dict | None) -> list[str]:
    if not sr:
        return []

    def interval(u: dict) -> str:
        b, s = u["bootstrap"], u["stored_interval"]
        parts = []
        if b:
            parts.append(f"{b['method']}: [{fmt(b['low'])}, {fmt(b['high'])}] at {100 * b['confidence']:g} %, "
                         f"{b['n_boot']} resamples, seed {b['seed']}")
        if s:
            parts.append(f"{s['method']}: [{fmt(s['low'])}, {fmt(s['high'])}] at {100 * s['confidence']:g} %")
        if not parts:
            parts.append(u["interval_note"] or f"no bootstrap interval: {u['bootstrap_unavailable']}")
        elif u["bootstrap_unavailable"] and not b:
            parts.append(f"no bootstrap interval: {u['bootstrap_unavailable']}")
        return "; ".join(parts)

    f = sr["floors"]
    out = ["## Statistical reporting (n, seed, interval method)", "",
           f"Floors: a group with n < {f['flag_below']} is flagged, a headline group with n < "
           f"{f['headline_below']} is flagged, and n < {f['caveat_below']} carries a caveat string. "
           "Headline groups are those cited in the README table 'Current numbers'; the bootstrap seed is "
           f"{sr['bootstrap_seed']} with {sr['n_boot']} resamples; the run seed is the one that generated "
           "the scenarios. A deterministic row has no scenarios (n = 1 solve) and no sampling interval.", "",
           md_table(["group", "run", "statistic", "value", "n", "run seed", "interval", "flags"],
                    [[u["group"], u["run"], u["statistic"], fmt(u["value"]), f"{u['n']} {u['n_unit']}",
                      "n/a" if u["run_seed"] is None else u["run_seed"], interval(u),
                      " ".join(u["flags"]) or "-"] for u in sr["units"]]), ""]
    out += ["### Sample-size floors by group", "",
            md_table(["group", "headline", "n (smallest)", "flags", "caveat or note"],
                     [[g["group"], "yes" if g["headline"] else "no",
                       "-" if g["n"] is None else f"{g['n']} {g['n_unit']}", " ".join(g["flags"]) or "-",
                       g["caveat"] or g["note"] or "-"] for g in sr["groups"]]), ""]
    if sr["check_n_failures"]:
        out += ["`--check-n` would FAIL:", ""] + [f"* {x}" for x in sr["check_n_failures"]] + [""]
    if sr["convergence"]:
        out += ["### Convergence of the quantile with the number of scenarios", "",
                "Each row is the mean over random subsamples of n scenarios (the full sample is one row "
                "with one repeat); `width` is the bootstrap interval width. The same table is in "
                "`convergence.csv`.", "",
                md_table(["run", "statistic", "n", "of", "point", "low", "high", "width", "repeats", "resamples",
                          "seed"],
                         [[c["run"], c["statistic"], c["n"], c["n_total"], fmt(c["point"]), fmt(c["low"]),
                           fmt(c["high"]), fmt(c["width"]), c["n_repeats"], c["n_boot"], c["seed"]]
                          for c in sr["convergence"]]), ""]
    return out


def write_convergence_csv(path: Path, rows: list[dict]) -> None:
    fields = ["run", "method", "statistic", "n_counts", "interval_method", "n", "n_total", "point", "low", "high",
              "width", "n_repeats", "n_boot", "confidence", "seed"]
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        for r in rows:
            w.writerow({k: r[k] for k in fields})


def write_csv(path: Path, records: Records) -> None:
    rows = [r.to_dict() for r in records.values()]
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        for r in rows:
            w.writerow({k: json.dumps(v) if isinstance(v, (list, tuple, dict)) else v for k, v in r.items()})


def file_hashes(directory: Path) -> dict[str, str]:
    return {str(p.relative_to(directory)).replace("\\", "/"): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(directory.rglob("*.parquet"))}


# --------------------------------------------------------------------------- figures
OKABE_ITO = {"blue": "#0072B2", "orange": "#E69F00", "green": "#009E73", "vermillion": "#D55E00",
             "purple": "#CC79A7", "sky": "#56B4E9", "black": "#000000", "grey": "#7F7F7F"}


def make_figures(a: dict, out: Path) -> list[str]:
    try:
        import matplotlib
    except ImportError as exc:  # pragma: no cover - exercised only without the extra
        raise SystemExit('--figures needs matplotlib: pip install -e "simulator[plots]"') from exc
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np

    plt.rcParams.update({"font.size": 9, "axes.spines.top": False, "axes.spines.right": False,
                         "axes.grid": True, "grid.alpha": 0.3, "figure.dpi": 150, "savefig.bbox": "tight",
                         "pdf.fonttype": 42})
    inv = a["inventory"]
    footer = (f"{', '.join(inv['protocols'])} | commits {', '.join(c[:10] for c in inv['commits']) or 'n/a'}"
              + (" | includes rows that must not be cited" if inv["not_citable"] else ""))
    written: list[str] = []

    def save(fig, name: str) -> None:
        fig.text(0.01, -0.02, footer, fontsize=6, color=OKABE_ITO["grey"], ha="left", va="top")
        for ext in ("pdf", "png"):
            fig.savefig(out / f"{name}.{ext}")
        plt.close(fig)
        written.append(name)

    def short(net: str) -> str:
        return net.replace("simbench_lv_", "sb_").replace("kerber_", "k_")

    panel = [r for r in a["panel"] if r["lambda_primary"] is not None or r["lambda_contrast"] is not None]
    if panel:
        fig, ax = plt.subplots(figsize=(6.3, 0.42 * len(panel) + 1.2))
        y = np.arange(len(panel))
        for off, key, bkey, label, color in ((-0.18, "lambda_primary", "binding_primary", "PRODIST (adequate band)",
                                              OKABE_ITO["blue"]),
                                             (0.18, "lambda_contrast", "binding_contrast", "EN 50160 (envelope)",
                                              OKABE_ITO["orange"])):
            vals = [r[key] or 0.0 for r in panel]
            ax.barh(y + off, vals, height=0.34, color=color, label=label)
            for yi, r in zip(y, panel):
                if r[key] is not None:
                    ax.text(r[key], yi + off, f" {r[key]:.2f} ({binding_family(r[bkey])[0].upper()})",
                            va="center", fontsize=7)
        ax.set_yticks(y, [short(r["network"]) for r in panel])
        ax.invert_yaxis()
        ax.set_xlabel("Hosting capacity, lambda (PV / nominal load)")
        ax.set_title("Deterministic capacity by criterion (V = voltage-bound, T = thermally bound)",
                     fontsize=9, pad=22)
        ax.set_xlim(0, 1.15 * max(max(r["lambda_primary"] or 0.0, r["lambda_contrast"] or 0.0) for r in panel))
        ax.legend(frameon=False, loc="lower center", bbox_to_anchor=(0.5, 1.0), ncol=2, fontsize=8)
        ax.grid(axis="y", visible=False)
        save(fig, "fig_panel")

    methods = [r for r in a["methods"] if any(r[k] is not None for k in
                                              ("deterministic", "stochastic", "qsts_tau0", "qsts_drp_drc"))]
    if methods:
        fig, ax = plt.subplots(figsize=(6.3, 0.6 * len(methods) + 1.4))
        series = (("deterministic", "Deterministic (series point)", "s", OKABE_ITO["black"]),
                  ("stochastic", "Stochastic p10 (95 % CI)", "o", OKABE_ITO["vermillion"]),
                  ("qsts_tau0", "QSTS, zero tolerance", "v", OKABE_ITO["sky"]),
                  ("qsts_drp_drc", "QSTS, PRODIST DRP/DRC", "D", OKABE_ITO["blue"]),
                  ("qsts_en50160", "QSTS, EN 50160 weekly", "^", OKABE_ITO["orange"]))
        for i, r in enumerate(methods):
            for j, (key, label, marker, color) in enumerate(series):
                if r[key] is None:
                    continue
                yy = i + (j - 2) * 0.13
                ax.plot(r[key], yy, marker=marker, color=color, linestyle="none", markersize=5,
                        label=label if i == 0 else None)
                c = r["stochastic_ci"]
                if key == "stochastic" and c and c[0] is not None and c[1] is not None:
                    ax.plot([c[0], c[1]], [yy, yy], color=color, linewidth=1)
        ax.set_yticks(range(len(methods)), [short(r["network"]) for r in methods])
        ax.invert_yaxis()
        ax.set_xlabel("Hosting capacity, lambda (PV / nominal load)")
        ax.set_title("Three methods on the same data", fontsize=9)
        handles, labels = ax.get_legend_handles_labels()
        seen = dict(zip(labels, handles))
        ax.legend(seen.values(), seen.keys(), frameon=False, fontsize=7, loc="best")
        ax.grid(axis="y", visible=False)
        save(fig, "fig_methods")

    weekly = [r for r in a["weekly_series"] if r["criterion"] == PRIMARY and len(r["lambdas"]) >= 2]
    if weekly:
        fig, ax = plt.subplots(figsize=(6.3, 3.0))
        colors = [OKABE_ITO[c] for c in ("blue", "orange", "green", "vermillion", "purple", "sky", "black")]
        for r, color in zip(weekly, colors * 3):
            x = np.arange(1, len(r["lambdas"]) + 1)
            ax.plot(x, r["lambdas"], color=color, linewidth=1, marker=".", markersize=3, label=short(r["run"]))
            k = int(np.argmin(r["lambdas"]))
            ax.plot(x[k], r["lambdas"][k], marker="o", markersize=7, markerfacecolor="none", color=color)
        ax.set_xlabel("Compliance window with an exceedance (chronological)")
        ax.set_ylabel("Weekly capacity, lambda")
        ax.set_title("Weekly capacities under PRODIST DRP/DRC (circle = the week that sets the capacity)",
                     fontsize=9)
        ax.legend(frameon=False, fontsize=7, ncol=2)
        save(fig, "fig_weekly")

    sens = [r for r in a.get("sensitivity") or [] if r["effect"] is not None]
    factors = [f for f in ("pv_power_factor", "source_vm_pu", "block_average_min") if any(r["factor"] == f for r in sens)]
    if factors:
        titles = {"pv_power_factor": "PV power factor (inductive)", "source_vm_pu": "Source voltage (pu)",
                  "block_average_min": "Block average (min)"}
        fig, axes = plt.subplots(1, len(factors), figsize=(3.2 * len(factors), 2.9), squeeze=False)
        palette = [OKABE_ITO[c] for c in ("blue", "orange", "green", "vermillion", "purple", "sky", "black")]
        networks = sorted({r["network"] for r in sens if r["factor"] in factors})
        color_of = {net: palette[i % len(palette)] for i, net in enumerate(networks)}   # one colour per network
        handles: dict[str, object] = {}
        for ax, factor in zip(axes[0], factors):
            lines: dict[tuple[str, str], list[tuple[float, float]]] = {}
            for r in sens:
                if r["factor"] == factor:
                    lines.setdefault((r["network"], r["method"]), []).append(
                        (float(r["value"]), 100 * r["effect"]["relative"]))
            for (net, method), pts in sorted(lines.items()):
                pts.sort()
                label = f"{short(net)}, {'QSTS DRP/DRC' if method == 'qsts' else method}"
                (line,) = ax.plot([p[0] for p in pts], [p[1] for p in pts], "--" if method == "qsts" else "-",
                                  marker="D" if method == "qsts" else "o", markersize=3, color=color_of[net],
                                  linewidth=1)
                handles.setdefault(label, line)
            ax.axhline(0, color=OKABE_ITO["grey"], linewidth=0.8)
            ax.set_xlabel(titles[factor])
        axes[0][0].set_ylabel("Change of capacity vs base run (%)")
        fig.legend(handles.values(), handles.keys(), frameon=False, fontsize=6, loc="lower center",
                   bbox_to_anchor=(0.5, 1.0), ncol=min(4, len(handles)))
        save(fig, "fig_sensitivity")
    return written


# --------------------------------------------------------------------------- main
def analyze(results_dir: Path, protocol: dict | None, tolerance: float, seed: int,
            sensitivity_dir: Path | None = None, sensitivity_protocol: dict | None = None, *,
            n_boot: int = 2000, headline: set[tuple[str, str]] | None = None,
            rank_tau_threshold: float | None = None,
            rank_tau_source: str | None = None) -> tuple[dict, Records]:
    records = load_results(results_dir)
    groups = groups_of(protocol)
    panel = panel_table(records, groups, tolerance)
    methods = method_table(records, groups, tolerance)
    a = {
        "results_dir": str(results_dir), "tolerance": tolerance, "bootstrap_seed": seed,
        "inventory": inventory(records), "panel": panel, "methods": methods,
        "weekly": weekly_table(records, seed),
        "weekly_series": [{"run": run, "criterion": rec.criterion, "lambdas": list(rec.weekly_lambdas)}
                          for (run, method), rec in sorted(records.items())
                          if method == "qsts" and rec.weekly_lambdas and rec.block_average_min is None],
        "hypotheses": hypotheses(panel, methods, records, groups, tolerance),
        "source_files": file_hashes(results_dir),
    }
    a["statistical_reporting"] = statistical_reporting(records, groups, a["weekly"], a["hypotheses"], seed, n_boot,
                                                       headline or set(), tolerance)
    if is_br_protocol(protocol):
        a["hypotheses_br"] = hypotheses_br(records, protocol, tolerance, load_transformer_ratings(results_dir))
    if sensitivity_dir is not None and sensitivity_protocol is not None:
        sens = load_results(sensitivity_dir)
        a["sensitivity"] = sensitivity_table(sensitivity_protocol, sens, records, tolerance)
        a["ranking_stability"] = ranking_stability(a["sensitivity"], rank_tau_threshold, rank_tau_source)
        a["sensitivity_inventory"] = inventory(sens)
        a["sensitivity_files"] = file_hashes(sensitivity_dir)
    return a, records


def _protocol_for(results_dir: Path, explicit: str | None) -> dict | None:
    path = Path(explicit) if explicit else ROOT / "protocol" / f"{results_dir.name}.json"
    if not path.exists():
        if explicit:
            raise SystemExit(f"Protocol file {path} does not exist.")
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("results", help="Results directory of a protocol (e.g. data/protocol-v2).")
    p.add_argument("--protocol", default=None, help="Protocol file; default protocol/<results dir name>.json.")
    p.add_argument("--sensitivity", default=None, help="Results directory of the sensitivity protocol (v3).")
    p.add_argument("--sensitivity-protocol", default=None,
                   help="Its protocol file; default protocol/<sensitivity dir name>.json.")
    p.add_argument("--out", default=None, help="Output directory; default reports/<results dir name>.")
    p.add_argument("--tolerance", type=float, default=None,
                   help="Search resolution; default: the protocol's fixed_parameters.tolerance, else 0.01.")
    p.add_argument("--seed", type=int, default=0,
                   help="Seed of every bootstrap (weekly block bootstrap, iid scenario bootstrap) and of the "
                        "convergence curve.")
    p.add_argument("--rank-tau-threshold", type=float, default=None,
                   help="Kendall tau-b at or above which a ranking of the networks under a sensitivity is called "
                        "stable (-1 to 1); default: the rank_tau_threshold line of docs/HYPOTHESES.md, else no "
                        "verdict ('stability rule not frozen').")
    p.add_argument("--hypotheses", default=None, help="Hypotheses file read for rank_tau_threshold; "
                                                       "default docs/HYPOTHESES.md.")
    p.add_argument("--n-boot", type=int, default=2000,
                   help="Resamples of the iid scenario bootstrap and the convergence curve (at least 100); "
                        "the weekly block bootstrap keeps its own 2000.")
    p.add_argument("--readme", default=None,
                   help="README whose table 'Current numbers' defines the headline groups; default README.md.")
    p.add_argument("--check-n", action="store_true",
                   help="Print the FAIL list of the sample-size floors (n < 100 any group, n < 500 headline group, "
                        "n < 30 without caveat) and exit 1 when it is not empty.")
    p.add_argument("--figures", action="store_true", help="Also write fig_*.pdf/png (needs matplotlib).")
    args = p.parse_args(argv)

    results_dir = Path(args.results)
    if not results_dir.is_dir():
        raise SystemExit(f"{results_dir} is not a directory.")
    protocol = _protocol_for(results_dir, args.protocol)
    tolerance = args.tolerance or float(((protocol or {}).get("fixed_parameters") or {}).get("tolerance", 0.01))
    sens_dir = Path(args.sensitivity) if args.sensitivity else None
    sens_protocol = _protocol_for(sens_dir, args.sensitivity_protocol) if sens_dir else None
    if sens_dir is not None and sens_protocol is None:
        raise SystemExit("--sensitivity needs its protocol file (--sensitivity-protocol).")
    if args.n_boot < 100:
        raise SystemExit("--n-boot must be at least 100.")
    readme = Path(args.readme) if args.readme else ROOT / "README.md"
    if args.readme and not readme.is_file():
        raise SystemExit(f"README file {readme} does not exist.")
    headline = headline_runs(readme.read_text(encoding="utf-8")) if readme.is_file() else set()
    hyp_file = Path(args.hypotheses) if args.hypotheses else ROOT / "docs" / "HYPOTHESES.md"
    if args.hypotheses and not hyp_file.is_file():
        raise SystemExit(f"Hypotheses file {hyp_file} does not exist.")
    if args.rank_tau_threshold is not None and not -1.0 <= args.rank_tau_threshold <= 1.0:
        raise SystemExit("--rank-tau-threshold must lie in [-1, 1].")
    try:
        frozen = read_rank_tau_threshold(hyp_file)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    tau_threshold = args.rank_tau_threshold if args.rank_tau_threshold is not None else frozen
    tau_source = ("--rank-tau-threshold" if args.rank_tau_threshold is not None else str(hyp_file.name))
    a, records = analyze(results_dir, protocol, tolerance, args.seed, sens_dir, sens_protocol,
                         n_boot=args.n_boot, headline=headline, rank_tau_threshold=tau_threshold,
                         rank_tau_source=tau_source)

    out = Path(args.out) if args.out else ROOT / "reports" / results_dir.name
    out.mkdir(parents=True, exist_ok=True)
    write_csv(out / "results.csv", records)
    (out / "tables.md").write_text(render_markdown(a), encoding="utf-8")
    if a["statistical_reporting"]["convergence"]:
        write_convergence_csv(out / "convergence.csv", a["statistical_reporting"]["convergence"])
    if args.figures:
        a["figures"] = make_figures(a, out)
    (out / "analysis.json").write_text(json.dumps(a, indent=1, default=str) + "\n", encoding="utf-8")
    inv = a["inventory"]
    print(f"{inv['n_rows']} row(s), {inv['n_citable']} citable, {len(inv['not_citable'])} not citable; "
          f"wrote {out}")
    for x in (a.get("hypotheses_br") or {}).get("hypotheses", []):
        print(f"{x['id']}: {x['decision']}")
    if args.check_n:
        fails = (check_n_preconditions(headline, a["statistical_reporting"]["groups"])
                 + a["statistical_reporting"]["check_n_failures"])
        if fails:
            print(f"check-n: FAIL ({len(fails)})")
            for line in fails:
                print(f"  {line}")
            return 1
        gs = a["statistical_reporting"]["groups"]
        print(f"check-n: OK ({sum(g['kind'] == 'sampled' for g in gs)} sampled group(s) meet the floors, "
              f"{sum(g['kind'] == 'deterministic' for g in gs)} deterministic group(s) exempt; "
              "only groups present in the results directory are checked)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
