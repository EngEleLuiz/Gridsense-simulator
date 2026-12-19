#!/usr/bin/env python3
"""Select the six Brazilian LV networks that complete the 10-network panel (rule R-BR-10, items A8b and A9).

The rule itself (gates G1 to G6, strata, quotas, hash order, cap, replacement policy) lives in
``gridsense_sim.bdgd.panel_selection`` and is documented there. This script only supplies the population and the
pick-time check:

* the population is every transformer of the BDGD V11 releases named in the sources file, which must be the
  releases recorded in ``data-manifests/shortlist.json`` (same labels, same SHA-256: a different file is refused);
* G1 to G5 facts are read with the existing reader and converter (``gridsense_sim.bdgd``) and the existing
  shortlisting helpers of ``scripts/bdgd_shortlist.py``; the converter runs in memory for every network that
  passes G1 and G2 (this is the expensive part of a run on a full release; no timing was measured);
* G6 is the existing OpenDSS cross-check (``scripts/validate_bdgd_against_opendss.py``, imported lazily), applied
  only to the candidates the selection asks for. Only its status and ``max_abs_dv_pu`` are used.
  Declared dependence: that cross-check compares two solvers at states placed by the hosting-capacity search of
  the converted network (no PV, PV at the capacity found, PV 20 percent above it). The selection reads only pass or
  fail and the maximum absolute voltage difference, never a hosting-capacity value or a result file, and the
  technical failure it reacts to is solver disagreement, not a capacity outcome. The gate is the one the owner
  fixed; a stricter variant on the no-PV state alone is possible (``states["no_pv"]["max_abs_dv_pu"]`` of the
  row) but is not implemented.
* the realised descriptor ranges come from ``gridsense_sim.descriptors.describe_network`` run on the rebuilt
  network of each panel member (the selected networks and the given networks found in the population); this
  needs one more read of each release (``--skip-descriptors`` leaves the field "not_available").

Sources file: the format of ``scripts/bdgd_shortlist.py`` (JSON list of label, distributor, edition, date, path).
Given networks (``--given``): a JSON list of ``{"distributor", "cod_id", "lv_kv", "rated_kva"}``; by default the
``selected`` networks of the reference manifest (``--manifest-ref``), whose ``lv_kv`` and ``rated_kva`` are
recorded there. No BDGD value and no geometry is written: manifests hold identifiers, hashes and counts.

    python3 scripts/select_br_panel.py --sources data/raw/bdgd_sources.json --mv-kv 13.8 --load-factor 0.45 \\
        --vk-percent 4.5 --out-manifest data-manifests/br-panel-selection.json \\
        --out-report data-manifests/br-panel-selection-report.md

Exit code: 0 selection complete; 1 incomplete (a cell with a positive deficit had no eligible network);
2 invalid input. This script reads no result file.
"""

from __future__ import annotations

import argparse
import heapq
import json
import sys
from collections.abc import Callable, Iterator
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "simulator"))
sys.path.insert(0, str(ROOT / "scripts"))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

import bdgd_shortlist as sl  # noqa: E402
from gridsense_sim.bdgd import BdgdSchema, BuildOptions, build_lv_network, read_tables  # noqa: E402
from gridsense_sim.bdgd.panel_selection import (  # noqa: E402
    CROSS_CHECK_TOLERANCE_PU,
    DEFAULT_MAX_PER_DISTRIBUTOR,
    DEFAULT_SEED,
    ConverterFacts,
    GivenNetwork,
    NetworkFacts,
    SelectionInputError,
    TechnicalOutcome,
    build_manifest,
    dump_json,
    needs_converter_facts,
    parse_given,
    render_draft_row,
    render_report,
    select_panel,
)
from gridsense_sim.bdgd.reader import BdgdReadError, to_number  # noqa: E402

DEFAULT_REFERENCE = ROOT / "data-manifests" / "shortlist.json"
CrossCheck = Callable[[object, object, str], tuple[str, float | None]]   # (net, report, label) -> (status, dv)


