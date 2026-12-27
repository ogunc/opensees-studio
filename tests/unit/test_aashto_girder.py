"""AASHTO LRFD 9th ed. 6.10 I-girders, pinned by Steel Bridge Design Handbook
(2022) Design Example 2B: two 90 ft spans, W40x249 Gr. 50W, 8 in. deck
(f'c 4 ksi, n = 8), exterior beam (beff = 102 in.), kip and inch."""

from __future__ import annotations

import math

import pytest

from opensees_studio.core.design import aashto_girder as ag
from opensees_studio.core.design.aashto6 import AashtoError

#: W40x249 as plates (Example 2B, 8.1.3): D = 39.4 - 2(1.42) = 36.56.
W40X249 = ag.IGirder(
    top_width=15.8,
    top_thickness=1.42,
    web_depth=36.56,
    web_thickness=0.75,
    bottom_width=15.8,
    bottom_thickness=1.42,
    rolled=True,
)
#: Haunch 2.0 in. from the bottom of the top flange: 0.58 in. above the steel.
#: Bars (Table 11): 6.375 in.² at 2.98 in. and 4.335 in.² at 8 - 1.91 in.
DECK = ag.Deck(
    width=102.0,
    thickness=8.0,
    fc=4.0,
    gap=2.0 - 1.42,
    rebar=(ag.RebarLayer(6.375, 2.98, 60.0), ag.RebarLayer(4.335, 8.0 - 1.91, 60.0)),
)
#: The catalogue's W40x249 (8.1.2), not the plates.
CATALOGUE = ag.ElasticProps(area=73.5, inertia=19600.0, centroid=19.70)


def rel(a: float, b: float) -> float:
    return abs(a - b) / abs(b)


def test_positive_plastic_moment_of_8_1_3() -> None:
    plastic = ag.plastic_moment(W40X249, DECK, include_rebar=False)
    # PNA 0.53 in. below the top of the top flange; Mp = 83,697 kip-in.
    assert W40X249.depth - plastic.pna == pytest.approx(0.53, abs=0.005)
    assert plastic.mp == pytest.approx(83697.0, rel=2e-4)
    assert plastic.dcp == 0.0
    # 8.3.1.1.1: Dp = 9.11, Dt = 47.98.
    assert plastic.dp == pytest.approx(9.11, abs=0.005)
    assert plastic.dt == pytest.approx(47.98, abs=1e-9)


def test_negative_plastic_moment_of_8_1_3() -> None:
    plastic = ag.plastic_moment(W40X249, DECK, positive=False)
    # PNA 9.71 in. below the top of the web; Mp = 67,847 kip-in.
    assert W40X249.web_top - plastic.pna == pytest.approx(9.71, abs=0.005)
    # The example rounds its forces (Prt 383 for 382.5): 0.02 %.
    assert plastic.mp == pytest.approx(67847.0, rel=5e-4)
    # 8.2.1.1: Dcp = 36.56 - 9.71 = 26.85.
    assert plastic.dcp == pytest.approx(26.85, abs=0.005)


def test_noncomposite_plastic_moment_is_z_fy() -> None:
    plastic = ag.plastic_moment(W40X249)
    flange = 15.8 * 1.42 * (36.56 + 1.42)
    web = 0.75 * 36.56**2 / 4.0
    assert plastic.mp == pytest.approx(50.0 * (flange + web), rel=1e-12)
    assert plastic.pna == pytest.approx(W40X249.depth / 2.0, rel=1e-12)


def test_plastic_axis_in_the_deck_follows_table_d6_1_1_case_iii() -> None:
    # A wide deck puts the axis in the concrete above the bars: Case VII.
    deck = ag.Deck(width=240.0, thickness=8.0, fc=4.0, gap=0.58)
    plastic = ag.plastic_moment(W40X249, deck)
    ps = 0.85 * 4.0 * 240.0 * 8.0
    steel = 50.0 * (2 * 15.8 * 1.42 + 36.56 * 0.75)
    y = 8.0 * steel / ps
    assert plastic.dp == pytest.approx(y, rel=1e-9)
    # Mp = Y²Ps/(2ts) + Σ P d about the axis.
    d_top = 8.0 - y + 0.58
    expected = y * y * ps / (2 * 8.0) + 50.0 * (
        15.8 * 1.42 * (d_top + 0.71)
        + 36.56 * 0.75 * (d_top + 1.42 + 36.56 / 2)
        + 15.8 * 1.42 * (d_top + 1.42 + 36.56 + 0.71)
    )
    assert plastic.mp == pytest.approx(expected, rel=1e-9)


