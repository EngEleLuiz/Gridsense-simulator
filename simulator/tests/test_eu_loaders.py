"""European LV loaders, licence manifests and the OpenDSS check, on tiny synthetic fixtures built inside the tests.

No network access and no third-party data: every file below is generated in ``tmp_path``.
"""

from __future__ import annotations

import copy
import hashlib
import re
import sys
from pathlib import Path

import pandapower as pp
import pandas as pd
import pytest

from gridsense_sim import eu_dss, eu_loaders, eu_manifest as em
from gridsense_sim.eu_loaders import EuLoaderError, check_contract

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))


def _manifest(**over):
    doc = {"source_id": "toy", "title": None, "owner": None, "url": None, "doi": None, "retrieved_on": None,
           "version": None, "licence_name": None, "licence_url": None, "licence_status": "not_found",
           "attribution_text": "toy", "share_alike": "unknown", "redistribution_in_repository": "not_allowed",
           "files": [], "expected": {}}
    return {**doc, **over}


# ------------------------------------------------------------------------------------------ manifests
def test_committed_manifests_are_valid_and_cover_the_required_sources() -> None:
    files = em.manifest_files()
    assert {f.stem for f in files} >= {"simbench", "kerber", "cigre_lv", "lv_schutterwald", "ieee_european_lv",
                                       "zenodo_8274780_porto", "zenodo_14528192_norway", "mendeley_685vgp64sm", "enwl"}
    for f in files:
        em.load_manifest(f.stem)
    sb = em.load_manifest("simbench")
    assert sb["licence_name"].startswith("Open Database License") and "ODbL" in sb["attribution_text"]
    assert sb["licence_status"] == "stated_open" and sb["share_alike"] is True
    for sid in ("kerber", "cigre_lv", "lv_schutterwald", "ieee_european_lv"):
        m = em.load_manifest(sid)
        assert (m["licence_status"], m["redistribution_in_repository"]) == ("not_found", "not_allowed")
    enwl = em.load_manifest("enwl")
    assert (enwl["licence_status"], enwl["redistribution_in_repository"]) == ("pending_permission", "not_allowed")
    assert enwl["files"] == []                                           # nothing of ENWL is stored or hashed here


def test_manifest_validation_rules() -> None:
    assert em.validate_manifest(_manifest(), file_stem="toy") == []
    bad = {
        "licence_status": "free", "redistribution_in_repository": "maybe", "share_alike": "yes",
    }
    for field, value in bad.items():
        assert any(field in e for e in em.validate_manifest(_manifest(**{field: value})))
    assert any("stated_open needs" in e for e in em.validate_manifest(_manifest(licence_status="stated_open")))
    assert any("cannot allow" in e for e in em.validate_manifest(
        _manifest(licence_status="pending_permission", redistribution_in_repository="allowed")))
    assert any("differs from the file name" in e for e in em.validate_manifest(_manifest(), file_stem="other"))
    assert any("missing field" in e for e in em.validate_manifest({"source_id": "x"}))
    assert any("sha256" in e for e in em.validate_manifest(_manifest(files=[{"path": "a", "sha256": "zz"}])))
    assert any("expected" in e for e in em.validate_manifest(_manifest(expected={"k": {"lv_buses": 1}})))
    ok = {"lv_buses": 1, "lines": 0, "loads": 1, "transformer_kva": None}
    assert em.validate_manifest(_manifest(expected={"k": ok})) == []


def test_verify_files_checks_presence_and_sha256(tmp_path) -> None:
    f = tmp_path / "a.csv"
    f.write_text("x", encoding="utf-8")
    sha = hashlib.sha256(b"x").hexdigest()
    em.verify_files(_manifest(files=[{"path": "a.csv", "sha256": sha}]), tmp_path)
    with pytest.raises(em.EuManifestError, match="differs"):
        em.verify_files(_manifest(files=[{"path": "a.csv", "sha256": "0" * 64}]), tmp_path)
    with pytest.raises(em.EuManifestError, match="not recorded"):
        em.verify_files(_manifest(files=[{"path": "a.csv", "sha256": None}]), tmp_path)
    with pytest.raises(em.EuManifestError, match="not found"):
        em.verify_files(_manifest(files=[{"path": "b.csv", "sha256": sha}]), tmp_path)
    with pytest.raises(em.EuManifestError, match="no file"):
        em.verify_files(_manifest(), tmp_path)


