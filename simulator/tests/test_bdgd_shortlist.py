"""scripts/bdgd_shortlist.py: DRAFT selection of single-transformer LV feeders, manifests only (A8b).

Synthetic fixture only: every "distributor" is a copy of the fixture under another label.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

import _bdgd_fixtures as fx

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import bdgd_shortlist as sl  # noqa: E402

REPO_MANIFESTS = Path(__file__).resolve().parents[2] / "data-manifests"
BASE_NO_LV = ["--mv-kv", "13.8", "--load-factor", "0.5", "--vk-percent", "4.5", "--min-consumers", "1",
              "--max-island-share", "0.5", "--max-dropped-load-share", "0.5"]
BASE = [*BASE_NO_LV, "--lv-kv", "0.38"]      # there is no default LV level any more: the old runs got 0.38 here


def _write_source(directory: Path, rated: dict[str, str] | None = None, secondary: str = "0.38") -> Path:
    """The fixture as CSV with the three transformers on one secondary voltage (kV) and, optionally, other ratings."""
    tables = fx.tables()
    tr = tables["UNTRMT"]
    tr["TEN_LIN_SE"] = secondary
    ucb = tables["UCBT_tab"]
    ucb.loc[ucb["UNI_TR_MT"] == "T3", "TEN_FORN"] = ["10", "15"]
    for tid, kva in (rated or {}).items():
        tr.loc[tr["COD_ID"] == tid, "POT_NOM"] = kva
    directory.mkdir(parents=True)
    for name, df in tables.items():
        df.to_csv(directory / f"{name}.csv", sep=";", index=False)
    return directory


def _spec(tmp_path: Path, labels=("dist-a", "dist-b"), rated: dict[str, str] | None = None,
          secondary: dict[str, str] | None = None, lv_kv: dict[str, float] | None = None) -> Path:
    """``secondary``: TEN_LIN_SE written per label; ``lv_kv``: lv_kv written in the sources file per label."""
    entries = []
    for i, label in enumerate(labels):
        _write_source(tmp_path / "raw" / label, rated, (secondary or {}).get(label, "0.38"))
        entries.append({"label": label, "distributor": f"D{label[-1].upper()}", "region": f"R{i}",
                        "edition": "synthetic", "date": "2024-12-31", "path": f"raw/{label}"})
        if lv_kv and label in lv_kv:
            entries[-1]["lv_kv"] = lv_kv[label]
    spec = tmp_path / "sources.json"
    spec.write_text(json.dumps(entries), encoding="utf-8")
    return spec


def _run(tmp_path: Path, spec: Path, *extra: str, out: str = "out", base: list[str] = BASE) -> tuple[int, Path]:
    out_dir = tmp_path / out
    code = sl.main(["--sources", str(spec), "--out", str(out_dir), *base, *extra])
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
    assert set(data) == {"manifest_version", "rule", "status", "reasons", "thresholds", "refused_sources", "sources",
                         "candidates",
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


def test_a_rerun_with_a_stricter_threshold_leaves_no_old_feeder_manifests(tmp_path) -> None:
    spec = _spec(tmp_path)
    code, out = _run(tmp_path, spec)
    assert code == 0 and list((out / "feeders").glob("*.json"))
    code, out = _run(tmp_path, spec, "--min-consumers", "99")
    assert code == 1 and _shortlist(out)["status"] == "no_valid_shortlist"
    assert not list(out.rglob("feeders/*.json"))


def test_bad_input_after_a_good_run_leaves_no_old_shortlist(tmp_path, capsys) -> None:
    spec = _spec(tmp_path)
    _, out = _run(tmp_path, spec)
    assert _shortlist(out)["status"] == "ok"
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps([{"label": "a"}]), encoding="utf-8")
    assert sl.main(["--sources", str(bad), "--out", str(out), *BASE]) == 2
    assert "missing" in capsys.readouterr().err
    assert not (out / "shortlist.json").exists()
    assert not list(out.rglob("feeders/*.json"))


def test_only_the_old_manifests_of_out_are_removed(tmp_path) -> None:
    spec = _spec(tmp_path)
    _, out = _run(tmp_path, spec)
    (out / "notes.txt").write_text("keep", encoding="utf-8")
    (out / "feeders" / "keep.txt").write_text("keep", encoding="utf-8")
    other = tmp_path / "other"
    (other / "feeders").mkdir(parents=True)
    (other / "shortlist.json").write_text("{}", encoding="utf-8")
    (other / "feeders" / "x.json").write_text("{}", encoding="utf-8")
    _run(tmp_path, spec, "--min-consumers", "99")
    assert (out / "notes.txt").read_text(encoding="utf-8") == "keep"
    assert (out / "feeders" / "keep.txt").exists() and not list((out / "feeders").glob("*.json"))
    assert (other / "shortlist.json").exists() and (other / "feeders" / "x.json").exists()


def test_a_missing_schema_file_is_exit_2_with_a_one_line_message(tmp_path, capsys) -> None:
    (tmp_path / "raw").mkdir()
    spec = tmp_path / "s.json"
    spec.write_text(json.dumps([{"label": "a", "distributor": "A", "edition": "e", "date": "2024-12-31",
                                 "path": "raw", "schema": "no-such-schema.json"}]), encoding="utf-8")
    assert sl.main(["--sources", str(spec), "--out", str(tmp_path / "o"), *BASE]) == 2
    err = capsys.readouterr().err
    assert "schema" in err and "no-such-schema.json" in err and len(err.strip().splitlines()) == 1


def test_a_missing_sources_file_or_source_path_is_exit_2(tmp_path, capsys) -> None:
    assert sl.main(["--sources", str(tmp_path / "none.json"), "--out", str(tmp_path / "o"), *BASE]) == 2
    assert "cannot read the sources file" in capsys.readouterr().err
    spec = tmp_path / "s.json"
    spec.write_text(json.dumps([{"label": "a", "distributor": "A", "edition": "e", "date": "2024-12-31",
                                 "path": "raw/missing.gdb"}]), encoding="utf-8")
    assert sl.main(["--sources", str(spec), "--out", str(tmp_path / "o"), *BASE]) == 2
    assert "does not exist" in capsys.readouterr().err


# --- ranking order: one case per element of the rank tuple ---------------------------------------------------

def _cand(cid: str, *, consumers: int = 150, dropped: float = 0.0, issues: tuple[str, ...] = (),
          distributor: str = "D", source: str = "s") -> dict:
    return {"source": source, "distributor": distributor, "region": None, "id": cid, "rank": None, "admitted": True,
            "counters": {"consumers_with_energy": consumers, "dropped_load_share": dropped, "rated_kva": 75.0},
            "issues": [{"code": "X", "severity": sev, "count": 1} for sev in issues]}


@pytest.mark.parametrize("name, best, worse", [
    # each "worse" candidate is better than "best" on every LATER element, so only the tested one can decide
    ("preferred-consumers flag", _cand("b", consumers=100, dropped=0.01, issues=("warning",)),
     _cand("a", consumers=99)),
    ("fewest warning/error issues", _cand("b", issues=("info", "info", "info")),
     _cand("a", issues=("warning",), consumers=900)),
    ("error counts like warning", _cand("b", issues=("warning",)), _cand("a", issues=("error", "warning"))),
    ("lowest dropped load share", _cand("b", dropped=0.001), _cand("a", dropped=0.002, consumers=900)),
    ("most consumers", _cand("b", consumers=300), _cand("a", consumers=200)),
    ("distributor", _cand("b", distributor="DA"), _cand("a", distributor="DB")),
    ("COD_ID", _cand("a1"), _cand("a2")),
    ("source label (full tie otherwise)", _cand("t", source="dist-a"), _cand("t", source="dist-b")),
])
def test_rank_one_is_decided_by_each_element_of_the_key_in_turn(name, best, worse) -> None:
    for order in ([best, worse], [worse, best]):
        cands = [dict(c) for c in order]
        ranked = sl.rank(cands, sl.Thresholds())
        first = ranked[0]
        assert (first["distributor"], first["id"], first["source"]) == (
            best["distributor"], best["id"], best["source"]), name
        assert [c["rank"] for c in ranked] == [1, 2]


def test_rank_skips_candidates_that_are_not_admitted_and_numbers_the_rest_from_one() -> None:
    out = {**_cand("x"), "admitted": False}
    ranked = sl.rank([out, _cand("y"), _cand("z", consumers=200)], sl.Thresholds())
    assert [c["id"] for c in ranked] == ["z", "y"] and [c["rank"] for c in ranked] == [1, 2]
    assert out["rank"] is None


# --- every threshold, at the boundary, on a stubbed quality report ------------------------------------------

def _stub_build(monkeypatch, *, lines=100, removed=0, loops=0, zero=0, mismatch=0, missing_geo=0) -> None:
    """A report with 100 loads, ``lines`` lines, 100 buses (kept + removed) and the given defect counts."""
    counts = {"lines": lines, "lv_buses": 100 - removed, "loads": 100, "disconnected_nodes_removed": removed,
              "consumers_not_in_network": 0, "dropped_load_share": 0.0, "independent_loops": loops,
              "zero_length_branches": zero, "self_loop_branches_dropped": 0}
    issues = [SimpleNamespace(code=code, severity="warning", count=n) for code, n in
              (("CONSUMER_VOLTAGE_CODE_MISMATCH", mismatch), ("MISSING_GEOMETRY", missing_geo)) if n]
    quality = SimpleNamespace(issues=issues, has_errors=False, stats={
        "consumers_with_energy": 100, "geometry_checked": True, "voltage_level": "LV"})
    report = SimpleNamespace(counts=counts, quality=quality)
    monkeypatch.setattr(sl, "build_lv_network", lambda *a, **k: (None, report))


def _criteria(th: sl.Thresholds) -> dict:
    return sl.evaluate({}, None, "T", 75.0, None, th, single_transformer=True)[0]


@pytest.mark.parametrize("criterion, limit, relaxed, at_limit, above", [
    # island share = removed / (buses + removed) = removed / 100
    ("max_island_share", 0.10, 0.20, {"removed": 10}, {"removed": 11}),
    ("max_loops", 0, 1, {"loops": 0}, {"loops": 1}),
    # zero-length share = branches / lines = branches / 100
    ("max_zero_length_share", 0.05, 0.10, {"zero": 5}, {"zero": 6}),
    # voltage mismatch share = count / loads = count / 100
    ("max_voltage_mismatch_share", 0.05, 0.10, {"mismatch": 5}, {"mismatch": 6}),
    # missing geometry share = count / (lines + 1) = count / 100 with 99 lines
    ("max_missing_geometry_share", 0.05, 0.10, {"lines": 99, "missing_geo": 5}, {"lines": 99, "missing_geo": 6}),
])
def test_each_threshold_fails_only_its_criterion_just_above_the_limit(monkeypatch, criterion, limit, relaxed,
                                                                      at_limit, above) -> None:
    th = sl.Thresholds(**{criterion: limit})
    _stub_build(monkeypatch, **at_limit)
    assert all(v is True for v in _criteria(th).values())                       # at the limit: passes
    _stub_build(monkeypatch, **above)
    assert [k for k, v in _criteria(th).items() if v is not True] == [criterion]    # above: this one only
    assert all(v is True for v in _criteria(sl.Thresholds(**{criterion: relaxed})).values())   # relaxed: passes


def test_help_is_in_english_and_the_default_out_is_data_manifests(capsys) -> None:
    with pytest.raises(SystemExit) as exc:
        sl.main(["--help"])
    assert exc.value.code == 0
    text = capsys.readouterr().out
    assert "MANIFESTS ONLY" in text and "DRAFT" in text and "data-manifests" in text


# --- the LV level is never a silent default (A8b) ------------------------------------------------------------------

MIXED = {"dist-a": "0.22", "dist-b": "0.38"}          # a 220/127 V release and a 380/220 V one


def _by_label(data: dict) -> dict[str, dict]:
    return {r["label"]: r for r in data["sources"]}


def test_no_lv_kv_anywhere_refuses_every_source_and_says_the_dominant_voltage(tmp_path, capsys) -> None:
    spec = _spec(tmp_path, secondary=MIXED)
    stale = tmp_path / "out" / "feeders"
    stale.mkdir(parents=True)
    (stale / "old.json").write_text("{}", encoding="utf-8")
    code, out = _run(tmp_path, spec, base=BASE_NO_LV)
    data = _shortlist(out)
    assert code == 1 and data["status"] == "no_valid_shortlist"
    assert data["candidates"] == [] and data["selected"] == []          # nothing was built or ranked
    assert not (out / "feeders").exists()                               # the stale manifest is gone, none written
    recs = _by_label(data)
    for label, kv in (("dist-a", 0.22), ("dist-b", 0.38)):
        assert recs[label]["refused"] is True and recs[label]["lv_kv"] is None
        assert recs[label]["lv_kv_source"] == "none"
        assert (recs[label]["dominant_secondary_kv"], recs[label]["dominant_secondary_share"],
                recs[label]["transformers_read"]) == (kv, 1.0, 3)
        reason = next(r for r in data["reasons"] if f"source {label} has no lv_kv" in r)
        assert f"dominant secondary {kv:g} kV (share 1.00)" in reason
        assert "--lv-kv" in reason and "--assume-lv-kv" in reason and "sources file" in reason
    assert "has no lv_kv" in capsys.readouterr().err


def test_one_refused_source_is_not_built_and_the_other_still_counts(tmp_path) -> None:
    spec = _spec(tmp_path, secondary=MIXED, lv_kv={"dist-b": 0.38})
    code, out = _run(tmp_path, spec, base=BASE_NO_LV)
    data = _shortlist(out)
    recs = _by_label(data)
    assert recs["dist-a"]["refused"] is True and recs["dist-b"]["refused"] is False
    assert {c["source"] for c in data["candidates"]} == {"dist-b"}
    assert code == 1 and data["status"] == "no_valid_shortlist"          # one distributor left, two are needed
    assert any("source dist-a has no lv_kv" in r for r in data["reasons"])
    assert any("distributor" in r and "needed" in r for r in data["reasons"])


def test_a_refused_source_is_listed_at_the_top_level_even_when_the_shortlist_is_ok(tmp_path, capsys) -> None:
    spec = _spec(tmp_path, labels=("dist-a", "dist-b", "dist-c"), secondary={"dist-c": "0.22"},
                 lv_kv={"dist-a": 0.38, "dist-b": 0.38})
    code, out = _run(tmp_path, spec, base=BASE_NO_LV)
    data = _shortlist(out)
    assert code == 0 and data["status"] == "ok" and data["reasons"] == []
    assert [r["label"] for r in data["refused_sources"]] == ["dist-c"]
    assert "source dist-c has no lv_kv" in data["refused_sources"][0]["reason"]
    assert data["refused_sources"][0]["reason"] == _by_label(data)["dist-c"]["refusal"]
    assert _by_label(data)["dist-c"]["refused"] is True
    assert all(c["source"] != "dist-c" for c in data["candidates"])
    assert not any(f.name.startswith("dist-c") for f in (out / "feeders").iterdir())
    assert "source dist-c has no lv_kv" in capsys.readouterr().err


def test_refused_sources_is_always_present_and_empty_when_nothing_is_refused(tmp_path) -> None:
    _, out = _run(tmp_path, _spec(tmp_path))
    assert _shortlist(out)["refused_sources"] == []


def test_lv_kv_in_the_sources_file_is_used_and_the_dominant_voltage_is_recorded_next_to_it(tmp_path) -> None:
    spec = _spec(tmp_path, secondary=MIXED, lv_kv={"dist-a": 0.22, "dist-b": 0.38})
    code, out = _run(tmp_path, spec, base=BASE_NO_LV)
    data = _shortlist(out)
    recs = _by_label(data)
    for label, kv, level in (("dist-a", 0.22, "220/127"), ("dist-b", 0.38, "380/220")):
        assert recs[label]["lv_kv"] == kv and recs[label]["lv_kv_source"] == "sources_file"
        assert recs[label]["dominant_secondary_kv"] == kv and recs[label]["refused"] is False
        assert {c["counters"]["voltage_level"] for c in data["candidates"] if c["source"] == label} == {level}
    assert data["candidates"] and data["status"] == ("ok" if code == 0 else "no_valid_shortlist")
    for sel in data["selected"]:
        feeder = json.loads((out / "feeders" / f"{sel['source']}__{sel['id']}.json").read_text(encoding="utf-8"))
        assert {k: feeder["source"][k] for k in sl.VOLTAGE_KEYS} == {k: recs[sel["source"]][k]
                                                                    for k in sl.VOLTAGE_KEYS}


def test_the_dominant_voltage_is_recorded_even_when_it_differs_from_the_lv_kv_in_use(tmp_path) -> None:
    spec = _spec(tmp_path, secondary=MIXED, lv_kv={"dist-a": 0.38, "dist-b": 0.38})
    _, out = _run(tmp_path, spec, base=BASE_NO_LV)
    rec = _by_label(_shortlist(out))["dist-a"]
    assert rec["lv_kv"] == 0.38 and rec["dominant_secondary_kv"] == 0.22        # the manifest shows the divergence


def test_lv_kv_on_the_command_line_serves_the_sources_without_their_own(tmp_path) -> None:
    spec = _spec(tmp_path, secondary=MIXED, lv_kv={"dist-a": 0.22})
    _, out = _run(tmp_path, spec, "--lv-kv", "0.38", base=BASE_NO_LV)
    recs = _by_label(_shortlist(out))
    assert (recs["dist-a"]["lv_kv"], recs["dist-a"]["lv_kv_source"]) == (0.22, "sources_file")   # its own wins
    assert (recs["dist-b"]["lv_kv"], recs["dist-b"]["lv_kv_source"]) == (0.38, "cli")
    assert not recs["dist-a"]["refused"] and not recs["dist-b"]["refused"]


def test_assume_lv_kv_is_used_and_recorded_as_assumed(tmp_path) -> None:
    spec = _spec(tmp_path, secondary=MIXED, lv_kv={"dist-a": 0.22})
    _, out = _run(tmp_path, spec, "--assume-lv-kv", "0.38", base=BASE_NO_LV)
    data = _shortlist(out)
    recs = _by_label(data)
    assert (recs["dist-a"]["lv_kv"], recs["dist-a"]["lv_kv_source"]) == (0.22, "sources_file")
    assert (recs["dist-b"]["lv_kv"], recs["dist-b"]["lv_kv_source"]) == (0.38, "assumed")
    assert not recs["dist-b"]["refused"] and any(c["source"] == "dist-b" for c in data["candidates"])
    for sel in data["selected"]:
        if sel["source"] == "dist-b":
            feeder = json.loads((out / "feeders" / f"{sel['source']}__{sel['id']}.json").read_text(encoding="utf-8"))
            assert feeder["source"]["lv_kv_source"] == "assumed"


def test_the_command_line_level_wins_over_the_assumed_one(tmp_path) -> None:
    spec = _spec(tmp_path, secondary=MIXED)
    _, out = _run(tmp_path, spec, "--lv-kv", "0.38", "--assume-lv-kv", "0.22", base=BASE_NO_LV)
    assert {r["lv_kv_source"] for r in _shortlist(out)["sources"]} == {"cli"}


def test_lv_kv_has_no_default() -> None:
    args = sl.build_parser().parse_args(["--sources", "x.json"])
    assert args.lv_kv is None and args.assume_lv_kv is None


def test_the_dominant_voltage_is_the_most_frequent_with_ties_to_the_lower_value() -> None:
    f = sl.dominant_secondary
    assert f(pd.Series(["0.38", "0,38", "0.22", "0.22", "0.22"])) == (0.22, 0.6, 5)
    assert f(pd.Series(["0.38", "0.22", "0.38", "0.22"])) == (0.22, 0.5, 4)          # tie: the lower one
    assert f(pd.Series(["0.254", "0.38", "0.23"])) == (0.23, 0.3333, 3)


def test_the_dominant_voltage_ignores_nulls_blanks_zeros_and_text() -> None:
    f = sl.dominant_secondary
    series = pd.Series(["0.38", None, "", "0", "0,0", "n/a", "0.22", "0.38", float("nan")], dtype=object)
    assert f(series) == (0.38, 0.6667, 9)               # 2 of the 3 usable values; every row was read
    assert f(pd.Series(["", "0", None], dtype=object)) == (None, None, 3)
    assert f(pd.Series([], dtype=object)) == (None, None, 0)


def test_a_source_without_any_usable_voltage_is_refused_with_a_clear_reason(tmp_path) -> None:
    spec = _spec(tmp_path, secondary={"dist-a": "0", "dist-b": "0"})
    code, out = _run(tmp_path, spec, base=BASE_NO_LV)
    data = _shortlist(out)
    assert code == 1
    assert any("source dist-a has no lv_kv: no usable secondary voltage" in r for r in data["reasons"])


def test_the_secondary_voltage_is_read_from_a_geodatabase(tmp_path) -> None:
    pytest.importorskip("pyogrio")
    gdb = fx.write(tmp_path / "g", fmt="gdb")
    src = sl.Source(label="g", distributor="D", edition="e", date="2024-12-31", path=gdb)
    assert sl.secondary_profile(src, sl.BdgdSchema()) == {
        "dominant_secondary_kv": 0.38, "dominant_secondary_share": 0.6667, "transformers_read": 3}
