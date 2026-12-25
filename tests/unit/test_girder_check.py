"""The girder bridge check against SBDH (2022) Design Example 2B, exterior beam:
Strength I at Section 1 (0.4 L) and Section 2 (the pier), Service II flange
stresses, shear at the pier. Moments from the example's Tables 2 and 3 (kip-ft)."""

from __future__ import annotations

import pytest

from opensees_studio.core.bridges import girder_check as gc
from opensees_studio.core.design import aashto_girder as ag

W40X249 = ag.IGirder(15.8, 1.42, 36.56, 0.75, 15.8, 1.42, rolled=True)
DECK = ag.Deck(
    width=102.0,
    thickness=8.0,
    fc=4.0,
    gap=2.0 - 1.42,
    rebar=(ag.RebarLayer(6.375, 2.98, 60.0), ag.RebarLayer(4.335, 8.0 - 1.91, 60.0)),
)
EXTERIOR = gc.GirderType(
    name="exterior",
    girder=W40X249,
    steel=ag.ElasticProps(area=73.5, inertia=19600.0, centroid=19.70),
    deck=DECK,
    modular_ratio=8.0,
    rebar_fy=60.0,
    unbraced_length=180.0,
)
SECTIONS = gc.sections(EXTERIOR)


def kip_in(kip_ft: float) -> float:
    return 12.0 * kip_ft


#: Section 1, 0.4 L: DC1 780, DC2 147, DW 121, LL+IM 1,664 / -383 (Tables 2, 3).
SECTION_1 = gc.Effects(kip_in(780), kip_in(147), kip_in(121), kip_in(1664), kip_in(-383))
#: Section 2, the pier: DC1 -1,387, DC2 -263, DW -216, LL+IM -1,723.
SECTION_2 = gc.Effects(kip_in(-1387), kip_in(-263), kip_in(-216), 0.0, kip_in(-1723))
#: Shears at the pier (Tables 6, 7): -75, -15, -12, LL+IM -125 x 0.952.
PIER_SHEAR = gc.Effects(-75.0, -15.0, -12.0, 0.0, -125.0 * 0.952)


def test_strength_i_positive_flexure_of_section_1() -> None:
    check = gc.check_station(EXTERIOR, SECTIONS, SECTION_1, gc.Effects(0, 0, 0, 0, 0))
    # 8.3.1.1: Mu = 4,252 kip-ft < φMn = 6,536 kip-ft.
    assert check.mu_max == pytest.approx(kip_in(4252.25))
    assert check.positive_resistance == pytest.approx(kip_in(6536.0), rel=2e-4)
    assert check.flexure_positive == pytest.approx(4252.25 / 6536.0, rel=2e-4)
    # Table 4 at 0.4 L, negative: 1.25 DC1 + 1.25 DC2 + 1.5 DW is not the least: 0.9 / 0.65.
    assert check.mu_min == pytest.approx(kip_in(0.9 * 927 + 0.65 * 121 - 1.75 * 383))


def test_strength_i_negative_flexure_of_section_2() -> None:
    check = gc.check_station(EXTERIOR, SECTIONS, SECTION_2, PIER_SHEAR, cb=1.36)
    # 8.2.1: Mu = -5,402 kip-ft; φMnc = 5,589 (Cb 1.36), φMnt = 5,638 (Appendix A6).
    assert check.mu_min == pytest.approx(kip_in(-5401.75))
    assert check.method_negative == "A6"
    assert check.negative_resistance == pytest.approx(kip_in(5589.0), rel=1e-3)
    assert check.flexure_negative == pytest.approx(5402.0 / 5589.0, rel=1e-3)
    # 8.2.1.2: Vu = 339 kip < φVcr = 795 kip.
    assert check.vu == pytest.approx(339.0, abs=0.5)
    assert check.shear_resistance == pytest.approx(795.0, abs=0.5)
    # Service II governs: 46.42 / (0.95 x 50) = 0.977.
    assert check.governing == "Service II"
    assert check.service == pytest.approx(46.42 / 47.5, abs=2e-3)


def test_service_ii_stresses_of_section_2_with_the_deck_cracked() -> None:
    # 8.2.2: fdeck = 1.27 ksi > 2 fr = 0.96 ksi, so the steel and the bars.
    composite = kip_in(-263 - 216 + 1.3 * -1723)
    assert gc.deck_cracked(EXTERIOR, SECTIONS, composite)
    stress = -composite / SECTIONS.deck_top_short / 8.0
    assert stress == pytest.approx(1.27, abs=0.01)
    top, bottom = gc.service_stresses(EXTERIOR, SECTIONS, SECTION_2, larger=False)
    # -46.42 ksi bottom (S 993 and 1,100), 38.45 ksi top (993 and 1,504).
    assert bottom == pytest.approx(-46.42, abs=0.1)
    assert top == pytest.approx(38.45, abs=0.1)


def test_service_ii_bottom_flange_of_section_1() -> None:
    # 8.4.2: 31.41 ksi (S 993, 1,223, 1,341). The top flange's -13.69 ksi takes
    # the long-term modulus 3,039 computed with 11.02 for 12.02 (see test_aashto_girder).
    top, bottom = gc.service_stresses(EXTERIOR, SECTIONS, SECTION_1, larger=True)
    assert bottom == pytest.approx(31.41, abs=0.1)
    assert -14.5 < top < -13.69


def test_permanent_factors_take_the_worst_side() -> None:
    effects = gc.Effects(dc1=-10.0, dc2=4.0, dw=2.0, ll_max=3.0, ll_min=-5.0)
    assert effects.strength_total(True) == pytest.approx(-9.0 + 5.0 + 3.0 + 1.75 * 3.0)
    assert effects.strength_total(False) == pytest.approx(-12.5 + 3.6 + 1.3 - 1.75 * 5.0)
    assert effects.service(True) == (-10.0, 6.0, pytest.approx(3.9))


def test_bend_buckling_and_cb() -> None:
    dc = SECTIONS.dc_negative
    # Table 11: neutral axis of the steel and the bars 22.76 in. above the bottom.
    assert dc == pytest.approx(22.76 - 1.42, abs=0.02)
    k = 9.0 / (dc / 36.56) ** 2
    assert gc.bend_buckling(EXTERIOR, dc) == pytest.approx(min(0.9 * 29000 * k / 48.75**2, 50.0))
    # 8.2.1.1: M2 5,402, M0 2,265, concave: Cb 1.36.
    assert gc.girder_cb(5402.0, 3800.0, 2265.0) == pytest.approx(1.36, abs=5e-3)
    assert gc.girder_cb(0.0, 1.0, -1.0) == 1.0