def test_elastic_sections_of_tables_9_10_11() -> None:
    short = ag.section_moduli(CATALOGUE, 39.4, DECK, n=8.0)
    assert short.props.inertia == pytest.approx(45325.0, rel=2e-4)
    assert short.s_bottom == pytest.approx(1341.0, rel=1e-3)
    assert short.s_top == pytest.approx(8108.0, rel=1e-3)
    long = ag.section_moduli(CATALOGUE, 39.4, DECK, n=24.0)
    assert long.props.inertia == pytest.approx(33485.0, rel=2e-4)
    assert long.s_bottom == pytest.approx(1223.0, rel=1e-3)
    # The example prints 3,039 from 19.70 - 7.68 = "11.02"; it is 12.02.
    assert long.s_top == pytest.approx(33485.0 / 12.02, rel=1e-3)
    bars = ag.section_moduli(CATALOGUE, 39.4, DECK, rebar=True)
    assert bars.props.inertia == pytest.approx(25028.0, rel=2e-4)
    assert bars.props.centroid == pytest.approx(22.76, abs=0.005)
    assert bars.s_bottom == pytest.approx(1100.0, rel=1e-3)
    assert bars.s_top == pytest.approx(1504.0, rel=1e-3)


def test_steel_props_of_the_plates() -> None:
    props = ag.steel_props(W40X249)
    assert props.area == pytest.approx(2 * 15.8 * 1.42 + 36.56 * 0.75, rel=1e-12)
    assert props.centroid == pytest.approx(19.70, rel=1e-12)
    expected = 0.75 * 36.56**3 / 12 + 2 * (15.8 * 1.42**3 / 12 + 15.8 * 1.42 * (19.70 - 0.71) ** 2)
    assert props.inertia == pytest.approx(expected, rel=1e-12)


NONCOMPOSITE = ag.SectionModuli(props=CATALOGUE, s_bottom=993.0, s_top=993.0)


def test_positive_yield_moment_of_8_1_4() -> None:
    long = ag.SectionModuli(props=CATALOGUE, s_bottom=1223.0, s_top=3039.0)
    short = ag.SectionModuli(props=CATALOGUE, s_bottom=1341.0, s_top=8108.0)
    md1 = 1.25 * 780.0 * 12.0
    md2 = (1.25 * 147.0 + 1.50 * 121.0) * 12.0
    moments = ag.positive_yield_moments(W40X249, md1, md2, NONCOMPOSITE, long, short)
    # MAD = 46,444 kip-in., My = 5,210 kip-ft (bottom flange).
    assert moments.myt - md1 - md2 == pytest.approx(46444.0, rel=2e-4)
    assert moments.my / 12.0 == pytest.approx(5210.0, abs=1.0)
    assert moments.myc > moments.myt


def test_negative_yield_moments_of_8_1_4() -> None:
    bars = ag.SectionModuli(props=CATALOGUE, s_bottom=1100.0, s_top=1504.0, s_rebar=1107.0)
    md1 = 1.25 * 1387.0 * 12.0
    md2 = (1.25 * 263.0 + 1.50 * 216.0) * 12.0
    moments = ag.negative_yield_moments(W40X249, md1, md2, NONCOMPOSITE, bars, rebar_fy=60.0)
    # Myc 4,397, Myt 5,375 (top flange; the bars, without MD1, at 5,535).
    assert moments.myc / 12.0 == pytest.approx(4397.0, abs=1.0)
    assert moments.myt / 12.0 == pytest.approx(5375.0, abs=1.0)
    bars_only = ag.yield_moment(60.0, 0.0, md2, 993.0, 1107.0, 1107.0)
    assert bars_only / 12.0 == pytest.approx(5535.0, abs=1.0)


