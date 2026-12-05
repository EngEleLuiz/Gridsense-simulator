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
SHA256 = re.compile(r"^[0-9a-f]{64}$")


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
    for key in ("git_commit", "device", "protocol_id"):
        if not row.get(key):
            problems.append(f"row has no {key}")
    sha = row.get("protocol_sha256")
    if not isinstance(sha, str) or not SHA256.match(sha):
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


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--results", nargs="+", required=True, type=Path,
                   help="Result directories (Bronze parquet plus _runs/ markers).")
    p.add_argument("--docs", nargs="+", type=Path, default=None,
                   help="Markdown files or directories (scanned recursively for *.md) "
                        "(default: README.md and docs/*.md).")
    p.add_argument("--protocol-dir", type=Path, default=ROOT / "protocol")
    p.add_argument("--require-tags", action="store_true", help="Fail when no cited number carries a trace tag.")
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
        else:
            where, found = f"{c.protocol}/{c.run}/{c.method}/{c.field}", check_citation(c, rows, args.protocol_dir)
        for problem in found:
            failures += 1
            print(f"{c.file}:{c.line}: {c.number} [{where}]: {problem}", file=sys.stderr)
    print(f"{len(citations)} cited number(s), {failures} problem(s).")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
