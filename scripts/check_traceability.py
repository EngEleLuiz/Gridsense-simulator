"""Check that numbers cited in the documentation trace to a result row (checklist item A2).

A cited number carries a trace tag right after it::

    The deterministic capacity is 1.57 {{trace protocol=protocol-v2 run=D-cigre-m8 method=deterministic field=lambda_max}} per unit.

``protocol`` is the protocol id (the part of ``params.run_label`` before the slash) and
is required: run names repeat across protocol versions. For every tag the script finds
the row in the result directories (latest by ``run_timestamp`` for that protocol, run
name, the part of ``params.run_label`` after the protocol id, and method) and checks that

1. the row exists and ``field`` (a dotted path into the payload) holds a number that
   rounds to the cited one, at the number of decimals the text shows;
2. the row records the git commit (``provenance.git_commit``) and the device
   (``device``), and the run marker ``_runs/<run>.json`` written by
   ``scripts/run_protocol.py`` records the same protocol id, the protocol SHA-256 and
   the same commit (a marker without a commit fails);
3. that SHA-256 equals the hash of ``protocol/<protocol_id>.json`` as it is now, so a
   protocol edited after the run is caught.

A text field (for example ``error`` of a ``baseline_infeasible`` row, "... undervoltage@bus_35
(0.9123 pu) ...") can be cited too: the number must round to one of the decimals in the text.

A second kind of tag cites the OpenDSS cross-check report written by
``scripts/validate_against_opendss.py`` (``data/validation/opendss-<date>.json``)::

    ... 2.0e-08 {{trace source=validation file=opendss-2026-12-05.json network=cigre_lv criterion=prodist_m8_bt field=max_abs_dv_pu}}

The row is found by ``network`` and ``criterion`` in ``file`` (looked up in the result
directories); the cited value must match the row's ``field`` at the printed precision
(also for scientific notation), and the row must record ``git_commit``, ``device``,
``protocol_id`` and a ``protocol_sha256`` equal to the hash of that protocol file now.

A report row that belongs to no frozen protocol (for example the benchmark written by
``scripts/benchmark_power_flow.py``) says ``"protocol_applicable": false``; for it the
checker does not ask for ``protocol_id`` and ``protocol_sha256``, but still requires the
git commit and the device.

A third kind of tag cites the JSON report of ``scripts/validate_bdgd_against_opendss.py`` (one file per
feeder, for example ``data/validation/bdgd_<transformer>.json``)::

    ... 1.9e-05 {{trace source=bdgd-validation file=bdgd_T1.json field=feeders.0.max_abs_dv_pu}}
    ... 0.0 {{trace source=bdgd-validation file=bdgd_T1.json field=feeders.0.hosting_capacity.percent_difference}}

``field`` is a dotted path into the report; a numeric part indexes a list (``feeders.0`` is the first
feeder; ``summary.worst_max_abs_dv_pu`` is addressable too). The cited value must match the field at the
printed precision. The report must also record ``provenance.git_commit``, ``provenance.device`` and
``provenance.report_sha256``, must say ``provenance.git_dirty`` is false (a missing flag or a dirty tree is a
problem, as for ``source=validation``), and ``report_sha256`` must equal the SHA-256 of the report body
(everything but ``provenance``, canonical JSON: see :func:`report_body_sha256`), so a file edited after
the run is caught. The timestamp is in ``provenance`` and is not hashed. The value is compared as stored:
there is no unit conversion or derived quantity, so a displayed number must be a stored field.

``--strict-tables`` also fails for every decimal (scientific notation included) inside a
markdown table row that has no trace tag after it. Skipped: ``docs/CHANGES_*.md`` (owner
exemption: historical phase notes), fenced code blocks, and tables preceded by a comment
``<!-- trace: parameters -->`` (inputs and settings, not results) or
``<!-- trace: timing -->`` (wall times of a run: measured and machine-dependent, not
results; the text must say so). Also skipped, inside a table row, are two kinds of inline code span that
are identifiers and not numbers: a full SHA-256 (64 hex digits) and a run name (no spaces, starts with a letter,
at least three hyphen-separated parts, such as `V-feeder-prodist-x0.35`). A number in any other code span still fails.

Exit code 1 when any tag fails (or, with ``--require-tags``, when there is none), 2 on
bad arguments::

    python scripts/check_traceability.py --results data/protocol-v2 data/protocol-v3
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# <number><short unit text>{{trace key=value ...}}
TAG = re.compile(r"(?P<num>[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)(?P<unit>[^\d\n{]{0,16}?)\{\{trace (?P<attrs>[^}\n]*)\}\}")
NUMBER = re.compile(r"\d+\.\d+")                  # decimals inside a text field
DECIMAL = re.compile(r"(?<![\d.])(?:\d+\.\d+(?:[eE][-+]?\d+)?|\d+[eE][-+]?\d+)(?!\.\w)(?!\d)")
TRACE_SPAN = re.compile(r"\{\{trace[^}\n]*\}\}")
ALLOW_TABLE = re.compile(r"<!--\s*trace:\s*(parameters|timing)\s*-->")
SHA256 = re.compile(r"^[0-9a-f]{64}$")
# Inline code spans whose digits are part of a name: a SHA-256 or a run name (letter first, two or more hyphens).
IDENTIFIER_SPAN = re.compile(r"`(?:[0-9a-f]{64}|[A-Za-z][A-Za-z0-9_]*(?:-[A-Za-z0-9_.]+){2,})`")


@dataclass(frozen=True)
class Citation:
    file: str
    line: int
    number: str
    protocol: str
    run: str
    method: str
    field: str
    source: str = ""
    file_name: str = ""
    network: str = ""
    criterion: str = ""


def parse_citations(path: Path) -> list[Citation]:
    out: list[Citation] = []
    for n, text in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        for m in TAG.finditer(text):
            attrs = dict(kv.split("=", 1) for kv in m["attrs"].split() if "=" in kv)
            out.append(Citation(str(path), n, m["num"], attrs.get("protocol", ""),
                                attrs.get("run", ""), attrs.get("method", ""),
                                attrs.get("field", ""), attrs.get("source", ""), attrs.get("file", ""),
                                attrs.get("network", ""), attrs.get("criterion", "")))
    return out


def load_rows(directories: list[Path]) -> dict[tuple[str, str, str], dict]:
    """(protocol id, run name, method) -> latest payload, with the directory its markers live in."""
    import pyarrow.parquet as pq

    rows: dict[tuple[str, str, str], tuple[str, dict]] = {}
    for directory in directories:
        for path in sorted(directory.rglob("*.parquet")):
            for row in pq.read_table(path).to_pylist():
                payload = json.loads(row["raw_value"])
                label = (payload.get("params") or {}).get("run_label") or ""
                protocol, _, run = label.partition("/") if "/" in label else ("", "", label)
                if not run:
                    continue
                key = (protocol, run, row["method"])
                if key not in rows or row["run_timestamp"] > rows[key][0]:
                    rows[key] = (row["run_timestamp"], {**payload, "_protocol_id": protocol,
                                                        "_results_dir": str(directory)})
    return {k: v[1] for k, v in rows.items()}


def _dig(payload: dict, dotted: str):
    cur = payload
    for part in dotted.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]
    return cur


def _differs(value: float, number: str) -> bool:
    """True when ``value`` does not round to ``number`` at the precision the text prints."""
    return abs(Decimal(repr(float(value))) - Decimal(number)) > Decimal(5).scaleb(Decimal(number).as_tuple().exponent - 1)


def report_body_sha256(report: dict) -> str:
    """SHA-256 of ``report`` without its ``provenance`` block: sorted keys, compact separators, ASCII, UTF-8.

    Same definition as ``report_body_sha256`` in ``scripts/validate_bdgd_against_opendss.py`` (the writer).
    """
    body = {k: v for k, v in report.items() if k != "provenance"}
    text = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _dig_path(payload, dotted: str):
    """Like :func:`_dig`, and a numeric part indexes a list (``feeders.0.max_abs_dv_pu``)."""
    cur = payload
    for part in dotted.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        elif isinstance(cur, list) and part.isdigit() and int(part) < len(cur):
            cur = cur[int(part)]
        else:
            return None
    return cur


def check_bdgd_validation_citation(c: Citation, results: list[Path]) -> list[str]:
    """Problems with one ``source=bdgd-validation`` citation (empty list when it traces)."""
    if not (c.file_name and c.field):
        return ["bdgd-validation tag needs file= and field="]
    if Path(c.file_name).name != c.file_name:
        return [f"file= must be a bare file name, not a path (got {c.file_name!r})"]
    path = next((d / c.file_name for d in results if (d / c.file_name).is_file()), None)
    if path is None:
        return [f"BDGD cross-check report {c.file_name!r} not found in the result directories"]
    try:
        report = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        return [f"{c.file_name} is not valid JSON ({exc})"]
    if not isinstance(report, dict):
        return [f"{c.file_name} is not a JSON object"]
    problems: list[str] = []
    value = _dig_path(report, c.field)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        problems.append(f"field {c.field!r} is not a number in the report (got {value!r})")
    elif _differs(value, c.number):
        problems.append(f"text says {c.number} but the report has {c.field} = {value}")
    prov = report.get("provenance")
    prov = prov if isinstance(prov, dict) else {}
    if "git_dirty" not in prov:
        problems.append("report has no provenance.git_dirty (regenerate it with the current script)")
    elif prov["git_dirty"] is not False:
        problems.append(f"report was produced on a dirty tree (git_dirty = {prov['git_dirty']!r}): rerun on a clean tree")
    for key in ("git_commit", "device"):
        if not prov.get(key):
            problems.append(f"report has no provenance.{key}")
    sha = prov.get("report_sha256")
    if not isinstance(sha, str) or not SHA256.match(sha):
        problems.append("report has no provenance.report_sha256")
    elif report_body_sha256(report) != sha:
        problems.append("report body no longer matches provenance.report_sha256 (the file was edited after the run)")
    return problems


def check_validation_citation(c: Citation, results: list[Path], protocol_dir: Path) -> list[str]:
    """Problems with one ``source=validation`` citation (empty list when it traces)."""
    if not (c.file_name and c.network and c.criterion and c.field):
        return ["validation tag needs file=, network=, criterion= and field="]
    path = next((d / c.file_name for d in results if (d / c.file_name).is_file()), None)
    if path is None:
        return [f"validation report {c.file_name!r} not found in the result directories"]
    rows = [r for r in json.loads(path.read_text(encoding="utf-8")).get("rows", [])
            if r.get("network") == c.network and r.get("criterion") == c.criterion]
    if len(rows) != 1:
        return [f"{len(rows)} rows for network {c.network!r}, criterion {c.criterion!r} in {c.file_name}"]
    row = rows[0]
    problems: list[str] = []
    value = row.get(c.field)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        problems.append(f"field {c.field!r} is not a number in the row (got {value!r})")
    elif _differs(value, c.number):
        problems.append(f"text says {c.number} but the row has {c.field} = {value}")
    if "git_dirty" not in row:
        problems.append("row has no git_dirty (regenerate the report with the current script)")
    elif row["git_dirty"] is not False:
        problems.append(f"row was produced on a dirty tree (git_dirty = {row['git_dirty']!r}): rerun on a clean tree")
    needs_protocol = row.get("protocol_applicable") is not False
    for key in ("git_commit", "device", *(("protocol_id",) if needs_protocol else ())):
        if not row.get(key):
            problems.append(f"row has no {key}")
    sha = row.get("protocol_sha256")
    if not needs_protocol:
        pass
    elif not isinstance(sha, str) or not SHA256.match(sha):
        problems.append("row has no protocol_sha256")
    elif row.get("protocol_id"):
        pfile = protocol_dir / f"{row['protocol_id']}.json"
        if not pfile.is_file():
            problems.append(f"protocol file {pfile} not found to verify the hash")
        elif hashlib.sha256(pfile.read_bytes()).hexdigest() != sha:
            problems.append(f"protocol {pfile.name} no longer matches the hash the report recorded")
    return problems


def check_citation(c: Citation, rows: dict[tuple[str, str, str], dict], protocol_dir: Path) -> list[str]:
    """Problems with one citation (empty list when it traces)."""
    if not (c.protocol and c.run and c.method and c.field):
        return ["tag needs protocol=, run=, method= and field="]
    payload = rows.get((c.protocol, c.run, c.method))
    if payload is None:
        return [f"no result row for protocol {c.protocol!r}, run {c.run!r}, method {c.method!r}"]
    problems: list[str] = []
    value = _dig(payload, c.field)
    if isinstance(value, str):           # e.g. the error of a baseline_infeasible row: cite a number inside it
        if not any(not _differs(float(n), c.number) for n in NUMBER.findall(value)):
            problems.append(f"text says {c.number} but no number in {c.field} = {value!r} matches it")
    elif isinstance(value, bool) or not isinstance(value, (int, float)):
        problems.append(f"field {c.field!r} is not a number in the row (got {value!r})")
    else:
        if _differs(value, c.number):
            problems.append(f"text says {c.number} but the row has {c.field} = {value}")
    commit = _dig(payload, "provenance.git_commit")
    if not commit:
        problems.append("row has no provenance.git_commit")
    if not payload.get("device"):
        problems.append("row has no device")
    marker_path = Path(payload["_results_dir"]) / "_runs" / f"{c.run}.json"
    if not marker_path.is_file():
        problems.append(f"no run marker {marker_path}")
        return problems
    marker = json.loads(marker_path.read_text(encoding="utf-8"))
    if marker.get("protocol_id") != c.protocol:
        problems.append(f"run marker is for protocol {marker.get('protocol_id')!r}, not {c.protocol!r}")
    sha = marker.get("protocol_sha256")
    if not isinstance(sha, str) or not SHA256.match(sha):
        problems.append("run marker has no protocol_sha256")
    else:
        pfile = protocol_dir / f"{marker.get('protocol_id', '')}.json"
        if not pfile.is_file():
            problems.append(f"protocol file {pfile} not found to verify the hash")
        elif hashlib.sha256(pfile.read_bytes()).hexdigest() != sha:
            problems.append(f"protocol {pfile.name} no longer matches the hash the run recorded")
    if not marker.get("commit"):
        problems.append("run marker has no commit")
    elif commit and marker["commit"] != commit:
        problems.append("row commit differs from the run marker commit")
    return problems


def _identifier_like(line: str, m: re.Match) -> bool:
    """A match glued to letters on both sides (``v2.1a``) or after an underscore or a letter-digit
    run (``bus_1.5``, ``A1e5``) is part of a name, not a number. A unit after the number (``2.168MW``,
    ``5.8us``) or a letter before it (``x0.25``) still counts as a number."""
    before = line[m.start() - 1] if m.start() else ""
    after = line[m.end()] if m.end() < len(line) else ""
    if before == "_" or (before.isalpha() and after.isalpha()):
        return True
    return "." not in m.group() and (before.isalnum() or before == "_")      # a bare exponent such as 3e5


def untagged_table_decimals(path: Path) -> list[tuple[int, str]]:
    """(line, number) of every decimal in a markdown table row without a trace tag after it.

    Fenced code blocks, tables allowlisted with ``<!-- trace: parameters|timing -->`` and identifier code spans
    (:data:`IDENTIFIER_SPAN`) are skipped.
    """
    out: list[tuple[int, str]] = []
    lines = path.read_text(encoding="utf-8").splitlines()
    fenced = in_table = allowed = False
    for n, line in enumerate(lines, 1):
        if line.lstrip().startswith("```"):
            fenced = not fenced
        if fenced or not line.lstrip().startswith("|"):
            in_table = False
            continue
        if not in_table:                       # first row of a table: look back for the allowlist comment
            in_table = True
            prev = next((x for x in reversed(lines[:n - 1]) if x.strip()), "")
            allowed = bool(ALLOW_TABLE.fullmatch(prev.strip()))
        if allowed:
            continue
        tagged = {m.end("num") for m in TAG.finditer(line)}
        spans = [m.span() for rx in (TRACE_SPAN, IDENTIFIER_SPAN) for m in rx.finditer(line)]
        for m in DECIMAL.finditer(line):
            if _identifier_like(line, m):
                continue
            if m.end() not in tagged and not any(a <= m.start() < b for a, b in spans):
                out.append((n, m.group()))
    return out


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--results", nargs="+", required=True, type=Path,
                   help="Result directories (Bronze parquet plus _runs/ markers).")
    p.add_argument("--docs", nargs="+", type=Path, default=None,
                   help="Markdown files or directories (scanned recursively for *.md) "
                        "(default: README.md and docs/*.md).")
    p.add_argument("--protocol-dir", type=Path, default=ROOT / "protocol")
    p.add_argument("--require-tags", action="store_true", help="Fail when no cited number carries a trace tag.")
    p.add_argument("--strict-tables", action="store_true",
                   help="Also fail for every decimal in a markdown table row without a trace tag "
                        "(docs/CHANGES_*.md and tables marked <!-- trace: parameters|timing --> are skipped).")
    args = p.parse_args(argv)

    docs = args.docs or [ROOT / "README.md", *sorted((ROOT / "docs").glob("*.md"))]
    docs = [f for d in docs for f in (sorted(d.rglob("*.md")) if d.is_dir() else [d])]
    missing = [str(d) for d in docs if not d.is_file()] + [str(r) for r in args.results if not r.is_dir()]
    if missing:
        print(f"Not found: {', '.join(missing)}. Pass existing paths.", file=sys.stderr)
        return 2
    citations = [c for d in docs for c in parse_citations(d)]
    if not citations:
        print("No trace tags found.", file=sys.stderr if args.require_tags else sys.stdout)
        return 1 if args.require_tags else 0
    rows = load_rows(args.results)
    failures = 0
    for c in citations:
        if c.source == "validation":
            where, found = f"validation/{c.file_name}/{c.network}/{c.criterion}/{c.field}",                 check_validation_citation(c, args.results, args.protocol_dir)
        elif c.source == "bdgd-validation":
            where, found = f"bdgd-validation/{c.file_name}/{c.field}", check_bdgd_validation_citation(c, args.results)
        else:
            where, found = f"{c.protocol}/{c.run}/{c.method}/{c.field}", check_citation(c, rows, args.protocol_dir)
        for problem in found:
            failures += 1
            print(f"{c.file}:{c.line}: {c.number} [{where}]: {problem}", file=sys.stderr)
    if args.strict_tables:
        for d in docs:
            if d.name.startswith("CHANGES_"):
                continue
            for line_no, number in untagged_table_decimals(d):
                failures += 1
                print(f"{d}:{line_no}: {number} [table]: decimal in a table row without a trace tag "
                      "(tag it, or mark the table <!-- trace: parameters --> / <!-- trace: timing -->)",
                      file=sys.stderr)
    print(f"{len(citations)} cited number(s), {failures} problem(s).")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
