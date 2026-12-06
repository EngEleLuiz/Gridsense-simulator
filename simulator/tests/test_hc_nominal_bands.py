"""PRODIST Module 8 LV bands keyed by nominal pair (Annex 8.A, Tables 4 and 5)."""

import pytest

from gridsense_sim.hosting_capacity.limits import (
    PRODIST_M8_BT_BY_NOMINAL,
    limits_for,
)


def test_legacy_band_unchanged():
    lim = limits_for("cigre_lv", "prodist_m8_bt")
    assert (lim.v_min_pu, lim.v_max_pu) == (0.92, 1.05)
    assert lim.framework == "prodist_m8_bt"


@pytest.mark.parametrize(
    "pair,lo,hi",
    [((127, 220), 202 / 220, 231 / 220), ((220, 380), 350 / 380, 399 / 380)],
)
def test_regulatory_pairs_are_exact(pair, lo, hi):
    lim = limits_for("cigre_lv", "prodist_m8_bt", nominal_pair=pair)
    assert lim.v_min_pu == lo and lim.v_max_pu == hi
    assert lim.v_min_pu != 0.92  # not the rounded legacy edge
    assert lim.framework == f"prodist_m8_bt@{pair[0]}/{pair[1]}"


def test_neutral_column_volts_recorded():
    assert PRODIST_M8_BT_BY_NOMINAL[(127, 220)].neutral_adequate_v == (117.0, 133.0)
    assert PRODIST_M8_BT_BY_NOMINAL[(220, 380)].neutral_adequate_v == (202.0, 231.0)


def test_230_400_is_a_flagged_transfer():
    band = PRODIST_M8_BT_BY_NOMINAL[(230, 400)]
    assert band.regulatory is False and "NOT in the regulation" in band.source
    lim = limits_for("cigre_lv", "prodist_m8_bt", nominal_pair=(230, 400))
    assert lim.v_min_pu == pytest.approx(350 / 380)
    assert lim.v_max_pu == pytest.approx(399 / 380)
    assert lim.framework.endswith("-transfer")


@pytest.mark.parametrize("pair", [(120, 208), (115, 230), (240, 415), (0, 0)])
def test_unmapped_pair_refused(pair):
    with pytest.raises(ValueError, match="No PRODIST Module 8 band mapped"):
        limits_for("cigre_lv", "prodist_m8_bt", nominal_pair=pair)


def test_pair_with_other_framework_refused():
    with pytest.raises(ValueError, match="only to 'prodist_m8_bt'"):
        limits_for("cigre_lv", "en50160_envelope", nominal_pair=(220, 380))