def test_positive_flexure_of_8_3_1_1() -> None:
    plastic = ag.plastic_moment(W40X249, DECK, include_rebar=False)
    flexure = ag.positive_flexure(W40X249, plastic, 5210.0 * 12.0)
    assert flexure.compact
    # Mn = 6,975 (1.07 - 0.7 · 9.11/47.98) = 6,536 kip-ft < 1.3 My = 6,773.
    assert flexure.mn is not None
    assert flexure.mn / 12.0 == pytest.approx(6536.0, rel=5e-4)
    assert flexure.ductile
    assert flexure.notes == ()
    # With a smaller My the 1.3 Rh My cap governs.
    capped = ag.positive_flexure(W40X249, plastic, 4000.0 * 12.0)
    assert capped.mn == pytest.approx(1.3 * 4000.0 * 12.0)
    free = ag.positive_flexure(W40X249, plastic, 4000.0 * 12.0, continuous=False)
    assert free.mn == pytest.approx(flexure.mn)


def test_ductility_limit_of_6_10_7_3() -> None:
    # A thin wide deck on a heavy girder pushes the axis deep into the web.
    heavy = ag.IGirder(20.0, 3.0, 40.0, 1.0, 24.0, 3.0)
    deck = ag.Deck(width=36.0, thickness=8.0, fc=4.0)
    plastic = ag.plastic_moment(heavy, deck)
    flexure = ag.positive_flexure(heavy, plastic, 1.0e9)
    assert plastic.dp > 0.42 * plastic.dt
    assert not flexure.ductile


def test_appendix_a6_of_8_2_1_1() -> None:
    dc = 22.76 - 1.42
    assert ag.a6_problems(W40X249, dc, "bottom") == []
    assert ag.limiting_web_slenderness(W40X249, dc, "bottom", 29000.0) == pytest.approx(
        5.7 * math.sqrt(29000.0 / 50.0)
    )
    flexure = ag.appendix_a6(
        W40X249,
        mp=67847.0,
        myc=4397.0 * 12.0,
        myt=5375.0 * 12.0,
        dc=dc,
        dcp=26.85,
        lb=15.0 * 12.0,
        cb=1.36,
    )
    assert flexure.web == "noncompact"
    assert flexure.rpc == pytest.approx(1.271, abs=5e-4)
    assert flexure.rpt == pytest.approx(1.049, abs=5e-4)
    # Compact flange: Mnc = Rpc Myc = 5,589 kip-ft; LTB 6,746 capped to it.
    assert flexure.flb / 12.0 == pytest.approx(5589.0, abs=2.0)
    assert flexure.lp == pytest.approx(98.74, abs=0.05)
    assert flexure.lr == pytest.approx(423.4, abs=0.2)
    assert flexure.fyr == pytest.approx(35.0)
    assert flexure.ltb == pytest.approx(flexure.flb)
    assert flexure.mnc / 12.0 == pytest.approx(5589.0, abs=2.0)
    # φf Mnt = Rpt Myt = 5,638 kip-ft.
    assert flexure.mnt / 12.0 == pytest.approx(5638.0, abs=2.0)


def test_lateral_torsional_buckling_branches() -> None:
    args = dict(mp=67847.0, myc=4397.0 * 12.0, myt=5375.0 * 12.0, dc=21.34, dcp=26.85)
    inelastic = ag.appendix_a6(W40X249, lb=180.0, cb=1.0, **args)  # type: ignore[arg-type]
    # Eq. A6.3.3-2 with Cb = 1 (the example's 6,746 kip-ft is Cb = 1.36 before the cap).
    cap = inelastic.rpc * 4397.0 * 12.0
    ratio = inelastic.fyr * (4397.0 * 12.0 / 50.0) / cap
    expected = (1.0 - (1.0 - ratio) * (180.0 - inelastic.lp) / (inelastic.lr - inelastic.lp)) * cap
    assert inelastic.ltb == pytest.approx(expected, rel=1e-12)
    assert 1.36 * expected / 12.0 == pytest.approx(6746.0, rel=2e-3)
    elastic = ag.appendix_a6(W40X249, lb=600.0, cb=1.0, **args)  # type: ignore[arg-type]
    assert elastic.ltb < inelastic.ltb