# --- reference manifest, sources, given networks ----------------------------------------------------------------

def load_reference(path: Path) -> dict:
    try:
        ref = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise sl.ShortlistError(f"cannot read the reference manifest {path}: {exc}") from exc
    if not isinstance(ref.get("sources"), list) or not ref["sources"]:
        raise sl.ShortlistError(f"{path} has no 'sources' list; pass the shortlist manifest with --manifest-ref.")
    return ref


def verify_sources(sources: list[sl.Source], ref: dict) -> list[dict]:
    """Source records for the manifest; the sources must be exactly those of the reference manifest, byte for byte."""
    recorded = {s["label"]: s for s in ref["sources"]}
    labels = sorted(s.label for s in sources)
    if labels != sorted(recorded):
        raise sl.ShortlistError(
            f"the sources file lists {labels} but the reference manifest lists {sorted(recorded)}: the population "
            "is every network of the releases in the existing manifests, so list exactly those releases.")
    out = []
    for src in sources:
        digest, method, n_files = sl.hash_source(src.path)
        rec = recorded[src.label]
        if digest != rec["sha256"] or src.distributor != rec["distributor"]:
            raise sl.ShortlistError(
                f"source {src.label}: the file hash or the distributor differs from the reference manifest; "
                "use the release that was shortlisted (the population must be pinned).")
        out.append({"label": src.label, "distributor": src.distributor, "edition": src.edition, "date": src.date,
                    "sha256": digest, "sha256_method": method, "files": n_files, "verified_against": "reference "
                    "manifest (same label, distributor and sha256)"})
    return sorted(out, key=lambda r: r["label"])


def load_given(path: Path | None, ref: dict) -> list[GivenNetwork]:
    """The given networks: an explicit JSON mapping, or the ``selected`` networks of the reference manifest."""
    if path is not None:
        try:
            entries = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise SelectionInputError(f"cannot read --given {path}: {exc}") from exc
        if not isinstance(entries, list) or not entries:
            raise SelectionInputError(f"{path} must hold a non-empty JSON list of given networks.")
        return parse_given(entries)
    distributor = {s["label"]: s["distributor"] for s in ref["sources"]}
    entries = []
    for sel in ref.get("selected", []):
        if "lv_kv" not in sel or "rated_kva" not in sel or sel.get("source") not in distributor:
            raise SelectionInputError(
                "the reference manifest does not record lv_kv and rated_kva of its selected networks; give the "
                "given networks explicitly with --given (JSON list of distributor, cod_id, lv_kv, rated_kva).")
        entries.append({"distributor": distributor[sel["source"]], "cod_id": sel["id"], "lv_kv": sel["lv_kv"],
                        "rated_kva": sel["rated_kva"]})
    if not entries:
        raise SelectionInputError("the reference manifest selects no network; give --given explicitly.")
    return parse_given(entries)


# --- the population provider --------------------------------------------------------------------------------------

def _index(df: pd.DataFrame | None, column: str) -> dict[str, np.ndarray] | None:
    if df is None or column not in df:
        return None
    return dict(df.groupby(df[column].astype(str), sort=False).indices)


class SourceIndex:
    """One release in memory with row positions per transformer, so a network is sliced without a full scan."""

    def __init__(self, src: sl.Source, schema: BdgdSchema) -> None:
        self.schema = schema
        self.tables = read_tables(src.path, schema)
        link = schema.transformer_link
        self.positions = {
            schema.transformers: _index(self.tables[schema.transformers], schema.id),
            schema.lv_segments: _index(self.tables[schema.lv_segments], link),
            schema.service_drops: _index(self.tables.get(schema.service_drops), link),
            schema.lv_consumers: _index(self.tables[schema.lv_consumers], link),
            schema.lv_generators: _index(self.tables.get(schema.lv_generators), link),
            schema.transformer_equipment: _index(self.tables.get(schema.transformer_equipment),
                                                 schema.equipment_link),
        }

    def transformer_ids(self) -> list[str]:
        return sorted(self.positions[self.schema.transformers] or {})

    def duplicated_ids(self) -> set[str]:
        return {t for t, pos in (self.positions[self.schema.transformers] or {}).items() if len(pos) > 1}

    def slice(self, tid: str) -> dict[str, pd.DataFrame]:
        """The tables the converter needs for one transformer (catalogue and curves whole, the rest filtered)."""
        out = dict(self.tables)
        for name, positions in self.positions.items():
            table = self.tables.get(name)
            if table is None or positions is None:
                continue
            idx = positions.get(tid)
            out[name] = table.iloc[idx] if idx is not None else table.iloc[0:0]
        return out


