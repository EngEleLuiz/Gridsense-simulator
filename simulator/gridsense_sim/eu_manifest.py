"""Licence manifests of the open European LV sources (``data-manifests/eu/<source_id>.json``).

One JSON file per source. The manifest is the single place that records where a network comes from, under what licence it
may be used and redistributed, which file bytes the loader expects (SHA-256) and what the loaded network must look like
(expected counts). Loaders (:mod:`.eu_loaders`, :mod:`.eu_dss`) read it; nothing third-party is ever committed, the
real files live under the git-ignored ``data/eu/<source_id>/``.

Fields::

    source_id, title, owner, url, doi, retrieved_on, version        free text, ``null`` while unknown
    licence_name, licence_url
    licence_status               stated_open | not_found | pending_permission
    attribution_text
    share_alike                  true | false | "unknown"
    redistribution_in_repository allowed | not_allowed | unknown
    files                        [{"path": relative to data/eu/<source_id>/, "sha256": hex or null}]
    expected                     {network key: {"lv_buses", "lines", "loads", "transformer_kva"}} (numbers or null)
    loader                       optional loader parameters (base voltage, layout, ...), see the loaders
    notes                        optional free text

Consistency rules checked by :func:`validate_manifest`: ``stated_open`` needs a licence name and URL;
``pending_permission`` and ``not_found`` never allow redistribution; ``allowed`` redistribution needs ``stated_open``.
A ``null`` SHA-256 means the owner has not recorded the file yet: :func:`verify_files` refuses to run on it.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from .pathutil import rel_path

LICENCE_STATUSES = ("stated_open", "not_found", "pending_permission")
REDISTRIBUTION = ("allowed", "not_allowed", "unknown")
SHARE_ALIKE = (True, False, "unknown")
EXPECTED_FIELDS = ("lv_buses", "lines", "loads", "transformer_kva")
NULLABLE_TEXT = ("title", "owner", "url", "doi", "retrieved_on", "version", "licence_name", "licence_url")
REQUIRED = ("source_id", *NULLABLE_TEXT, "licence_status", "attribution_text", "share_alike",
            "redistribution_in_repository", "files", "expected")
OPTIONAL = ("loader", "notes")

ROOT = Path(__file__).resolve().parents[2]
MANIFEST_DIR = ROOT / "data-manifests" / "eu"
DATA_DIR = ROOT / "data" / "eu"


class EuManifestError(ValueError):
    """A manifest is invalid, or the files on disk do not match it."""


def validate_manifest(doc: Any, *, file_stem: str | None = None) -> list[str]:
    """Problems of one parsed manifest (empty list when valid)."""
    if not isinstance(doc, dict):
        return ["the manifest is not a JSON object"]
    errors = [f"missing field '{k}'" for k in REQUIRED if k not in doc]
    errors += [f"unknown field '{k}'" for k in doc if k not in REQUIRED + OPTIONAL]
    for k in NULLABLE_TEXT:
        if k in doc and doc[k] is not None and not (isinstance(doc[k], str) and doc[k].strip()):
            errors.append(f"'{k}' must be a non-empty string or null")
    for k in ("source_id", "attribution_text"):
        if k in doc and not (isinstance(doc[k], str) and doc[k].strip()):
            errors.append(f"'{k}' must be a non-empty string")
    if file_stem is not None and doc.get("source_id") != file_stem:
        errors.append(f"source_id {doc.get('source_id')!r} differs from the file name {file_stem!r}")
    if "licence_status" in doc and doc["licence_status"] not in LICENCE_STATUSES:
        errors.append(f"unknown licence_status {doc['licence_status']!r}; allowed: {list(LICENCE_STATUSES)}")
    if "redistribution_in_repository" in doc and doc["redistribution_in_repository"] not in REDISTRIBUTION:
        errors.append(f"unknown redistribution_in_repository {doc['redistribution_in_repository']!r}; "
                      f"allowed: {list(REDISTRIBUTION)}")
    if "share_alike" in doc and not (doc["share_alike"] is True or doc["share_alike"] is False
                                     or doc["share_alike"] == "unknown"):
        errors.append("share_alike must be true, false or \"unknown\"")
    status, redist = doc.get("licence_status"), doc.get("redistribution_in_repository")
    if status == "stated_open" and not (doc.get("licence_name") and doc.get("licence_url")):
        errors.append("licence_status stated_open needs licence_name and licence_url")
    if status in ("pending_permission", "not_found") and redist == "allowed":
        errors.append(f"licence_status {status} cannot allow redistribution in the repository")
    if redist == "allowed" and status != "stated_open":
        errors.append("redistribution allowed needs licence_status stated_open")
    files = doc.get("files")
    if files is not None:
        if not isinstance(files, list):
            errors.append("'files' must be a list")
        else:
            for i, f in enumerate(files):
                ok = isinstance(f, dict) and set(f) == {"path", "sha256"} and isinstance(f["path"], str) and f["path"]
                sha = f.get("sha256") if isinstance(f, dict) else None
                if not ok or not (sha is None or (isinstance(sha, str) and len(sha) == 64
                                                  and all(c in "0123456789abcdef" for c in sha))):
                    errors.append(f"files[{i}] must be {{path, sha256 (64 hex or null)}}")
    expected = doc.get("expected")
    if expected is not None:
        if not isinstance(expected, dict):
            errors.append("'expected' must be an object keyed by network key")
        else:
            for key, row in expected.items():
                if not isinstance(row, dict) or set(row) != set(EXPECTED_FIELDS):
                    errors.append(f"expected[{key!r}] must have exactly {list(EXPECTED_FIELDS)}")
                    continue
                for field, value in row.items():
                    if value is not None and not (isinstance(value, (int, float)) and not isinstance(value, bool)
                                                  and value >= 0):
                        errors.append(f"expected[{key!r}].{field} must be a non-negative number or null")
    return errors


def load_manifest(source_id: str, directory: str | Path | None = None) -> dict[str, Any]:
    """The validated manifest of ``source_id``."""
    path = Path(directory or MANIFEST_DIR) / f"{source_id}.json"
    if not path.is_file():
        raise EuManifestError(f"no manifest for source '{source_id}' ({rel_path(path, ROOT)}).")
    doc = json.loads(path.read_text(encoding="utf-8"))
    errors = validate_manifest(doc, file_stem=path.stem)
    if errors:
        raise EuManifestError(f"{path.name}: " + "; ".join(errors))
    return doc


def manifest_files(directory: str | Path | None = None) -> list[Path]:
    return sorted(Path(directory or MANIFEST_DIR).glob("*.json"))


def sha256_file(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_files(manifest: dict[str, Any], root: str | Path, *, prefix: str = "") -> None:
    """Every file of the manifest (under ``prefix``) exists under ``root`` with the recorded SHA-256; a null hash is refused."""
    root = Path(root)
    problems = []
    listed = [f for f in manifest["files"] if f["path"].startswith(prefix)]
    if not listed:
        problems.append("the manifest lists no file" + (f" under {prefix!r}" if prefix else ""))
    for f in listed:
        path = root / f["path"]
        if f["sha256"] is None:
            problems.append(f"{f['path']}: sha256 is not recorded in the manifest (owner must fill it in)")
        elif not path.is_file():
            problems.append(f"{f['path']}: not found under {rel_path(root, ROOT)}")
        elif sha256_file(path) != f["sha256"]:
            problems.append(f"{f['path']}: sha256 differs from the manifest")
    if problems:
        raise EuManifestError(f"source '{manifest['source_id']}': " + "; ".join(problems))


def network_counts(net) -> dict[str, float]:
    """Counts as the manifests define them: LV buses are buses below 1 kV; loads include asymmetric loads."""
    n_trafo = len(net.trafo)
    return {"lv_buses": int((net.bus["vn_kv"] < 1.0).sum()), "lines": int(len(net.line)),
            "loads": int(len(net.load) + (len(net.asymmetric_load) if "asymmetric_load" in net else 0)),
            "transformer_kva": float(net.trafo["sn_mva"].iloc[0] * 1000.0) if n_trafo == 1 else None}


def check_counts(net, manifest: dict[str, Any], key: str) -> list[str]:
    """Differences between the network and ``manifest['expected'][key]`` (null expectations are skipped)."""
    if key not in manifest["expected"]:
        return [f"manifest has no expected counts for '{key}'"]
    got, want = network_counts(net), manifest["expected"][key]
    out = []
    for field in EXPECTED_FIELDS:
        if want[field] is not None and (got[field] is None or abs(got[field] - want[field]) > 1e-9):
            out.append(f"{field}: loaded {got[field]}, manifest expects {want[field]}")
    return out


__all__ = ["DATA_DIR", "EXPECTED_FIELDS", "EuManifestError", "LICENCE_STATUSES", "MANIFEST_DIR", "check_counts",
           "load_manifest", "manifest_files", "network_counts", "sha256_file", "validate_manifest", "verify_files"]
