"""scripts/bdgd_shortlist.py: DRAFT selection of single-transformer LV feeders, manifests only (A8b).

Synthetic fixture only: every "distributor" is a copy of the fixture under another label.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import pytest

import _bdgd_fixtures as fx

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import bdgd_shortlist as sl  # noqa: E402

REPO_MANIFESTS = Path(__file__).resolve().parents[2] / "data-manifests"
BASE = ["--mv-kv", "13.8", "--load-factor", "0.5", "--vk-percent", "4.5", "--min-consumers", "1",
        "--max-island-share", "0.5", "--max-dropped-load-share", "0.5"]


def _write_source(directory: Path, rated: dict[str, str] | None = None) -> Path:
    """The fixture as CSV with the three transformers on 380/220 V and, optionally, other ratings."""
    tables = fx.tables()
    tr = tables["UNTRMT"]
    tr["TEN_LIN_SE"] = "0.38"
    ucb = tables["UCBT_tab"]
    ucb.loc[ucb["UNI_TR_MT"] == "T3", "TEN_FORN"] = ["10", "15"]
    for tid, kva in (rated or {}).items():
        tr.loc[tr["COD_ID"] == tid, "POT_NOM"] = kva
    directory.mkdir(parents=True)
    for name, df in tables.items():
        df.to_csv(directory / f"{name}.csv", sep=";", index=False)
    return directory


def _spec(tmp_path: Path, labels=("dist-a", "dist-b"), rated: dict[str, str] | None = None) -> Path:
    entries = []
    for i, label in enumerate(labels):
        _write_source(tmp_path / "raw" / label, rated)
        entries.append({"label": label, "distributor": f"D{label[-1].upper()}", "region": f"R{i}",
                        "edition": "synthetic", "date": "2024-12-31", "path": f"raw/{label}"})
    spec = tmp_path / "sources.json"
    spec.write_text(json.dumps(entries), encoding="utf-8")
    return spec


def _run(tmp_path: Path, spec: Path, *extra: str, out: str = "out") -> tuple[int, Path]:
    out_dir = tmp_path / out
    code = sl.main(["--sources", str(spec), "--out", str(out_dir), *BASE, *extra])
    return code, out_dir


def _shortlist(out_dir: Path) -> dict:
    return json.loads((out_dir / "shortlist.json").read_text(encoding="utf-8"))


def test_shortlist_selects_three_feeders_of_two_distributors_with_different_ratings(tmp_path) -> None:
    code, out = _run(tmp_path, _spec(tmp_path))
    data = _shortlist(out)
    assert code == 0 and data["status"] == "ok" and data["reasons"] == []
    picked = data["selected"]
    assert len(picked) == 3
    assert len({p["rated_kva"] for p in picked}) == 3
    by_label = {s["label"]: s["distributor"] for s in data["sources"]}
    assert len({by_label[p["source"]] for p in picked}) >= 2
    assert [p["rank"] for p in picked] == sorted(p["rank"] for p in picked)
    files = sorted(p.name for p in (out / "feeders").iterdir())
    assert files == sorted(f"{p['source']}__{p['id']}.json" for p in picked)


def test_two_runs_give_identical_manifests(tmp_path) -> None:
    spec = _spec(tmp_path)
    _, first = _run(tmp_path, spec, out="one")
    _, second = _run(tmp_path, spec, out="two")
    names = sorted(p.relative_to(first).as_posix() for p in first.rglob("*.json"))
    assert names == sorted(p.relative_to(second).as_posix() for p in second.rglob("*.json"))
    for name in names:
        assert (first / name).read_bytes() == (second / name).read_bytes()


def test_order_of_the_sources_file_does_not_change_the_manifests(tmp_path) -> None:
    spec = _spec(tmp_path)
    _, first = _run(tmp_path, spec, out="one")
    entries = json.loads(spec.read_text(encoding="utf-8"))
    spec.write_text(json.dumps(entries[::-1]), encoding="utf-8")
    _, second = _run(tmp_path, spec, out="two")
    assert (first / "shortlist.json").read_bytes() == (second / "shortlist.json").read_bytes()


def test_manifests_have_the_required_keys_and_the_right_sha256(tmp_path) -> None:
    spec = _spec(tmp_path)
    _, out = _run(tmp_path, spec)
    data = _shortlist(out)
    for rec in data["sources"]:
        assert {"label", "distributor", "region", "edition", "date", "sha256", "sha256_method"} <= set(rec)
        folder = tmp_path / "raw" / rec["label"]
        digest = hashlib.sha256()
        for p in sorted(folder.rglob("*"), key=lambda q: q.relative_to(folder).as_posix()):
            digest.update(p.relative_to(folder).as_posix().encode() + b"\0" + p.read_bytes() + b"\0")
        assert rec["sha256"] == digest.hexdigest() and rec["date"] == "2024-12-31" and rec["kind"] == "directory"
        assert str(tmp_path) not in json.dumps(rec)                       # no local path is stored
    sel = data["selected"][0]
    feeder = json.loads((out / "feeders" / f"{sel['source']}__{sel['id']}.json").read_text(encoding="utf-8"))
    rec = next(r for r in data["sources"] if r["label"] == sel["source"])
    assert feeder["source"]["sha256"] == rec["sha256"] and feeder["feeder"]["id"] == sel["id"]


def test_a_single_file_source_is_hashed_by_its_bytes(tmp_path) -> None:
    f = tmp_path / "one.bin"
    f.write_bytes(b"abc")
    digest, method, n = sl.hash_source(f)
    assert digest == hashlib.sha256(b"abc").hexdigest() and n == 1 and method == sl.FILE_HASH_METHOD


def test_manifests_hold_only_the_documented_keys_and_no_data_values(tmp_path) -> None:
    _, out = _run(tmp_path, _spec(tmp_path))
    data = _shortlist(out)
    assert set(data) == {"manifest_version", "rule", "status", "reasons", "thresholds", "sources", "candidates",
                         "selected"}
    for cand in data["candidates"]:
        assert set(cand) == set(sl.CANDIDATE_KEYS)
        assert set(cand["criteria"]) == set(sl.QUALITY_CRITERIA)
        assert set(cand["counters"]) == set(sl.COUNTER_KEYS)
        assert all(set(i) == set(sl.ISSUE_KEYS) for i in cand["issues"])
    text = "".join(p.read_text(encoding="utf-8") for p in out.rglob("*.json")).lower()
    for forbidden in ("coord", "latitude", "longitude", "p_mw", "peak_load", "annual", "customer", "pac_", "ene_"):
        assert forbidden not in text


def test_a_candidate_failing_a_threshold_is_excluded_and_shows_which(tmp_path) -> None:
    spec = _spec(tmp_path)
    _, out = _run(tmp_path, spec, "--max-dropped-load-share", "0.0001")      # T1 has an unmatched consumer
    t1 = [c for c in _shortlist(out)["candidates"] if c["id"] == "T1"]
    assert len(t1) == 2
    for cand in t1:
        assert cand["admitted"] is False and cand["rank"] is None
        assert cand["criteria"]["max_dropped_load_share"] is False
        assert cand["criteria"]["min_consumers"] is True
    assert all(p["rated_kva"] != 75 for p in _shortlist(out)["selected"])


def test_build_failure_excludes_the_candidate(tmp_path) -> None:
    spec = _spec(tmp_path)
    _, out = _run(tmp_path, spec, "--lv-kv", "0.22")      # every transformer says 0.38 on a three-phase secondary
    data = _shortlist(out)
    assert all(c["criteria"]["build_ok"] is False and c["admitted"] is False for c in data["candidates"])
    assert data["status"] == "no_valid_shortlist"


def test_a_transformer_sharing_a_node_with_another_is_not_single(tmp_path) -> None:
    spec = _spec(tmp_path, labels=("dist-a",))
    seg = tmp_path / "raw" / "dist-a" / "SSDBT.csv"
    text = seg.read_text(encoding="utf-8").replace("K0;K1", "L0;K1")      # T2 now touches the node L0 of T1
    seg.write_text(text, encoding="utf-8")
    _, out = _run(tmp_path, spec)
    flags = {c["id"]: c["criteria"]["single_transformer"] for c in _shortlist(out)["candidates"]}
    assert flags == {"T1": False, "T2": False, "T3": True}


def test_fails_with_fewer_than_two_distributors(tmp_path) -> None:
    code, out = _run(tmp_path, _spec(tmp_path, labels=("dist-a",)))
    data = _shortlist(out)
    assert code == 1 and data["status"] == "no_valid_shortlist" and data["selected"] == []
    assert any("distributor" in r for r in data["reasons"])
    assert not (out / "feeders").exists()


def test_two_sources_of_one_distributor_do_not_count_as_two_distributors(tmp_path) -> None:
    spec = _spec(tmp_path)
    entries = json.loads(spec.read_text(encoding="utf-8"))
    entries[1]["distributor"] = entries[0]["distributor"]
    spec.write_text(json.dumps(entries), encoding="utf-8")
    code, out = _run(tmp_path, spec)
    assert code == 1 and any("distributor" in r for r in _shortlist(out)["reasons"])
    code, _ = _run(tmp_path, spec, "--diversity-by", "region", out="regions")       # two regions: accepted
    assert code == 0


def test_fails_with_fewer_than_three_feeders(tmp_path) -> None:
    # T1 fails on the dropped share and T2 on its single consumer: only T3 of each distributor remains.
    code, out = _run(tmp_path, _spec(tmp_path), "--max-dropped-load-share", "0.0001", "--min-consumers", "2")
    data = _shortlist(out)
    assert code == 1 and data["selected"] == []
    assert any("only 2 admitted" in r for r in data["reasons"])


def test_fails_when_every_admitted_feeder_has_the_same_rating(tmp_path) -> None:
    spec = _spec(tmp_path, rated={"T1": "75", "T2": "75", "T3": "75"})
    code, out = _run(tmp_path, spec)
    data = _shortlist(out)
    assert code == 1 and data["selected"] == []
    assert sum(c["admitted"] for c in data["candidates"]) == 6
    assert any("different transformer rating" in r for r in data["reasons"])


def test_a_valid_set_is_found_even_when_the_best_ranked_ones_would_miss_a_distributor(tmp_path) -> None:
    # One distributor has all three ratings, the other only the 75 kVA one: the second must be kept for the
    # distributor condition, so the other two come from the first.
    cands = [
        {"source": "x", "distributor": "DX", "region": None, "id": "a", "rank": 1, "counters": {"rated_kva": 75.0}},
        {"source": "x", "distributor": "DX", "region": None, "id": "b", "rank": 2, "counters": {"rated_kva": 45.0}},
        {"source": "x", "distributor": "DX", "region": None, "id": "c", "rank": 3, "counters": {"rated_kva": 30.0}},
        {"source": "y", "distributor": "DY", "region": None, "id": "d", "rank": 4, "counters": {"rated_kva": 75.0}},
    ]
    picked, reasons = sl.select(cands, sl.Thresholds())
    assert reasons == [] and {c["id"] for c in picked} == {"b", "c", "d"}


def test_nothing_is_written_outside_out_and_the_sources_are_untouched(tmp_path, monkeypatch) -> None:
    spec = _spec(tmp_path)
    cwd = tmp_path / "cwd"
    cwd.mkdir()
    monkeypatch.chdir(cwd)

    def snapshot(root: Path) -> dict[str, bytes]:
        return {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}

    before = snapshot(tmp_path)
    repo_before = sorted(p.name for p in REPO_MANIFESTS.iterdir()) if REPO_MANIFESTS.exists() else None
    code, out = _run(tmp_path, spec, out="only-here")
    assert code == 0
    after = snapshot(tmp_path)
    added = {k for k in after if k not in before}
    assert added and all(k.startswith("only-here/") for k in added)
    assert {k: v for k, v in after.items() if k in before} == before
    assert list(cwd.iterdir()) == []
    assert (sorted(p.name for p in REPO_MANIFESTS.iterdir()) if REPO_MANIFESTS.exists() else None) == repo_before


@pytest.mark.parametrize("entry, text", [
    ({"label": "a", "distributor": "A", "edition": "e", "date": "31/12/2024", "path": "raw"}, "ISO"),
    ({"label": "a", "distributor": "A", "edition": "e", "date": "2024-12-31", "path": "nope"}, "does not exist"),
    ({"label": "a", "distributor": "A", "edition": "e", "date": "2024-12-31", "path": "raw", "x": 1}, "unknown"),
    ({"label": "a", "distributor": "A", "date": "2024-12-31", "path": "raw"}, "edition"),
])
def test_bad_sources_files_are_rejected_with_exit_2(tmp_path, capsys, entry, text) -> None:
    (tmp_path / "raw").mkdir()
    spec = tmp_path / "s.json"
    spec.write_text(json.dumps([entry]), encoding="utf-8")
    assert sl.main(["--sources", str(spec), "--out", str(tmp_path / "o"), *BASE]) == 2
    assert text in capsys.readouterr().err
    assert not (tmp_path / "o").exists()


def test_help_is_in_english_and_the_default_out_is_data_manifests(capsys) -> None:
    with pytest.raises(SystemExit) as exc:
        sl.main(["--help"])
    assert exc.value.code == 0
    text = capsys.readouterr().out
    assert "MANIFESTS ONLY" in text and "DRAFT" in text and "data-manifests" in text