def graph_facts(lv_node: str, edges: list[tuple[str, str, float]]) -> tuple[bool, float]:
    """(connected, longest shortest path in metres from the secondary node) over the LV segments and drops."""
    adjacency: dict[str, list[tuple[str, float]]] = {}
    for a, b, w in edges:
        adjacency.setdefault(a, []).append((b, w))
        adjacency.setdefault(b, []).append((a, w))
    if not edges or lv_node not in adjacency:
        return False, 0.0
    dist = {lv_node: 0.0}
    heap = [(0.0, lv_node)]
    while heap:
        d, node = heapq.heappop(heap)
        if d > dist[node]:
            continue
        for nxt, w in adjacency[node]:
            nd = d + w
            if nd < dist.get(nxt, float("inf")):
                dist[nxt] = nd
                heapq.heappush(heap, (nd, nxt))
    return len(dist) == len(adjacency), max(dist.values())


def _edges(frames: list[pd.DataFrame | None], schema: BdgdSchema) -> list[tuple[str, str, float]]:
    out: list[tuple[str, str, float]] = []
    for df in frames:
        if df is None or df.empty or not {schema.node_from, schema.node_to} <= set(df.columns):
            continue
        a, b = df[schema.node_from].astype(str), df[schema.node_to].astype(str)
        length = (to_number(df[schema.length_m]).fillna(0.0).clip(lower=0.0)
                  if schema.length_m in df else pd.Series(0.0, index=df.index))
        out += [(x, y, float(w)) for x, y, w in zip(a, b, length) if x and y]
    return out


def _number(value: object) -> float | None:
    v = float(to_number(pd.Series([value])).iloc[0])
    return v if np.isfinite(v) else None


def build_options(src: sl.Source, args: argparse.Namespace, supply_kv: float | None) -> BuildOptions:
    """Converter options for one network. ``lv_kv`` is the transformer's own supply voltage when it has one.

    The converter only compares the supply voltage with ``lv_kv`` for a three-phase secondary and raises on a
    difference; using the network's own voltage keeps that difference from being counted as a G3 failure when
    it is really a G5 matter (other voltage). Without a supply voltage the source ``lv_kv`` or ``--lv-kv`` or
    0.38 only lets the converter run; no classification uses it.
    """
    mv_kv = src.mv_kv if src.mv_kv is not None else args.mv_kv
    if mv_kv is None:
        raise sl.ShortlistError(f"source {src.label}: give mv_kv in the sources file or pass --mv-kv (kV, line-line).")
    fallback = src.lv_kv if src.lv_kv is not None else (args.lv_kv if args.lv_kv is not None else 0.38)
    return BuildOptions(mv_kv=float(mv_kv), lv_kv=float(supply_kv if supply_kv else fallback),
                        power_factor=args.power_factor, load_factor=args.load_factor, vk_percent=args.vk_percent,
                        vkr_percent=args.vkr_percent)


def converter_facts(sliced: dict, schema: BdgdSchema, tid: str, options: BuildOptions) -> ConverterFacts:
    try:
        _, report = build_lv_network(sliced, tid, options, schema)
    except ValueError:                       # BdgdBuildError and invalid options; other exceptions are bugs
        return ConverterFacts(build_failed=True)
    loads = report.counts["loads"]
    mismatch = sl._issue_count(report, "CONSUMER_VOLTAGE_CODE_MISMATCH")
    return ConverterFacts(build_failed=False,
                          error_issue_codes=tuple(sorted({i.code for i in report.quality.errors()})),
                          voltage_code_mismatch_share=sl._ratio(mismatch, loads))


