"""The machine-readable protocol v7 draft: one explicit run per network and criterion, and its validation.

The draft JSON (``docs/drafts/protocol-v7-draft.json``) is built by ``scripts/build_protocol_v7_draft.py`` and executed by
``scripts/run_protocol_v7.py``. It holds no result value of any kind and no absolute path.

Document schema (``SCHEMA`` = ``gridsense-protocol-v7-draft/2``; keys sorted, ``indent=1``, LF, no timestamp)
-------------------------------------------------------------------------------------------------------------
``schema``, ``panel_id``, ``panel_sha256``, ``decision_date``, ``seed``, ``evaluator_version``, ``evaluator_sha256``
    the header; every run repeats ``panel_id``, ``seed``, ``evaluator_version`` and ``evaluator_sha256`` and must agree.
``runs``
    the list of run dicts below, in panel order (slot, then criterion).
``slots_without_run``
    ``[{"slot", "reason"}]``: slots that have no network to run yet (selection pending, or neither side ready).

Run dict (every key is required, no other key is allowed)
---------------------------------------------------------
``run_id``
    ``<network_key>.<criterion name>`` with every character outside ``A-Za-z0-9._-`` replaced by ``-``; stable and unique.
``network_key``, ``slot``
    the network to build (a key of the panel factories, or ``br_<id>`` for a Brazilian network) and its panel slot.
``source_decision``
    ``primary`` or ``fallback`` (European slot, as decided by readiness), ``fixed`` (protocol v6 network) or ``selection``
    (R-BR-10).
``criterion``
    exactly the fields the evaluator uses for that ``kind``. Deterministic: ``name``, ``kind``, ``v_min_pu``, ``v_max_pu``,
    ``duration_criterion`` (``null``), ``series`` (``null``), ``load_scale``, ``pv_power_factor``, ``tolerance``,
    ``max_line_loading_percent``, ``max_trafo_loading_percent``. Weekly (a duration criterion): ``name``, ``kind``,
    ``duration_criterion`` (its band and allowances are those of the named criterion, not of the run), ``series`` (the
    declared ``{"days", "resolution_minutes"}``, required), ``pv_power_factor``, ``tolerance``; the band, load scale and
    loading limits are not fields of a weekly run because the evaluator does not read them there.
``arm``
    ``{"role": "main" | "extra", "label", "rationale"}``; the main arm is the common 0.95 to 1.05 pu criterion that every
    network has, an extra arm is appended by ``benchmark_panel.extra_arms(decision)`` when that function exists.
``cross_check``
    ``{"status", "max_abs_dv_pu"}``: the OpenDSS cross-check of the network as decided (``NOT_RUN`` when it needs data that
    this machine does not hold).
``secondary_metric``
    ``SECONDARY_METRIC``, the same on every run: the exploratory capacity per limit family that the evaluator reports
    next to the combined capacity (``evaluation.limit_families.{voltage,thermal}``, each with ``status``,
    ``binding_constraint`` and, when ``ok``, ``lambda_max``). The draft declares it and never holds its values.
``panel_id``, ``seed``, ``evaluator_version``, ``evaluator_sha256``
    provenance, as in the header.
"""

from __future__ import annotations

import copy
import dataclasses
import json
import re
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from . import benchmark_panel
from .benchmark_arms import arm_config, arm_rationale
from .benchmark_evaluator import EVALUATOR_VERSION, LIMIT_FAMILIES, MAIN, CriterionConfig
from .hosting_capacity.duration import get_criterion
from .pathutil import absolute_path_in

SCHEMA = "gridsense-protocol-v7-draft/2"
BRAZIL_KEY_PREFIX = "br_"
SOURCE_DECISIONS = ("primary", "fallback", "fixed", "selection")
ARM_ROLES = ("main", "extra")
HEADER_FIELDS = ("schema", "panel_id", "panel_sha256", "decision_date", "seed", "evaluator_version", "evaluator_sha256",
                 "runs", "slots_without_run")
RUN_FIELDS = ("run_id", "network_key", "slot", "source_decision", "criterion", "arm", "cross_check", "panel_id", "seed",
              "evaluator_version", "evaluator_sha256", "secondary_metric")