# ---------------------------------------------------------------------------------------------- contract
def _tiny() -> pp.pandapowerNet:
    net = pp.create_empty_network()
    mv, a, b = (pp.create_bus(net, vn_kv=v) for v in (20.0, 0.4, 0.4))
    pp.create_ext_grid(net, mv)
    pp.create_transformer_from_parameters(net, mv, a, sn_mva=0.25, vn_hv_kv=20.0, vn_lv_kv=0.4, vk_percent=4.0,
                                          vkr_percent=1.0, pfe_kw=0.0, i0_percent=0.0)
    pp.create_line_from_parameters(net, a, b, 0.1, 0.2, 0.1, 0.0, 0.3)
    pp.create_load(net, b, 0.01, 0.002)
    return net


def test_contract_rejects_more_than_one_grid_open_switch_and_extra_transformers() -> None:
    assert check_contract(_tiny(), "ok")
    two_grids = _tiny()
    pp.create_ext_grid(two_grids, 0)
    with pytest.raises(EuLoaderError, match="external grid"):
        check_contract(two_grids, "t")
    sw = _tiny()
    pp.create_switch(sw, 1, 0, et="l", closed=False)
    with pytest.raises(EuLoaderError, match="open switches"):
        check_contract(sw, "t")
    two_t = _tiny()
    pp.create_transformer_from_parameters(two_t, 0, 2, sn_mva=0.1, vn_hv_kv=20.0, vn_lv_kv=0.4, vk_percent=4.0,
                                          vkr_percent=1.0, pfe_kw=0.0, i0_percent=0.0)
    with pytest.raises(EuLoaderError, match="transformers"):
        check_contract(two_t, "t")


# ---------------------------------------------------------------------------- priority 1: SimBench
def test_simbench_loaders_return_one_grid_no_switches_and_match_the_manifest() -> None:
    pytest.importorskip("simbench")
    manifest = em.load_manifest("simbench")
    for key, code in eu_loaders.SIMBENCH_EXTRA.items():
        net = eu_loaders.simbench_factory(code)()
        assert len(net.switch) == 0 and int(net.ext_grid["in_service"].sum()) == 1 and len(net.trafo) == 1
        assert em.check_counts(net, manifest, key) == []
    with pytest.raises(EuLoaderError, match="no-switch"):
        eu_loaders.simbench_factory("1-LV-rural1--0-sw")
    with pytest.raises(EuLoaderError, match="no-switch"):
        eu_loaders.simbench_factory("1-LV-rural2--1-no_sw")


def test_register_eu_networks_adds_the_three_grids_outside_the_panel(tmp_path) -> None:
    pytest.importorskip("simbench")
    from gridsense_sim.networks import NETWORKS, hc_panel, make_network, unregister_network

    keys = eu_loaders.register_eu_networks(data_root=tmp_path)            # nothing under tmp_path: only SimBench
    try:
        assert keys == list(eu_loaders.SIMBENCH_EXTRA)
        assert not set(keys) & set(hc_panel())
        assert len(make_network("simbench_lv_rural2").sgen) == 0          # panel policy: existing PV removed
        assert all(NETWORKS[k].source.startswith("eu_loader:") for k in keys)
    finally:
        for k in keys:
            unregister_network(k)


# ------------------------------------------------------------------------------------ priority 2: Porto
def _porto_xlsx(path: Path, lv_rated_v: float = 420.0) -> None:
    pytest.importorskip("openpyxl")
    lay = eu_loaders.DEFAULT_PORTO_LAYOUT
    buses = pd.DataFrame({"bus": ["B0", "B1", "B2", "B3"]})
    cables = pd.DataFrame({"from_bus": ["B0", "B1", "B1"], "to_bus": ["B1", "B2", "B3"], "length_m": [100, 50, 80],
                           "r_ohm_per_km": [0.3, 0.3, 0.6], "x_ohm_per_km": [0.08, 0.08, 0.09], "max_i_a": [250, 250, 150]})
    loads = pd.DataFrame({"bus": ["B2", "B3"], "p_kw": [10.0, 6.0], "q_kvar": [3.0, 2.0]})
    trafo = pd.DataFrame({"sn_kva": [1000], "vk_percent": [4.0], "vkr_percent": [1.0], "vn_hv_kv": [15.0],
                          "vn_lv_v": [lv_rated_v], "lv_bus": ["B0"]})
    with pd.ExcelWriter(path) as xw:
        for part, frame in (("buses", buses), ("cables", cables), ("loads", loads), ("transformer", trafo)):
            frame.to_excel(xw, sheet_name=lay[part]["sheet"], index=False)