def iter_source_facts(src: sl.Source, index: SourceIndex, args: argparse.Namespace) -> Iterator[NetworkFacts]:
    """Facts of every transformer of a release, in COD_ID order; the converter runs only when G3 can be reached."""
    schema = index.schema
    duplicated = index.duplicated_ids()
    shared = sl._shared_node_transformers(index.tables, schema)
    for n, tid in enumerate(index.transformer_ids(), start=1):
        sliced = index.slice(tid)
        row = sliced[schema.transformers].iloc[0]
        connected, longest = graph_facts(str(row.get(schema.node_to, "")),
                                         _edges([sliced[schema.lv_segments], sliced.get(schema.service_drops)],
                                                schema))
        supply = _number(row.get(schema.secondary_kv, ""))
        facts = NetworkFacts(
            distributor=src.distributor, source=src.label, edition=src.edition, cod_id=tid,
            rated_kva=_number(row.get(schema.rated_kva, "")), supply_kv=supply,
            secondary_phase_code=str(row.get(schema.transformer_phases, "")),
            single_transformer_id=tid not in duplicated, shares_node_with_other_transformer=tid in shared,
            connected=connected, consumer_units=int(len(sliced[schema.lv_consumers])), longest_path_m=longest)
        if needs_converter_facts(facts):
            facts = replace(facts, converter=converter_facts(sliced, schema, tid, build_options(src, args, supply)))
        yield facts
        if n % 20000 == 0:
            print(f"  {src.label}: {n} transformers read", file=sys.stderr)


# --- the pick-time check ------------------------------------------------------------------------------------------

class PickBuilder:
    """Rebuilds the network of a selected candidate; keeps one release in memory at a time."""

    def __init__(self, sources: list[sl.Source], args: argparse.Namespace) -> None:
        self._sources = {s.label: s for s in sources}
        self._args = args
        self._cached: tuple[str, SourceIndex] | None = None

    def build(self, facts: NetworkFacts):
        src = self._sources[facts.source]
        if self._cached is None or self._cached[0] != src.label:
            self._cached = None                                  # free the previous release first
            schema = BdgdSchema.from_json(src.schema) if src.schema else BdgdSchema()
            self._cached = (src.label, SourceIndex(src, schema))
        index = self._cached[1]
        return build_lv_network(index.slice(facts.cod_id), facts.cod_id,
                                build_options(src, self._args, facts.supply_kv), index.schema)


def opendss_cross_check(load_scale: float | None) -> CrossCheck:
    """The existing OpenDSS cross-check, imported lazily (importing it loads OpenDSS and the solvers).

    Only ``status`` and ``max_abs_dv_pu`` of its row are read; the hosting-capacity fields of the row are never
    looked at.
    """
    import validate_bdgd_against_opendss as v

    def check(net, report, label: str) -> tuple[str, float | None]:
        with v.registered_feeder(net, report, label) as name:
            kw = {} if load_scale is None else {"load_scale": load_scale}
            row = v.compare_feeder(net, name, **kw)
        return str(row["status"]), row.get("max_abs_dv_pu")

    return check


def make_technical_check(builder: PickBuilder, cross_check: CrossCheck | None,
                         tolerance: float = CROSS_CHECK_TOLERANCE_PU) -> Callable[[NetworkFacts], TechnicalOutcome]:
    def check(facts: NetworkFacts) -> TechnicalOutcome:
        try:
            net, report = builder.build(facts)
        except ValueError as exc:
            return TechnicalOutcome(False, "conversion", note=str(exc))
        if cross_check is None:
            return TechnicalOutcome(True)
        try:
            status, dv = cross_check(net, report, facts.source)
        except Exception as exc:     # one candidate's solver failure is a technical failure, not a crash
            print(f"  G6 {facts.distributor} {facts.cod_id}: cross-check raised {type(exc).__name__}: {exc}",
                  file=sys.stderr)
            return TechnicalOutcome(False, "cross_check", note=type(exc).__name__)
        if status != "ok" or dv is None or not dv <= tolerance:
            return TechnicalOutcome(False, "cross_check", None if dv is None else float(dv), note=status)
        return TechnicalOutcome(True, None, float(dv))

    return check


