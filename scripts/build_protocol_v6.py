"""Expand the partially filled protocol v6 into a runs list (checklist item A8c).

    python3 scripts/build_protocol_v6.py --params owner_params.json
    python3 scripts/build_protocol_v6.py --params owner_params.json --check protocol/protocol-v6.expanded.json

Input: ``protocol/protocol-v6.json`` (``--protocol``), whose groups Q to X hold per-feeder run templates
(``runs[].per_feeder``, ``name_template``, ``args_template``, ``requires``, ``baseline``), and a SEPARATE
JSON file of the owner's values (``--params``). Output: ``--out`` (default
``protocol/protocol-v6.expanded.json``), a runs list in the format of ``protocol/protocol-v5.json`` (``group``,
``name``, ``args``, ``estimate_min``, ``backend`` and, for sweeps, ``factor`` and ``baseline``; ``requires`` is
added as in the templates). This script never writes ``protocol/protocol-v6.json`` nor any
``protocol-v<N>.json``, and runs no power flow. Freezing the expanded file is the owner's decision.

Expansion rules
---------------
* ``{feeder}`` is the feeder label of the params file; ``{level}`` is one level of the group's
  ``factor.levels`` (the level equal to ``factor.base_level`` is dropped: it is the base run). Levels are
  written with two decimals when they are floats (``0.10``, ``1.00``) and as integers otherwise, as in v5.
* Placeholders in an ``args_template`` are filled by the option that precedes them: ``--bdgd-source``,
  ``--bdgd-transformer`` and ``--bdgd-lv-kv`` from the protocol's feeder list; ``--bdgd-source-label`` likewise;
  ``--bdgd-mv-kv`` from ``params.feeders``; ``--bdgd-load-factor``, ``--bdgd-vk-percent``, ``--load-scale``,
  ``--qsts-series`` from the params. A placeholder after any other option is an error: nothing is guessed.
* ``keep_bdgd_ids`` true appends ``--bdgd-keep-ids`` after ``--bdgd-source-label``.
* Voltage band. Every DETERMINISTIC run of a feeder carries ``--nominal-pair`` with the pair of that feeder's
  secondary kV (0.22 -> 127/220, 0.38 -> 220/380; any other kV is refused). The one exception is a template
  with ``"nominal_pair": null`` (group Q, phase-neutral arm), which is kept without the option as the template
  says. A template that names a pair must name the feeder's pair. A group with ``feeder_subset`` "380/220 V
  feeders only" (group Q) is expanded for the feeders of that pair only.
* Stochastic and QSTS runs (groups T and R) are NOT given a band by default: the expansion is the one of every
  earlier version, byte for byte. With the params key ``pair_for_estimators`` true they get the feeder's
  ``--nominal-pair`` too (same value as the deterministic runs; a template with ``"nominal_pair": null`` is still
  left without it). A QSTS run whose duration criterion cannot take the pair (``for_nominal_pair`` of
  ``hosting_capacity/duration.py``: a precarious band whose adequate edge differs from the pair's) is a
  ``BuildError`` naming the run and the criterion; it is never dropped or passed on silently.
* Runs that do not carry the option are NOT given a band by this script. Their criterion is listed per feeder
  pair under ``criteria_by_pair`` of the output, read from the code, and the open points are in
  ``docs/PROTOCOL_V6_PLAN.md``.
* The output is written only when no ``<OWNER`` text remains in it. Otherwise the script exits 2 and lists them.

Params file (JSON object; every key required except the optional one below, no other key accepted, no defaults)
-----------------------------------------------------------------------------------------------------------------
``schema_version``  1
``selection_rule``  string, fills ``feeders.selection_rule`` (the A8b rule and the commit that fixes it)
``exclusions``      string, fills ``feeders.exclusions``
``feeders``         object keyed by the ``transformer_id`` of every entry of the protocol's feeder list (no more,
                    no fewer); each value is ``{"label": str, "mv_kv": number}``. The label is unique and made of
                    letters, digits, ``.``, ``_`` and ``-`` (it enters the run names). ``mv_kv`` is the primary kV.
``bdgd_load_factor``   number in (0, 1], for ``--bdgd-load-factor``
``bdgd_vk_percent``    number > 0, for ``--bdgd-vk-percent``
``load_scale``         number > 0: the operating point of groups S and T and the base level of group V
``keep_bdgd_ids``      true or false
``qsts_series``        the documented per-consumer series of group R, in one of three forms:
                       * a path (string): the one series used by the group R runs of every feeder;
                       * null (or an empty object): group R is not expanded and is listed under
                         ``groups_not_expanded`` (H-BR2 reported as untested);
                       * an object keyed by the ``transformer_id`` of the feeders, each value a non-empty path
                         (string) or null: the path is added to the ``requires`` and to ``--qsts-series`` of the
                         group R runs of THAT feeder only. A key that is not a transformer_id of the feeder list is
                         an error. A feeder with no entry, or with null, has its group R runs not expanded and is
                         listed under ``groups_not_expanded`` with its feeder label (no default, no other feeder's
                         file is reused).
``estimate_min``       object keyed by the ``name_template`` of every expanded template (exactly those), each value a
                       number > 0 or an object ``{feeder label: number > 0}`` covering every feeder of the template
``pair_for_estimators``  OPTIONAL, true or false (anything else is an error); default false, and absent means false.
                       True adds ``--nominal-pair`` of the feeder to the stochastic runs (group T) and the QSTS runs
                       (group R), as the deterministic runs already have it; false or absent leaves them as before.
                       It changes the runs of a protocol: the owner decides it before the freeze
                       (``docs/PROTOCOL_V6_PLAN.md``, gaps 7 to 9). It is recorded in ``owner_parameters`` only when true.

A file in the protocol's feeder list or the params that disagrees with a value already filled in the protocol
is an error, not an override.

Exit codes: 0 built (and written, or equal to the ``--check`` file); 1 ``--check`` differs or the file is missing;
2 invalid input, refusal to write, or placeholders remain.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import math
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "simulator"))

from gridsense_sim.hosting_capacity.duration import DURATION_CRITERIA, for_nominal_pair  # noqa: E402
from gridsense_sim.hosting_capacity.limits import FRAMEWORKS, PRODIST_M8_BT_BY_NOMINAL  # noqa: E402

PROTOCOL_ID = "protocol-v6"
STATUS = "expanded from the partially filled protocol-v6 / not frozen"
V6_PATH = ROOT / "protocol" / "protocol-v6.json"
DEFAULT_OUT = ROOT / "protocol" / "protocol-v6.expanded.json"
FROZEN_NAME = re.compile(r"protocol-v\d+\.json$")        # names this script refuses to write
PLACEHOLDER = "<OWNER"
BACKEND = "pandapower"
SCHEMA_VERSION = 1
LABEL = re.compile(r"[A-Za-z0-9._-]+$")
PLAN = "docs/PROTOCOL_V6_PLAN.md"

# Secondary kV -> nominal pair (phase-neutral V, line-line V). Only these two are Brazilian systems of the v6
# feeders; a kV outside the table is refused. The pair must be a key of limits.PRODIST_M8_BT_BY_NOMINAL, which
# is also what the study script's --nominal-pair accepts.
PAIR_BY_LV_KV: dict[float, tuple[int, int]] = {0.22: (127, 220), 0.38: (220, 380)}

# Option that precedes a placeholder -> where its value comes from.
FEEDER_OPTIONS = {"--bdgd-source": "bdgd_source", "--bdgd-transformer": "transformer_id",
                  "--bdgd-lv-kv": "lv_kv", "--bdgd-source-label": "source_label", "--bdgd-mv-kv": "mv_kv"}
PARAM_OPTIONS = {"--bdgd-load-factor": "bdgd_load_factor", "--bdgd-vk-percent": "bdgd_vk_percent",
                 "--load-scale": "load_scale", "--qsts-series": "qsts_series"}

PARAM_KEYS = ("schema_version", "selection_rule", "exclusions", "feeders", "bdgd_load_factor", "bdgd_vk_percent",
              "load_scale", "keep_bdgd_ids", "qsts_series", "estimate_min")
OPTIONAL_PARAM_KEYS = ("pair_for_estimators",)
# Any registered network name does for the criterion check: the framework is fixed to prodist_m8_bt, so the pair
# alone decides the band (the study script checks with the name of the network it builds).
CRITERION_CHECK_NETWORK = "cigre_lv"


class BuildError(Exception):
    """Invalid input, or a refusal to write: the message says what to change."""


# --- helpers ----------------------------------------------------------------------------------------------------
def pair_text(pair: tuple[int, int]) -> str:
    return f"{pair[0]}/{pair[1]}"


def pair_for_lv_kv(lv_kv: Any, who: str) -> tuple[int, int]:
    """Nominal pair of a secondary kV; refuses rather than guesses."""
    if isinstance(lv_kv, str) and lv_kv.startswith(PLACEHOLDER):
        raise BuildError(f"{who}: lv_kv is still a placeholder; fill it in protocol/protocol-v6.json before expanding.")
    pair = PAIR_BY_LV_KV.get(lv_kv) if isinstance(lv_kv, (int, float)) and not isinstance(lv_kv, bool) else None
    if pair is None or pair not in PRODIST_M8_BT_BY_NOMINAL:
        raise BuildError(f"{who}: lv_kv {lv_kv!r} has no nominal pair (known: "
                         f"{', '.join(f'{k} kV -> {pair_text(v)}' for k, v in sorted(PAIR_BY_LV_KV.items()))}). "
                         "Refusing to guess a band; extend PAIR_BY_LV_KV with the Annex 8.A pair of this system, "
                         "or remove the feeder.")
    return pair


def _number(params: dict, key: str, lo_open: float = 0.0, hi: float | None = None) -> float:
    v = params[key]
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v <= lo_open \
            or (hi is not None and v > hi):
        bound = f"> {lo_open:g}" + (f" and <= {hi:g}" if hi is not None else "")
        raise BuildError(f"params key {key!r} must be a finite number {bound}, got {v!r}.")
    return v


def _text(params: dict, key: str) -> str:
    v = params[key]
    if not isinstance(v, str) or not v.strip() or PLACEHOLDER in v:
        raise BuildError(f"params key {key!r} must be a non-empty string without '{PLACEHOLDER}', got {v!r}.")
    return v


def fmt_value(v: float) -> str:
    return str(v)


def fmt_level(v: float) -> str:
    """Integers as integers, floats with two decimals (as the v5 names and arguments)."""
    if isinstance(v, int):
        return str(v)
    if round(v, 2) != v:
        raise BuildError(f"level {v!r} needs more than two decimals; the name and argument format has two.")
    return f"{v:.2f}"


def _is_placeholder(v: Any) -> bool:
    return isinstance(v, str) and v.startswith(PLACEHOLDER)


def find_placeholders(node: Any, path: str = "$") -> list[tuple[str, str]]:
    """Every (json path, text) whose string contains ``<OWNER``."""
    found: list[tuple[str, str]] = []
    if isinstance(node, str):
        if PLACEHOLDER in node:
            found.append((path, node))
    elif isinstance(node, dict):
        for k in sorted(node):
            found += find_placeholders(node[k], f"{path}.{k}")
    elif isinstance(node, list):
        for i, v in enumerate(node):
            found += find_placeholders(v, f"{path}[{i}]")
    return found


# --- params -----------------------------------------------------------------------------------------------------
def _is_path(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip()) and PLACEHOLDER not in value


def series_of(params: dict, feeder: dict) -> str | None:
    """QSTS series of one feeder: the single path, or the entry of its transformer_id (None: no series)."""
    series = params["qsts_series"]
    return series.get(feeder["transformer_id"]) if isinstance(series, dict) else series


def validate_params(params: Any, transformer_ids: list[str]) -> dict:
    """Check the params file against the schema in the module docstring; return it unchanged."""
    if not isinstance(params, dict):
        raise BuildError("the params file must be a JSON object (see the docstring of scripts/build_protocol_v6.py).")
    missing = [k for k in PARAM_KEYS if k not in params]
    if missing:
        raise BuildError(f"params file lacks key(s) {missing}; every key is required and has no default.")
    unknown = sorted(set(params) - set(PARAM_KEYS) - set(OPTIONAL_PARAM_KEYS))
    if unknown:
        raise BuildError(f"params file has unknown key(s) {unknown}; known keys: {list(PARAM_KEYS)} "
                         f"and the optional {list(OPTIONAL_PARAM_KEYS)}.")
    if "pair_for_estimators" in params and not isinstance(params["pair_for_estimators"], bool):
        raise BuildError(f"params key 'pair_for_estimators' must be true or false, got {params['pair_for_estimators']!r}.")
    if params["schema_version"] != SCHEMA_VERSION:
        raise BuildError(f"params key 'schema_version' must be {SCHEMA_VERSION}, got {params['schema_version']!r}.")
    _text(params, "selection_rule")
    _text(params, "exclusions")
    _number(params, "bdgd_load_factor", hi=1.0)
    _number(params, "bdgd_vk_percent")
    _number(params, "load_scale")
    if not isinstance(params["keep_bdgd_ids"], bool):
        raise BuildError(f"params key 'keep_bdgd_ids' must be true or false, got {params['keep_bdgd_ids']!r}.")
    series = params["qsts_series"]
    if isinstance(series, dict):
        unknown_ids = sorted(set(series) - set(transformer_ids))
        if unknown_ids:
            raise BuildError(f"params.qsts_series has key(s) {unknown_ids} that are not transformer ids of the protocol "
                             f"feeder list {sorted(transformer_ids)}; name each feeder by its transformer_id.")
        for tid, path in series.items():
            if path is not None and not _is_path(path):
                raise BuildError(f"params.qsts_series[{tid!r}] must be a non-empty path string or null, got {path!r}.")
    elif series is not None and not _is_path(series):
        raise BuildError(f"params key 'qsts_series' must be a path string, an object keyed by transformer_id or null, "
                         f"got {series!r}.")
    feeders = params["feeders"]
    if not isinstance(feeders, dict):
        raise BuildError("params key 'feeders' must be an object keyed by transformer_id.")
    if sorted(feeders) != sorted(transformer_ids):
        raise BuildError(f"params.feeders keys {sorted(feeders)} must be exactly the transformer ids of the protocol "
                         f"feeder list {sorted(transformer_ids)}: missing {sorted(set(transformer_ids) - set(feeders))}, "
                         f"unknown {sorted(set(feeders) - set(transformer_ids))}.")
    labels = []
    for tid, entry in feeders.items():
        if not isinstance(entry, dict) or sorted(entry) != ["label", "mv_kv"]:
            raise BuildError(f"params.feeders[{tid!r}] must be exactly {{\"label\": str, \"mv_kv\": number}}, got {entry!r}.")
        if not isinstance(entry["label"], str) or not LABEL.match(entry["label"]):
            raise BuildError(f"params.feeders[{tid!r}].label {entry['label']!r} must be letters, digits, '.', '_' or '-'.")
        _number({"mv_kv": entry["mv_kv"]}, "mv_kv")
        labels.append(entry["label"])
    if len(set(labels)) != len(labels):
        raise BuildError(f"params feeder labels must be unique, got {labels}.")
    if not isinstance(params["estimate_min"], dict):
        raise BuildError("params key 'estimate_min' must be an object keyed by name_template.")
    return params


def merge_feeders(v6: dict, params: dict) -> list[dict]:
    """The feeder list with label and mv_kv from the params (never over a value already in the protocol)."""
    feeders = []
    for f in v6["feeders"]["list"]:
        tid = f["transformer_id"]
        merged = dict(f)
        for key, value in (("label", params["feeders"][tid]["label"]), ("mv_kv", params["feeders"][tid]["mv_kv"])):
            if _is_placeholder(f.get(key)):
                merged[key] = value
            elif f.get(key) != value:
                raise BuildError(f"feeder {tid}: protocol has {key}={f.get(key)!r} but params say {value!r}; "
                                 "a filled value is not overridden. Change one of the two files.")
        merged["nominal_pair"] = pair_text(pair_for_lv_kv(f["lv_kv"], f"feeder {tid}"))
        feeders.append(merged)
    return feeders


# --- expansion --------------------------------------------------------------------------------------------------
def option_values(args: list[str], option: str) -> list[str]:
    """Tokens that follow ``option`` up to the next ``--`` token."""
    if option not in args:
        return []
    out = []
    for tok in args[args.index(option) + 1:]:
        if tok.startswith("--"):
            break
        out.append(tok)
    return out


def _fill_args(template: list[str], feeder: dict, params: dict, where: str) -> list[str]:
    args: list[str] = []
    for i, tok in enumerate(template):
        if not _is_placeholder(tok):
            args.append(tok)
            continue
        option = template[i - 1] if i else ""
        if option in FEEDER_OPTIONS:
            value = feeder[FEEDER_OPTIONS[option]]
        elif option in PARAM_OPTIONS:
            value = series_of(params, feeder) if option == "--qsts-series" else params[PARAM_OPTIONS[option]]
        else:
            raise BuildError(f"{where}: placeholder after {option!r} has no source in this builder: {tok[:90]}")
        if _is_placeholder(value) or value is None:
            raise BuildError(f"{where}: the value for {option} is not filled ({value!r}).")
        args.append(value if isinstance(value, str) else fmt_value(value))
    return args


def _subset_pair(group: dict) -> tuple[int, int] | None:
    text = group.get("feeder_subset")
    if text is None:
        return None
    m = re.fullmatch(r"(\d+)/(\d+) V feeders only", text)
    if not m:
        raise BuildError(f"group {group['group']}: unsupported feeder_subset {text!r}; this builder reads "
                         "'<LL>/<PN> V feeders only'.")
    return tuple(sorted((int(m.group(1)), int(m.group(2)))))  # type: ignore[return-value]


def _group_levels(group: dict, params: dict) -> tuple[list[Any], Any]:
    fac = group["factor"]
    base = fac["base_level"]
    if _is_placeholder(base):
        if fac["name"] != "load_scale":
            raise BuildError(f"group {group['group']}: base_level placeholder of factor {fac['name']!r} has no source.")
        base = params["load_scale"]
    levels = [lv for lv in fac["levels"] if not (isinstance(base, (int, float)) and math.isclose(lv, base, abs_tol=1e-9))]
    return levels, base


def _estimate(params: dict, template: dict, label: str, where: str) -> Any:
    if template["name_template"] not in params["estimate_min"]:
        raise BuildError(f"params.estimate_min lacks template {template['name_template']!r}; give one number per "
                         "template, no default.")
    est = params["estimate_min"][template["name_template"]]
    if isinstance(est, dict):
        if label not in est:
            raise BuildError(f"params.estimate_min[{template['name_template']!r}] lacks feeder {label!r} ({where}).")
        est = est[label]
    if isinstance(est, bool) or not isinstance(est, (int, float)) or not math.isfinite(est) or est <= 0:
        raise BuildError(f"params.estimate_min for {where} must be a number > 0, got {est!r}.")
    return est


def expand(v6: dict, params: dict, feeders: list[dict]) -> tuple[list[dict], list[dict], list[dict], dict[str, str]]:
    """Return (runs, expanded group metadata, groups not expanded, feeder label of each run name)."""
    runs: list[dict] = []
    groups_out: list[dict] = []
    not_expanded: list[dict] = []
    used_templates: set[str] = set()
    label_of: dict[str, str] = {}
    for group in v6["groups"]:
        gname = group["group"]
        subset = _subset_pair(group)
        gfeeders = [f for f in feeders if subset is None or f["nominal_pair"] == pair_text(subset)]
        needs_series = any("--qsts-series" in t["args_template"] for t in group["runs"])
        if needs_series and not params["qsts_series"]:                        # null, or an empty object
            not_expanded.append({"group": gname, "reason": "params.qsts_series is null: no documented per-consumer "
                                 "series; the group is reported as untested, with this reason"})
            continue
        if needs_series:
            for f in [f for f in gfeeders if series_of(params, f) is None]:
                not_expanded.append({"group": gname, "feeder": f["label"],
                                     "reason": f"params.qsts_series has no series for feeder {f['transformer_id']} "
                                               f"({f['label']}): its runs of this group are not expanded and are "
                                               "reported as untested, with this reason"})
            gfeeders = [f for f in gfeeders if series_of(params, f) is not None]
            if not gfeeders:
                continue
        levels, base = _group_levels(group, params) if "factor" in group else ([None], None)
        before = len(runs)
        for tpl in group["runs"]:
            if not tpl.get("per_feeder"):
                raise BuildError(f"group {gname}: template {tpl['name_template']!r} is not per_feeder; "
                                 "this builder expands per-feeder templates only.")
            used_templates.add(tpl["name_template"])
            for feeder in gfeeders:
                for level in levels:
                    runs.append(_make_run(group, tpl, feeder, level, base, params))
                    label_of[runs[-1]["name"]] = feeder["label"]
        groups_out.append({**{k: copy.deepcopy(v) for k, v in group.items() if k != "runs"},
                           "n_runs": len(runs) - before,
                           **({"factor": {**group["factor"], "base_level": base, "levels": levels}} if levels != [None] else {})})
    stale = sorted(set(params["estimate_min"]) - used_templates)
    if stale:
        raise BuildError(f"params.estimate_min has key(s) {stale} that match no expanded template; known: {sorted(used_templates)}.")
    missing = sorted(used_templates - set(params["estimate_min"]))
    if missing:
        raise BuildError(f"params.estimate_min lacks template(s) {missing}; give one number per template, no default.")
    names = [r["name"] for r in runs]
    dup = sorted({n for n in names if names.count(n) > 1})
    if dup:
        raise BuildError(f"duplicate run names {dup}: labels or name templates collide.")
    for r in runs:
        base_run = r.get("baseline", {}).get("run")
        if base_run is not None and base_run not in names:
            raise BuildError(f"run {r['name']} names baseline {base_run!r}, which is not in the expanded runs.")
    return runs, groups_out, not_expanded, label_of


def _make_run(group: dict, tpl: dict, feeder: dict, level: Any, base: Any, params: dict) -> dict:
    label = feeder["label"]
    sub = {"feeder": label, **({"level": fmt_level(level)} if level is not None else {})}
    name = tpl["name_template"].format(**sub)
    args = _fill_args(tpl["args_template"], feeder, params, f"run {name}")
    args = [a.format(**sub) if "{" in a else a for a in args]
    if params["keep_bdgd_ids"]:
        if "--bdgd-source-label" not in args:
            raise BuildError(f"run {name}: keep_bdgd_ids is true but the template has no --bdgd-source-label to follow.")
        at = args.index("--bdgd-source-label") + 2
        args[at:at] = ["--bdgd-keep-ids"]
    _apply_pair(args, tpl, feeder, name, params.get("pair_for_estimators", False))
    run: dict[str, Any] = {"group": group["group"], "name": name, "args": args,
                           "estimate_min": _estimate(params, tpl, label, f"run {name}"), "backend": BACKEND}
    if "factor" in group:
        run["factor"] = {"name": group["factor"]["name"], "value": level, "base_value": base}
    if "baseline" in tpl:
        run["baseline"] = {k: (v.format(feeder=label) if isinstance(v, str) else v) for k, v in tpl["baseline"].items()}
    requires = [feeder["bdgd_source"] if _is_placeholder(r) else r for r in tpl.get("requires", [])]
    if "--qsts-series" in args:
        requires.append(series_of(params, feeder))
    if requires:
        run["requires"] = requires
    if "criterion" in tpl:
        run["criterion"] = tpl["criterion"]
    return run


def _check_criterion_takes_pair(args: list[str], feeder: dict, name: str) -> None:
    """A QSTS run with --nominal-pair: refuse, before the run exists, a criterion the pair cannot be applied to."""
    if "--qsts-criterion-file" in args:
        raise BuildError(f"run {name}: pair_for_estimators is true but the run reads --qsts-criterion-file, which this "
                         "builder cannot check against the pair; use a built-in --qsts-criterion or set "
                         "pair_for_estimators to false.")
    given = option_values(args, "--qsts-criterion")
    criterion = given[0] if given else "zero_tolerance"
    if criterion == "zero_tolerance":                     # classic QSTS: the study script takes the pair's band as is
        return
    pair = tuple(int(v) for v in feeder["nominal_pair"].split("/"))
    try:
        for_nominal_pair(DURATION_CRITERIA[criterion], CRITERION_CHECK_NETWORK, pair)    # type: ignore[arg-type]
    except (KeyError, ValueError) as exc:
        raise BuildError(f"run {name}: criterion {criterion!r} cannot take --nominal-pair {feeder['nominal_pair']} "
                         f"(feeder {feeder['label']}, pair_for_estimators is true): {exc} Change the criterion of the "
                         "template, or set pair_for_estimators to false.") from exc


def _apply_pair(args: list[str], tpl: dict, feeder: dict, name: str, pair_estimators: bool = False) -> None:
    """Give a deterministic run its feeder's --nominal-pair, unless the template deliberately has none.

    With ``pair_estimators`` the stochastic and QSTS runs follow the same rules.
    """
    methods = option_values(args, "--methods")
    has = "--nominal-pair" in args
    takes_pair = methods == ["deterministic"] or (pair_estimators and methods in (["stochastic"], ["qsts"]))
    if not takes_pair:
        if has:
            raise BuildError(f"run {name}: --nominal-pair on a {methods} run; the study script accepts it for "
                             "deterministic runs only here (stochastic and QSTS runs take it with the params key "
                             "pair_for_estimators true).")
        return
    if option_values(args, "--framework") != ["prodist_m8_bt"]:
        raise BuildError(f"run {name}: --nominal-pair needs --framework prodist_m8_bt; the template has "
                         f"{option_values(args, '--framework')}.")
    if "nominal_pair" in tpl and tpl["nominal_pair"] is None:
        if has:
            raise BuildError(f"run {name}: template says nominal_pair null but its args carry --nominal-pair.")
        return
    if has:
        given = option_values(args, "--nominal-pair")
        if given != [feeder["nominal_pair"]] or tpl.get("nominal_pair") not in (None, feeder["nominal_pair"]):
            raise BuildError(f"run {name}: template pair {given} / {tpl.get('nominal_pair')!r} differs from "
                             f"the pair {feeder['nominal_pair']} of feeder {feeder['label']} (secondary {feeder['lv_kv']} kV).")
    if methods == ["qsts"]:
        _check_criterion_takes_pair(args, feeder, name)
    if not has:
        args += ["--nominal-pair", feeder["nominal_pair"]]


# --- criteria of the runs that cannot take --nominal-pair --------------------------------------------------------
def criteria_by_pair(feeders: list[dict], runs: list[dict], label_of: dict[str, str]) -> dict[str, Any]:
    """Per feeder pair: its band, and the criterion each run WITHOUT --nominal-pair applies (listed, not chosen)."""
    fw = FRAMEWORKS["prodist_m8_bt"]
    out: dict[str, Any] = {}
    for pair in sorted({f["nominal_pair"] for f in feeders}):
        pn, ll = (int(x) for x in pair.split("/"))
        band = PRODIST_M8_BT_BY_NOMINAL[(pn, ll)]
        entry: dict[str, Any] = {
            "feeders": [f["label"] for f in feeders if f["nominal_pair"] == pair],
            "pair_band": {"v_min_pu": band.v_min_pu, "v_max_pu": band.v_max_pu, "regulatory": band.regulatory,
                          "source": band.source, "applied_by": "deterministic runs with --nominal-pair " + pair},
            "runs_without_nominal_pair": [],
            "status": f"open: no choice made here; see {PLAN}, runner gaps 7 to 10",
        }
        for r in runs:
            if "--nominal-pair" in r["args"] or label_of[r["name"]] not in entry["feeders"]:
                continue
            methods = option_values(r["args"], "--methods")
            item: dict[str, Any] = {"group": r["group"], "run": r["name"], "method": methods[0]}
            if methods == ["qsts"]:
                crit = DURATION_CRITERIA[option_values(r["args"], "--qsts-criterion")[0]]
                item["criterion_applied"] = {
                    "kind": "duration criterion, fixed band on a 220 V base, independent of the pair",
                    "name": crit.name, "adequate_lo_pu": crit.adequate_lo_pu, "adequate_hi_pu": crit.adequate_hi_pu,
                    "critical_lo_pu": crit.critical_lo_pu, "critical_hi_pu": crit.critical_hi_pu,
                    "allowed_fractions": {"upper_precarious": crit.upper_precarious_max,
                                          "upper_critical": crit.upper_critical_max,
                                          "lower_precarious": crit.lower_precarious_max,
                                          "lower_critical": crit.lower_critical_max}}
                item["framework_limits_also_read"] = {"framework": fw.name, "v_min_pu": fw.v_min_pu, "v_max_pu": fw.v_max_pu}
            else:
                item["criterion_applied"] = {
                    "kind": "framework band without nominal pair (the legacy band)" if methods == ["stochastic"]
                    else "framework band without nominal pair, by the template's own design",
                    "framework": fw.name, "v_min_pu": fw.v_min_pu, "v_max_pu": fw.v_max_pu}
            entry["runs_without_nominal_pair"].append(item)
        out[pair] = entry
    return out


# --- document ---------------------------------------------------------------------------------------------------
def build(v6: dict, params: dict, v6_sha: str, params_sha: str) -> dict:
    """The expanded protocol (not yet checked for placeholders)."""
    ids = [f["transformer_id"] for f in v6["feeders"]["list"]]
    params = validate_params(params, ids)
    feeders = merge_feeders(v6, params)
    runs, groups, not_expanded, label_of = expand(v6, params, feeders)
    meta = v6["feeders"]
    doc = {k: copy.deepcopy(v) for k, v in v6.items()
           if k not in ("groups", "open_parameters", "description", "freeze_checklist", "status", "feeders", "frozen")}
    doc.update({
        "id": PROTOCOL_ID,
        "status": STATUS,
        "frozen": False,
        "description": ("Protocol v6 for the frozen H-BR hypotheses, expanded from the partially filled "
                        "protocol/protocol-v6.json and the owner's params file by scripts/build_protocol_v6.py. NOT "
                        "frozen: no frozen hash, no results. Deterministic runs carry the --nominal-pair of their "
                        "feeder; the criterion of the runs that cannot is listed in criteria_by_pair, not chosen."),
        "freeze_checklist": [
            "read criteria_by_pair and record each open point of docs/PROTOCOL_V6_PLAN.md as accepted or resolved",
            "save the result as protocol/protocol-v6.json, commit it alone, and record its SHA-256 and the group "
            "mapping in a new deviation-log row of docs/HYPOTHESES.md",
        ],
        "source": {"protocol": "protocol/protocol-v6.json", "protocol_sha256": v6_sha, "params_sha256": params_sha,
                   "builder": "scripts/build_protocol_v6.py"},
        "feeders": {"count": meta["count"], "expansion": meta["expansion"], "exclusions": params["exclusions"],
                    "selection_rule": params["selection_rule"], "list": feeders},
        "owner_parameters": {**{k: params[k] for k in ("bdgd_load_factor", "bdgd_vk_percent", "load_scale",
                                                        "keep_bdgd_ids", "qsts_series", "estimate_min")},
                             **({"pair_for_estimators": True} if params.get("pair_for_estimators") else {})},
        "groups": groups,
        "groups_not_expanded": not_expanded,
        "criteria_by_pair": criteria_by_pair(feeders, runs, label_of),
        "runs": runs,
    })
    if meta["count"] != len(feeders):
        raise BuildError(f"protocol feeders.count is {meta['count']} but the list has {len(feeders)} entries.")
    return doc


def render(protocol: dict) -> bytes:
    """Deterministic bytes: sorted keys, one-space indent, LF, ASCII."""
    return (json.dumps(protocol, indent=1, sort_keys=True, ensure_ascii=True) + "\n").encode("ascii")


def generate(protocol_path: Path, params_path: Path) -> bytes:
    """Bytes of the expanded protocol; raises BuildError on bad input or remaining placeholders."""
    try:
        raw = protocol_path.read_bytes()
        v6 = json.loads(raw)
    except (OSError, ValueError) as exc:
        raise BuildError(f"cannot read the protocol {protocol_path}: {exc}") from exc
    try:
        praw = params_path.read_bytes()
        params = json.loads(praw)
    except (OSError, ValueError) as exc:
        raise BuildError(f"cannot read the params file {params_path}: {exc}. Schema: docstring of "
                         "scripts/build_protocol_v6.py.") from exc
    doc = build(v6, params, hashlib.sha256(raw).hexdigest(), hashlib.sha256(praw).hexdigest())
    left = find_placeholders(doc)
    if left:
        lines = "\n".join(f"  {p}: {t[:100]}" for p, t in left)
        raise BuildError(f"refusing to write: {len(left)} '{PLACEHOLDER}' placeholder(s) remain in the result; "
                         f"fill them in protocol/protocol-v6.json or extend the params:\n{lines}")
    return render(doc)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--params", type=Path, required=True, help="The owner's values (schema in the script docstring).")
    p.add_argument("--protocol", type=Path, default=V6_PATH, help="Default: protocol/protocol-v6.json (read only).")
    p.add_argument("--out", type=Path, default=DEFAULT_OUT, help="Default: protocol/protocol-v6.expanded.json")
    p.add_argument("--check", type=Path, default=None, metavar="FILE",
                   help="Build in memory and compare with FILE byte for byte; write nothing.")
    args = p.parse_args(argv)
    try:
        if args.check is None:
            if FROZEN_NAME.search(args.out.name) or args.out.resolve() == args.protocol.resolve():
                raise BuildError(f"refusing to write {args.out}: protocol-v<N>.json names and the input protocol are "
                                 "never overwritten. Freezing the expansion is the owner's decision.")
        data = generate(args.protocol, args.params)
    except BuildError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if args.check is not None:
        if not args.check.exists() or args.check.read_bytes() != data:
            print(f"{args.check} differs from the generated protocol: rebuild with scripts/build_protocol_v6.py", file=sys.stderr)
            return 1
        print(f"{args.check} is up to date")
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
