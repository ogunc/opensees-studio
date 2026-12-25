"""AISC 360-22 single angles with unequal legs (E4, E5, F10, G3, H2)."""

from __future__ import annotations

import math

import pytest

from opensees_studio.core.design.aisc360 import Demand, Steel, check_member
from opensees_studio.core.design.unequal_angle import (
    UnequalLegAngle,
    _lowest_root,
    single_angle_slenderness,
)
from opensees_studio.core.units import UnitSystem
from opensees_studio.services.steel_design import shape_in_units

KIP_IN = UnitSystem.US_IN_KIP
STEEL = Steel(Fy=36.0, E=29000.0, G=11200.0, Fu=58.0)


def angle(name: str) -> UnequalLegAngle:
    shape = shape_in_units(name, KIP_IN)
    assert isinstance(shape, UnequalLegAngle)
    return shape


@pytest.mark.parametrize(
    ("name", "beta_w"),
    [
        ("L8X4X1", 5.48),
        ("L8X6X1", 3.31),
        ("L6X4X1/2", 3.14),
        ("L5X3X1/2", 2.99),
        ("L4X3X1/2", 1.65),
        ("L3X2X1/4", 1.56),
        ("L4X3_1_2X1_2", 0.87),
    ],
)
def test_beta_w_matches_commentary_table(name: str, beta_w: float) -> None:
    """Table C-F10.1 of the 2022 Commentary (average over thicknesses)."""
    assert angle(name).beta_w == pytest.approx(beta_w, rel=0.03)


@pytest.mark.parametrize(
    ("name", "rz", "tan_alpha"),
    [("L8X4X1", 0.834, 0.247), ("L4X3X1/2", 0.636, 0.543), ("L6X4X1/2", 0.864, 0.440)],
)
def test_principal_axes_match_the_manual(name: str, rz: float, tan_alpha: float) -> None:
    shape = angle(name)
    assert shape.rz == pytest.approx(rz, rel=0.03)
    assert shape.tan_alpha == pytest.approx(tan_alpha, rel=0.03)
    assert shape.Iw + shape.Iz == pytest.approx(shape.Ix + shape.Iy, rel=1e-12)


def test_e5_effective_slenderness() -> None:
    assert single_angle_slenderness(60.0) == pytest.approx(72.0 + 45.0)
    assert single_angle_slenderness(100.0) == pytest.approx(32.0 + 125.0)
    assert single_angle_slenderness(60.0, space_truss=True) == pytest.approx(60.0 + 48.0)
    assert single_angle_slenderness(100.0, space_truss=True) == pytest.approx(145.0)
    # E5(a)(2): short leg connected, 4 [(bl/bs)^2 - 1] more, at least 0.95 L/rz
    added = single_angle_slenderness(
        60.0, long_leg=4.0, short_leg=3.0, connected_leg="short", l_over_rz=100.0
    )
    assert added == pytest.approx(117.0 + 4.0 * (16.0 / 9.0 - 1.0))
    floor = single_angle_slenderness(
        10.0, long_leg=4.0, short_leg=3.0, connected_leg="short", l_over_rz=200.0
    )
    assert floor == pytest.approx(190.0)
    with pytest.raises(ValueError):
        single_angle_slenderness(-1.0)


def test_stocky_angle_buckles_about_z() -> None:
    """b/t = 8 ≤ 0.71 √(E/Fy): E5 leaves flexural-torsional buckling out."""
    shape = angle("L4X3X1/2")
    length = 60.0
    strength = shape.compression(STEEL, "LRFD", length_x=length, length_y=length)
    fe = math.pi**2 * STEEL.E / (length / shape.rz) ** 2
    fcr = 0.658 ** (STEEL.Fy / fe) * STEEL.Fy
    assert strength.nominal == pytest.approx(fcr * shape.A, rel=1e-12)
    assert "E3-4 about z" in strength.equation


def test_thin_angle_takes_the_cubic_root() -> None:
    shape = angle("L8X4X7/16")
    steel = Steel(Fy=50.0, E=29000.0, G=11200.0)
    assert shape.leg_ratio > 0.71 * math.sqrt(steel.E / steel.Fy)
    strength = shape.compression(steel, "LRFD", length_x=40.0, length_y=40.0)
    assert "E4-4" in strength.equation
    fe_z = math.pi**2 * steel.E / (40.0 / shape.rz) ** 2
    assert strength.nominal < 0.658 ** (steel.Fy / fe_z) * steel.Fy * shape.A


def test_cubic_root_is_a_root_below_every_stress() -> None:
    fex, fey, fez, xo, yo, ro2 = 80.0, 30.0, 45.0, 0.8, -0.6, 3.0
    root = _lowest_root(fex, fey, fez, xo, yo, ro2)
    residual = (
        (root - fex) * (root - fey) * (root - fez)
        - root**2 * (root - fey) * xo**2 / ro2
        - root**2 * (root - fex) * yo**2 / ro2
    )
    assert 0.0 < root < min(fex, fey, fez)
    assert residual == pytest.approx(0.0, abs=1e-8)


def test_flexure_about_w_falls_with_length_and_caps_cb() -> None:
    shape = angle("L6X4X1/2")
    short = shape.flexure_major(STEEL, "LRFD", unbraced=1.0)
    long = shape.flexure_major(STEEL, "LRFD", unbraced=240.0)
    assert long.nominal < short.nominal
    capped = shape.flexure_major(STEEL, "LRFD", unbraced=240.0, cb=3.0)
    at_limit = shape.flexure_major(STEEL, "LRFD", unbraced=240.0, cb=1.5)
    assert capped.nominal == at_limit.nominal
    minor = shape.flexure_minor(STEEL, "LRFD", unbraced=240.0)
    assert minor.nominal < short.nominal


def test_principal_moments_cover_either_orientation() -> None:
    shape = angle("L6X4X1/2")
    mw, mz = shape.principal_moments(10.0, 0.0)
    assert math.hypot(mw, mz) == pytest.approx(10.0)
    assert shape.principal_moments(10.0, 4.0) == shape.principal_moments(-10.0, 4.0)


def test_check_member_uses_h2() -> None:
    shape = angle("L6X4X1/2")
    demand = Demand(
        axial=-20.0, moment_major=30.0, moment_minor=5.0, shear_major=1.0, shear_minor=1.0
    )
    check = check_member(
        shape, STEEL, "LRFD", demand, length_x=100.0, length_y=100.0, length_ltb=100.0
    )
    assert check.equations["P-M interaction"] == "H2-1"
    total = (
        check.ratios["Compression"] + check.ratios["Major flexure"] + check.ratios["Minor flexure"]
    )
    assert check.ratios["P-M interaction"] == pytest.approx(total)
