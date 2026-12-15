#!/usr/bin/env python3
"""Rank candidate BDGD low-voltage networks and write manifests only (checklist item A8b, DRAFT rule).

For every source in a sources file (one BDGD release per distributor) the script lists the distribution
transformers, builds the quality report of the candidate networks with the existing ``gridsense_sim.bdgd``
reader and builder (nothing is saved: no network file, no sidecar), applies the DRAFT admission rule of
``docs/BDGD.md`` ("Selection of the Brazilian feeders"), ranks the admitted candidates in a fixed order and
selects a shortlist that spans enough distributors (or regions) and has pairwise different transformer
ratings. It writes JSON manifests, and only under ``--out``: no coordinates, loads, customer names or any
measured value, only identifiers, ranks, pass/fail per criterion and quality counters.

Sources file (JSON list; relative paths are resolved against the folder of this file)::

    [{"label": "dist-a-2024", "distributor": "A", "region": "south", "edition": "SIGR_V11",
      "date": "2024-12-31", "path": "raw/dist_a.gdb"}, ...]

``mv_kv`` and ``lv_kv`` may be added per source (the defaults are ``--mv-kv`` and ``--lv-kv``), as may
``schema`` (a JSON file overriding layer and column names, see ``gridsense-bdgd inspect --schema``).

There is no silent default secondary voltage: the real releases mix 0.22, 0.23, 0.254 and 0.38 kV. The LV level of
a source is, in order, its own ``lv_kv``, ``--lv-kv``, ``--assume-lv-kv`` (recorded as assumed), else the source
is refused (not built, not ranked; the reason is in ``sources[].refusal`` and in the top-level
``refused_sources`` of ``shortlist.json``, and is printed to stderr; it is also the first of ``reasons`` when no
shortlist results). The manifests always show the dominant
transformer secondary voltage (``TEN_LIN_SE``) of each source next to the level that was used.

``--min-per-class N`` (default 0 = off, the output is then byte-identical to a run without the option) asks for at
least N selected feeders in every secondary-voltage class, the class of a feeder being the ``lv_kv`` resolved for its
source as above. Only when N > 0 are the extra keys written (``min_per_class`` in ``shortlist.json``, ``lv_kv`` in
``selected``, ``min_per_class`` in each feeder manifest). See ``select`` for the exact semantics.

Exit code: 0 a valid shortlist was written, 1 no valid shortlist exists or the minimum per class cannot be met (the
manifests still say why), 2 bad arguments or an unreadable source.

    python scripts/bdgd_shortlist.py --sources data/raw/bdgd_sources.json --mv-kv 13.8 --load-factor 0.45 \\
        --vk-percent 4.5
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path

import pandas as pd

from gridsense_sim.bdgd import BdgdSchema, BuildOptions, build_lv_network, list_transformers, read_tables
from gridsense_sim.bdgd.builder import BdgdBuildError
from gridsense_sim.bdgd.reader import BdgdReadError, read_layer, to_number

MANIFEST_VERSION = 1
DEFAULT_OUT = Path("data-manifests")
DIR_HASH_METHOD = ("sha256 over the files of the directory in the order of their sorted relative POSIX paths; "
                   "for each file the bytes of: relative path (UTF-8), 0x00, file content, 0x00")
FILE_HASH_METHOD = "sha256 of the file bytes"
SOURCE_KEYS = {"label", "distributor", "region", "edition", "date", "path", "mv_kv", "lv_kv", "schema"}
REQUIRED_SOURCE_KEYS = ("label", "distributor", "edition", "date", "path")
QUALITY_CRITERIA = ("single_transformer", "build_ok", "no_error_issue", "voltage_level_supported",
                    "min_consumers", "max_dropped_load_share", "max_island_share", "max_loops",
                    "max_zero_length_share", "max_voltage_mismatch_share", "max_missing_geometry_share")
COUNTER_KEYS = ("rated_kva", "consumers_with_energy", "loads", "lines", "lv_buses", "consumers_not_in_network",
                "dropped_load_share", "disconnected_nodes_removed", "island_share", "independent_loops",
                "zero_length_branches", "zero_length_share", "self_loop_branches_dropped",
                "voltage_code_mismatch", "voltage_mismatch_share", "missing_geometry", "missing_geometry_share",
                "geometry_checked", "impedance_from_equipment", "voltage_level")
CANDIDATE_KEYS = ("source", "distributor", "region", "id", "rank", "admitted", "criteria", "counters", "issues")
ISSUE_KEYS = ("code", "severity", "count")


@dataclass(frozen=True)
class Thresholds:
    """DRAFT thresholds of the selection rule; every one is a proposal and a command-line parameter."""

    min_consumers: int = 30
    max_dropped_load_share: float = 0.02
    max_island_share: float = 0.10
    max_loops: int = 0
    max_zero_length_share: float = 0.05
    max_voltage_mismatch_share: float = 0.05
    max_missing_geometry_share: float = 0.05
    preferred_consumers: int = 100
    per_rating: int = 5
    feeders: int = 3
    min_groups: int = 2
    diversity_by: str = "distributor"


@dataclass(frozen=True)
class Source:
    label: str
    distributor: str
    edition: str
    date: str
    path: Path
    region: str | None = None
    mv_kv: float | None = None
    lv_kv: float | None = None
    schema: Path | None = None


class ShortlistError(ValueError):
    """Bad input: the message says what to change."""


# --- sources and hashes --------------------------------------------------------------------------------------

def hash_source(path: Path) -> tuple[str, str, int]:
    """(sha256 hex, method, file count) of a file, or of a directory such as a ``.gdb`` (see DIR_HASH_METHOD)."""
    digest = hashlib.sha256()
    if path.is_file():
        files = [(None, path)]
        method = FILE_HASH_METHOD
    else:
        files = sorted(((p.relative_to(path).as_posix(), p) for p in path.rglob("*") if p.is_file()),
                       key=lambda item: item[0])
        method = DIR_HASH_METHOD
    for rel, p in files:
        if rel is not None:
            digest.update(rel.encode("utf-8") + b"\0")
        with p.open("rb") as fh:                                  # chunks: bounded memory on a large .gdb
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                digest.update(chunk)
        if rel is not None:
            digest.update(b"\0")
    return digest.hexdigest(), method, len(files)


def load_sources(spec: Path, diversity_by: str) -> list[Source]:
    try:
        raw = json.loads(spec.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ShortlistError(f"cannot read the sources file {spec}: {exc}") from exc
    if not isinstance(raw, list) or not raw:
        raise ShortlistError(f"{spec} must hold a non-empty JSON list of source objects.")
    sources: list[Source] = []
    for i, item in enumerate(raw):
        if not isinstance(item, dict):
            raise ShortlistError(f"{spec}: entry {i} is not an object.")
        unknown = sorted(set(item) - SOURCE_KEYS)
        missing = [k for k in REQUIRED_SOURCE_KEYS if not item.get(k)]
        if diversity_by == "region" and not item.get("region"):
            missing.append("region (needed by --diversity-by region)")
        if unknown or missing:
            raise ShortlistError(f"{spec}: entry {i}: unknown key(s) {unknown}, missing key(s) {missing}.")
        try:
            date.fromisoformat(str(item["date"]))
        except ValueError as exc:
            raise ShortlistError(f"{spec}: entry {i}: date must be ISO YYYY-MM-DD, got {item['date']!r}.") from exc
        base = spec.parent
        path = (base / item["path"]).resolve() if not Path(item["path"]).is_absolute() else Path(item["path"])
        if not path.exists():
            raise ShortlistError(f"{spec}: entry {i}: source {item['path']!r} does not exist.")
        schema = (base / item["schema"]) if item.get("schema") else None
        if schema is not None and not schema.is_file():
            raise ShortlistError(f"{spec}: entry {i}: schema file {item['schema']!r} does not exist "
                                 f"(resolved against {base}); fix the path or drop the key.")
        sources.append(Source(label=str(item["label"]), distributor=str(item["distributor"]),
                              edition=str(item["edition"]), date=str(item["date"]), path=path,
                              region=str(item["region"]) if item.get("region") else None,
                              mv_kv=item.get("mv_kv"), lv_kv=item.get("lv_kv"), schema=schema))
    labels = [s.label for s in sources]
    if len(set(labels)) != len(labels):
        raise ShortlistError(f"{spec}: source labels must be unique, got {sorted(labels)}.")
    return sorted(sources, key=lambda s: (s.distributor, s.label))


# --- candidates ----------------------------------------------------------------------------------------------

def _shared_node_transformers(tables: dict[str, pd.DataFrame], schema: BdgdSchema) -> set[str]:
    """Transformers owning an LV segment that shares a node with a segment of another transformer."""
    seg = tables[schema.lv_segments]
    link = seg[schema.transformer_link].astype(str)
    nodes = pd.concat([pd.DataFrame({"node": seg[schema.node_from].astype(str), "tr": link}),
                       pd.DataFrame({"node": seg[schema.node_to].astype(str), "tr": link})])
    nodes = nodes[nodes["node"] != ""].drop_duplicates()
    owners = nodes.groupby("node")["tr"].nunique()
    shared = set(owners[owners > 1].index)
    return set(nodes.loc[nodes["node"].isin(shared), "tr"])


def _issue_count(report, code: str) -> int:
    return sum(i.count for i in report.quality.issues if i.code == code)


def _ratio(num: float, den: float) -> float:
    return round(float(num) / float(den), 6) if den else 0.0


def evaluate(tables: dict[str, pd.DataFrame], schema: BdgdSchema, tid: str, rated_kva: float, options: BuildOptions,
             th: Thresholds, single_transformer: bool) -> tuple[dict, dict, list[dict], str]:
    """Build one candidate and return (criteria, counters, issues, build error text).

    The builder runs in memory only; its network and report are dropped after the counters are read.
    """
    criteria: dict[str, bool | None] = {name: None for name in QUALITY_CRITERIA}
    criteria["single_transformer"] = single_transformer
    counters: dict = {k: None for k in COUNTER_KEYS}
    counters["rated_kva"] = round(float(rated_kva), 3)
    try:
        _, report = build_lv_network(tables, tid, options, schema)
    except BdgdBuildError as exc:
        criteria["build_ok"] = False
        return criteria, counters, [], str(exc)
    c, stats = report.counts, report.quality.stats
    lines, buses, loads = c["lines"], c["lv_buses"], c["loads"]
    removed = c["disconnected_nodes_removed"]
    counters.update({
        "consumers_with_energy": int(stats["consumers_with_energy"]), "loads": int(loads), "lines": int(lines),
        "lv_buses": int(buses), "consumers_not_in_network": int(c["consumers_not_in_network"]),
        "dropped_load_share": round(float(c["dropped_load_share"]), 6),
        "disconnected_nodes_removed": int(removed), "island_share": _ratio(removed, buses + removed),
        "independent_loops": int(c["independent_loops"]), "zero_length_branches": int(c["zero_length_branches"]),
        "zero_length_share": _ratio(c["zero_length_branches"], lines),
        "self_loop_branches_dropped": int(c["self_loop_branches_dropped"]),
        "voltage_code_mismatch": _issue_count(report, "CONSUMER_VOLTAGE_CODE_MISMATCH"),
        "voltage_mismatch_share": _ratio(_issue_count(report, "CONSUMER_VOLTAGE_CODE_MISMATCH"), loads),
        "missing_geometry": _issue_count(report, "MISSING_GEOMETRY"),
        "missing_geometry_share": _ratio(_issue_count(report, "MISSING_GEOMETRY"), lines + 1),
        "geometry_checked": bool(stats["geometry_checked"]),
        "impedance_from_equipment": _issue_count(report, "TRANSFORMER_IMPEDANCE_FROM_EQUIPMENT") > 0,
        "voltage_level": stats.get("voltage_level"),
    })
    criteria.update({
        "build_ok": True,
        "no_error_issue": not report.quality.has_errors,
        "voltage_level_supported": stats.get("voltage_level") is not None,
        "min_consumers": counters["consumers_with_energy"] >= th.min_consumers,
        "max_dropped_load_share": counters["dropped_load_share"] <= th.max_dropped_load_share,
        "max_island_share": counters["island_share"] <= th.max_island_share,
        "max_loops": counters["independent_loops"] <= th.max_loops,
        "max_zero_length_share": counters["zero_length_share"] <= th.max_zero_length_share,
        "max_voltage_mismatch_share": counters["voltage_mismatch_share"] <= th.max_voltage_mismatch_share,
        "max_missing_geometry_share": counters["missing_geometry_share"] <= th.max_missing_geometry_share,
    })
    issues = sorted(({"code": i.code, "severity": i.severity, "count": int(i.count)} for i in report.quality.issues),
                    key=lambda i: (i["code"], i["severity"]))
    return criteria, counters, issues, ""


def prefilter(tables: dict[str, pd.DataFrame], schema: BdgdSchema, th: Thresholds) -> tuple[pd.DataFrame, int]:
    """Transformers with enough consumers, at most ``per_rating`` per rating (most consumers first, then id)."""
    listed = list_transformers(tables, schema)
    kept = listed[(listed["consumers"] >= th.min_consumers) & (listed["rated_kva"] > 0)]
    kept = kept.sort_values(["rated_kva", "consumers", "transformer_id"], ascending=[True, False, True])
    return kept.groupby("rated_kva", sort=True).head(th.per_rating).reset_index(drop=True), len(listed)


def dominant_secondary(values: pd.Series) -> tuple[float | None, float | None, int]:
    """(dominant kV, its share, transformers read) of a ``TEN_LIN_SE`` column.

    The dominant value is the most frequent one, the lower value on a tie. Null, blank, non-numeric and zero
    values are ignored by the vote and by the share (share = transformers at the dominant voltage / transformers
    with a usable voltage); ``transformers read`` counts every row. ``(None, None, n)`` when no row has a voltage.
    """
    n_read = int(len(values))
    kv = to_number(values)
    kv = kv[kv.notna() & (kv > 0)]
    if kv.empty:
        return None, None, n_read
    counts = kv.value_counts()
    top = float(counts[counts == counts.max()].index.min())
    return top, round(float(counts.max()) / len(kv), 4), n_read


def _read_secondary_column(path: Path, schema: BdgdSchema) -> pd.Series:
    """The secondary-voltage column of the transformer layer, as a Series.

    GDB: only that column of that layer is read, never the geometry. CSV / Parquet: the transformer layer is read
    through ``read_layer`` (attributes only, all its columns) and the column is picked from it.
    """
    layer, column = schema.transformers, schema.secondary_kv
    if path.is_dir() and path.suffix.lower() != ".gdb":
        df = read_layer(path, layer)                          # CSV / Parquet: attributes only
        if df is None:
            raise BdgdReadError(f"layer {layer} not found in {path.name}; check --schema.")
        if column.upper() not in df.columns:
            raise BdgdReadError(f"layer {layer} of {path.name} has no column {column}; set it with --schema.")
        return df[column.upper()]
    try:
        import pyogrio
        from pyogrio.raw import read
    except ImportError as exc:
        raise BdgdReadError(f"Reading {path.suffix} needs pyogrio (python3 -m pip install pyogrio "
                            "--break-system-packages); or export the layers to CSV/Parquet.") from exc
    layers = {name.lower(): name for name, _ in pyogrio.list_layers(path)}
    if layer.lower() not in layers:
        raise BdgdReadError(f"layer {layer} not found in {path.name}; check --schema.")
    fields = {str(f).upper(): str(f) for f in pyogrio.read_info(path, layer=layers[layer.lower()])["fields"]}
    if column.upper() not in fields:
        raise BdgdReadError(f"layer {layer} of {path.name} has no column {column}; set it with --schema.")
    _, _, _, data = read(path, layer=layers[layer.lower()], columns=[fields[column.upper()]], read_geometry=False)
    return pd.Series(data[0]).astype(object).where(lambda s: s.notna(), "")


def secondary_profile(src: Source, schema: BdgdSchema) -> dict:
    kv, share, n_read = dominant_secondary(_read_secondary_column(src.path, schema))
    return {"dominant_secondary_kv": kv, "dominant_secondary_share": share, "transformers_read": n_read}


def resolve_lv_kv(src: Source, args: argparse.Namespace, profile: dict) -> tuple[float | None, str, str | None]:
    """(lv_kv, lv_kv_source, refusal reason) of a source; ``lv_kv_source`` is sources_file, cli, assumed or none."""
    if src.lv_kv is not None:
        return float(src.lv_kv), "sources_file", None
    if args.lv_kv is not None:
        return float(args.lv_kv), "cli", None
    if args.assume_lv_kv is not None:
        return float(args.assume_lv_kv), "assumed", None
    kv, share = profile["dominant_secondary_kv"], profile["dominant_secondary_share"]
    seen = (f"dominant secondary {kv:g} kV (share {share:.2f})" if kv is not None
            else "no usable secondary voltage in the transformer layer")
    return None, "none", (f"source {src.label} has no lv_kv: {seen}; give lv_kv in the sources file, --lv-kv, "
                          "or --assume-lv-kv")


def evaluate_source(src: Source, args: argparse.Namespace, th: Thresholds, lv_kv: float) -> tuple[list[dict], dict]:
    schema = BdgdSchema.from_json(src.schema) if src.schema else BdgdSchema()
    mv_kv = src.mv_kv if src.mv_kv is not None else args.mv_kv
    if mv_kv is None:
        raise ShortlistError(f"source {src.label}: give mv_kv in the sources file or pass --mv-kv (kV, line-line).")
    options = BuildOptions(
        mv_kv=float(mv_kv), lv_kv=float(lv_kv),
        power_factor=args.power_factor, load_factor=args.load_factor, vk_percent=args.vk_percent,
        vkr_percent=args.vkr_percent, max_dropped_load_share=0.99)       # the rule below judges the share, not the build
    tables = read_tables(src.path, schema)
    tr = tables[schema.transformers]
    duplicated = set(tr[schema.id][tr[schema.id].duplicated(keep=False)].astype(str))
    shared = _shared_node_transformers(tables, schema)
    chosen, n_listed = prefilter(tables, schema, th)
    rows = []
    for tid, kva in zip(chosen["transformer_id"].astype(str), chosen["rated_kva"]):
        criteria, counters, issues, error = evaluate(tables, schema, tid, float(kva), options, th,
                                                     single_transformer=tid not in duplicated and tid not in shared)
        if error:
            print(f"  {src.label} {tid}: not built: {error}", file=sys.stderr)
        rows.append({"source": src.label, "distributor": src.distributor, "region": src.region, "id": tid,
                     "rank": None, "admitted": all(v is True for v in criteria.values()),
                     "criteria": criteria, "counters": counters, "issues": issues})
    return rows, {"transformers_listed": n_listed, "candidates_evaluated": len(rows)}


# --- ranking and selection -------------------------------------------------------------------------------------

def _rank_key(cand: dict, th: Thresholds) -> tuple:
    n_defects = sum(1 for i in cand["issues"] if i["severity"] in ("warning", "error"))
    big = cand["counters"]["consumers_with_energy"] >= th.preferred_consumers
    return (0 if big else 1, n_defects, cand["counters"]["dropped_load_share"],
            -cand["counters"]["consumers_with_energy"], cand["distributor"], cand["id"], cand["source"])


def rank(candidates: list[dict], th: Thresholds) -> list[dict]:
    """Rank the admitted candidates in place (1 = best) and return them in rank order."""
    admitted = sorted((c for c in candidates if c["admitted"]), key=lambda c: _rank_key(c, th))
    for i, cand in enumerate(admitted, start=1):
        cand["rank"] = i
    return admitted


def _group(cand: dict, th: Thresholds) -> str:
    return str(cand["region"] if th.diversity_by == "region" else cand["distributor"])


def quota_reasons(admitted: list[dict], th: Thresholds, minimum: int, class_of: dict[str, float],
                  classes: list[float]) -> list[str]:
    """Why ``minimum`` feeders per class cannot be met, one reason per cause (empty when no single cause shows)."""
    reasons = []
    if minimum * len(classes) > th.feeders:
        reasons.append(f"{minimum} feeder(s) per class over {len(classes)} class(es) "
                       f"({', '.join(f'{kv:g} kV' for kv in classes)}) need {minimum * len(classes)} feeders, "
                       f"but --feeders is {th.feeders}")
    for kv in classes:
        have = sum(1 for c in admitted if class_of[c["source"]] == kv)
        if have < minimum:
            reasons.append(f"lv_kv class {kv:g} kV has only {have} admitted candidate(s), {minimum} needed")
    return reasons


def select(admitted: list[dict], th: Thresholds, min_per_class: int = 0, class_of: dict[str, float] | None = None,
           classes: list[float] | None = None) -> tuple[list[dict], list[str]]:
    """First combination, in rank order, of ``feeders`` candidates with different ratings and enough groups.

    Only the best candidate of each (source, rating) pair can matter, since the conditions look at the rating,
    the group and the class (a property of the source) alone. The search is a depth-first walk over those
    representatives in rank order, so the answer is deterministic and is the lexicographically best set of ranks.

    ``min_per_class`` N > 0 adds one constraint to that same search: the set holds at least N feeders of every
    class in ``classes`` (the lv_kv values of the sources that were built, also those without an admitted
    candidate; ``class_of`` maps a source label to its class). Rules 2 (distinct ratings) and 3 (``min_groups``)
    stay in force, and the answer is still the first feasible set in rank order, so with a quota it is not "the
    default set plus patches": it can leave out a better ranked feeder to make room for a class. It never enlarges
    ``feeders``. When nothing is feasible the reasons name the classes (by kV) and the sizes; with N = 0 the
    behaviour and the reasons are exactly those without the option.
    """
    if min_per_class > 0 and class_of is None:
        raise ShortlistError("select: min_per_class needs class_of (source label -> lv_kv) and classes.")
    classes = list(classes or [])
    reps: dict[tuple, dict] = {}
    for cand in admitted:                                     # rank order: the first one of a pair is the best
        reps.setdefault((cand["source"], cand["counters"]["rated_kva"]), cand)
    pool = sorted(reps.values(), key=lambda c: c["rank"])

    def search(start: int, chosen: list[dict], ratings: set, groups: set, held: dict) -> list[dict] | None:
        left = th.feeders - len(chosen)
        missing = sum(max(0, min_per_class - held.get(kv, 0)) for kv in classes) if min_per_class > 0 else 0
        if left == 0:
            return chosen if len(groups) >= th.min_groups and missing == 0 else None
        if len(pool) - start < left or max(0, th.min_groups - len(groups)) > left or missing > left:
            return None
        for i in range(start, len(pool)):
            cand = pool[i]
            if cand["counters"]["rated_kva"] in ratings:
                continue
            kv = class_of[cand["source"]] if min_per_class > 0 else None
            found = search(i + 1, [*chosen, cand], ratings | {cand["counters"]["rated_kva"]},
                           groups | {_group(cand, th)}, {**held, kv: held.get(kv, 0) + 1})
            if found:
                return found
        return None

    picked = search(0, [], set(), set(), {})
    if picked:
        return sorted(picked, key=lambda c: c["rank"]), []
    ratings = {c["counters"]["rated_kva"] for c in admitted}
    groups = {_group(c, th) for c in admitted}
    reasons = []
    if len(admitted) < th.feeders:
        reasons.append(f"only {len(admitted)} admitted candidate(s), {th.feeders} needed")
    if len(ratings) < th.feeders:
        reasons.append(f"only {len(ratings)} different transformer rating(s) among the admitted candidates, "
                       f"{th.feeders} needed")
    if len(groups) < th.min_groups:
        reasons.append(f"only {len(groups)} {th.diversity_by}(s) among the admitted candidates, "
                       f"{th.min_groups} needed")
    if min_per_class > 0:
        reasons += quota_reasons(admitted, th, min_per_class, class_of, classes)
        return [], reasons or [f"no set of {th.feeders} admitted candidates has pairwise different ratings, "
                               f"{th.min_groups} {th.diversity_by}s and {min_per_class} per lv_kv class"]
    return [], reasons or [f"no set of {th.feeders} admitted candidates has pairwise different ratings and "
                           f"{th.min_groups} {th.diversity_by}s"]


# --- manifests -------------------------------------------------------------------------------------------------

def _safe(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]", "_", text)


def write_json(path: Path, obj: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")


VOLTAGE_KEYS = ("lv_kv", "lv_kv_source", "dominant_secondary_kv", "dominant_secondary_share", "transformers_read")


def source_record(src: Source, stats: dict) -> dict:
    digest, method, n_files = hash_source(src.path)
    return {"label": src.label, "distributor": src.distributor, "region": src.region, "edition": src.edition,
            "date": src.date, "path_name": src.path.name, "kind": "directory" if src.path.is_dir() else "file",
            "files": n_files, "sha256": digest, "sha256_method": method, **stats}


def class_block(minimum: int, classes: list[float], admitted: list[dict], picked: list[dict],
                class_of: dict[str, float], ok: bool) -> dict:
    """The ``min_per_class`` block of ``shortlist.json`` (written only when the minimum is > 0).

    Counts come from the same lists that are written (admitted candidates, selected feeders); ``met`` is true only
    for a valid shortlist in which every class holds at least ``minimum`` selected feeders.
    """
    rows = []
    for kv in sorted(classes):
        n_sel = sum(1 for c in picked if class_of[c["source"]] == kv)
        rows.append({"lv_kv": kv, "admitted": sum(1 for c in admitted if class_of[c["source"]] == kv),
                     "selected": n_sel, "met": n_sel >= minimum})
    return {"minimum": minimum, "classes": rows, "met": ok and all(r["met"] for r in rows)}


def feeder_manifest(cand: dict, record: dict, th: Thresholds, minimum: int = 0) -> dict:
    manifest = _feeder_manifest(cand, record, th)
    if minimum > 0:                                          # extra key only when the option is on
        manifest["min_per_class"] = {"minimum": minimum, "lv_kv": record["lv_kv"]}
    return manifest


def _feeder_manifest(cand: dict, record: dict, th: Thresholds) -> dict:
    return {"manifest_version": MANIFEST_VERSION, "rule": "DRAFT, docs/BDGD.md (Selection of the Brazilian feeders)",
            "thresholds": asdict(th), "source": {k: record[k] for k in ("label", "distributor", "region", "edition",
                                                                       "date", "sha256", "sha256_method", *VOLTAGE_KEYS)},
            "feeder": {k: cand[k] for k in CANDIDATE_KEYS if k not in ("source", "distributor", "region")}}


def clear_previous_outputs(out: Path) -> None:
    """Remove the manifests of an earlier run: ``shortlist.json`` and ``feeders/*.json`` directly under ``out``.

    Nothing else is touched (other files of ``out``, anything outside it), so stale feeder manifests cannot
    survive next to a newer shortlist and a failed run cannot leave an old ``shortlist.json`` saying "ok".
    """
    (out / "shortlist.json").unlink(missing_ok=True)
    feeders = out / "feeders"
    if feeders.is_dir() and not feeders.is_symlink():
        for old in feeders.glob("*.json"):
            if old.is_file():
                old.unlink()
        try:
            feeders.rmdir()                                  # only when empty
        except OSError:
            pass


def run(args: argparse.Namespace) -> int:
    minimum = args.min_per_class
    if minimum < 0:
        raise ShortlistError(f"--min-per-class must be 0 (off) or a positive number of feeders, got {minimum}.")
    th = Thresholds(min_consumers=args.min_consumers, max_dropped_load_share=args.max_dropped_load_share,
                    max_island_share=args.max_island_share, max_loops=args.max_loops,
                    max_zero_length_share=args.max_zero_length_share,
                    max_voltage_mismatch_share=args.max_voltage_mismatch_share,
                    max_missing_geometry_share=args.max_missing_geometry_share,
                    preferred_consumers=args.preferred_consumers, per_rating=args.per_rating,
                    feeders=args.feeders, min_groups=args.min_groups, diversity_by=args.diversity_by)
    sources = load_sources(Path(args.sources), th.diversity_by)
    candidates: list[dict] = []
    records: list[dict] = []
    refusals: list[dict[str, str]] = []
    for src in sources:                                       # one source in memory at a time
        print(f"{src.label}: reading {src.path.name}")
        schema = BdgdSchema.from_json(src.schema) if src.schema else BdgdSchema()
        profile = secondary_profile(src, schema)
        lv_kv, lv_source, refusal = resolve_lv_kv(src, args, profile)
        voltage = {"lv_kv": lv_kv, "lv_kv_source": lv_source, **profile}
        if refusal:                                           # not built, not ranked
            print(f"  refused: {refusal}", file=sys.stderr)
            refusals.append({"label": src.label, "reason": refusal})
            records.append(source_record(src, {**voltage, "refused": True, "refusal": refusal,
                                               "transformers_listed": None, "candidates_evaluated": 0}))
            continue
        rows, stats = evaluate_source(src, args, th, lv_kv)
        candidates += rows
        records.append(source_record(src, {**voltage, "refused": False, "refusal": None, **stats}))
    admitted = rank(candidates, th)
    class_of = {r["label"]: r["lv_kv"] for r in records if not r["refused"]}      # the class is the resolved lv_kv
    classes = sorted(set(class_of.values()))
    picked, reasons = select(admitted, th, minimum, class_of, classes)
    if not picked:
        reasons = [*(r["reason"] for r in refusals), *reasons]                       # why a source is missing comes first
    ok = bool(picked)
    by_label = {r["label"]: r for r in records}
    out = Path(args.out)
    order = sorted(candidates, key=lambda c: (c["distributor"], c["id"], c["source"]))
    for cand in picked:
        write_json(out / "feeders" / f"{_safe(cand['source'])}__{_safe(cand['id'])}.json",
                   feeder_manifest(cand, by_label[cand["source"]], th, minimum))
    block = class_block(minimum, classes, admitted, picked, class_of, ok) if minimum > 0 else {}
    write_json(out / "shortlist.json", {                     # last: a shortlist.json on disk is a complete run
        "manifest_version": MANIFEST_VERSION, "rule": "DRAFT, docs/BDGD.md (Selection of the Brazilian feeders)",
        "status": "ok" if ok else "no_valid_shortlist", "reasons": reasons, "thresholds": asdict(th),
        "refused_sources": refusals, "sources": records, "candidates": order,
        "selected": [{"source": c["source"], "id": c["id"], "rank": c["rank"],
                      "rated_kva": c["counters"]["rated_kva"],
                      **({"lv_kv": class_of[c["source"]]} if minimum > 0 else {})} for c in picked],
        **({"min_per_class": block} if minimum > 0 else {})})
    print(f"{len(candidates)} candidate(s) evaluated, {len(admitted)} admitted, "
          f"{len(picked)} selected: {'ok' if ok else 'NO VALID SHORTLIST'}")
    if minimum > 0:
        print(f"minimum {minimum} per class: {'met' if block['met'] else 'NOT MET'} ("
              + ", ".join(f"{r['lv_kv']:g} kV: {r['selected']}" for r in block["classes"]) + ")")
    for reason in reasons:
        print(f"  cannot select: {reason}", file=sys.stderr)
    print(f"manifests written under {out}")
    return 0 if ok else 1


def build_parser() -> argparse.ArgumentParser:
    d = Thresholds()
    p = argparse.ArgumentParser(
        description="Rank candidate single-transformer LV networks of several BDGD releases by the DRAFT rule of "
                    "docs/BDGD.md, select a shortlist and write MANIFESTS ONLY (no network, no data values). "
                    "Every threshold below is a proposal, not a fact; the rule is a draft until the owner commits it.",
        epilog="Exit code 0: valid shortlist; 1: no valid shortlist or minimum per class unmet (see the reasons in shortlist.json); 2: bad input.")
    p.add_argument("--sources", required=True, help="JSON list of sources (label, distributor, edition, date, path).")
    p.add_argument("--out", default=str(DEFAULT_OUT), help="Output directory; nothing is written elsewhere "
                                                           "(default: %(default)s).")
    g = p.add_argument_group("network options (passed to gridsense_sim.bdgd, as in 'gridsense-bdgd build')")
    g.add_argument("--mv-kv", type=float, default=None, help="Primary voltage, kV line-line, when a source has none.")
    g.add_argument("--lv-kv", type=float, default=None,
                   help="Secondary voltage, kV line-line, for the sources without their own lv_kv. There is no "
                        "default: a source with none of lv_kv, --lv-kv or --assume-lv-kv is refused.")
    g.add_argument("--assume-lv-kv", type=float, default=None, metavar="KV",
                   help="Last resort for the sources with neither lv_kv nor --lv-kv: use this secondary voltage "
                        "(kV, line-line) and record it as assumed in the manifests.")
    g.add_argument("--load-factor", type=float, default=None, help="Mean / peak demand for consumers without a curve.")
    g.add_argument("--vk-percent", type=float, default=None, help="Transformer short-circuit voltage fallback.")
    g.add_argument("--vkr-percent", type=float, default=None, help="Its resistive part, fallback.")
    g.add_argument("--power-factor", type=float, default=0.92)
    t = p.add_argument_group("DRAFT admission thresholds (quality-report fields; proposals)")
    t.add_argument("--min-consumers", type=int, default=d.min_consumers,
                   help="stats.consumers_with_energy at least this (default %(default)s).")
    t.add_argument("--max-dropped-load-share", type=float, default=d.max_dropped_load_share,
                   help="counts.dropped_load_share at most this (default %(default)s).")
    t.add_argument("--max-island-share", type=float, default=d.max_island_share,
                   help="ISLAND_NODES: disconnected nodes / (LV buses + disconnected nodes) at most this "
                        "(default %(default)s).")
    t.add_argument("--max-loops", type=int, default=d.max_loops,
                   help="counts.independent_loops at most this; 0 = radial (default %(default)s).")
    t.add_argument("--max-zero-length-share", type=float, default=d.max_zero_length_share,
                   help="ZERO_LENGTH_SEGMENT count / lines at most this (default %(default)s).")
    t.add_argument("--max-voltage-mismatch-share", type=float, default=d.max_voltage_mismatch_share,
                   help="CONSUMER_VOLTAGE_CODE_MISMATCH count / loads at most this (default %(default)s).")
    t.add_argument("--max-missing-geometry-share", type=float, default=d.max_missing_geometry_share,
                   help="MISSING_GEOMETRY count / (lines + 1) at most this (default %(default)s).")
    r = p.add_argument_group("DRAFT ranking and selection (proposals)")
    r.add_argument("--preferred-consumers", type=int, default=d.preferred_consumers,
                   help="Candidates with at least this many consumers rank before smaller ones (default %(default)s).")
    r.add_argument("--per-rating", type=int, default=d.per_rating,
                   help="Candidates built per distributor and transformer rating, most consumers first "
                        "(default %(default)s).")
    r.add_argument("--feeders", type=int, default=d.feeders, help="Size of the shortlist (default %(default)s).")
    r.add_argument("--min-groups", type=int, default=d.min_groups,
                   help="Distinct distributors (or regions) the shortlist must span (default %(default)s).")
    r.add_argument("--min-per-class", type=int, default=0, metavar="N",
                   help="At least N selected feeders per secondary-voltage class (the lv_kv of the source); 0 = off "
                        "and the output is unchanged (default %(default)s). Never enlarges --feeders: exit 1 if "
                        "N times the number of classes exceeds it or a class has fewer than N admitted candidates.")
    r.add_argument("--diversity-by", choices=("distributor", "region"), default=d.diversity_by,
                   help="What --min-groups counts; 'region' needs a region in every source (default %(default)s).")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        clear_previous_outputs(Path(args.out))
        return run(args)
    except (ShortlistError, BdgdReadError, ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
