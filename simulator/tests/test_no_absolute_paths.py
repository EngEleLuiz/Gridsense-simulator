"""No generated or committed draft file carries an absolute local path; generators write repository-relative paths.

The samples of absolute paths are assembled from pieces so that no line of this file is itself an absolute path.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from gridsense_sim import benchmark_panel as bp
from gridsense_sim import benchmark_runs as br
from gridsense_sim import eu_manifest as em
from gridsense_sim.pathutil import absolute_path_in, rel_path, scrub_paths

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import build_protocol_v7_draft as build  # noqa: E402
import run_protocol_v7 as rp  # noqa: E402

BS, FS = "\\", "/"
USERS = "Us" + "ers"
POSITIVE = [
    "C" + ":" + BS + USERS + BS + "someone" + BS + "repo" + BS + "x.json",
    "c" + ":" + FS + USERS + FS + "someone" + FS + "repo",
    "D" + ":" + BS + "data",
    BS + BS + "server" + BS + "share" + BS + "file.csv",
    FS + USERS + FS + "someone" + FS + "repo",
    FS + "ho" + "me" + FS + "someone" + FS + "repo",
    FS + "mn" + "t" + FS + "c" + FS + USERS + FS + "someone",
    "file" + ":" + FS + FS + FS + "C" + ":" + FS + "x",
    "file" + ":" + FS + FS + "host" + FS + "x",
    "no manifest for source 'a' (" + "C" + ":" + BS + USERS + BS + "x" + BS + "a.json).",
    "read '" + FS + "ho" + "me" + FS + "x" + "' now",
    "path=" + FS + USERS + FS + "x",
]
NEGATIVE = [
    "data/eu/x.json", "docs/drafts/protocol-v7-draft.md", "https://example.org/a/b?c=d", "http://localhost:8000/x",
    "the users of the network and the home owner", "see data-manifests/eu/oviedo_urban.json", "220/127 V and 380/220 V",
    "a/home/b and x/mnt/y", "0.95 to 1.05 pu", "", "relative" + FS + "only", "sha256 of 39_semi_urban/bus.csv is not recorded",
]


# ------------------------------------------------------------------------------------------------ 1: the detector
@pytest.mark.parametrize("text", POSITIVE)
def test_detector_flags_absolute_local_paths(text):
    assert absolute_path_in(text)


@pytest.mark.parametrize("text", NEGATIVE)
def test_detector_leaves_relative_paths_urls_and_prose_alone(text):
    assert not absolute_path_in(text)


def test_rel_path_is_relative_with_forward_slashes_and_falls_back_to_the_file_name(tmp_path):
    (tmp_path / "data-manifests" / "eu").mkdir(parents=True)
    assert rel_path(tmp_path / "data-manifests" / "eu" / "a.json", tmp_path) == "data-manifests/eu/a.json"
    assert rel_path(tmp_path, tmp_path) == "."
    outside = tmp_path.parent / "elsewhere" / "b.json"
    assert rel_path(outside, tmp_path) == "b.json"
    for text in (rel_path(tmp_path / "x" / "y.json", tmp_path), rel_path(outside, tmp_path)):
        assert not absolute_path_in(text)


def test_scrub_paths_removes_the_repository_root_in_either_slash_form(tmp_path):
    root = tmp_path.resolve()
    for text in (f"not found: {root / 'data' / 'x.csv'}", f"not found: {root.as_posix()}/data/x.csv"):
        cleaned = scrub_paths(text, root)
        assert not absolute_path_in(cleaned) and "data" in cleaned and "x.csv" in cleaned
    assert scrub_paths("nothing to clean", root) == "nothing to clean"


# ------------------------------------------------------------------------------------------------ 2: committed drafts
def _tracked_drafts() -> list[Path]:
    try:
        out = subprocess.run(["git", "ls-files", "-z", "docs/drafts"], cwd=ROOT, capture_output=True, check=True, timeout=60)
        names = [n for n in out.stdout.decode("utf-8").split("\0") if n]
    except (OSError, subprocess.SubprocessError):
        names = []
    files = [ROOT / n for n in names] or sorted(p for p in (ROOT / "docs" / "drafts").glob("*") if p.is_file())
    return [p for p in files if p.suffix.lower() in (".md", ".json", ".txt", ".csv")]


def test_the_committed_drafts_are_found():
    assert {p.name for p in _tracked_drafts()} >= {"protocol-v7-draft.md", "v7-freeze-checklist.md", "protocol-v7-draft.json"}


def test_no_file_under_docs_drafts_holds_an_absolute_local_path():
    offenders = []
    for path in _tracked_drafts():
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if absolute_path_in(line) or any(absolute_path_in(cell.strip(" `")) for cell in line.split("|")):
                offenders.append(f"{path.relative_to(ROOT).as_posix()}:{n}")
    assert not offenders, "absolute local path in: " + ", ".join(offenders)


# ------------------------------------------------------------------------------------------------ 3: generators
@pytest.fixture
def documents(tmp_path, monkeypatch):
    """The builder's documents with a licence-manifest folder that lives under an absolute tmp_path (and is empty)."""
    manifests = tmp_path / "data-manifests" / "eu"
    manifests.mkdir(parents=True)
    monkeypatch.setattr(em, "ROOT", tmp_path)                      # the repository root as seen by the manifest messages
    monkeypatch.setattr(bp, "available_networks", lambda *a, **k: {})       # no loader: no study, no cross-check
    draft, checklist, state = build.build_documents(build.DEFAULT_PANEL, ROOT, allow_pending=True, data_root=None,
                                                    enwl_path=None, run_tests=False, manifest_dir=manifests)
    return tmp_path, draft, checklist, state


