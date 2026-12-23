"""Readiness of the European licence manifests and of the panel that names them (no download, no OpenDSS).

Every manifest of ``data-manifests/eu/`` records who owns the source, where it was read, when and which version; its
licence is either quoted (name and URL) or explicitly recorded as not found with the page that was checked and the
access date, and a source without a stated licence is never redistributed. Every source of ``panel-v7.json`` has a
manifest, and the Oviedo slot reports a missing primary (not an unknown source) and falls back to Schutterwald.
"""

from __future__ import annotations

import datetime as dt
import re
from pathlib import Path

import pytest

from gridsense_sim import benchmark_panel as bp
from gridsense_sim import eu_manifest as em

ROOT = Path(__file__).resolve().parents[2]
PANEL = ROOT / "data-manifests" / "panel-v7.json"
ISO_DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
NO_LICENCE_STATUSES = ("not_found", "pending_permission")
# manifests that no slot of the panel names (they back loaders or checks only); a new unused manifest must be listed here
NOT_IN_PANEL = {"cigre_lv"}

# source -> (licence_status, licence_name), as the package or the primary page states it on 2026-12-23; a source whose
# licence is not found has no name and no URL (a code licence such as pandapower's BSD 3-Clause is not a data licence)
EXPECTED_LICENCE = {
    "simbench": ("stated_open", "Open Database License"),
    "mendeley_685vgp64sm": ("stated_open", "CC BY 4.0"),
    "zenodo_14528192_norway": ("stated_open", "Creative Commons Attribution 4.0 International"),
    "zenodo_8274780_porto": ("stated_open", "Creative Commons Attribution 4.0 International"),
    "enwl": ("pending_permission", None),
    "cigre_lv": ("not_found", None),
    "ieee_european_lv": ("not_found", None),
    "kerber": ("not_found", None),
    "lv_schutterwald": ("not_found", None),
}

SOURCES = sorted(f.stem for f in em.manifest_files())


def _manifest(source_id: str) -> dict:
    return em.load_manifest(source_id)


def _panel_sources() -> set[str]:
    out = set()
    for slot in bp.load_panel(PANEL)["europe"]["slots"]:
        out |= {slot["primary"]["source_id"], slot["fallback"]["source_id"]}
    return out


def test_every_expected_source_has_a_manifest():
    assert set(SOURCES) >= {"cigre_lv", "enwl", "ieee_european_lv", "kerber", "lv_schutterwald", "mendeley_685vgp64sm",
                            "simbench", "zenodo_14528192_norway", "zenodo_8274780_porto"}


@pytest.mark.parametrize("source_id", SOURCES)
def test_owner_url_retrieval_date_and_version_are_recorded(source_id):
    m = _manifest(source_id)
    for field in ("owner", "url", "retrieved_on", "version"):
        assert m[field], f"{source_id}: {field} is not recorded"
    assert m["url"].startswith("https://")
    assert dt.date.fromisoformat(m["retrieved_on"]).isoformat() == m["retrieved_on"]


@pytest.mark.parametrize("source_id", SOURCES)
def test_licence_is_quoted_or_recorded_as_not_found_with_the_page_and_the_date(source_id):
    m = _manifest(source_id)
    if m["licence_status"] == "stated_open":
        assert m["licence_name"] and m["licence_url"], f"{source_id}: a stated licence needs its name and URL"
        assert m["licence_url"].startswith(("http://", "https://"))
        return
    assert m["licence_status"] in NO_LICENCE_STATUSES
    assert m["licence_name"] is None and m["licence_url"] is None, f"{source_id}: a licence must not be filled in unstated"
    notes = m.get("notes") or ""
    assert "https://" in notes, f"{source_id}: notes must name the page that was checked"
    assert ISO_DATE.search(notes), f"{source_id}: notes must give the access date"
    assert "not found" in notes.lower() or "no licence" in notes.lower(), f"{source_id}: notes must say the licence was not found"


def test_the_expected_licence_table_covers_every_manifest():
    assert set(EXPECTED_LICENCE) == set(SOURCES)


