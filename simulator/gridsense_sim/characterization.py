"""Per-component provenance tables of the data sources (``docs/characterization/<source>.yaml``).

Each data source (the BDGD converter, each loader of :mod:`.networks`) has one YAML file::

    source_id: bdgd_converter          # equals the file name without extension
    description: ...
    rows:
      - component: ...                 # one row per modelled component or parameter group
        pandapower_element: line       # a pandapower element table (see PANDAPOWER_ELEMENTS)
        parameters_and_units: ...
        value_or_rule: ...
        source_reference: ...
        provenance_class: catalogue    # measured | typical | catalogue | assumed
        basis: catalogue_table         # metered | register | campaign_sample | catalogue_table | standard |
                                       # literature | modeller_default | generated_archetype
        source_version: ...
        spatial_scope: ...
        validity_range: ...
        bias_direction: unknown        # optimistic | pessimistic | neutral | unknown (for hosting capacity)
        sensitivity_flag: unknown      # high | medium | low | unknown
        simplification: ...
        verification_status: to_verify # verified | to_verify | not_applicable

``verified`` means the statement was confirmed against the code of this repository; everything
else is ``to_verify``. :func:`validate_file` fails on a missing or extra field, an unknown class or
status, an empty text field, a ``source_id`` that differs from the file name and a duplicated
(component, element) pair. :func:`check_coverage` fails when the network contains a pandapower element
type (a non-empty element table) that has no row. :data:`SCHEMA` is the single source of the rules;
``docs/characterization/schema.json`` is generated from it (``scripts/describe_networks.py --write-schema``)
and a test keeps the two equal.

Reading YAML needs PyYAML (``pip install pyyaml``); nothing else in the package does.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .pathutil import rel_path

PROVENANCE_CLASSES = ("measured", "typical", "catalogue", "assumed")
BASES = ("metered", "register", "campaign_sample", "catalogue_table", "standard", "literature",
         "modeller_default", "generated_archetype")
VERIFICATION_STATUSES = ("verified", "to_verify", "not_applicable")
BIAS_DIRECTIONS = ("optimistic", "pessimistic", "neutral", "unknown")
SENSITIVITY_FLAGS = ("high", "medium", "low", "unknown")
PANDAPOWER_ELEMENTS = (
    "bus", "line", "trafo", "trafo3w", "ext_grid", "load", "asymmetric_load", "sgen", "asymmetric_sgen", "gen",
    "storage", "shunt", "impedance", "switch", "ward", "xward", "dcline", "motor", "svc", "tcsc", "ssc", "vsc")
TEXT_FIELDS = ("component", "parameters_and_units", "value_or_rule", "source_reference", "source_version",
               "spatial_scope", "validity_range", "simplification")
ENUM_FIELDS = {
    "pandapower_element": PANDAPOWER_ELEMENTS, "provenance_class": PROVENANCE_CLASSES, "basis": BASES,
    "bias_direction": BIAS_DIRECTIONS, "sensitivity_flag": SENSITIVITY_FLAGS,
    "verification_status": VERIFICATION_STATUSES,
}
ROW_FIELDS = ("component", "pandapower_element", "parameters_and_units", "value_or_rule", "source_reference",
              "provenance_class", "basis", "source_version", "spatial_scope", "validity_range", "bias_direction",
              "sensitivity_flag", "simplification", "verification_status")

SCHEMA: dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "GridSense per-component provenance table (one file per data source)",
    "type": "object",
    "additionalProperties": False,
    "required": ["source_id", "description", "rows"],
    "properties": {
        "source_id": {"type": "string", "minLength": 1},
        "description": {"type": "string", "minLength": 1},
        "rows": {
            "type": "array", "minItems": 1,
            "items": {
                "type": "object", "additionalProperties": False, "required": list(ROW_FIELDS),
                "properties": {
                    **{f: {"type": "string", "minLength": 1} for f in TEXT_FIELDS},
                    **{f: {"enum": list(v)} for f, v in ENUM_FIELDS.items()},
                },
            },
        },
    },
}

ROOT = Path(__file__).resolve().parents[2]
CHARACTERIZATION_DIR = ROOT / "docs" / "characterization"


class ProvenanceError(ValueError):
    """A provenance table is invalid or does not cover a network."""


def _load_yaml(path: Path) -> Any:
    try:
        import yaml
    except ImportError as exc:  # pragma: no cover - PyYAML is in the dev extra
        raise ImportError("Reading provenance tables needs PyYAML: pip install pyyaml") from exc
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def validate_document(doc: Any, *, file_stem: str | None = None) -> list[str]:
    """Problems of one parsed table (an empty list when it is valid)."""
    if not isinstance(doc, dict):
        return ["the file is not a mapping"]
    errors: list[str] = []
    for key in SCHEMA["required"]:
        if key not in doc:
            errors.append(f"missing top-level field '{key}'")
    errors += [f"unknown top-level field '{k}'" for k in doc if k not in SCHEMA["properties"]]
    for key in ("source_id", "description"):
        if key in doc and not (isinstance(doc[key], str) and doc[key].strip()):
            errors.append(f"'{key}' must be a non-empty string")
    if file_stem is not None and isinstance(doc.get("source_id"), str) and doc["source_id"] != file_stem:
        errors.append(f"source_id '{doc['source_id']}' differs from the file name '{file_stem}'")
    rows = doc.get("rows")
    if rows is None:
        return errors
    if not isinstance(rows, list) or not rows:
        return errors + ["'rows' must be a non-empty list"]
    seen: set[tuple[str, str]] = set()
    for i, row in enumerate(rows):
        where = f"rows[{i}]"
        if not isinstance(row, dict):
            errors.append(f"{where} is not a mapping")
            continue
        errors += [f"{where}: missing field '{f}'" for f in ROW_FIELDS if f not in row]
        errors += [f"{where}: unknown field '{f}'" for f in row if f not in ROW_FIELDS]
        for f in TEXT_FIELDS:
            if f in row and not (isinstance(row[f], str) and row[f].strip()):
                errors.append(f"{where}: '{f}' must be a non-empty string")
        for f, allowed in ENUM_FIELDS.items():
            if f in row and row[f] not in allowed:
                errors.append(f"{where}: unknown {f} {row[f]!r}; allowed: {list(allowed)}")
        key = (str(row.get("component")), str(row.get("pandapower_element")))
        if key in seen:
            errors.append(f"{where}: duplicate (component, pandapower_element) {key}")
        seen.add(key)
    return errors


def validate_file(path: str | Path) -> dict[str, Any]:
    """Load and validate one table; raises :class:`ProvenanceError` listing every problem."""
    path = Path(path)
    errors = validate_document(_load_yaml(path), file_stem=path.stem)
    if errors:
        raise ProvenanceError(f"{path.name}: " + "; ".join(errors))
    return _load_yaml(path)


def load_source(source_id: str, directory: str | Path | None = None) -> dict[str, Any]:
    """The validated table of ``source_id``."""
    path = Path(directory or CHARACTERIZATION_DIR) / f"{source_id}.yaml"
    if not path.is_file():
        raise ProvenanceError(f"no provenance table for source '{source_id}' ({rel_path(path, ROOT)}).")
    return validate_file(path)


def source_files(directory: str | Path | None = None) -> list[Path]:
    return sorted(Path(directory or CHARACTERIZATION_DIR).glob("*.yaml"))


def elements_present(net) -> list[str]:
    """pandapower element tables of ``net`` with at least one row (a table that is empty is not present)."""
    present = [e for e in PANDAPOWER_ELEMENTS if e in net and hasattr(net[e], "__len__") and len(net[e])]
    return present


def check_coverage(net, table: dict[str, Any]) -> list[str]:
    """Element types in ``net`` without a row in ``table``; empty when the table covers the network."""
    covered = {row["pandapower_element"] for row in table["rows"]}
    return [e for e in elements_present(net) if e not in covered]


def require_coverage(net, table: dict[str, Any]) -> None:
    missing = check_coverage(net, table)
    if missing:
        raise ProvenanceError(
            f"source '{table['source_id']}' has no provenance row for pandapower element(s) {missing} "
            "present in the network.")


def summary(table: dict[str, Any]) -> dict[str, Any]:
    """Counts of the table by class and verification status (for the descriptor report)."""
    rows = table["rows"]
    out: dict[str, Any] = {"source_id": table["source_id"], "n_rows": len(rows)}
    for field, values in (("provenance_class", PROVENANCE_CLASSES), ("verification_status", VERIFICATION_STATUSES)):
        out[field] = {v: sum(1 for r in rows if r[field] == v) for v in values}
    return out


__all__ = ["CHARACTERIZATION_DIR", "ProvenanceError", "ROW_FIELDS", "SCHEMA", "check_coverage", "elements_present",
           "load_source", "require_coverage", "source_files", "summary", "validate_document", "validate_file"]
