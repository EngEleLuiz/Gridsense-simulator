"""Pre-freeze dry check for protocol v6 (checklist item A8c): is the protocol ready to be frozen?

    python3 scripts/check_protocol_v6_ready.py --params owner_params.json
    python3 scripts/check_protocol_v6_ready.py --params owner_params.json --out check_report.json

The check expands ``protocol/protocol-v6.json`` (read only) with the owner's params exactly as
``scripts/build_protocol_v6.py`` does (it imports the builder's own functions), then looks for every reason the
expanded protocol could not be frozen and run. It runs no power flow, imports no solver entry point, and writes
nothing except the ``--out`` file the caller names. It never writes ``protocol/`` and never calls the main of the
builder or of the study runner. Exit codes: 0 ready; 1 not ready (the reasons are listed); 2 invalid input (the
params file or the protocol cannot be read or is not a JSON object, or an unknown option).

Checks, and the reason code each failure gets
---------------------------------------------
1. ``expansion``: the builder's ``validate_params``, ``merge_feeders`` and ``expand``. A ``BuildError`` (also a params
   file that breaks the builder's schema) is ``expansion_error`` with the builder's message; the checks that need no
   expansion still run. One exception: the builder's refusal of a duration criterion that a ``--nominal-pair``
   cannot take stops at the first run, so that single guard is replaced here and the refusals are collected by
   check 4 (the same resolution, every run listed).
2. ``owner_placeholders``: ``owner_placeholder``, with the JSON path and the kind (names only, never the text):
   ``params`` (the params file), ``protocol`` (the protocol file outside the slots the expansion fills from the
   params: ``description``, ``open_parameters``, ``freeze_checklist`` and ``status`` are not carried into the frozen
   file; the template slots ``args_template``, ``requires``, ``estimate_min``, ``factor.base_level`` and the
   feeder fields ``label``, ``mv_kv``, ``selection_rule``, ``exclusions`` are filled by the params, so a
   placeholder there is not a failure of the protocol file but of the expansion), ``merged_feeders``,
   ``expanded_runs`` and ``expanded_groups`` (what the builder would write). A protocol file that already holds
   ``runs`` (expanded, frozen) is scanned whole and its runs are used as they are.
3. ``cli_parse``: every expanded run, plus the tokens ``scripts/run_protocol.py`` appends (``--output-dir``,
   ``--run-label``, ``-v``), goes through ``parse_args`` of ``scripts/run_hosting_capacity_study.py`` (its parser and
   ``_validate_args``); a rejection (argparse exit, or a criterion file that cannot be read) is ``cli_parse_error``
   with the run name and the parser's message. Runs are parsed from the repository root, as the runner's
   subprocess is. The one deliberate difference: the two existence tests of ``_validate_args`` (``--bdgd-source``
   and ``--qsts-series`` exist) are answered "yes" here, so that the result does not depend on whether the data
   is on this machine; the same paths are checked by check 5 (``requires``), where a missing one is a finding of
   its own.
4. ``criterion_resolution``: for each run that parsed and has ``qsts`` in ``--methods``, ``--nominal-pair`` and a
   duration ``--qsts-criterion`` other than ``zero_tolerance``, ``for_nominal_pair`` (the call of the study
   runner) is applied; a ``ValueError`` is ``criterion_refused`` naming the run, the criterion and the pair.
   Every refused run is listed.
5. ``required_paths``: every path of every run's ``requires`` must exist under the repository root; a missing one
   is ``required_path_missing`` (the run name and the path), also on a machine that has no data.
6. ``manifests``: what the protocol and the manifests record. ``protocol-v6.json`` records, per feeder, only
   ``transformer_id``, ``lv_kv``, ``bdgd_source`` and ``source_label``; it records NO sha256 of a manifest file.
   Its one hash field per feeder that could be compared is absent, so the byte-level match cannot be checked and
   the reason ``manifest_hash_not_recorded`` is given for each feeder (a missing hash never counts as ready) unless
   ``--allow-unrecorded-manifest-hash`` is passed, which turns it into a ``not_checkable`` line of the report. The
   field that has to be added to each entry of ``feeders.list`` for the match to be checked is
   ``manifest_sha256``: when it is present it is compared with the SHA-256 of the manifest file's bytes after
   ``\\r\\n`` is replaced by ``\\n`` (nothing else is normalised), and a difference is ``manifest_mismatch``. The
   checks that the records allow, always made: a manifest under ``data-manifests/feeders`` of the same
   transformer id whose source distributor appears in the protocol's ``source_label``
   (``manifest_missing``, ``manifest_mismatch``), with the same ``lv_kv`` as the protocol; the manifest's recorded
   source SHA-256 is 64 lowercase hex characters (``manifest_source_hash_invalid``); the file name of
   ``bdgd_source`` equals ``path_name`` of the matching source of ``data-manifests/shortlist.json`` and that source
   has the same SHA-256 as the manifest (``manifest_mismatch``; ``not_checkable`` when there is no shortlist,
   because the feeder manifests do not record a path). The source's SHA-256 is NOT recomputed from the raw data.
   Feeders are named by the params' label (or by ``feeder-<8 hex of the sha256 of the id>``) in every message.
7. The report: runs per group, ``estimate_min`` per group and in total (counts and names only). Transformer ids never
   appear in the output: they are replaced by ``<transformer-id>`` in every text.

With ``--out FILE`` the same result is written as JSON (sorted keys, no timestamp): ``ready``, ``reasons``
(``code``, ``detail`` and the run, path or feeder it concerns), ``runs_per_group``, ``estimate_min`` (``total`` and
``per_group``), ``checks`` (name, status ``pass``, ``fail``, ``skipped`` or ``not_checkable``, number of findings)
and the SHA-256 of the protocol and params files. Two runs on the same inputs give identical bytes.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import io
import json
import os
import re
import sys
from pathlib import Path
from typing import Any, Iterator
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "simulator"))
sys.path.insert(0, str(ROOT / "scripts"))

import build_protocol_v6 as builder  # noqa: E402
import run_hosting_capacity_study as study  # noqa: E402
from build_protocol_v6 import BuildError  # noqa: E402
from gridsense_sim.hosting_capacity.duration import DURATION_CRITERIA, for_nominal_pair  # noqa: E402

DEFAULT_MANIFESTS = ROOT / "data-manifests" / "feeders"
PLACEHOLDER = builder.PLACEHOLDER
HEX64 = re.compile(r"[0-9a-f]{64}$")
CHECKS = ("expansion", "owner_placeholders", "cli_parse", "criterion_resolution", "required_paths", "manifests")
MANIFEST_HASH_FIELD = "manifest_sha256"
REDACTED = "<transformer-id>"

# Keys of the protocol file that the builder does not carry into the expanded file, and the slots it fills
# from the params: a placeholder there is not a placeholder of the protocol file (see the module docstring).
NOT_CARRIED = ("description", "open_parameters", "freeze_checklist", "status")
FEEDER_SLOTS = ("label", "mv_kv")
FEEDERS_SLOTS = ("selection_rule", "exclusions")
TEMPLATE_SLOTS = ("args_template", "requires", "estimate_min")


class InvalidInput(Exception):
    """The params file or the protocol cannot be read: exit 2, as the builder does."""


# --- small helpers ----------------------------------------------------------------------------------------------
def feeder_hash_label(tid: str) -> str:
    return "feeder-" + hashlib.sha256(str(tid).encode("utf-8")).hexdigest()[:8]


def redactor(ids: list[str]) -> Any:
    """A function that replaces every transformer id by a fixed text (longest first, so no id hides in another)."""
    ordered = sorted({str(i) for i in ids if str(i)}, key=lambda s: (-len(s), s))

    def redact(text: str) -> str:
        for tid in ordered:
            text = text.replace(tid, REDACTED)
        return text
    return redact


def read_json(path: Path, what: str) -> tuple[Any, str]:
    try:
        raw = path.read_bytes()
        return json.loads(raw), hashlib.sha256(raw).hexdigest()
    except (OSError, ValueError) as exc:
        raise InvalidInput(f"cannot read the {what} {path}: {exc}") from exc


@contextlib.contextmanager
def working_directory(path: Path) -> Iterator[None]:
    before = os.getcwd()
    os.chdir(path)
    try:
        yield
    finally:
        os.chdir(before)


# --- expansion --------------------------------------------------------------------------------------------------
def expand_all_runs(v6: dict, params: dict, feeders: list[dict]) -> tuple[list[dict], list[dict], list[dict]]:
    """The builder's ``expand``, with its first-refusal criterion guard replaced (check 4 lists every refusal)."""
    with mock.patch.object(builder, "_check_criterion_takes_pair", lambda *a, **k: None):
        runs, groups, not_expanded, _labels = builder.expand(v6, params, feeders)
    return runs, groups, not_expanded