def _porto_manifest(declared, verified=False, expect_kva=1000.0):
    return _manifest(expected={eu_loaders.PORTO_KEY: {"lv_buses": 4, "lines": 3, "loads": 2, "transformer_kva": expect_kva}},
                     loader={"nominal_voltage_ll_v": declared, "base_verified": verified, "source_vm_pu": 1.0})


def test_porto_fails_loudly_when_the_base_differs_from_the_rated_voltage(tmp_path) -> None:
    xlsx = tmp_path / "porto.xlsx"
    _porto_xlsx(xlsx, lv_rated_v=420.0)
    with pytest.raises(EuLoaderError, match="differs from the declared base"):
        eu_loaders.load_porto(xlsx, _porto_manifest(400.0))
    with pytest.raises(EuLoaderError, match="nominal_voltage_ll_v"):
        eu_loaders.load_porto(xlsx, _porto_manifest(None))
    net = eu_loaders.load_porto(xlsx, _porto_manifest(420.0))                      # within 1 percent: no flag needed
    assert net.bus.loc[net.bus["vn_kv"] < 1, "vn_kv"].eq(0.42).all() and len(net.line) == 3
    assert net.trafo["sn_mva"].iloc[0] == pytest.approx(1.0)
    net = eu_loaders.load_porto(xlsx, _porto_manifest(400.0, verified=True))        # owner confirmed the base
    assert net.trafo["vn_lv_kv"].iloc[0] == pytest.approx(0.42) and net.bus["vn_kv"].min() == pytest.approx(0.4)
    assert net.line["length_km"].tolist() == pytest.approx([0.1, 0.05, 0.08])
    boundary = eu_loaders.load_porto(xlsx, _porto_manifest(420.0 / 1.0099))         # 0.99 percent: still accepted
    assert len(boundary.load) == 2
    with pytest.raises(EuLoaderError, match="manifest"):
        eu_loaders.load_porto(xlsx, _porto_manifest(420.0, expect_kva=800.0))


def test_porto_reports_missing_sheets_and_columns(tmp_path) -> None:
    xlsx = tmp_path / "porto.xlsx"
    _porto_xlsx(xlsx)
    layout = {"cables": {"r_ohm_per_km": "resistance"}}
    with pytest.raises(EuLoaderError, match="missing column"):
        eu_loaders.load_porto(xlsx, {**_porto_manifest(420.0), "loader": {**_porto_manifest(420.0)["loader"], "layout": layout}})
    layout = {"loads": {"sheet": "Consumers"}}
    with pytest.raises(EuLoaderError, match="Consumers"):
        eu_loaders.load_porto(xlsx, {**_porto_manifest(420.0), "loader": {**_porto_manifest(420.0)["loader"], "layout": layout}})
    with pytest.raises(EuLoaderError, match="not found"):
        eu_loaders.load_porto(tmp_path / "none.xlsx", _porto_manifest(420.0))


# ----------------------------------------------------------------------------------- priority 3: Norway
def _norway_folder(folder: Path) -> None:
    folder.mkdir(parents=True)
    # MATPOWER order, no header: bus_i type pd qd gs bs area vm va base_kv zone vmax vmin
    rows = [[1, 3, 0, 0, 0, 0, 1, 1, 0, 0.4, 1, 1.1, 0.9], [2, 1, 0, 0, 0, 0, 1, 1, 0, 0.4, 1, 1.1, 0.9],
            [3, 1, 0, 0, 0, 0, 1, 1, 0, 0.4, 1, 1.1, 0.9]]
    pd.DataFrame(rows).to_csv(folder / "bus.csv", header=False, index=False)
    # fbus tbus r x b rate_a rate_b rate_c ratio angle status   (per unit on 1 MVA)
    br = [[1, 2, 0.02, 0.01, 0, 0.2, 0, 0, 0, 0, 1], [2, 3, 0.04, 0.02, 0, 0.1, 0, 0, 0, 0, 1]]
    pd.DataFrame(br).to_csv(folder / "branch.csv", header=False, index=False)
    pd.DataFrame({"2": [0.01, 0.02, 0.015], "3": [0.005, 0.01, 0.03]}).to_csv(folder / "p_load.csv", index=False)
    pd.DataFrame({"2": [0.002, 0.004, 0.003], "3": [0.001, 0.002, 0.006]}).to_csv(folder / "q_load.csv", index=False)


