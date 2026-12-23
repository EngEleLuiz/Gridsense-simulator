"""Draft and checklist text, the generated files and the guards of the builder."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from gridsense_sim import benchmark_draft as bd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import build_protocol_v7_draft as build  # noqa: E402


def test_deviation_rows_cover_the_five_subjects():
    rows = bd.deviation_rows("panel-v7-draft", "2026-12-19", "seed-x")
    assert [s for s, _ in rows] == ["panel", "selection rule", "EN 50160 sensitivity", "substitution rule",
                                  "limit-family metric"]
    assert all(r.startswith("| DEV-<n> |") and r.endswith("|") for _, r in rows)
    assert "to_verify" in rows[2][1] and "7 days" in rows[2][1]
    assert "post hoc and exploratory" in rows[4][1] and "No new hypothesis" in rows[4][1]


def test_checklist_marks_and_summary():
    items = [{"status": "DONE", "text": "a", "evidence": ["x"]}, {"status": "OPEN", "text": "b", "evidence": []},
             {"status": "FAILED", "text": "c", "evidence": ["y"]}]
    text = bd.render_checklist(items, {"k": "v"})
    assert "1. [x] **a**" in text and "2. [ ] **b**" in text and "3. [!] **c**" in text
    assert "1 done, 1 open, 1 failed" in text


def test_delimitations_are_stated():
    joined = " ".join(bd.DELIMITATIONS)
    for needle in ("One transformer per unit", "reticulated or meshed", "72 to 99 percent", "descriptive and not predictors"):
        assert needle in joined


def test_substitution_text_names_the_three_conditions_and_the_blindness():
    t = bd.SUBSTITUTION_TEXT
    assert "loader exists" in t and "licence manifest is complete" in t and "1e-3 pu" in t and "reads no hosting-capacity" in t


def test_evaluator_hash_is_stable_and_covers_the_composed_modules():
    h1, parts = build.evaluator_hash(ROOT)
    assert h1 == build.evaluator_hash(ROOT)[0] and len(parts) == len(build.EVALUATOR_FILES) > 5


def test_bdgd_index_filter():
    assert build.bdgd_in_index(["a.py", "data/raw/x.gdb/a", "docs/x.gpkg", "data-manifests/eu/simbench.json"]) == \
        ["data/raw/x.gdb/a", "docs/x.gpkg"]


def test_builder_refuses_to_write_into_protocol():
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "build_protocol_v7_draft.py"), "--out-dir",
                        str(ROOT / "protocol")], capture_output=True, text=True, cwd=ROOT)
    assert r.returncode == 2 and "refusing" in r.stderr


def test_builder_source_has_no_write_to_protected_folders():
    src = (ROOT / "scripts" / "build_protocol_v7_draft.py").read_text(encoding="utf-8")
    assert "write_text" in src and src.count("write_text(") == 2      # the draft and the checklist, nothing else


@pytest.mark.skipif(not (ROOT / "docs" / "drafts" / "protocol-v7-draft.md").is_file(), reason="draft not generated yet")
def test_generated_files_are_ascii_and_contain_no_result_value():
    for name in ("protocol-v7-draft.md", "v7-freeze-checklist.md"):
        text = (ROOT / "docs" / "drafts" / name).read_text(encoding="utf-8")
        text.encode("ascii")
        for word in ("lambda_max", "lambda_fail", "hosting capacity of"):
            assert word not in text