def test_the_licence_manifest_message_is_relative_in_the_draft_and_the_checklist(documents):
    tmp_path, draft, checklist, state = documents
    relative = "data-manifests/eu/mendeley_685vgp64sm.json"
    assert relative in draft
    for text in (draft, checklist):
        assert str(tmp_path) not in text and tmp_path.as_posix() not in text
        assert [ln for ln in text.splitlines() if absolute_path_in(ln)] == []


def test_the_json_draft_holds_no_absolute_path(documents):
    tmp_path, _, _, state = documents
    raw = br.dumps_draft(state["runs_doc"]).decode("ascii")
    assert str(tmp_path) not in raw and tmp_path.as_posix() not in raw
    assert br.draft_problems(json.loads(raw)) == []
    assert not any(absolute_path_in(t) for _, t in br._walk_strings(json.loads(raw)))


def test_a_loader_error_message_that_embeds_the_root_is_cleaned_in_the_cross_check_reason(tmp_path, monkeypatch):
    monkeypatch.setattr(bp, "ROOT", tmp_path)

    def factory():
        raise FileNotFoundError(f"cannot open {tmp_path / 'data' / 'eu' / 'x.csv'}")

    out = bp.cross_check(factory)
    assert out["status"] == "ERROR" and "data" in out["reason"] and not absolute_path_in(out["reason"])
    assert str(tmp_path) not in out["reason"]


def test_a_runner_marker_written_from_a_root_under_tmp_path_is_relative(tmp_path):
    root = tmp_path / "repo"
    (root / "docs" / "drafts").mkdir(parents=True)
    doc = br.assemble_draft({"panel_id": "p", "decision_date": "2026-12-22"}, "a" * 64, "s", "e" * 64,
                            [{"slot": "EU-a", "used": "primary", "used_key": "net_a", "used_source_id": "s",
                              "slot_filled": True, "reason": "r", "primary": {"cross_check": {"status": "PASS",
                                                                                              "max_abs_dv_pu": 1e-5}},
                              "fallback": None, "series": None}], [])
    br.write_draft(root / "docs" / "drafts" / "protocol-v7-draft.json", doc)
    (root / ".gitignore").write_text("data/\n", encoding="utf-8")
    for args in (("init", "-q"), ("config", "core.autocrlf", "false"), ("add", "-A")):
        subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "-m", "d"], cwd=root,
                   check=True, capture_output=True)
    lines: list[str] = []
    code = rp.main([], root=root, resolver=lambda key: object(), evaluate=lambda net, cfg: {"status": "ok"},
                   out=lines.append)
    assert code == 0
    markers = sorted((root / "data" / "protocol-v7").glob("*.marker.json"))
    assert markers
    for path in markers:
        text = path.read_text(encoding="utf-8")
        assert json.loads(text)["protocol"] == "docs/drafts/protocol-v7-draft.json"
        assert str(root) not in text and root.as_posix() not in text and not absolute_path_in(text.replace('"', " "))
    assert not any(absolute_path_in(ln) for ln in lines) and not any(str(root) in ln for ln in lines)