def protocol_placeholders(v6: dict) -> list[tuple[str, str]]:
    """Placeholders of the protocol file outside the slots that the expansion fills from the params."""
    if "runs" in v6:                                   # already expanded: nothing is a slot
        return builder.find_placeholders(v6)
    doc = {k: v for k, v in v6.items() if k not in NOT_CARRIED}
    feeders = dict(doc.get("feeders", {}))
    for key in FEEDERS_SLOTS:
        feeders.pop(key, None)
    feeders["list"] = [{k: v for k, v in f.items() if k not in FEEDER_SLOTS} for f in feeders.get("list", [])]
    doc["feeders"] = feeders
    groups = []
    for g in doc.get("groups", []):
        g = dict(g)
        g["runs"] = [{k: v for k, v in t.items() if k not in TEMPLATE_SLOTS} for t in g.get("runs", [])]
        if isinstance(g.get("factor"), dict):
            g["factor"] = {k: v for k, v in g["factor"].items() if k != "base_level"}
        groups.append(g)
    doc["groups"] = groups
    return builder.find_placeholders(doc)


# --- study parser -----------------------------------------------------------------------------------------------
class _ExistingPath:
    """Stand-in for ``Path`` inside ``_validate_args``: the two existence tests answer yes (see check 3)."""

    def __init__(self, *parts: Any) -> None:
        self._path = Path(*parts)

    def exists(self) -> bool:
        return True

    def is_file(self) -> bool:
        return True

    def __getattr__(self, name: str) -> Any:
        return getattr(self._path, name)