def test_moment_gradient_of_a6_3_3_7() -> None:
    # Example 2B pier: M2 5,402, M0 2,265, concave → M1 = M0, Cb 1.36.
    assert ag.moment_gradient(5402.0, 3000.0, 2265.0) == pytest.approx(1.36, abs=0.005)
    assert ag.moment_gradient(100.0, 120.0, 50.0) == 1.0
    assert ag.moment_gradient(0.0, 10.0, 5.0) == 1.0
    assert ag.moment_gradient(100.0, 0.0, -100.0) == 2.3
    # A straight line through M2 and Mmid governs when it gives the smaller Cb.
    assert ag.moment_gradient(100.0, 80.0, 0.0) == pytest.approx(1.75 - 1.05 * 0.6 + 0.3 * 0.36)


def test_shear_of_8_2_1_3() -> None:
    shear = ag.shear_resistance(W40X249)
    # D/tw 48.75 ≤ 1.12 √(Ek/Fyw) = 60.31: C = 1, Vcr = 795 kip.
    assert shear.c == 1.0
    assert shear.vn == pytest.approx(795.0, abs=0.5)
    assert not shear.stiffened


def test_shear_of_stiffened_panels_by_hand() -> None:
    plate = ag.IGirder(18.0, 1.0, 60.0, 0.4375, 18.0, 1.0)
    d_tw = 60.0 / 0.4375
    k = 5.0 + 5.0 / (1.0**2)
    c = 1.57 / d_tw**2 * 29000.0 * k / 50.0
    vp = 0.58 * 50.0 * 60.0 * 0.4375
    shear = ag.shear_resistance(plate, stiffener_spacing=60.0)
    assert shear.c == pytest.approx(c, rel=1e-12)
    # 2Dtw/(bfc tfc + bft tft) = 1.46 ≤ 2.5: Eq. 6.10.9.3.2-2.
    assert shear.vn == pytest.approx(vp * (c + 0.87 * (1 - c) / math.sqrt(2.0)), rel=1e-12)
    end = ag.shear_resistance(plate, stiffener_spacing=60.0, end_panel=True)
    assert end.vn == pytest.approx(c * vp, rel=1e-12)
    small = ag.IGirder(8.0, 0.75, 60.0, 0.4375, 8.0, 0.75)
    narrow = ag.shear_resistance(small, stiffener_spacing=60.0)
    assert narrow.vn == pytest.approx(vp * (c + 0.87 * (1 - c) / (math.sqrt(2.0) + 1.0)), rel=1e-12)
    wide = ag.shear_resistance(plate, stiffener_spacing=200.0)
    assert not wide.stiffened
    assert wide.k == 5.0


def test_6_10_8_flange_stresses_by_hand() -> None:
    plate = ag.IGirder(16.0, 1.0, 60.0, 0.4375, 16.0, 1.0)
    dc = 32.0
    stresses = ag.flange_stresses(plate, dc=dc, lb=240.0)
    awc = 2 * dc * 0.4375 / 16.0
    lam_rw = 5.7 * math.sqrt(29000.0 / 50.0)
    rb = 1.0 - awc / (1200.0 + 300.0 * awc) * (2 * dc / 0.4375 - lam_rw)
    assert stresses.rb == pytest.approx(rb, rel=1e-12)
    assert stresses.flb == pytest.approx(rb * 50.0, rel=1e-12)  # bf/2tf = 8 < 9.15
    rt = 16.0 / math.sqrt(12 * (1 + dc * 0.4375 / (3 * 16.0)))
    lp, lr = rt * math.sqrt(29000.0 / 50.0), math.pi * rt * math.sqrt(29000.0 / 35.0)
    assert (stresses.lp, stresses.lr) == pytest.approx((lp, lr), rel=1e-12)
    expected = (1 - (1 - 0.7) * (240.0 - lp) / (lr - lp)) * rb * 50.0
    assert stresses.ltb == pytest.approx(expected, rel=1e-12)
    assert stresses.fnc == pytest.approx(min(expected, rb * 50.0))


def test_proportions_and_hybrids_are_refused() -> None:
    assert ag.proportion_problems(W40X249) == []
    thin = ag.IGirder(10.0, 0.5, 80.0, 0.5, 10.0, 0.5)
    problems = ag.proportion_problems(thin)
    assert any("150" in p for p in problems)
    assert any("D/6" in p for p in problems)
    assert any("1.1 tw" in p for p in problems)
    hybrid = ag.IGirder(16.0, 1.0, 60.0, 0.5, 16.0, 1.0, fy_top=70.0, fy_web=50.0, fy_bottom=70.0)
    with pytest.raises(AashtoError):
        ag.plastic_moment(hybrid)