def _norway_manifest(un=400.0, verified=True, trafo=True):
    cfg = {"nominal_voltage_ll_v": un, "base_verified": verified, "base_mva": 1.0,
           "transformer": {"sn_kva": 100.0, "vk_percent": 4.0, "vkr_percent": 1.5, "vn_hv_kv": 11.0} if trafo else None}
    key = "eu_norway_50_rural"
    return _manifest(expected={key: {"lv_buses": 3, "lines": 2, "loads": 2, "transformer_kva": 100.0}},
                     loader={"networks": {key: cfg}})


def test_norway_refuses_until_the_base_is_declared_and_verified(tmp_path) -> None:
    _norway_folder(tmp_path / "50_rural")
    key = "eu_norway_50_rural"
    for un, verified in ((None, True), (230.0, False), (None, False)):
        with pytest.raises(EuLoaderError, match="refusing to run"):
            eu_loaders.load_norway(tmp_path / "50_rural", _norway_manifest(un, verified), key)
    with pytest.raises(EuLoaderError, match="transformer"):
        eu_loaders.load_norway(tmp_path / "50_rural", _norway_manifest(trafo=False), key)
    with pytest.raises(EuLoaderError, match="no loader.networks"):
        eu_loaders.load_norway(tmp_path / "50_rural", _manifest(), key)


def test_norway_converts_per_unit_with_the_manifest_base(tmp_path) -> None:
    _norway_folder(tmp_path / "50_rural")
    net = eu_loaders.load_norway(tmp_path / "50_rural", _norway_manifest(400.0), "eu_norway_50_rural")
    z_base = 400.0 ** 2 / 1e6
    assert net.line["r_ohm_per_km"].tolist() == pytest.approx([0.02 * z_base, 0.04 * z_base])
    assert net.line["x_ohm_per_km"].tolist() == pytest.approx([0.01 * z_base, 0.02 * z_base])
    assert net.line["max_i_ka"].tolist() == pytest.approx([0.2 * 1e6 / (3 ** 0.5 * 400.0) / 1000, 0.1 * 1e6 / (3 ** 0.5 * 400.0) / 1000])
    assert net.load["p_mw"].tolist() == pytest.approx([0.02, 0.03])          # the peak hour of each load, MW
    assert net.load["q_mvar"].tolist() == pytest.approx([0.004, 0.006])      # q of that same hour
    assert net.bus["vn_kv"].min() == pytest.approx(0.4)
    other = eu_loaders.load_norway(tmp_path / "50_rural", _norway_manifest(416.0), "eu_norway_50_rural")
    assert other.line["r_ohm_per_km"].iloc[0] == pytest.approx(0.02 * 416.0 ** 2 / 1e6)


def test_norway_rejects_a_load_on_an_unknown_bus(tmp_path) -> None:
    _norway_folder(tmp_path / "50_rural")
    pd.DataFrame({"9": [0.01]}).to_csv(tmp_path / "50_rural" / "p_load.csv", index=False)
    pd.DataFrame({"9": [0.01]}).to_csv(tmp_path / "50_rural" / "q_load.csv", index=False)
    with pytest.raises(EuLoaderError, match="not a bus"):
        eu_loaders.load_norway(tmp_path / "50_rural", _norway_manifest(), "eu_norway_50_rural")


# ------------------------------------------------------------------------- priorities 4 and 5: OpenDSS
pytest.importorskip("opendssdirect")
from gridsense_sim.validation.opendss import compare_power_flow  # noqa: E402

LINECODE = ("New Linecode.lc nphases=4 rmatrix=(0.2 | 0.05 0.2 | 0.05 0.05 0.2 | 0.05 0.05 0.05 0.25) "
            "xmatrix=(0.1 | 0.03 0.1 | 0.03 0.03 0.1 | 0.03 0.03 0.03 0.12) units=km")