SECONDARY_METRIC = {"name": "capacity_by_limit_family", "families": list(LIMIT_FAMILIES), "role": "exploratory"}
CRITERION_FIELDS = ("name", "kind", "v_min_pu", "v_max_pu", "duration_criterion", "series", "load_scale",
                    "pv_power_factor", "tolerance", "max_line_loading_percent", "max_trafo_loading_percent")
WEEKLY_CRITERION_FIELDS = ("name", "kind", "duration_criterion", "series", "pv_power_factor", "tolerance")
ARM_FIELDS = ("role", "label", "rationale")
CROSS_CHECK_FIELDS = ("status", "max_abs_dv_pu")
SERIES_FIELDS = ("days", "resolution_minutes")
RESULT_LIKE_KEYS = (*benchmark_panel.FORBIDDEN_RESULT_KEYS, "binding_constraint", "baseline_infeasible", "bounded",
                    "resolved", "lambda", "result", "results", "limit_families")
_RUN_ID_OK = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
_NUMBER = (int, float)


class DraftError(ValueError):
    """The protocol draft JSON is invalid; the message lists every problem."""


def make_run_id(network_key: str, criterion_name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]", "-", f"{network_key}.{criterion_name}")


def criterion_dict(config: CriterionConfig, series_declaration: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """The JSON form of a criterion: the fields the evaluator uses for its kind (see the module docstring).

    A weekly criterion carries the declared series instead of the series object.
    """
    d = dataclasses.asdict(config)
    d["series"] = dict(series_declaration) if (series_declaration and config.kind == "weekly") else None
    return {k: d[k] for k in (WEEKLY_CRITERION_FIELDS if config.kind == "weekly" else CRITERION_FIELDS)}


def criterion_from_dict(doc: Mapping[str, Any], series: Any = None) -> CriterionConfig:
    """Rebuild a :class:`CriterionConfig`; ``series`` is the object built from the declaration by the caller."""
    kwargs = {k: v for k, v in doc.items() if k != "series"}
    return CriterionConfig(**kwargs, series=series)


def network_key_for(decision: Mapping[str, Any]) -> str:
    """Network key of a decided European slot (``used_key``) or a resolved Brazilian slot (``br_<id>``)."""
    if "used_key" in decision:
        return str(decision["used_key"])
    if decision.get("id") is None:
        raise ValueError(f"slot {decision.get('slot')!r} has no network yet.")
    return f"{BRAZIL_KEY_PREFIX}{decision['id']}"


def _source_decision(decision: Mapping[str, Any]) -> str:
    return str(decision["used"]) if "used_key" in decision else ("fixed" if decision.get("origin") == "protocol-v6"
                                                                  else "selection")


def _cross_check(decision: Mapping[str, Any]) -> dict[str, Any]:
    if "used_key" in decision:
        side = decision["primary"] if decision["used"] == "primary" else decision["fallback"]
        cc = side["cross_check"]
        return {"status": str(cc["status"]), "max_abs_dv_pu": cc.get("max_abs_dv_pu")}
    return {"status": "NOT_RUN", "max_abs_dv_pu": None}


def _extra_criterion(arm: Mapping[str, Any]) -> tuple[dict[str, Any], str]:
    """``(criterion block, label)`` of an extra arm, built by ``benchmark_arms.arm_config`` (what the evaluator executes).

    An arm that names a duration criterion (``arm["criterion"]``, a key of the duration criteria) is run in the evaluator's
    weekly mode and the run states the series it requires, taken from that criterion (``window_days`` at
    ``reading_minutes``); no series data is put in the run. An arm without ``criterion`` is a plain band run in the
    deterministic mode. The arm's own ``kind`` is only its role marker (``extra``), never an evaluator mode.
    """
    duration = arm.get("criterion")
    if not duration:
        return criterion_dict(arm_config(dict(arm))), str(arm["name"])
    crit = get_criterion(str(duration))
    declaration = {"days": crit.window_days, "resolution_minutes": crit.reading_minutes}
    return criterion_dict(arm_config(dict(arm), kind="weekly"), declaration), str(duration)


def runs_for_decision(decision: Mapping[str, Any], panel: Mapping[str, Any], *, seed: str | None = None,
                      evaluator_sha256: str | None = None) -> list[dict[str, Any]]:
    """The explicit runs of one decided slot: the common main criterion first, then the extra arms of the panel module.

    ``decision`` is an entry of ``benchmark_panel.decide_slot`` (European) or of ``resolve_brazil`` (Brazilian). The extra
    arms come from ``benchmark_panel.extra_arms(decision)`` when that function exists, else there are none. Each arm is a
    mapping as returned by that function (``name``, ``band_min_pu``, ``band_max_pu``, ``kind == "extra"``, ``rationale``,
    optionally ``criterion``, the duration criterion; extra keys such as ``sources`` are tolerated).
    """
    key = network_key_for(decision)
    series = decision.get("series")
    seen_input = dict(decision)
    seen_input.setdefault("origin", "europe")
    seen_input["network_key"] = key
    criteria: list[tuple[dict[str, Any], dict[str, Any]]] = [
        (criterion_dict(MAIN, series), {"role": "main", "label": "common_band", "rationale": None})]
    extra = getattr(benchmark_panel, "extra_arms", None)
    for arm in (extra(seen_input) if callable(extra) else None) or ():
        block, label = _extra_criterion(arm)
        criteria.append((block, {"role": "extra", "label": label, "rationale": arm_rationale(arm)}))
    return [{
        "run_id": make_run_id(key, crit["name"]), "network_key": key, "slot": str(decision["slot"]),
        "source_decision": _source_decision(decision), "criterion": crit, "arm": arm, "cross_check": _cross_check(decision),
        "panel_id": str(panel["panel_id"]), "seed": seed, "evaluator_version": EVALUATOR_VERSION,
        "evaluator_sha256": evaluator_sha256, "secondary_metric": copy.deepcopy(SECONDARY_METRIC),
    } for crit, arm in criteria]


def assemble_draft(panel: Mapping[str, Any], panel_sha256: str, seed: str, evaluator_sha256: str,
                   decisions: Sequence[Mapping[str, Any]], brazil: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """The whole draft document; validates it before returning (a draft that does not validate is never written)."""
    runs: list[dict[str, Any]] = []
    unrun: list[dict[str, str]] = []
    for d in decisions:
        if d["slot_filled"]:
            runs += runs_for_decision(d, panel, seed=seed, evaluator_sha256=evaluator_sha256)
        else:
            unrun.append({"slot": str(d["slot"]), "reason": "neither side of the slot is ready (see the markdown draft)"})
    for b in brazil:
        if b.get("id") is None:
            unrun.append({"slot": str(b["slot"]), "reason": "R-BR-10 selection manifest not present"})
        else:
            runs += runs_for_decision(b, panel, seed=seed, evaluator_sha256=evaluator_sha256)
    doc = {"schema": SCHEMA, "panel_id": str(panel["panel_id"]), "panel_sha256": panel_sha256,
           "decision_date": str(panel["decision_date"]), "seed": seed, "evaluator_version": EVALUATOR_VERSION,
           "evaluator_sha256": evaluator_sha256, "runs": runs, "slots_without_run": unrun}
    validate_draft(doc)
    return doc


# ------------------------------------------------------------------------------------------------ validation
def _walk_strings(obj: Any, path: str = "$"):
    if isinstance(obj, str):
        yield path, obj
    elif isinstance(obj, Mapping):
        for k, v in obj.items():
            yield from _walk_strings(k, f"{path}.<key>")
            yield from _walk_strings(v, f"{path}.{k}")
    elif isinstance(obj, (list, tuple)):
        for i, v in enumerate(obj):
            yield from _walk_strings(v, f"{path}[{i}]")


def _walk_keys(obj: Any, path: str = "$"):
    if isinstance(obj, Mapping):
        for k, v in obj.items():
            yield path, str(k)
            yield from _walk_keys(v, f"{path}.{k}")
    elif isinstance(obj, (list, tuple)):
        for i, v in enumerate(obj):
            yield from _walk_keys(v, f"{path}[{i}]")


def _fields(obj: Any, expected: Sequence[str], where: str, problems: list[str]) -> bool:
    if not isinstance(obj, dict):
        problems.append(f"{where}: must be an object")
        return False
    problems += [f"{where}: unknown field '{k}'" for k in obj if k not in expected]
    problems += [f"{where}: missing field '{k}'" for k in expected if k not in obj]
    return all(k in obj for k in expected)          # unknown fields are reported but do not hide nested problems


def _check_criterion(c: Any, where: str, problems: list[str]) -> None:
    weekly = isinstance(c, dict) and c.get("kind") == "weekly"
    if not _fields(c, WEEKLY_CRITERION_FIELDS if weekly else CRITERION_FIELDS, where, problems):
        return
    if not (isinstance(c["name"], str) and c["name"]):
        problems.append(f"{where}: name must be a non-empty string")
    if c["kind"] not in ("deterministic", "weekly"):
        problems.append(f"{where}: kind must be 'deterministic' or 'weekly'")
    numeric = ("pv_power_factor", "tolerance") if weekly else ("v_min_pu", "v_max_pu", "load_scale", "pv_power_factor",
                                                               "tolerance", "max_line_loading_percent", "max_trafo_loading_percent")
    for k in numeric:
        if isinstance(c[k], bool) or not isinstance(c[k], _NUMBER):
            problems.append(f"{where}: {k} must be a number")
    if not weekly and all(isinstance(c[k], _NUMBER) and not isinstance(c[k], bool) for k in ("v_min_pu", "v_max_pu")) \
            and not c["v_min_pu"] < c["v_max_pu"]:
        problems.append(f"{where}: v_min_pu must be below v_max_pu")
    if c["kind"] == "weekly" and not c["duration_criterion"]:
        problems.append(f"{where}: a weekly criterion needs duration_criterion")
    if c["kind"] == "weekly" and c["series"] is None:
        problems.append(f"{where}: a weekly criterion must declare the series it needs")
    if c["duration_criterion"] is not None and not isinstance(c["duration_criterion"], str):
        problems.append(f"{where}: duration_criterion must be null or a string")
    s = c["series"]
    if s is not None and not (isinstance(s, dict) and set(s) == set(SERIES_FIELDS)):
        problems.append(f"{where}: series must be null or {{days, resolution_minutes}}")
    if c["kind"] == "deterministic" and s is not None:
        problems.append(f"{where}: a deterministic criterion declares no series")


def draft_problems(doc: Any) -> list[str]:
    """Every problem of a parsed draft (empty when valid)."""
    problems: list[str] = []
    if not _fields(doc, HEADER_FIELDS, "draft", problems):
        return problems
    if doc["schema"] != SCHEMA:
        problems.append(f"draft: schema must be '{SCHEMA}'")
    for k in ("panel_sha256", "evaluator_sha256"):
        if not (isinstance(doc[k], str) and re.fullmatch(r"[0-9a-f]{64}", doc[k])):
            problems.append(f"draft: {k} must be 64 hex characters")
    for k in ("panel_id", "decision_date", "seed", "evaluator_version"):
        if not (isinstance(doc[k], str) and doc[k]):
            problems.append(f"draft: {k} must be a non-empty string")
    runs = doc["runs"]
    if not isinstance(runs, list) or not runs:
        problems.append("draft: runs must be a non-empty list")
        runs = []
    ids: dict[str, int] = {}
    main_networks: set[str] = set()
    networks: set[str] = set()
    for i, r in enumerate(runs):
        where = f"runs[{i}]"
        if not _fields(r, RUN_FIELDS, where, problems):
            continue
        rid = r["run_id"]
        if not (isinstance(rid, str) and _RUN_ID_OK.match(rid)):
            problems.append(f"{where}: run_id must match [A-Za-z0-9][A-Za-z0-9._-]*")
        else:
            where = f"run '{rid}'"
            ids[rid] = ids.get(rid, 0) + 1
        for k in ("network_key", "slot"):
            if not (isinstance(r[k], str) and r[k]):
                problems.append(f"{where}: {k} must be a non-empty string")
        if r["source_decision"] not in SOURCE_DECISIONS:
            problems.append(f"{where}: source_decision must be one of {', '.join(SOURCE_DECISIONS)}")
        _check_criterion(r["criterion"], f"{where}.criterion", problems)
        if isinstance(r["criterion"], dict) and isinstance(r["network_key"], str) and isinstance(rid, str) \
                and isinstance(r["criterion"].get("name"), str) \
                and rid != make_run_id(r["network_key"], r["criterion"]["name"]):
            problems.append(f"{where}: run_id is not derived from network_key and criterion name")
        arm = r["arm"]
        if _fields(arm, ARM_FIELDS, f"{where}.arm", problems):
            if arm["role"] not in ARM_ROLES:
                problems.append(f"{where}.arm: role must be 'main' or 'extra'")
            elif arm["role"] == "main" and isinstance(r["network_key"], str):
                main_networks.add(r["network_key"])
        if isinstance(r["network_key"], str):
            networks.add(r["network_key"])
        _fields(r["cross_check"], CROSS_CHECK_FIELDS, f"{where}.cross_check", problems)
        if r["secondary_metric"] != SECONDARY_METRIC:
            problems.append(f"{where}: secondary_metric differs from the declared metric")
        for k in ("panel_id", "seed", "evaluator_version", "evaluator_sha256"):
            if r[k] != doc[k]:
                problems.append(f"{where}: {k} differs from the header")
    problems += [f"duplicate run_id '{k}' ({n} times)" for k, n in ids.items() if n > 1]
    problems += [f"network '{n}' has no main criterion run" for n in sorted(networks - main_networks)]
    unrun = doc["slots_without_run"]
    if not isinstance(unrun, list) or not all(isinstance(u, dict) and set(u) == {"slot", "reason"} for u in unrun):
        problems.append("draft: slots_without_run must be a list of {slot, reason}")
    for path, key in _walk_keys(doc):
        if key in RESULT_LIKE_KEYS:
            problems.append(f"{path}.{key}: a result-like key must not appear in the draft")
    for path, text in _walk_strings(doc):
        if absolute_path_in(text):
            problems.append(f"{path}: an absolute path must not appear in the draft (use paths relative to the repository)")
    return problems


def validate_draft(doc: Any) -> None:
    """Raise :class:`DraftError` listing every problem of the draft (duplicate run ids, unknown or missing fields, no main
    criterion for a network, result-like keys, absolute paths)."""
    problems = draft_problems(doc)
    if problems:
        raise DraftError("invalid protocol draft: " + "; ".join(problems))


def dumps_draft(doc: Mapping[str, Any]) -> bytes:
    """Deterministic bytes: sorted keys, indent 1, ASCII, LF, trailing newline, no timestamp."""
    return (json.dumps(doc, sort_keys=True, indent=1, ensure_ascii=True) + "\n").encode("ascii")


def write_draft(path: str | Path, doc: Mapping[str, Any]) -> None:
    validate_draft(doc)
    Path(path).write_bytes(dumps_draft(doc))


def load_draft(path: str | Path) -> tuple[dict[str, Any], str]:
    """Parse and validate a draft file; returns the document and the SHA-256 of its bytes."""
    import hashlib

    raw = Path(path).read_bytes()
    try:
        doc = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise DraftError(f"{Path(path).name} is not valid JSON ({exc.msg}); regenerate it with "
                         "scripts/build_protocol_v7_draft.py.") from exc
    validate_draft(doc)
    return doc, hashlib.sha256(raw).hexdigest()


__all__ = ["BRAZIL_KEY_PREFIX", "DraftError", "SCHEMA", "absolute_path_in", "assemble_draft", "criterion_dict",
           "criterion_from_dict", "draft_problems", "dumps_draft", "load_draft", "make_run_id", "network_key_for",
           "runs_for_decision", "validate_draft", "write_draft"]
