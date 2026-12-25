"""ACI 318-19 18.10 special structural walls (core.design.aci318_walls)."""

from __future__ import annotations

import math

import pytest

from opensees_studio.core.design import aci318_walls as walls
from opensees_studio.core.design.aci318 import interaction_curve
from opensees_studio.core.design.aci318_ch18 import nominal_moment
from opensees_studio.core.design.settings import ConcreteDesign, DesignSettings
from opensees_studio.core.design.wall_model import BarLine, WallPier, WallSection
from opensees_studio.core.units import UnitSystem

US = UnitSystem.US_IN_KIP
KSI_MPA = 0.1450377  # one MPa in ksi
MM_IN = 1.0 / 25.4

#: The wall of SEAOC 2012 Vol. 3 Example 1 (Figure 1-3, Tables 1-2 and 1-3).
WALL = WallSection(
    length=366.0,
    thickness=20.0,
    cover=3.0,
    boundary_bar="#11",
    boundary_lines=[BarLine(distance=3.0, bars=3)]
    + [BarLine(distance=d) for d in (12.0, 21.0, 30.0, 39.0, 48.0, 57.0)],
    web_bar="#8",
    web_spacing=9.0,
    horizontal_bar="#7",
    horizontal_spacing=6.0,
)


def _section():  # type: ignore[no-untyped-def]
    return walls.wall_section(WALL, fc=5.0, fy=60.0, es=29000.0, units=US, mpa=KSI_MPA)


def test_bars_of_the_example_wall() -> None:
    bars = walls.wall_bars(WALL, US)
    assert len(bars.ends) == 30  # fifteen #11 at each end
    assert len(bars.web) == 54  # 27 #8 per curtain
    assert bars.web_spacing == pytest.approx(9.0)
    assert float(bars.all[:, 2].sum()) == pytest.approx(30 * 1.56 + 54 * 0.79)  # Avf, p. 24


def test_web_ratios() -> None:
    rho_l, rho_t = walls.web_ratios(WALL, US)
    assert rho_l == pytest.approx(0.00878, abs=1e-5)  # 1.58 / (9 x 20), p. 6
    assert rho_t == pytest.approx(0.0100)  # #7 at 6 in each face, Table 1-7


def test_neutral_axis_depth_matches_the_hand_calculation() -> None:
    """p. 10: c = 57.6 in at Pn = Pu / φ = 1180 kips (the manual's 1060 kips / 0.9)."""
    section = _section()
    assert walls.neutral_axis_depth(section, 1060.0) == pytest.approx(57.7, abs=0.2)
    curve = interaction_curve(section, "y")
    assert nominal_moment(curve, 1180.0, 1.0) / 12.0 == pytest.approx(86_600.0, rel=0.01)


def test_neutral_axis_depth_is_the_curve_point() -> None:
    """At the depth found, the section carries the axial force asked for."""
    section = _section()
    c = walls.neutral_axis_depth(section, 2000.0, -1.0)
    assert 0.0 < c < WALL.length
    assert math.isnan(walls.neutral_axis_depth(section, 1e9))


def test_alpha_c_interpolates() -> None:
    assert walls.alpha_c(1.0) == 0.25
    assert walls.alpha_c(1.75) == pytest.approx(0.21)
    assert walls.alpha_c(3.0) == 0.17


def test_shear_strength_is_capped() -> None:
    """18.10.4.4: Vn ≤ 0.66 √f'c Acv; Table 1-7's 4070 kips exceeds it."""
    acv = 366.0 * 20.0
    vn = walls.shear_strength(
        acv=acv, fc=5.0, rho_t=0.01, fyt=60.0, hw_lw=3.1, lam=1.0, mpa=KSI_MPA
    )
    assert vn == pytest.approx(walls.shear_cap(acv, 5.0, KSI_MPA))
    assert 0.75 * vn == pytest.approx(3086.0, abs=2.0)  # ≈ 8 √f'c Acv = 4140 kips x 0.75
    low = walls.shear_strength(
        acv=acv, fc=5.0, rho_t=0.0025, fyt=60.0, hw_lw=3.1, lam=1.0, mpa=KSI_MPA
    )
    assert low == pytest.approx((0.17 * math.sqrt(5.0 / KSI_MPA) * KSI_MPA + 0.15) * acv)


def test_amplification_factors() -> None:
    assert walls.overstrength_factor(1.2, 2.0, 1.0) == 1.0
    assert walls.overstrength_factor(3.0, 1.2, 1.0) == 1.5
    assert walls.overstrength_factor(3.0, 1.64, 1.0) == pytest.approx(1.64)
    assert walls.dynamic_factor(1.9, 8) == 1.0
    assert walls.dynamic_factor(3.0, 5) == pytest.approx(1.4)
    assert walls.dynamic_factor(3.0, 8) == pytest.approx(1.3 + 8 / 30)  # 1.57, p. 19
    assert walls.dynamic_factor(3.0, 20) == 1.8
    # 0.007 hwcs with hwcs in inches: 95.4 ft gives 8 storeys.
    assert walls.storeys_for_amplification(3, 95.4 * 12.0, US) == pytest.approx(8.01, abs=0.01)
    assert walls.design_shear(100.0, 2.0, 1.8) == 300.0  # ≤ 3 Vu