def _feeder(tag: str, n_loads: int, with_circuit: bool = True, with_trafo: bool = True) -> list[str]:
    out = []
    if with_trafo:
        out.append(f"New Transformer.T{tag} phases=3 windings=2 buses=[src, lv{tag}] conns=[delta wye] kvs=[11, 0.416] "
                   "kvas=[500, 500] %loadloss=1.2 xhl=4 %noloadloss=0.1")
    prev = f"lv{tag}"
    for i in range(n_loads):
        out.append(f"New Line.L{tag}_{i} phases=4 bus1={prev}.1.2.3.0 bus2=n{tag}_{i}.1.2.3.0 linecode=lc length=0.1 units=km normamps=200")
        out.append(f"New Load.C{tag}_{i} phases=1 bus1=n{tag}_{i}.{1 + i % 3} kv=0.2402 kw={4 + i} kvar=1 model=1")
        prev = f"n{tag}_{i}"
    return out


def _write_master(path: Path, trafos: dict[str, int]) -> Path:
    lines = ["Clear", "New Circuit.c basekv=11 pu=1.02 phases=3 bus1=src", LINECODE]
    for tag, n in trafos.items():
        lines += _feeder(tag, n)
    lines += ["Set voltagebases=[11,0.416]", "Calcvoltagebases"]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def test_partition_counts_customers_per_transformer_and_picks_the_median(tmp_path) -> None:
    master = _write_master(tmp_path / "m.dss", {"a": 1, "b": 4, "c": 2, "d": 3, "e": 5})
    model = eu_dss.read_dss(master)
    parts = eu_dss.partition(model)
    assert {p["transformer"]["name"]: p["customers"] for p in parts} == {"ta": 1, "tb": 4, "tc": 2, "td": 3, "te": 5}
    pick, record = eu_dss.select_median(parts)
    assert pick["transformer"]["name"] == "td" and record["median_customers"] == 3.0
    four = eu_dss.partition(eu_dss.read_dss(_write_master(tmp_path / "m4.dss", {"a": 1, "b": 4, "c": 2, "d": 3})))
    assert eu_dss.select_median(four)[1]["selected_customers"] == 2        # lower median of 1, 2, 3, 4


def test_flattened_network_is_balanced_equivalent_and_agrees_with_opendss(tmp_path) -> None:
    master = _write_master(tmp_path / "m.dss", {"a": 1, "b": 4, "c": 2})
    net, record = eu_dss.load_mendeley_median(master)
    assert record["selected_transformer"] == "tc" and len(net.load) == 2 and len(net.trafo) == 1
    # neutral eliminated (Kron): diag 0.2 - 0.05**2/0.25 = 0.19, off-diagonal 0.05 - 0.01 = 0.04 -> r1 = 0.15 ohm/km
    assert net.line["r_ohm_per_km"].tolist() == pytest.approx([0.15, 0.15])
    assert net.line["x_ohm_per_km"].tolist() == pytest.approx([0.07, 0.07], abs=1e-9)
    assert net.load["phases"].tolist() == [1, 1] and net.load["p_mw"].tolist() == pytest.approx([0.004, 0.005])
    assert net.trafo["vk_percent"].iloc[0] == pytest.approx((1.2 ** 2 + 4.0 ** 2) ** 0.5)
    assert net.trafo["vn_lv_kv"].iloc[0] == 0.416 and net.ext_grid["vm_pu"].iloc[0] == pytest.approx(1.02)
    assert compare_power_flow(net)["max_abs_dv_pu"] < 1e-3


def test_mendeley_loader_checks_the_manifest_counts(tmp_path) -> None:
    master = _write_master(tmp_path / "m.dss", {"a": 1, "b": 2, "c": 3})
    good = _manifest(expected={eu_dss.MENDELEY_KEY: {"lv_buses": 3, "lines": 2, "loads": 2, "transformer_kva": 500.0}})
    assert len(eu_dss.load_mendeley_median(master, good)[0].load) == 2
    bad = copy.deepcopy(good)
    bad["expected"][eu_dss.MENDELEY_KEY]["loads"] = 7
    with pytest.raises(EuLoaderError, match="differs from the manifest"):
        eu_dss.load_mendeley_median(master, bad)


