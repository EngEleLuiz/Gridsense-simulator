"""Protocol v5 skeleton (checklist A5): structure and determinism only; nothing is run, no power flow."""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import build_protocol_v5 as builder

PROTOCOL_DIR = ROOT / "protocol"
SKELETON = PROTOCOL_DIR / "protocol-v5.skeleton.json"
FROZEN_FILES = [PROTOCOL_DIR / f"protocol-v{n}.json" for n in (1, 2, 3, 4)]


def _skeleton() -> dict:
    return json.loads(SKELETON.read_text(encoding="utf-8"))


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_skeleton_is_marked_not_frozen_and_has_no_results_or_hash_claim() -> None:
    sk = _skeleton()
    assert sk["status"] == "skeleton / not frozen"
    assert sk["frozen"] is False
    for forbidden in ("results", "sha256", "frozen_sha256", "derived_from"):
        assert forbidden not in sk


def test_frozen_v5_exists_is_marked_frozen_and_keeps_groups_n_o_p() -> None:
    path = PROTOCOL_DIR / "protocol-v5.json"
    assert path.exists(), "protocol/protocol-v5.json is the frozen protocol; it must stay in the repository"
    v5 = json.loads(path.read_text(encoding="utf-8"))
    assert v5["frozen"] is True and v5["status"] == "frozen"
    assert {r["group"] for r in v5["runs"]} == {"N_trafo_limit", "O_operating_point", "P_source_voltage_gap"}
    assert set(v5["a5_sweeps"]) >= {"transformer_limit_percent", "operating_point_load_scale", "source_voltage_pu"}


def test_skeleton_is_the_committed_output_of_the_generator_and_deterministic() -> None:
    data = builder.generate()
    assert data == SKELETON.read_bytes(), "re-run scripts/build_protocol_v5.py"
    assert builder.generate() == data
    assert b"\r" not in data and data.endswith(b"\n")
    sk = json.loads(data)
    assert data == (json.dumps(sk, indent=1, sort_keys=True) + "\n").encode("ascii")   # sorted keys, LF, ASCII


def test_base_and_referenced_hashes_match_the_files_and_v2_is_the_base_of_v3_and_v4() -> None:
    sk = _skeleton()
    v2 = _sha(PROTOCOL_DIR / "protocol-v2.json")
    assert sk["base_protocol"] == {"id": "protocol-v2", "sha256": v2, "output_dir": "data/protocol-v2"}
    assert {r["id"]: r["sha256"] for r in sk["referenced_protocols"]} == {
        "protocol-v3": _sha(PROTOCOL_DIR / "protocol-v3.json"), "protocol-v4": _sha(PROTOCOL_DIR / "protocol-v4.json")}
    for n in (3, 4):
        assert json.loads((PROTOCOL_DIR / f"protocol-v{n}.json").read_text(encoding="utf-8"))["base_protocol"]["sha256"] == v2
    assert sk["output_dir"] == "data/protocol-v5"


def test_sweep_levels_cover_the_a5_ranges() -> None:
    sw = _skeleton()["a5_sweeps"]
    trafo = sw["transformer_limit_percent"]
    assert trafo["levels"] == [100, 120, 140, 160, 180] and trafo["step"] == builder.TRAFO_LIMIT_STEP_PCT == 20
    op = sw["operating_point_load_scale"]
    assert op["levels"][0] == 0.10 and op["levels"][-1] == 0.50 and op["step"] == 0.05
    assert len(op["levels"]) == 9 and 0.25 in op["levels"] and op["base_level"] == 0.25
    sv = sw["source_voltage_pu"]
    assert sv["levels"][0] == 1.00 and sv["levels"][-1] == 1.05
    assert sv["referenced"]["protocol"] == "protocol-v3" and sv["new_levels"] == [1.05]
    assert set(sv["referenced"]["levels"]) | set(sv["new_levels"]) == set(sv["levels"])
    pf = sw["power_factor"]
    assert pf["referenced"]["protocol"] == "protocol-v3" and pf["referenced"]["levels"] == [0.92, 0.95]
    assert "runs" not in pf and "group" not in pf                      # not duplicated here