def run_arguments(run: dict, protocol: dict) -> list[str]:
    """The argument list the study runner receives from ``scripts/run_protocol.py`` for this run."""
    out = protocol.get("output_dir", "data/protocol-v6")
    return [*run["args"], "--output-dir", str(out), "--run-label", f"{protocol.get('id', 'protocol-v6')}/{run['name']}", "-v"]


def parse_run(run: dict, protocol: dict, root: Path) -> tuple[Any, str | None]:
    """(namespace, None) when the study parser accepts the run, else (None, message). Never exits."""
    stderr = io.StringIO()
    try:
        with working_directory(root), contextlib.redirect_stderr(stderr), \
                mock.patch.object(study, "Path", _ExistingPath):
            return study.parse_args(run_arguments(run, protocol)), None
    except SystemExit as exc:
        if exc.code not in (None, 0) and not isinstance(exc.code, int):
            return None, str(exc.code)
        lines = [ln for ln in stderr.getvalue().splitlines() if ln.strip()]
        text = lines[-1] if lines else f"the parser exited with status {exc.code}"
        return None, text.split(": error: ", 1)[-1]
    except Exception as exc:                            # a criterion file that cannot be read, a plugin that refuses
        return None, f"{type(exc).__name__}: {exc}"


def refused_pair(args: Any) -> str | None:
    """The study runner's own test (``_study_records``): None when the criterion takes the pair, else the message."""
    if args.nominal_pair is None or "qsts" not in args.methods or args.qsts_criterion == "zero_tolerance":
        return None
    pair = tuple(int(v) for v in args.nominal_pair.split("/"))
    try:
        for_nominal_pair(DURATION_CRITERIA[args.qsts_criterion], builder.CRITERION_CHECK_NETWORK, pair)  # type: ignore[arg-type]
    except ValueError as exc:
        return f"criterion {args.qsts_criterion!r} with --nominal-pair {args.nominal_pair}: {exc}"
    return None


# --- manifests --------------------------------------------------------------------------------------------------
def _norm_sha256(raw: bytes) -> str:
    return hashlib.sha256(raw.replace(b"\r\n", b"\n")).hexdigest()


