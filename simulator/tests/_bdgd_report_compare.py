"""Comparison of two BDGD cross-check reports of the same input (no OpenDSS needed, so it can be unit-tested)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

import check_traceability as ct  # noqa: E402

PROVENANCE_KEYS = ("git_commit", "git_dirty", "device", "generated_utc", "tool", "tool_version", "report_sha256")
VOLATILE = {"generated_utc"}        # the only provenance field allowed to differ between two runs
FORBIDDEN_IN_BODY = ("timestamp", "generated", "utc", "commit")


def _body(report: dict) -> dict:
    return {k: v for k, v in report.items() if k != "provenance"}


def _canonical(body: dict) -> str:
    return json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def assert_runs_agree(a: dict, b: dict) -> None:
    """Two reports of one input: identical bodies, a complete provenance block, and nothing else differing."""
    for report in (a, b):
        prov = report.get("provenance")
        assert isinstance(prov, dict), "report has no provenance block"
        missing = [k for k in PROVENANCE_KEYS if k not in prov]
        assert not missing, f"provenance lacks {missing}"
        assert prov["report_sha256"] == ct.report_body_sha256(report), "report_sha256 is not the hash of the body"
        text = _canonical(_body(report))
        assert not any(k in text for k in FORBIDDEN_IN_BODY), "the report body carries a timestamp or commit"
    assert _canonical(_body(a)) == _canonical(_body(b)), "the report bodies differ between two runs"
    assert a["provenance"]["report_sha256"] == b["provenance"]["report_sha256"]
    differing = {k for k in {*a["provenance"], *b["provenance"]} if a["provenance"].get(k) != b["provenance"].get(k)}
    assert differing <= VOLATILE, f"provenance fields other than {sorted(VOLATILE)} differ: {sorted(differing - VOLATILE)}"