def test_transformers_sharing_an_lv_network_cannot_be_partitioned(tmp_path) -> None:
    lines = ["Clear", "New Circuit.c basekv=11 pu=1.0 phases=3 bus1=src", LINECODE]
    lines += _feeder("a", 1)
    lines += [_feeder("b", 1, with_trafo=True)[0].replace("lvb", "lva2"),
              "New Line.tie phases=4 bus1=lva.1.2.3.0 bus2=lva2.1.2.3.0 linecode=lc length=0.1 units=km normamps=200"]
    (tmp_path / "m.dss").write_text("\n".join(lines) + "\n", encoding="utf-8")
    with pytest.raises(EuLoaderError, match="share an LV network"):
        eu_dss.partition(eu_dss.read_dss(tmp_path / "m.dss"))


def _enwl_network(root: Path) -> Path:
    """Two feeder files that share the transformer and the busbar and add their own lines and loads."""
    for tag, n in (("1", 2), ("2", 3)):
        lines = ["Clear", "New Circuit.c basekv=11 pu=1.0 phases=3 bus1=src", LINECODE,
                 "New Transformer.TX phases=3 windings=2 buses=[src, lvbus] conns=[delta wye] kvs=[11, 0.416] "
                 "kvas=[500, 500] %loadloss=1.2 xhl=4"]
        prev = "lvbus"
        for i in range(n):
            lines.append(f"New Line.F{tag}_{i} phases=4 bus1={prev}.1.2.3.0 bus2=f{tag}_{i}.1.2.3.0 linecode=lc length=0.1 units=km normamps=200")
            lines.append(f"New Load.F{tag}_{i} phases=3 bus1=f{tag}_{i}.1.2.3 kv=0.416 kw=5 kvar=1 model=1")
            prev = f"f{tag}_{i}"
        d = root / f"Feeder_{tag}"
        d.mkdir(parents=True)
        (d / "Master.dss").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return root


def test_enwl_merges_the_feeders_of_one_network_and_never_writes(tmp_path) -> None:
    data = tmp_path / "data"
    net_dir = _enwl_network(data / "enwl" / "network_1")
    before = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in data.rglob("*") if p.is_file()}
    net = eu_dss.load_enwl(net_dir, name="eu_enwl_1", data_root=data)
    assert len(net.trafo) == 1 and len(net.load) == 5 and len(net.line) == 5 and net.load["phases"].eq(3).all()
    assert compare_power_flow(net)["max_abs_dv_pu"] < 1e-3
    assert before == {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in data.rglob("*") if p.is_file()}
    with pytest.raises(EuLoaderError, match="not under"):
        eu_dss.load_enwl(_enwl_network(tmp_path / "elsewhere"), data_root=data)
    with pytest.raises(EuLoaderError, match="never downloads"):
        eu_dss.load_enwl(data / "missing", data_root=data)
    with pytest.raises(EuLoaderError, match="no master"):
        (data / "empty").mkdir()
        eu_dss.load_enwl(data / "empty", data_root=data)


def test_enwl_code_has_no_download_or_write_path() -> None:
    text = Path(eu_dss.__file__).read_text(encoding="utf-8")
    code = re.sub(r'""".*?"""', "", text, flags=re.S)
    assert not re.search(r"urllib|requests|http|socket|wget|\.write_|open\([^)]*['\"][wa]b?['\"]|shutil", code)
    assert em.load_manifest("enwl")["licence_status"] == "pending_permission"


# ------------------------------------------------------------------------------------ OpenDSS script
def test_validation_script_has_a_fixed_tolerance_and_reports_failures(monkeypatch, tmp_path) -> None:
    import validate_eu_networks as v

    assert v.TOLERANCE_PU == 1e-3
    assert not any("tol" in a for a in v.main.__code__.co_consts if isinstance(a, str) and a.startswith("--"))
    row = v.check_one("toy", _tiny())
    assert row["status"] == "PASS" and row["max_abs_dv_pu"] < 1e-3
    monkeypatch.setattr(v, "TOLERANCE_PU", 1e-12)                          # report the failure, do not loosen
    assert v.check_one("toy", _tiny())["status"] == "FAIL"
    unsupported = _tiny()
    pp.create_ext_grid(unsupported, 0)
    assert v.check_one("toy", unsupported)["status"] == "UNSUPPORTED"
    assert "FAIL" in v.render([{"network": "x", "status": "FAIL", "max_abs_dv_pu": 0.1}])