def check_manifests(feeders: list[dict], names: dict[str, str], folder: Path, allow_unrecorded: bool,
                    add: Any) -> str:
    """Checks 6. ``add(code, detail, **where)`` records a reason; returns the status of the check."""
    manifests: dict[str, list[tuple[bytes, dict]]] = {}
    unreadable = 0
    files = sorted(folder.glob("*.json")) if folder.is_dir() else []
    for path in files:
        try:
            raw = path.read_bytes()
            doc = json.loads(raw)
            manifests.setdefault(str(doc["feeder"]["id"]), []).append((raw, doc))
        except (OSError, ValueError, KeyError, TypeError):
            unreadable += 1
    if unreadable:
        add("manifest_unreadable", f"{unreadable} file(s) of the manifests folder are not manifests (invalid JSON or no feeder id)")
    shortlist: dict[str, dict] | None = None
    short_path = folder.parent / "shortlist.json"
    if short_path.is_file():
        try:
            shortlist = {s["label"]: s for s in json.loads(short_path.read_text(encoding="utf-8"))["sources"]}
        except (OSError, ValueError, KeyError, TypeError):
            add("manifest_unreadable", "the shortlist next to the manifests folder cannot be read")
    status = "pass"
    unrecorded_seen = path_unchecked = False
    for f in feeders:
        tid, who = str(f["transformer_id"]), names[str(f["transformer_id"])]
        by_id = manifests.get(tid, [])
        label_text = str(f.get("source_label", ""))
        found = [(raw, doc) for raw, doc in by_id if str(doc.get("source", {}).get("distributor", "\0")) in label_text]
        if not by_id:
            add("manifest_missing", f"no manifest of this feeder in the manifests folder ({len(files)} file(s) read)", feeder=who)
            continue
        if not found:
            add("manifest_mismatch", "no manifest of this transformer id has a source distributor named by the protocol's "
                                     "source_label", feeder=who)
            continue
        raw, doc = found[0]
        src = doc["source"]
        if src.get("lv_kv") != f.get("lv_kv"):
            add("manifest_mismatch", "lv_kv of the protocol differs from the one the manifest records for its source", feeder=who)
        for key in ("edition", "date"):
            if str(src.get(key, "\0")) not in label_text:
                add("manifest_mismatch", f"the protocol's source_label does not contain the {key} the manifest records", feeder=who)
        recorded = src.get("sha256")
        if not isinstance(recorded, str) or not HEX64.match(recorded):
            add("manifest_source_hash_invalid", "the manifest's recorded source sha256 is absent or not 64 lowercase hex characters",
                feeder=who)
        if shortlist is None:
            path_unchecked = True
        else:
            rec = shortlist.get(str(src.get("label")))
            if rec is None:
                add("manifest_mismatch", "the source of the manifest is not in the shortlist", feeder=who)
            else:
                if Path(str(f.get("bdgd_source", ""))).name != rec.get("path_name"):
                    add("manifest_mismatch", "the file name of the protocol's bdgd_source differs from the shortlist's path_name "
                                             "of this source", feeder=who)
                if rec.get("sha256") != recorded:
                    add("manifest_mismatch", "the manifest's source sha256 differs from the one of the shortlist", feeder=who)
        if MANIFEST_HASH_FIELD in f:
            want = f[MANIFEST_HASH_FIELD]
            if not isinstance(want, str) or not HEX64.match(want) or want != _norm_sha256(raw):
                add("manifest_mismatch", f"{MANIFEST_HASH_FIELD} of the protocol differs from the sha256 of the manifest file "
                                         "(bytes, CRLF read as LF)", feeder=who)
        elif allow_unrecorded:
            unrecorded_seen = True
        else:
            add("manifest_hash_not_recorded", f"the protocol records no sha256 of this feeder's manifest, so the byte-level "
                                              f"match cannot be checked; add the field feeders.list[].{MANIFEST_HASH_FIELD}",
                feeder=who)
    if unrecorded_seen or path_unchecked:
        status = "not_checkable"
    return status


