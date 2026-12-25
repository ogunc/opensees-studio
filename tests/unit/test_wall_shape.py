"""The plan of a wall with flanges and its biaxial strength (N, mm)."""

from __future__ import annotations

import math

import numpy as np
import pytest

from opensees_studio.core.design.aci318 import (
    RcSection,
    design_moment_capacity,
    interaction_curve,
)
from opensees_studio.core.design.aci318_walls import flanged_section, wall_bars
from opensees_studio.core.design.wall_model import BarLine, WallSection
from opensees_studio.core.design.wall_shape import Leg, biaxial_strength, leg_fibres, wall_shape
from opensees_studio.core.units import UnitSystem

T = [
    (0.0, 0.0, 2000.0, 0.0, 300.0),
    (4000.0, 0.0, 2000.0, 0.0, 300.0),
    (4000.0, -1000.0, 4000.0, 0.0, 250.0),
    (4000.0, 0.0, 4000.0, 1500.0, 250.0),
]


def _area(shape) -> float:  # type: ignore[no-untyped-def]
    return shape.web_area + sum(p.leg.length * p.leg.thickness for p in shape.parts)


def test_a_t_wall_has_one_web_and_two_effective_overhangs() -> None:
    shape = wall_shape(T, reach=1200.0)
    assert len(shape.webs) == 1 and len(shape.flanges) == 1
    assert shape.web.length == pytest.approx(4125.0)  # to the outer face of the flange
    overhangs = {round(p.leg.length): (p.free_start, p.free_end) for p in shape.parts}
    assert overhangs == {850: (True, False), 1200: (False, False)}  # 1350 cut to the reach
    assert shape.end_flange(1.0) == pytest.approx((850.0 + 1200.0 + 300.0, 250.0))
    assert shape.end_flange(-1.0) == (0.0, 0.0)


def test_a_box_and_an_l_have_their_true_area() -> None:
    box = [
        (0.0, 0.0, 4000.0, 0.0, 300.0),
        (0.0, 3000.0, 4000.0, 3000.0, 300.0),
        (0.0, 0.0, 0.0, 3000.0, 300.0),
        (4000.0, 0.0, 4000.0, 3000.0, 300.0),
    ]
    assert _area(wall_shape(box, 1e6)) == pytest.approx(4300.0 * 3300.0 - 3700.0 * 2700.0)
    # Two webs share the flange between them: 500 from each face.
    assert sum(p.leg.length for p in wall_shape(box, 500.0).parts) == pytest.approx(2000.0)
    # An L ends at the middle of the other wall: the shells leave the outer corner to the web.
    ell = [(0.0, 0.0, 3000.0, 0.0, 200.0), (0.0, 0.0, 0.0, 2000.0, 200.0)]
    assert _area(wall_shape(ell, 1e6)) == pytest.approx(3100.0 * 200.0 + 1900.0 * 200.0)


def _rectangle() -> RcSection:
    concrete = leg_fibres(Leg((-2000.0, 0.0), (2000.0, 0.0), 250.0), 100, 100)
    spec = WallSection(
        length=4000.0,
        thickness=250.0,
        cover=50.0,
        boundary_lines=[BarLine(distance=50.0), BarLine(distance=200.0)],
        web_spacing=200.0,
        horizontal_spacing=200.0,
    )
    bars = wall_bars(spec, UnitSystem.SI_MM_N).all
    return RcSection(concrete=concrete, bars=bars, fc=28.0, fy=420.0, es=2e5, mpa=1.0)


def test_the_surface_of_a_rectangle_is_its_two_curves_on_the_axes() -> None:
    section = _rectangle()
    surface = biaxial_strength(section, depths=200)
    for pu in (-5e5, 0.0, 2e6, 6e6):
        strong = design_moment_capacity(interaction_curve(section, "y", 400), pu, section, 1.0)[0]
        weak = design_moment_capacity(interaction_curve(section, "z", 400), pu, section, 1.0)[0]
        assert surface.ratio(pu, strong, 0.0) == pytest.approx(1.0, abs=0.01)
        assert surface.ratio(pu, -strong, 0.0) == pytest.approx(1.0, abs=0.01)
        assert surface.ratio(pu, 0.0, weak) == pytest.approx(1.0, abs=0.01)
        both = surface.ratio(pu, 0.5 * strong, 0.5 * weak)
        assert 0.5 < both <= 1.01
    assert surface.ratio(2.0 * section.pn_max, 0.0, 0.0) == math.inf
    assert surface.ratio(1e6, 0.0, 0.0) == 0.0


def test_the_flanges_take_the_web_bars_and_the_end_bars_where_asked() -> None:
    spec = WallSection(
        length=4125.0,
        thickness=300.0,
        cover=50.0,
        boundary_bar="φ25",
        boundary_lines=[BarLine(distance=50.0, bars=2)],
        web_bar="φ12",
        web_spacing=200.0,
        horizontal_spacing=200.0,
    )
    shape = wall_shape(T, reach=1200.0)

    def steel(end_bars: bool) -> np.ndarray:
        used = spec.model_copy(update={"flange_end_bars": end_bars})
        section = flanged_section(
            used, shape, fc=28.0, fy=420.0, es=2e5, units=UnitSystem.SI_MM_N, mpa=1.0
        )
        assert section.gross_area == pytest.approx(_area(shape))
        return section.bars

    plain, ended = steel(False), steel(True)
    big = math.pi * 25.0**2 / 4.0
    assert np.isclose(plain[:, 2], big, rtol=0.01).sum() == 4
    # Only the overhang of 850 reaches its free end; the other one is cut by the reach.
    assert np.isclose(ended[:, 2], big, rtol=0.01).sum() == 6
    # 850/200 and 1200/200 round up to 5 and 6 rows of two bars.
    assert len(plain) - len(wall_bars(spec, UnitSystem.SI_MM_N).all) == 22
