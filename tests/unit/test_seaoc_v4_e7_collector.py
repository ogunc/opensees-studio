"""SEAOC 2012 IBC SSDM Vol. 4, Design Example 7B: the second-floor collector W18x46 on grid 4.

The manual's composite flexural strength and the axial strength of the
collector against the program's AISC 360 Chapter I and Chapter E routines; see
``docs/validation/seaoc.md``. Page numbers of Vol. 4.
"""

from __future__ import annotations

import pytest

from opensees_studio.core import UnitSystem
from opensees_studio.core.design.aisc360 import IShape, Steel
from opensees_studio.core.design.composite_beam import Slab, concrete_modulus, plastic_moment
from opensees_studio.services.steel_design import shape_in_units

STEEL = Steel(Fy=50.0, E=29000.0, G=11200.0, Fu=65.0)


def _collector() -> IShape:
    shape = shape_in_units("W18X46", UnitSystem.US_IN_KIP)
    assert isinstance(shape, IShape)
    return shape


def test_composite_flexural_strength() -> None:
    # 3 1/4 in of 3 ksi concrete over a 2 in deck (ribs neglected), b = 90 in,
    # sum Qn = 264 kips (p. 252).
    slab = Slab(
        tc=3.25,
        fc=3.0,
        Ec=concrete_modulus(145.0, 3.0),
        orientation="perpendicular",
        hr=2.0,
        wr=6.0,
        pitch=12.0,
    )
    plastic = plastic_moment(_collector(), 50.0, slab, 90.0, 264.0)
    assert plastic.a == pytest.approx(1.15, abs=0.005)  # p. 253
    # φMn = 549.6 kip-ft from AISC Manual Table 3-19 interpolated (p. 253).
    assert 0.9 * plastic.Mn / 12.0 == pytest.approx(549.6, rel=0.025)


@pytest.mark.xfail(
    strict=True,
    reason="the manual takes constrained-axis flexural-torsional buckling (the deck braces the "
    "top flange): φPn = 262 kips (p. 252); the program has no constrained axis and gives "
    "minor-axis buckling over 15 ft, 157 kips",
)
def test_collector_axial_strength() -> None:
    strength = _collector().compression(STEEL, "LRFD", length_x=360.0, length_y=180.0)
    assert strength.available == pytest.approx(262.0, rel=0.02)