# --- the check --------------------------------------------------------------------------------------------------
def check(protocol_path: Path, params_path: Path, root: Path, manifests: Path, allow_unrecorded: bool) -> dict:
    """Run every check; returns the result document (never writes, never exits)."""
    v6, protocol_sha = read_json(protocol_path, "protocol")
    params, params_sha = read_json(params_path, "params file")
    if not isinstance(v6, dict) or not isinstance(v6.get("feeders", {}).get("list"), list):
        raise InvalidInput(f"the protocol {protocol_path} must be a JSON object with feeders.list.")
    if not isinstance(params, dict):
        raise InvalidInput(f"the params file {params_path} must be a JSON object (schema: docstring of "
                           "scripts/build_protocol_v6.py).")
    feeders_in = v6["feeders"]["list"]
    ids = [str(f.get("transformer_id")) for f in feeders_in]
    param_ids = list(params["feeders"]) if isinstance(params.get("feeders"), dict) else []
    redact = redactor(ids + param_ids)
    reasons: list[dict] = []
    status: dict[str, str] = {}
    findings: dict[str, int] = {c: 0 for c in CHECKS}

    def add(code: str, detail: str, check_name: str | None = None, **where: str) -> None:
        reasons.append({"code": code, "detail": redact(detail), **{k: redact(v) for k, v in where.items()}})
        if check_name:
            findings[check_name] += 1

    # 1. expansion
    runs: list[dict] = []
    groups: list[dict] = []
    merged: list[dict] | None = None
    already_expanded = "runs" in v6
    if already_expanded:
        runs, merged = list(v6["runs"]), list(feeders_in)
        status["expansion"] = "pass"
    else:
        try:
            builder.validate_params(params, ids)
            merged = builder.merge_feeders(v6, params)
            runs, groups, _not_expanded = expand_all_runs(v6, params, merged)
            if v6["feeders"].get("count") != len(merged):
                raise BuildError(f"protocol feeders.count is {v6['feeders'].get('count')} but the list has {len(merged)} entries.")
            status["expansion"] = "pass"
        except BuildError as exc:
            runs = []
            add("expansion_error", str(exc), "expansion")
            status["expansion"] = "fail"
        except (KeyError, TypeError, AttributeError) as exc:
            runs = []
            add("expansion_error", f"the protocol or the params have an unexpected shape ({type(exc).__name__}: {exc})", "expansion")
            status["expansion"] = "fail"
    expanded = status["expansion"] == "pass"
    names = {str(f.get("transformer_id")): feeder_hash_label(str(f.get("transformer_id"))) for f in feeders_in}
    if merged is not None:
        for f in merged:
            if isinstance(f.get("label"), str) and PLACEHOLDER not in f["label"]:
                names[str(f["transformer_id"])] = f["label"]

    # 2. owner placeholders
    scans: list[tuple[str, list[tuple[str, str]]]] = [
        ("params", builder.find_placeholders(params)), ("protocol", protocol_placeholders(v6))]
    if expanded:
        scans += [("merged_feeders", builder.find_placeholders(merged)), ("expanded_groups", builder.find_placeholders(groups))]
    for kind, found in scans:
        for path, _text in found:
            add("owner_placeholder", f"a '{PLACEHOLDER}' placeholder remains ({kind})", "owner_placeholders", path=path, kind=kind)
    for i, run in enumerate(runs):
        for path, _text in builder.find_placeholders(run, f"$.runs[{i}]"):
            add("owner_placeholder", f"a '{PLACEHOLDER}' placeholder remains (expanded_runs)", "owner_placeholders",
                run=str(run.get("name", i)), path=path, kind="expanded_runs")
    status["owner_placeholders"] = "fail" if findings["owner_placeholders"] else "pass"

    # 3 and 4. study parser, criterion resolution
    if expanded:
        parsed: list[tuple[dict, Any]] = []
        for run in runs:
            args, error = parse_run(run, v6, root)
            if error is not None:
                add("cli_parse_error", error, "cli_parse", run=run["name"])
            else:
                parsed.append((run, args))
        for run, args in parsed:
            refusal = refused_pair(args)
            if refusal:
                add("criterion_refused", refusal, "criterion_resolution", run=run["name"])
        status["cli_parse"] = "fail" if findings["cli_parse"] else "pass"
        status["criterion_resolution"] = "fail" if findings["criterion_resolution"] else "pass"
        # 5. required paths
        for run in runs:
            for q in run.get("requires", []):
                if not isinstance(q, str) or not (root / q).exists():
                    add("required_path_missing", "a path of 'requires' does not exist under the repository root",
                        "required_paths", run=run["name"], path=str(q))
        status["required_paths"] = "fail" if findings["required_paths"] else "pass"
    else:
        for name in ("cli_parse", "criterion_resolution", "required_paths"):
            status[name] = "skipped"

    # 6. manifests
    def add_manifest(code: str, detail: str, **where: str) -> None:
        add(code, detail, "manifests", **where)

    status["manifests"] = check_manifests(feeders_in, names, manifests, allow_unrecorded, add_manifest)
    if findings["manifests"]:
        status["manifests"] = "fail"

    # 7. counts
    per_group: dict[str, int] = {}
    minutes: dict[str, float] = {}
    for run in runs:
        g = str(run.get("group"))
        per_group[g] = per_group.get(g, 0) + 1
        est = run.get("estimate_min")
        if isinstance(est, (int, float)) and not isinstance(est, bool):
            minutes[g] = minutes.get(g, 0) + est
    reasons.sort(key=lambda r: (r["code"], r.get("run", ""), r.get("feeder", ""), r.get("path", ""), r["detail"]))
    return {
        "ready": not reasons,
        "reasons": reasons,
        "runs_per_group": dict(sorted(per_group.items())),
        "runs_total": len(runs),
        "estimate_min": {"per_group": {g: round(v, 6) for g, v in sorted(minutes.items())},
                         "total": round(sum(minutes.values()), 6)},
        "checks": [{"check": c, "status": status[c], "findings": findings[c]} for c in CHECKS],
        "inputs": {"protocol_sha256": protocol_sha, "params_sha256": params_sha},
    }


