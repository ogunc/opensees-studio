"""Sag and tension of a wire (ASCE MOP 74 4th ed. Sec. 4.4-4.5), against its Table 5-1."""

from __future__ import annotations

import math

import pytest

from opensees_studio.core.towers import sag_tension as st
from opensees_studio.core.towers.mop74 import Mop74Error

INCH = 0.0254
FT = 0.3048
LB = 4.4482216152605
PSF = LB / FT**2
SPAN = 1250.0 * FT  # the example's ruling span


def _celsius(f: float) -> float:
    return (f - 32.0) * 5.0 / 9.0


# Table 5-1: loading case -> (°F, ice in., wind psf, sag ft, tension lb), conductor and shield.
RAIL = (1.165 * INCH, 1.075 * LB / FT)
SHIELD = (0.385 * INCH, 0.262 * LB / FT)
CASES = {
    "Wind": (60.0, 0.0, 16.1, (43.5, 8530.0), (38.8, 2917.0)),
    "Wind at 30°": (60.0, 0.0, 12.1, (42.1, 7396.0), (37.0, 2472.0)),
    "Wind and ice": (15.0, 0.273, 3.17, (39.3, 8092.0), (36.3, 2929.0)),
    "C&M": (15.0, 0.0, 3.0, (36.5, 5971.0), (31.0, 1757.0)),
    "FC": (30.0, 0.0, 0.0, (37.4, 5622.0), (31.4, 1628.0)),
    "No wind": (60.0, 0.0, 0.0, (39.6, 5305.0), (33.0, 1550.0)),
}


def _load(wire: tuple[float, float], ice: float, wind: float) -> float:
    return st.unit_load(wire[1], wire[0], wind * PSF, ice * INCH)


@pytest.mark.parametrize("case", list(CASES))
def test_the_sags_of_table_5_1_follow_from_its_tensions(case: str) -> None:
    _f, ice, wind, rail, shield = CASES[case]
    for wire, (sag_ft, tension_lb) in ((RAIL, rail), (SHIELD, shield)):
        c = st.catenary_constant(tension_lb * LB, _load(wire, ice, wind))
        assert st.sag(SPAN, c) / FT == pytest.approx(sag_ft, abs=0.07)
        assert st.sag(SPAN, c) == pytest.approx(SPAN**2 / (8.0 * c), rel=0.01)  # Eq. 4-4


def test_the_tensions_of_table_5_1_follow_from_one_state() -> None:
    # EA and α that rows Wind and FC fix (solved from those two rows, from No wind):
    # 5.94e6 lb and 11.53e-6 /°F. With them the other rows come within 0.2 %.
    axial = 5.9376e6 * LB
    alpha = 11.531e-6 * 9.0 / 5.0
    f0, ice0, wind0, _rail0, _ = CASES["No wind"]
    known = st.WireState(5305.0 * LB, _load(RAIL, ice0, wind0), _celsius(f0))
    for case, (f, ice, wind, (_sag, tension), _shield) in CASES.items():
        found = st.change_of_state(SPAN, axial, alpha, known, _load(RAIL, ice, wind), _celsius(f))
        assert found / LB == pytest.approx(tension, rel=0.002), case
    # The same state gives its own tension back.
    assert st.change_of_state(
        SPAN, axial, alpha, known, known.load, known.temperature
    ) == pytest.approx(known.tension, rel=1e-9)


def test_colder_or_heavier_tightens_and_the_parabola_agrees() -> None:
    axial, alpha = 5.0e7, 1.9e-5
    known = st.WireState(20_000.0, 15.0, 15.0)
    cold = st.change_of_state(300.0, axial, alpha, known, 15.0, 0.0)
    heavy = st.change_of_state(300.0, axial, alpha, known, 30.0, 15.0)
    assert cold > known.tension and heavy > known.tension
    # The classical parabolic state equation, for this flat span:
    # H2² (H2 - H1 + EA w1² S² / 24 H1² + EA α Δt) = EA w2² S² / 24.
    h1, w, s = known.tension, known.load, 300.0
    k = axial * w**2 * s**2 / 24.0
    parabola = math.nan
    lo, hi = 1.0, 1e6
    for _ in range(200):
        mid = (lo + hi) / 2.0
        value = mid**2 * (mid - h1 + k / h1**2 + axial * alpha * (-15.0)) - k
        lo, hi = (mid, hi) if value < 0 else (lo, mid)
        parabola = mid
    assert cold == pytest.approx(parabola, rel=0.01)


def test_ruling_span_and_low_point() -> None:
    # Eq. 4-1.
    assert st.ruling_span([300.0, 400.0, 500.0]) == pytest.approx(
        math.sqrt((300**3 + 400**3 + 500**3) / 1200.0)
    )
    assert st.ruling_span([350.0]) == pytest.approx(350.0)
    # Eqs. 4-5, 4-6: level supports put the low point at mid-span, a rise moves it down.
    assert st.low_point(300.0, 0.0, 1500.0) == pytest.approx((150.0, 150.0))
    xl, xu = st.low_point(300.0, 10.0, 1500.0)
    assert xl < 150.0 < xu and xl + xu == pytest.approx(300.0)
    with pytest.raises(Mop74Error):
        st.ruling_span([])
    with pytest.raises(Mop74Error):
        st.catenary_constant(0.0, 10.0)