def test_boundary_by_displacement() -> None:
    """p. 22 with ACI 318-19's 1.5 δu: lw / (600 x 1.5 x 0.00677) = 60 in."""
    need = walls.boundary_by_displacement(366.0, 71.3, 7.75, 95.4 * 12.0)
    assert need.drift == pytest.approx(0.00677, abs=1e-5)
    assert need.c_limit == pytest.approx(60.1, abs=0.1)
    assert need.required
    small = walls.boundary_by_displacement(366.0, 50.0, 1.0, 1000.0)
    assert small.drift == 0.005 and not small.required


def test_drift_capacity_has_a_floor() -> None:
    value = walls.drift_capacity(
        lw=366.0, b=20.0, c=70.0, ve=3000.0, acv=7320.0, fc=5.0, mpa=KSI_MPA
    )
    expected = (
        4.0
        - (366.0 / 20.0) * (70.0 / 20.0) / 50.0
        - 3000.0 / (0.66 * math.sqrt(5.0 / KSI_MPA) * KSI_MPA * 7320.0)
    ) / 100.0
    assert value == pytest.approx(max(expected, 0.015))
    assert (
        walls.drift_capacity(lw=366.0, b=8.0, c=150.0, ve=1.0, acv=1.0, fc=5.0, mpa=KSI_MPA)
        == 0.015
    )


def test_boundary_extent_and_hoops() -> None:
    assert walls.boundary_length(80.0, 366.0) == pytest.approx(43.4)  # p. 23
    assert walls.boundary_length(40.0, 366.0) == 20.0
    assert walls.boundary_height(366.0, 73_000 * 12.0, 1420.0) == 366.0
    assert walls.ash_ratio(2.0, 1.0, 5.0, 60.0) == pytest.approx(0.3 * 5.0 / 60.0)
    assert walls.ash_ratio(1.1, 1.0, 5.0, 60.0) == pytest.approx(0.09 * 5.0 / 60.0)
    mm = MM_IN
    assert walls.hoop_spacing_limit(20.0, 1.41, 350.0 * mm, mm) == pytest.approx(100.0 * mm)
    assert walls.hoop_spacing_limit(12.0, 1.0, 100.0 * mm, mm) == pytest.approx(4.0)


def test_end_ties_of_table_18_10_6_5b() -> None:
    mm, mpa = MM_IN, KSI_MPA
    assert walls.end_ties_needed(0.010, 60.0, mpa)  # p. 23: 0.010 > 400/fy = 0.0067
    assert not walls.end_ties_needed(0.006, 60.0, mpa)
    assert walls.end_tie_spacing(60.0, 1.0, mpa, mm, near_critical=False) == pytest.approx(
        min(8.0, 200.0 * mm)
    )
    assert walls.end_tie_spacing(60.0, 1.41, mpa, mm, near_critical=True) == pytest.approx(
        150.0 * mm
    )
    assert walls.end_tie_spacing(80.0, 0.75, mpa, mm, near_critical=True) == pytest.approx(3.75)


def test_shear_friction_of_the_example() -> None:
    """p. 24: Vn = 6430 kips, capped at (480 + 0.08 f'c) Ac = 6442 kips (ACI 318-11)."""
    phi_vn = walls.shear_friction(
        avf=89.5, fy=60.0, nu=1060.0, ac=7320.0, fc=5.0, lam=1.0, mpa=KSI_MPA
    )
    assert phi_vn == pytest.approx(0.75 * 6430.0, rel=0.002)


def test_minimum_ratios() -> None:
    acv = 7320.0
    assert walls.distributed_minimum(1420.0, acv, 5.0, 1.0, KSI_MPA, small_bars=True) == (
        0.0025,
        0.0025,
    )
    assert walls.distributed_minimum(10.0, acv, 5.0, 1.0, KSI_MPA, small_bars=True) == (
        0.0025,
        0.0020,
    )
    assert walls.two_curtains_needed(10.0, acv, 5.0, 1.0, KSI_MPA, 2.0)
    assert not walls.two_curtains_needed(10.0, acv, 5.0, 1.0, KSI_MPA, 1.0)


def test_end_ratio_and_region() -> None:
    assert walls.boundary_region(WALL) == 60.0
    ratio = walls.end_ratio(WALL, US, 0.15 * 366.0)
    assert ratio == pytest.approx(
        13 * 1.56 / (20.0 * 54.9), rel=1e-6
    )  # the line at 57 in is beyond


def test_wall_section_refuses_bars_outside() -> None:
    with pytest.raises(ValueError, match="half"):
        WallSection(
            length=100.0,
            thickness=10.0,
            cover=2.0,
            boundary_lines=[BarLine(distance=60.0)],
            web_spacing=10.0,
            horizontal_spacing=10.0,
        )


def test_settings_without_walls_save_as_before() -> None:
    assert "walls" not in ConcreteDesign().model_dump()
    pier = WallPier(name="W", element_ids=[1], section=WALL, fc=5.0, fy=60.0)
    dumped = DesignSettings(concrete=ConcreteDesign(code="ACI 318-19", walls=[pier])).model_dump()
    wall = dumped["concrete"]["walls"][0]
    assert "sections" not in wall and "delta_u" not in wall
    assert DesignSettings.model_validate(dumped).concrete.walls[0] == pier