def render_text(result: dict) -> str:
    lines = ["protocol v6 pre-freeze check (no power flow is run, nothing is written)", ""]
    for c in result["checks"]:
        lines.append(f"  {c['check']:<22s} {c['status']:<14s} {c['findings']} finding(s)")
    lines += ["", f"runs: {result['runs_total']}"]
    for g, n in result["runs_per_group"].items():
        lines.append(f"  {g}: {n} run(s), estimate_min {result['estimate_min']['per_group'].get(g, 0):g}")
    lines.append(f"estimate_min total: {result['estimate_min']['total']:g}")
    if any(c["status"] == "not_checkable" for c in result["checks"]):
        lines.append("not checkable (allowed by the flag, not a pass): the byte-level match of the manifests and/or the "
                     "source path.")
    lines.append("")
    if result["ready"]:
        lines.append("READY: no reason found.")
    else:
        lines.append(f"NOT READY: {len(result['reasons'])} reason(s)")
        for r in result["reasons"]:
            where = " ".join(f"{k}={r[k]}" for k in ("run", "feeder", "path", "kind") if k in r)
            lines.append(f"  [{r['code']}] {where + ': ' if where else ''}{r['detail']}")
    return "\n".join(lines) + "\n"


def render_json(result: dict) -> bytes:
    return (json.dumps(result, indent=1, sort_keys=True, ensure_ascii=True) + "\n").encode("ascii")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--params", type=Path, required=True, help="The owner's values (schema in scripts/build_protocol_v6.py).")
    p.add_argument("--protocol", type=Path, default=builder.V6_PATH, help="Default: protocol/protocol-v6.json (read only).")
    p.add_argument("--manifests", type=Path, default=DEFAULT_MANIFESTS,
                   help="Folder of the feeder manifests. Default: data-manifests/feeders (its shortlist.json is read from the parent).")
    p.add_argument("--root", type=Path, default=ROOT, help="Repository root that 'requires' paths are relative to (tests).")
    p.add_argument("--out", type=Path, default=None, metavar="FILE", help="Also write the result as deterministic JSON.")
    p.add_argument("--allow-unrecorded-manifest-hash", action="store_true",
                   help="Do not fail on manifest_hash_not_recorded: the protocol records no sha256 of the manifests, so the "
                        "byte-level match is reported as not checkable instead.")
    args = p.parse_args(argv)
    try:
        result = check(args.protocol, args.params, args.root, args.manifests, args.allow_unrecorded_manifest_hash)
    except InvalidInput as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    sys.stdout.write(render_text(result))
    if args.out is not None:
        try:
            args.out.write_bytes(render_json(result))
        except OSError as exc:
            print(f"error: cannot write {args.out}: {exc}", file=sys.stderr)
            return 2
    return 0 if result["ready"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
