"""scripts/bdgd_shortlist.py --min-per-class: a minimum of selected feeders per secondary-voltage class (A8b, DRAFT).

Synthetic fixture only. Every "distributor" is a copy of the fixture under another label. The fixture has three
transformers (75, 45 and 30 kVA); a source at lv_kv 0.22 is admitted only when --max-voltage-mismatch-share is
relaxed (its consumers carry 380/220 V codes), which gives the two classes used below.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

import test_bdgd_shortlist as base
from test_bdgd_shortlist import BASE_NO_LV, _run, _shortlist, _spec, sl

RELAX = ("--max-voltage-mismatch-share", "1")                    # lets the 0.22 kV copies of the fixture through
THREE = {"labels": ("dist-a", "dist-b", "dist-c"), "secondary": {"dist-a": "0.22"},
         "lv_kv": {"dist-a": 0.22, "dist-b": 0.38, "dist-c": 0.38}}      # one 0.22 kV class source, two at 0.38 kV

# Ranks of the three-source setup under RELAX (hand-checked from the candidates of shortlist.json):
#   dist-b T3=1 T2=3 T1=7, dist-c T3=2 T2=4 T1=8 (both 0.38 kV), dist-a T3=5 T2=6 T1=9 (0.22 kV).
DEFAULT_PICK = [("dist-b", "T3"), ("dist-b", "T2"), ("dist-c", "T1")]      # ranks 1, 3, 8: no 0.22 kV feeder
QUOTA_PICK = [("dist-b", "T3"), ("dist-b", "T2"), ("dist-a", "T1")]        # ranks 1, 3, 9: one 0.22 kV feeder

# sha256 of every manifest written by the code of origin/main (365a5e0) on the same synthetic sources, with CRLF
# folded to LF so that the pin holds on any platform.
GOLDEN = {
    "ok_two_dist": (0, {
        "feeders/dist-a__T2.json": "aa06416dd9a3273437044d81d0d5a53676c8569ba36d16d03e31c6de9a9d02a8",
        "feeders/dist-a__T3.json": "266c1ab40d94436a48dfff28e55a025ee9591033d496f718c4942742e06f5ba9",
        "feeders/dist-b__T1.json": "fae372ec8aefecf2b5a85dea4f292d3b269ca05f507ea4a51153480175d45917",
        "shortlist.json": "ad578713691e1b4e6706335cff55dabace742824ef360f87dc297c0c4dd78bb0"}),
    "mixed": (1, {"shortlist.json": "7d374088f15e28d25c1d0bc224dac4c6125a249a7296d244c71ca56f9dd48e7b"}),
    "one_distributor": (1, {"shortlist.json": "c33c32ab2e228ec3aecbdb45ed5ea25e289c3cc3d62a4d2944bbc8cc0d95931d"}),
    "refused": (1, {"shortlist.json": "c0277efe27190ff50459f2254802a16bf35dee5b77ee3e4178b0e0fda0d6b4b9"}),
    "three_classes": (0, {
        "feeders/dist-b__T2.json": "29640aa9b0fb87eed23c792ba7eeac0f3639ac55448f19968833436f199d5700",
        "feeders/dist-b__T3.json": "0f35453dfda0dcac99f485a75195789afb6ab8499d63df1e46097715765aeddc",
        "feeders/dist-c__T1.json": "2832829c853609d67a2f0aa25234195e5d05529f7a8718c005797715be6a0304",
        "shortlist.json": "80d3427ee5b7c3dc2f3b407fe5f7479a2e40e3b883b574ee4f982b840b027695"}),
}
SCENARIOS = {
    "ok_two_dist": ({}, (), None),
    "mixed": ({"secondary": base.MIXED, "lv_kv": {"dist-a": 0.22, "dist-b": 0.38}}, (), BASE_NO_LV),
    "one_distributor": ({"labels": ("dist-a",)}, (), None),
    "refused": ({"secondary": base.MIXED, "lv_kv": {"dist-b": 0.38}}, (), BASE_NO_LV),
    "three_classes": (THREE, RELAX, BASE_NO_LV),
}


def _hashes(out: Path) -> dict[str, str]:
    return {p.relative_to(out).as_posix(): hashlib.sha256(p.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
            for p in sorted(out.rglob("*.json"))}


def _picked(data: dict) -> list[tuple[str, str]]:
    return [(s["source"], s["id"]) for s in data["selected"]]


def _three(tmp_path: Path) -> Path:
    return _spec(tmp_path, **THREE)


def _quota(tmp_path: Path, *extra: str, n: str = "1", out: str = "out", spec: Path | None = None) -> tuple[int, Path]:
    return _run(tmp_path, spec or _three(tmp_path), *RELAX, "--min-per-class", n, *extra, out=out, base=BASE_NO_LV)


# --- the default is byte-identical to origin/main ------------------------------------------------------------------

@pytest.mark.parametrize("explicit_zero", [False, True])
@pytest.mark.parametrize("name", sorted(SCENARIOS))
def test_default_output_is_byte_identical_to_the_one_before_the_option(tmp_path, name, explicit_zero) -> None:
    spec_args, extra, base_args = SCENARIOS[name]
    spec = _spec(tmp_path, **spec_args)
    kw = {"base": base_args} if base_args is not None else {}
    code, out = _run(tmp_path, spec, *extra, *(["--min-per-class", "0"] if explicit_zero else []), **kw)
    expected_code, expected = GOLDEN[name]
    assert (code, _hashes(out)) == (expected_code, expected)


def test_the_new_keys_are_written_only_when_the_minimum_is_positive(tmp_path) -> None:
    spec = _three(tmp_path)
    _, off = _run(tmp_path, spec, *RELAX, out="off", base=BASE_NO_LV)
    data = _shortlist(off)
    assert "min_per_class" not in data and all("lv_kv" not in s for s in data["selected"])
    for f in (off / "feeders").iterdir():
        assert "min_per_class" not in json.loads(f.read_text(encoding="utf-8"))
    _, on = _quota(tmp_path, out="on", spec=spec)
    data = _shortlist(on)
    assert set(data["min_per_class"]) == {"minimum", "classes", "met"}
    assert all("lv_kv" in s for s in data["selected"])
    for f in (on / "feeders").iterdir():
        assert set(json.loads(f.read_text(encoding="utf-8"))["min_per_class"]) == {"minimum", "lv_kv"}


def test_the_parser_default_is_off() -> None:
    assert sl.build_parser().parse_args(["--sources", "x.json"]).min_per_class == 0


# --- the quota changes the choice ----------------------------------------------------------------------------------

def test_the_global_rank_alone_misses_the_class_and_the_quota_fixes_it(tmp_path) -> None:
    spec = _three(tmp_path)
    code, off = _run(tmp_path, spec, *RELAX, out="off", base=BASE_NO_LV)
    assert code == 0 and _picked(_shortlist(off)) == DEFAULT_PICK           # no 0.22 kV feeder: dist-a ranks 5, 6, 9
    code, on = _quota(tmp_path, out="on", spec=spec)
    data = _shortlist(on)
    assert code == 0 and data["status"] == "ok" and data["reasons"] == []
    assert _picked(data) == QUOTA_PICK                                       # ranks 1, 3, 9: dist-c T1 (8) made room
    assert [s["rank"] for s in data["selected"]] == [1, 3, 9]
    assert [s["lv_kv"] for s in data["selected"]] == [0.38, 0.38, 0.22]
    assert data["min_per_class"] == {"minimum": 1, "met": True, "classes": [
        {"lv_kv": 0.22, "admitted": 3, "selected": 1, "met": True},
        {"lv_kv": 0.38, "admitted": 6, "selected": 2, "met": True}]}
    assert sorted(p.name for p in (on / "feeders").iterdir()) == sorted(f"{s}__{i}.json" for s, i in QUOTA_PICK)
    feeder = json.loads((on / "feeders" / "dist-a__T1.json").read_text(encoding="utf-8"))
    assert feeder["min_per_class"] == {"minimum": 1, "lv_kv": 0.22} and feeder["source"]["lv_kv"] == 0.22


def test_the_counts_per_class_equal_the_selected_list_and_the_candidates(tmp_path, capsys) -> None:
    _, out = _quota(tmp_path)
    data = _shortlist(out)
    classes = {r["label"]: r["lv_kv"] for r in data["sources"] if not r["refused"]}
    block = data["min_per_class"]
    assert [c["lv_kv"] for c in block["classes"]] == sorted(set(classes.values()))      # sorted, one per class
    for row in block["classes"]:
        assert row["selected"] == sum(1 for s in data["selected"] if s["lv_kv"] == row["lv_kv"])
        assert row["admitted"] == sum(1 for c in data["candidates"]
                                      if c["admitted"] and classes[c["source"]] == row["lv_kv"])
        assert row["met"] is (row["selected"] >= block["minimum"])
    assert sum(r["selected"] for r in block["classes"]) == len(data["selected"])
    for s in data["selected"]:
        assert s["lv_kv"] == classes[s["source"]]
        feeder = json.loads((out / "feeders" / f"{s['source']}__{s['id']}.json").read_text(encoding="utf-8"))
        assert feeder["min_per_class"]["lv_kv"] == s["lv_kv"]
    assert "minimum 1 per class: met (0.22 kV: 1, 0.38 kV: 2)" in capsys.readouterr().out


def test_a_minimum_of_two_per_class_is_refused_when_it_does_not_fit_in_the_shortlist(tmp_path, capsys) -> None:
    code, out = _quota(tmp_path, n="2")
    data = _shortlist(out)
    assert code == 1 and data["status"] == "no_valid_shortlist" and data["selected"] == []
    reason = next(r for r in data["reasons"] if "--feeders is 3" in r)
    assert "2 feeder(s) per class over 2 class(es) (0.22 kV, 0.38 kV) need 4 feeders" in reason
    assert data["min_per_class"]["met"] is False and data["min_per_class"]["minimum"] == 2
    assert all(c["selected"] == 0 and c["met"] is False for c in data["min_per_class"]["classes"])
    assert not (out / "feeders").exists()
    assert "0.22 kV, 0.38 kV" in capsys.readouterr().err


def test_a_class_without_admitted_candidates_makes_the_minimum_unmet_and_is_named(tmp_path, capsys) -> None:
    spec = _three(tmp_path)
    code, off = _run(tmp_path, spec, out="off", base=BASE_NO_LV)             # dist-a fails the voltage-code share
    assert code == 0 and {s for s, _ in _picked(_shortlist(off))} == {"dist-b", "dist-c"}
    code, out = _run(tmp_path, spec, "--min-per-class", "1", out="on", base=BASE_NO_LV)
    data = _shortlist(out)
    assert code == 1 and data["status"] == "no_valid_shortlist" and data["selected"] == []
    assert "lv_kv class 0.22 kV has only 0 admitted candidate(s), 1 needed" in data["reasons"]
    assert not any("0.38 kV" in r for r in data["reasons"])                  # the class that is fine is not blamed
    assert data["min_per_class"]["met"] is False
    assert data["min_per_class"]["classes"] == [{"lv_kv": 0.22, "admitted": 0, "selected": 0, "met": False},
                                                {"lv_kv": 0.38, "admitted": 6, "selected": 0, "met": False}]
    assert not (out / "feeders").exists()
    err = capsys.readouterr().err
    assert "cannot select: lv_kv class 0.22 kV has only 0 admitted candidate(s), 1 needed" in err


def test_a_class_with_too_few_admitted_candidates_says_how_many_it_has() -> None:
    cands = [_c("a1", "sA", 75.0, 1, "DA"), _c("b1", "sB", 75.0, 2, "DB"), _c("b2", "sB", 45.0, 3, "DB"),
             _c("b3", "sB", 30.0, 4, "DB")]
    picked, reasons = sl.select(cands, sl.Thresholds(feeders=4, min_groups=1), 2, {"sA": 0.22, "sB": 0.38},
                                [0.22, 0.38])
    assert picked == []
    assert "lv_kv class 0.22 kV has only 1 admitted candidate(s), 2 needed" in reasons
    assert not any("0.38 kV" in r for r in reasons)


def test_a_class_with_no_candidate_at_all_still_counts_and_is_named() -> None:
    cands = [_c("b1", "sB", 75.0, 1, "DB"), _c("b2", "sB", 45.0, 2, "DC")]
    picked, reasons = sl.select(cands, sl.Thresholds(feeders=2, min_groups=1), 1, {"sB": 0.38, "sZ": 0.254},
                                [0.254, 0.38])
    assert picked == [] and reasons == ["lv_kv class 0.254 kV has only 0 admitted candidate(s), 1 needed"]


def test_a_negative_minimum_is_bad_input_exit_2(tmp_path, capsys) -> None:
    code, out = _quota(tmp_path, n="-1")
    assert code == 2 and "--min-per-class" in capsys.readouterr().err and not (out / "shortlist.json").exists()
    with pytest.raises(SystemExit) as exc:                                   # not a number: rejected by the parser
        sl.main(["--sources", "x.json", "--min-per-class", "many"])
    assert exc.value.code == 2


def test_a_run_with_the_minimum_is_deterministic_and_independent_of_the_sources_order(tmp_path) -> None:
    spec = _three(tmp_path)
    _, first = _quota(tmp_path, out="one", spec=spec)
    _, second = _quota(tmp_path, out="two", spec=spec)
    entries = json.loads(spec.read_text(encoding="utf-8"))
    spec.write_text(json.dumps(entries[::-1]), encoding="utf-8")
    _, third = _quota(tmp_path, out="three", spec=spec)
    assert _hashes(first) == _hashes(second) == _hashes(third)


def test_the_quota_keeps_the_rating_and_group_rules_through_the_cli(tmp_path) -> None:
    spec = _three(tmp_path)
    for extra in ((), ("--min-groups", "3"), ("--diversity-by", "region")):
        code, out = _quota(tmp_path, *extra, out="o" + "".join(extra), spec=spec)
        data = _shortlist(out)
        assert code == 0
        assert len({s["rated_kva"] for s in data["selected"]}) == len(data["selected"]) == 3
        distributors = {r["label"]: r["distributor"] for r in data["sources"]}
        assert len({distributors[s["source"]] for s in data["selected"]}) >= (3 if "3" in extra else 2)
        assert {s["lv_kv"] for s in data["selected"]} == {0.22, 0.38}


# --- select(): the quota is one more constraint of the existing search ----------------------------------------------

def _c(cid: str, source: str, kva: float, rank: int, distributor: str) -> dict:
    return {"source": source, "distributor": distributor, "region": None, "id": cid, "rank": rank,
            "counters": {"rated_kva": kva}}


CLASS_OF = {"sA": 0.22, "sB": 0.38, "sC": 0.38}


def _pool() -> list[dict]:
    return [_c("c1", "sB", 75.0, 1, "DB"), _c("c2", "sB", 45.0, 2, "DB"), _c("c3", "sC", 30.0, 3, "DC"),
            _c("c4", "sA", 45.0, 4, "DA"), _c("c5", "sA", 30.0, 5, "DA")]


def test_select_with_the_quota_is_the_first_feasible_set_in_rank_order() -> None:
    th = sl.Thresholds(feeders=3, min_groups=2)
    plain, _ = sl.select(_pool(), th)
    assert [c["id"] for c in plain] == ["c1", "c2", "c3"]                    # no class A feeder
    # c4 (best of class A, rating 45) would clash with c2 and with nothing better: the first feasible set that holds
    # a class A feeder is c1, c2, c5 (ranks 1, 2, 5), earlier than c1, c3, c4 (ranks 1, 3, 4).
    picked, reasons = sl.select(_pool(), th, 1, CLASS_OF, [0.22, 0.38])
    assert reasons == [] and [c["id"] for c in picked] == ["c1", "c2", "c5"]
    assert len({c["counters"]["rated_kva"] for c in picked}) == 3          # rules 2 and 3 still hold
    assert len({c["distributor"] for c in picked}) >= 2


def test_select_with_the_quota_still_honours_min_groups() -> None:
    th = sl.Thresholds(feeders=3, min_groups=3)
    picked, reasons = sl.select(_pool(), th, 1, CLASS_OF, [0.22, 0.38])
    assert reasons == [] and [c["id"] for c in picked] == ["c1", "c3", "c4"]
    assert {c["distributor"] for c in picked} == {"DA", "DB", "DC"}


def test_select_reports_a_clash_between_the_quota_and_the_other_rules() -> None:
    # Every class has a candidate and 3 classes x 1 fit in 3 feeders, but classes A and C only offer 75 kVA.
    cands = [_c("b1", "sB", 75.0, 1, "DB"), _c("b2", "sB", 45.0, 2, "DB"), _c("b3", "sB", 30.0, 3, "DB"),
             _c("a1", "sA", 75.0, 4, "DA"), _c("c1", "sC", 75.0, 5, "DC")]
    class_of = {"sA": 0.22, "sB": 0.38, "sC": 0.23}
    th = sl.Thresholds(feeders=3, min_groups=1)
    assert [c["id"] for c in sl.select(cands, th)[0]] == ["b1", "b2", "b3"]
    picked, reasons = sl.select(cands, th, 1, class_of, [0.22, 0.23, 0.38])
    assert picked == [] and len(reasons) == 1 and "1 per lv_kv class" in reasons[0]


def test_select_without_the_minimum_gives_the_same_answer_as_before() -> None:
    th = sl.Thresholds()
    assert sl.select(_pool(), th, 0, CLASS_OF, [0.22, 0.38]) == sl.select(_pool(), th)
    assert sl.select([], th) == ([], ["only 0 admitted candidate(s), 3 needed",
                                      "only 0 different transformer rating(s) among the admitted candidates, "
                                      "3 needed", "only 0 distributor(s) among the admitted candidates, 2 needed"])
