"""ACI 318-19 6.6.4 against StructurePoint's slender column examples.

*Slender Concrete Column Design in Sway Frames, Moment Magnification Method (ACI
318-19)*: 18 x 18 in., Q = 0.085, and *Slenderness of Concrete Columns in Non-Sway
Frames*: 17 x 17 in., lu = 120 in. (the examples take k from the alignment chart, so
``k lu`` is passed as the length here).
"""

from __future__ import annotations

import math

import pytest

from opensees_studio.core.design import aci318_slenderness as slenderness

INCH = 25.4  # mm


def test_the_sway_magnifier_of_the_example() -> None:
    q = slenderness.stability_index(2293.0, 0.16, 20.0, 216.0)
    assert q == pytest.approx(0.085, abs=5e-4)
    assert slenderness.sway_magnifier(q) == pytest.approx(1 / (1 - q))
    assert slenderness.sway_magnifier(0.05) == 1.0
    assert slenderness.sway_magnifier(1.2) == math.inf


@pytest.mark.parametrize(
    ("k", "lu", "beta", "pc"),
    [(1.282, 186.0, 0.0, 1655.6), (0.656, 186.0, 0.805, 3504.4), (0.656, 186.0, 0.899, 3331.0)],
)
def test_the_critical_loads_of_the_sway_example(k, lu, beta, pc) -> None:  # type: ignore[no-untyped-def]
    ei = slenderness.stiffness_with_bars(3605.0, 8748.0, 29000.0, 111.5, beta)
    assert slenderness.critical_load(ei, k * lu) == pytest.approx(pc, rel=5e-3)


def _nonsway(ends: tuple[float, float], pu: float, length: float) -> slenderness.AxisMagnifier:
    ei = slenderness.effective_stiffness(3122.0, 6960.0, 0.4, 29000.0, 360.0)
    return slenderness.magnify_along_length(
        pu=pu,
        ends=ends,
        middle=sum(ends) / 2,
        h=17.0,
        ig=6960.0,
        area=289.0,
        length=length,
        ei=ei,
        mm=1 / INCH,
    )


def test_a_stocky_column_is_left_alone() -> None:
    m = _nonsway((0.0, 1260.0), 525.0, 0.959 * 120.0)
    assert m.ratio == pytest.approx(23.45, rel=1e-3) and m.limit == pytest.approx(34.0)
    assert not m.slender and m.delta == 1.0 and m.design_moment == 1260.0
    assert m.pc == pytest.approx(7871.0, rel=5e-3)
    assert m.m2_min / 12 == pytest.approx(48.6, rel=0.01)  # 15 mm is 0.591 in.


def test_single_curvature_grows_and_double_does_not() -> None:
    single = _nonsway((1000.0, 1000.0), 525.0, 300.0)
    double = _nonsway((-1000.0, 1000.0), 525.0, 300.0)
    assert (single.limit, double.limit) == pytest.approx((22.0, 40.0))
    assert (single.cm, double.cm) == pytest.approx((1.0, 0.2))
    assert single.delta == pytest.approx(1 / (1 - 525.0 / (0.75 * single.pc)))
    assert double.delta == 1.0
    assert _nonsway((1000.0, 1000.0), 5000.0, 400.0).delta == math.inf


def test_loads_along_the_column_take_cm_one() -> None:
    m = slenderness.magnify_along_length(
        pu=100.0, ends=(-10.0, 10.0), middle=50.0, h=0.3, ig=0.3**4 / 12, area=0.09,
        length=6.0, ei=1e4, mm=1e-3,
    )  # fmt: skip
    assert m.cm == 1.0


def test_the_round_off_of_an_axis_without_moment_does_not_decide_its_slenderness() -> None:
    """600 kN on a 400 x 400 column of 3 m: klu/r = 26 is over 34 - 12 = 22 whatever the sign."""
    common = dict(
        pu=600e3, h=400.0, ig=400.0**4 / 12.0, area=400.0**2, length=3000.0, ei=3e13, mm=1.0
    )
    for ends in ((0.0, 0.0), (1e-9, 2e-9), (1e-9, -2e-9), (-3e-10, 0.0)):
        found = slenderness.magnify_along_length(ends=ends, middle=5e-10, **common)  # type: ignore[arg-type]
        assert found.slender and found.limit == 22.0 and found.cm == 1.0