# --- realised descriptors -----------------------------------------------------------------------------------------

BDGD_ORIGIN = "bdgd_converter"
Describe = Callable[[object, dict], dict]


def describe_with_module(net, meta: dict) -> dict:
    """``gridsense_sim.descriptors.describe_network``, imported lazily."""
    from gridsense_sim.descriptors import describe_network
    return describe_network(net, meta)


def collect_descriptors(builder: PickBuilder, panel: list[NetworkFacts], describe: Describe) -> dict:
    """Descriptors of the panel networks found in the population: key -> dict, or None when one failed.

    Networks are rebuilt release by release (the builder keeps one release in memory). The descriptor call
    is optional and never changes the selection.
    """
    out: dict = {}
    for facts in sorted(panel, key=lambda f: (f.source, f.cod_id)):
        try:
            net, _ = builder.build(facts)
            meta = {"origin": BDGD_ORIGIN, "nominal_voltage_v": float(net.trafo["vn_lv_kv"].iloc[0]) * 1000.0,
                    "consumer_basis": "consumer_unit",
                    "source_setpoint_pu": float(net.ext_grid["vm_pu"].iloc[0]) if len(net.ext_grid) else 1.0}
            out[facts.key] = describe(net, meta)
        except ValueError as exc:
            print(f"  descriptors of {facts.distributor} {facts.cod_id} not computed: {exc}", file=sys.stderr)
            out[facts.key] = None
    return out


# --- command line -------------------------------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Select the six Brazilian LV networks that complete the 10-network panel (rule R-BR-10): "
                    "stratified, seeded, result-blind. Writes a manifest, a report and an optional draft "
                    "deviation row; never writes BDGD values.",
        epilog="Exit code 0: complete; 1: a cell with a positive deficit had no eligible network; 2: invalid input.")
    p.add_argument("--sources", required=True, help="Sources file (format of scripts/bdgd_shortlist.py).")
    p.add_argument("--manifest-ref", default=str(DEFAULT_REFERENCE),
                   help="Reference manifest with the pinned releases (default: %(default)s).")
    p.add_argument("--given", default=None,
                   help="JSON list of the given networks (distributor, cod_id, lv_kv, rated_kva); default: the "
                        "selected networks of --manifest-ref.")
    p.add_argument("--seed", default=DEFAULT_SEED, help="Hash seed (default: %(default)s).")
    p.add_argument("--max-per-distributor", type=int, default=DEFAULT_MAX_PER_DISTRIBUTOR,
                   help="Cap per distributor, given networks included (default %(default)s).")
    p.add_argument("--out-manifest", required=True, help="Selection manifest (JSON).")
    p.add_argument("--out-report", required=True, help="Stratum report (markdown).")
    p.add_argument("--out-draft-row", default=None,
                   help="Optional: the draft deviation-log row filled from the manifest.")
    p.add_argument("--skip-descriptors", action="store_true",
                   help="Do not compute the realised descriptor ranges (saves one more read of each release).")
    p.add_argument("--skip-cross-check", action="store_true",
                   help="Do not apply gate G6 (OpenDSS). Recorded as a limitation in the manifest and the report. "
                        "Without this flag the cross-check always runs and its absence is an error.")
    g = p.add_argument_group("converter options (as in scripts/bdgd_shortlist.py)")
    g.add_argument("--mv-kv", type=float, default=None, help="Primary voltage, kV line-line, for sources without one.")
    g.add_argument("--lv-kv", type=float, default=None,
                   help="Only lets the converter run for a network with no supply voltage field.")
    g.add_argument("--load-factor", type=float, default=None)
    g.add_argument("--vk-percent", type=float, default=None)
    g.add_argument("--vkr-percent", type=float, default=None)
    g.add_argument("--power-factor", type=float, default=0.92)
    g.add_argument("--load-scale", type=float, default=None, help="Load multiplier of the cross-check (default: its own).")
    return p


