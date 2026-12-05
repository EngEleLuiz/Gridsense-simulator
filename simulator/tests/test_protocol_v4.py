"""Protocol v4: the README cases that no run of protocol v2 or v3 covers."""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import build_readme_protocol as builder  # noqa: E402
import run_hosting_capacity_study as study  # noqa: E402
import run_protocol  # noqa: E402
from gridsense_sim.networks import NETWORKS  # noqa: E402

V2 = ROOT / "protocol" / "protocol-v2.json"
V3 = ROOT / "protocol" / "protocol-v3.json"
V4 = ROOT / "protocol" / "protocol-v4.json"


def _v4() -> dict:
    return json.loads(V4.read_text(encoding="utf-8"))


def test_v4_is_the_committed_output_of_the_builder() -> None:
    raw = V2.read_bytes()
    built = builder.build(json.loads(raw), hashlib.sha256(raw).hexdigest())
    assert built == _v4(), "re-run scripts/build_readme_protocol.py"
    assert built["base_protocol"] == {"id": "protocol-v2", "sha256": hashlib.sha256(raw).hexdigest(),
                                      "output_dir": "data/protocol-v2"}
    assert built["output_dir"] == "data/protocol-v4"                 # base results are never overwritten
    assert b"\r\n" not in V4.read_bytes()                            # the file is hashed: LF on every platform


def test_every_v4_run_passes_the_runner_validation() -> None:
    protocol, _ = run_protocol.load_protocol(V4)
    names = [r["name"] for r in protocol["runs"]]
    assert len(names) == len(set(names)) == 4
    for r in protocol["runs"]:
        study.parse_args([*r["args"], "--output-dir", "x", "--run-label", f"{protocol['id']}/{r['name']}"])


def test_v4_repeats_no_run_of_v2_or_v3() -> None:
    others = {r["name"] for p in (V2, V3) for r in json.loads(p.read_text(encoding="utf-8"))["runs"]}
    assert not others & {r["name"] for r in _v4()["runs"]}
    assert len(builder_runs := _v4()["runs"]) == 4
    assert [r["group"] for r in builder_runs] == ["K_readme_deterministic", "K_readme_deterministic",
                                                  "L_readme_stochastic", "M_readme_qsts"]


def test_the_four_readme_cases_are_stated_as_the_readme_describes_them() -> None:
    by_name = {r["name"]: r["args"] for r in _v4()["runs"]}

    def opts(args: list[str]) -> dict[str, str]:
        return {a: args[i + 1] for i, a in enumerate(args[:-1]) if a.startswith("--")}

    en, pr, mc, qs = (opts(by_name[n]) for n in sorted(by_name, key=lambda n: n[0] + n))
    assert (en["--framework"], en["--load-scale"], en["--methods"]) == ("en50160_envelope", "1.0", "deterministic")
    assert (pr["--framework"], pr["--load-scale"], pr["--methods"]) == ("prodist_m8_bt", "1.0", "deterministic")
    assert (mc["--methods"], mc["--framework"], mc["--load-scale"]) == ("stochastic", "prodist_m8_bt", "0.25")
    assert (mc["--mc-n-scenarios"], mc["--seed"]) == ("40", "42")
    assert (qs["--methods"], qs["--framework"], qs["--qsts-peak-load"]) == ("qsts", "en50160_envelope", "1.0")
    assert int(qs["--qsts-total-steps"]) == 60 * int(qs["--qsts-steps-per-day"]) and qs["--qsts-steps-per-day"] == "288"
    assert all(o["--network"] == "cigre_lv" for o in (en, pr, mc, qs))


def test_v4_uses_only_the_built_in_international_panel() -> None:
    for r in _v4()["runs"]:
        assert "--network-file" not in r["args"]
        info = NETWORKS[r["args"][r["args"].index("--network") + 1]]
        assert info.source == "builtin" and info.country != "Brazil"


def test_builder_cli_writes_a_file_and_leaves_the_base_alone(tmp_path, capsys) -> None:
    before = V2.read_bytes(), V3.read_bytes()
    out = tmp_path / "p.json"
    assert builder.main(["--id", "protocol-test", "--out", str(out)]) == 0
    assert "4 run(s)" in capsys.readouterr().out
    built = json.loads(out.read_text(encoding="utf-8"))
    assert built["id"] == "protocol-test" and built["output_dir"] == "data/protocol-test"
    assert (V2.read_bytes(), V3.read_bytes()) == before