def test_runs_have_one_factor_a_v2_baseline_and_no_duplicate_of_v2_v3_v4() -> None:
    sk = _skeleton()
    runs = sk["runs"]
    names = [r["name"] for r in runs]
    assert len(names) == len(set(names))
    existing = {r["name"] for p in FROZEN_FILES for r in json.loads(p.read_text(encoding="utf-8"))["runs"]}
    assert not existing & set(names)
    v2_names = {r["name"] for r in json.loads(FROZEN_FILES[1].read_text(encoding="utf-8"))["runs"]}
    n_nets = len(builder.PANEL)
    by_group: dict[str, list[dict]] = {}
    for r in runs:
        by_group.setdefault(r["group"], []).append(r)
        assert r["baseline"]["protocol"] == "protocol-v2" and r["baseline"]["run"] in v2_names
        assert r["factor"]["base_value"] is not None and r["backend"] == "pandapower"
    assert {g: len(v) for g, v in by_group.items()} == {
        "N_trafo_limit": 4 * n_nets, "O_operating_point": 8 * n_nets, "P_source_voltage_gap": n_nets}
    assert {r["factor"]["value"] for r in by_group["N_trafo_limit"]} == {120, 140, 160, 180}      # 100 is the v2 run
    assert {r["factor"]["value"] for r in by_group["O_operating_point"]} == {0.10, 0.15, 0.20, 0.30, 0.35, 0.40, 0.45, 0.50}
    assert {r["factor"]["value"] for r in by_group["P_source_voltage_gap"]} == {1.05}
    for r in by_group["O_operating_point"]:
        assert r["args"][-2:] == ["--load-scale", f"{r['factor']['value']:.2f}"]
    for r in by_group["N_trafo_limit"]:
        assert builder.TRAFO_LIMIT_OPTION == r["args"][-2] and "requires_option" not in r   # option exists now


def test_existing_protocol_files_are_not_touched_and_frozen_names_are_refused(tmp_path: Path) -> None:
    before = {p.name: p.read_bytes() for p in [*FROZEN_FILES, PROTOCOL_DIR / "protocol-v5.skeleton.json"]}
    assert builder.main(["--out", str(tmp_path / "out.json")]) == 0
    assert builder.main(["--check", "--out", str(tmp_path / "out.json")]) == 0
    assert builder.main(["--check"]) == 0                                # the committed skeleton is current
    for name in ("protocol-v5.json", "protocol-v2.json"):
        with pytest.raises(SystemExit, match="refusing to write"):
            builder.main(["--out", str(tmp_path / name)])
        assert not (tmp_path / name).exists()
    assert before == {p.name: p.read_bytes() for p in [*FROZEN_FILES, SKELETON]}


def test_check_fails_on_a_stale_skeleton(tmp_path: Path) -> None:
    stale = tmp_path / "stale.json"
    stale.write_bytes(SKELETON.read_bytes().replace(b"skeleton / not frozen", b"frozen"))
    assert builder.main(["--check", "--out", str(stale)]) == 1
    assert builder.main(["--check", "--out", str(tmp_path / "missing.json")]) == 1


def test_missing_v3_group_gives_an_actionable_error() -> None:
    v3 = json.loads((PROTOCOL_DIR / "protocol-v3.json").read_text(encoding="utf-8"))
    v3["runs"] = [r for r in v3["runs"] if r["group"] != "H_source_voltage"]
    v2 = json.loads((PROTOCOL_DIR / "protocol-v2.json").read_text(encoding="utf-8"))
    with pytest.raises(KeyError, match="Regenerate protocol/protocol-v3.json"):
        builder.build(v2, v3, {"protocol-v2": "x", "protocol-v3": "y", "protocol-v4": "z"})