def run(args: argparse.Namespace, cross_check: CrossCheck | None = None, describe: Describe | None = None) -> int:
    sources = sl.load_sources(Path(args.sources), "distributor")
    ref = load_reference(Path(args.manifest_ref))
    source_records = verify_sources(sources, ref)
    given = load_given(Path(args.given) if args.given else None, ref)
    check_fn: CrossCheck | None = None
    if not args.skip_cross_check:
        if cross_check is None:
            try:
                import validate_bdgd_against_opendss as v
                available = v.opendss_available()
                cross_check = opendss_cross_check(args.load_scale) if available else None
            except Exception as exc:                     # OpenDSS or its solvers cannot be loaded at all
                raise SelectionInputError(
                    f"the OpenDSS cross-check cannot be loaded ({type(exc).__name__}: {exc}); fix the installation "
                    "or pass --skip-cross-check, which is recorded as a limitation.") from exc
            if cross_check is None:
                raise SelectionInputError(
                    "OpenDSS is not available, so gate G6 cannot run: install it (see scripts/"
                    "validate_against_opendss.py for the hint) or pass --skip-cross-check, which is recorded as a "
                    "limitation.")
        check_fn = cross_check
    population: list[NetworkFacts] = []
    for src in sources:                                       # one release in memory at a time
        print(f"{src.label}: reading {src.path.name}", file=sys.stderr)
        schema = BdgdSchema.from_json(src.schema) if src.schema else BdgdSchema()
        index = SourceIndex(src, schema)
        population += list(iter_source_facts(src, index, args))
        del index
    builder = PickBuilder(sources, args)
    selection = select_panel(population, given, seed=args.seed, max_per_distributor=args.max_per_distributor,
                             technical_check=make_technical_check(builder, check_fn),
                             cross_check_applied=not args.skip_cross_check)
    inputs = {"manifest_ref": Path(args.manifest_ref).name, "mv_kv": args.mv_kv, "lv_kv_fallback": args.lv_kv,
              "load_factor": args.load_factor, "vk_percent": args.vk_percent, "vkr_percent": args.vkr_percent,
              "power_factor": args.power_factor, "load_scale": args.load_scale}
    descriptors, why = None, None
    if args.skip_descriptors:
        why = "--skip-descriptors was given"
    else:
        by_key = {f.key: f for f in population}
        panel = [by_key[k] for k in sorted({(p["distributor"], p["cod_id"]) for p in selection.picks}
                                           | {g.key for g in selection.given}) if k in by_key]
        descriptors = collect_descriptors(builder, panel, describe or describe_with_module)
        why = "no panel network could be rebuilt and described"
    manifest = build_manifest(selection, source_records, build_inputs=inputs, descriptors=descriptors,
                              descriptors_unavailable_reason=why)
    for path, text in ((args.out_manifest, dump_json(manifest)), (args.out_report, render_report(manifest)),
                       *(((args.out_draft_row, render_draft_row(manifest)),) if args.out_draft_row else ())):
        out = Path(path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8", newline="\n")
    for note in manifest["limitations"]:
        print(f"limitation: {note}", file=sys.stderr)
    print(f"{len(population)} networks, {manifest['population']['passed_g1_to_g5']} pass G1 to G5, "
          f"{len(selection.picks)} selected, {len(selection.replacements)} replacement log entries: "
          f"{'complete' if selection.complete else 'INCOMPLETE'}")
    return 0 if selection.complete else 1


def main(argv: list[str] | None = None, *, cross_check: CrossCheck | None = None,
         describe: Describe | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return run(args, cross_check, describe)
    except (sl.ShortlistError, SelectionInputError, BdgdReadError, ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:         # exit 1 means "incomplete selection", so a crash must not look like it
        print(f"error: unexpected {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