@pytest.mark.parametrize("source_id", sorted(EXPECTED_LICENCE))
def test_the_licence_of_each_source_is_the_one_its_page_or_package_states(source_id):
    status, name = EXPECTED_LICENCE[source_id]
    m = _manifest(source_id)
    assert (m["licence_status"], m["licence_name"]) == (status, name)
    if name is None:
        assert m["licence_url"] is None
        assert m["redistribution_in_repository"] == "not_allowed"
    else:
        assert m["licence_url"]


@pytest.mark.parametrize("source_id", sorted(EXPECTED_LICENCE))
def test_the_doi_field_holds_a_data_set_doi_or_nothing(source_id):
    m = _manifest(source_id)
    if source_id == "lv_schutterwald":                  # the paper DOI is the source of a model, not a data-set DOI
        assert m["doi"] is None and "10.3390/en13164052" in m["attribution_text"]
    elif m["doi"] is not None:
        assert m["doi"].startswith("10.")


@pytest.mark.parametrize("source_id", ["cigre_lv", "kerber", "lv_schutterwald"])
def test_a_pandapower_code_copyright_is_labelled_as_such_and_not_as_the_data_owner(source_id):
    m = _manifest(source_id)
    assert "code copyright" in m["notes"] and "University of Kassel" in m["notes"]
    assert "University of Kassel" not in m["owner"] and "Fraunhofer" not in m["owner"]


@pytest.mark.parametrize("source_id", SOURCES)
def test_a_source_without_a_stated_licence_is_never_redistributed(source_id):
    m = _manifest(source_id)
    if m["licence_status"] in NO_LICENCE_STATUSES:
        assert m["redistribution_in_repository"] == "not_allowed"
    if m["redistribution_in_repository"] == "allowed":
        assert m["licence_status"] == "stated_open"


def test_every_source_of_the_panel_has_a_manifest_and_every_manifest_is_used_or_listed():
    used = _panel_sources()
    assert used <= set(SOURCES), f"panel sources without a manifest: {sorted(used - set(SOURCES))}"
    assert set(SOURCES) - used <= NOT_IN_PANEL, f"manifests no slot names: {sorted(set(SOURCES) - used - NOT_IN_PANEL)}"


def test_the_oviedo_slot_names_the_mendeley_record_with_a_loader_and_a_manifest():
    slot = next(s for s in bp.load_panel(PANEL)["europe"]["slots"] if s["slot"] == "EU-oviedo")
    primary = slot["primary"]
    assert primary["source_id"] == "mendeley_685vgp64sm" and primary["key"] == "eu_mendeley_median"
    assert bp.loader_code_exists(primary["key"])
    m = _manifest(primary["source_id"])
    assert (m["licence_status"], m["licence_name"]) == ("stated_open", "CC BY 4.0")
    assert m["redistribution_in_repository"] == "not_allowed"
    assert "no licence manifest yet" not in primary["description"] and "no loader" not in primary["description"]


def test_oviedo_reports_a_missing_primary_and_falls_back_to_schutterwald(monkeypatch):
    monkeypatch.setattr(bp, "cross_check", lambda factory: {"status": "PASS", "max_abs_dv_pu": 1e-5})
    slot = next(s for s in bp.load_panel(PANEL)["europe"]["slots"] if s["slot"] == "EU-oviedo")
    d = bp.decide_slot(slot, {bp.SCHUTTERWALD_KEY: object})            # the real files are absent: no Mendeley factory
    assert d["used"] == "fallback" and d["used_key"] == bp.SCHUTTERWALD_KEY and d["used_source_id"] == "lv_schutterwald"
    primary = d["primary"]
    assert primary["loader_exists"] is False and primary["loader_code"] is True and not primary["ready"]
    assert any("loader code exists but its data files are not available" in w for w in primary["why_not"])
    joined = " ".join(primary["why_not"])
    assert "no manifest for source" not in joined and "no licence manifest" not in joined      # not an unknown source
    assert "sha256 of master.dss is not recorded" in joined                                    # the missing primary file
    for field in ("owner", "url", "retrieved_on", "version", "licence_name", "licence_url"):
        assert f"{field} is not recorded" not in joined
    assert d["fallback"]["loader_exists"] is True and d["fallback"]["cross_check"]["status"] == "PASS"
    assert d["series"] is None
