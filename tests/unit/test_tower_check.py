"""TIA-222-H chapter 4 check of lattice tower members (core.towers.check, services.tower_check)."""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pytest

from opensees_studio.core.design import tia222
from opensees_studio.core.section_outline import hint_regions
from opensees_studio.core.sections import PolygonShape
from opensees_studio.core.sections.geometry import section_properties
from opensees_studio.core.towers.check import (
    MemberDemand,
    MemberShape,
    PoleForces,
    PoleShape,
    TowerCheckError,
    check_member,
    check_pole,
    equal_angle_rz,
    member_shape,
)
from opensees_studio.core.towers.monopole import pole_properties
from opensees_studio.services.tower_check import _axial_tension, member_demands

E = 29000.0  # ksi, inches
FY = 36.0


def _angle() -> MemberShape:
    return MemberShape("angle", 4.0, 0.375, 2.86, equal_angle_rz(4.0, 0.375))


def test_rz_of_an_equal_angle_by_hand() -> None:
    b, t = 4.0, 0.375
    area = t * (2 * b - t)
    c = (b * t * b / 2 + (b - t) * t * t / 2) / area
    ix = t * b**3 / 3 + (b - t) * t**3 / 3 - area * c**2
    ixy = abs(b * t * (b / 2 - c) * (t / 2 - c) + (b - t) * t * (t / 2 - c) * ((b + t) / 2 - c))
    assert equal_angle_rz(b, t) == pytest.approx(math.sqrt((ix - ixy) / area), rel=1e-12)
    # AISC tabulates 0.776 in with the fillet; sharp corners give a little more.
    assert equal_angle_rz(b, t) == pytest.approx(0.776, rel=0.02)


def test_a_leg_takes_k_1_and_the_angle_curve() -> None:
    shape = _angle()
    length = 100.0 * shape.r_min  # L/r = 100
    check = check_member(1, "leg", "L4X4X3/8", shape, length, FY, E, MemberDemand(35.0, "C1"))
    # w/t = 8.67 < 0.47 sqrt(E/Fy): F'y = Fy; Fe = 28.62 ksi above pi^2/4.44^2 Fy.
    fe = math.pi**2 * E / 100.0**2
    assert check.klr == pytest.approx(100.0)
    assert check.compression_strength == pytest.approx((1 - 0.25 * FY / fe) * FY * 2.86)
    assert check.compression_strength == pytest.approx(70.585, rel=1e-4)
    assert check.compression_ratio == pytest.approx(35.0 / check.compression_strength)
    assert check.limit == 150.0 and check.governing == "C1" and check.ok


def test_half_of_an_x_uses_table_4_4() -> None:
    shape = _angle()
    length = 80.0 * shape.r_min
    demand = MemberDemand(1.0, "C", 0.0, "")
    plain = check_member(2, "diagonal", "L", shape, length, FY, E, demand)
    in_x = check_member(2, "diagonal", "L", shape, length, FY, E, demand, in_x=True)
    assert plain.klr == pytest.approx(60 + 0.5 * 80)
    assert in_x.klr == pytest.approx(30 + 0.75 * 80)
    assert plain.limit == 200.0


def test_tension_only_member() -> None:
    shape = _angle()
    check = check_member(
        3, "diagonal", "L", shape, 250.0 * shape.r_min, FY, E, MemberDemand(0.0, "", 50.0, "T")
    )
    assert check.tension_strength == pytest.approx(0.9 * FY * 2.86)
    assert check.limit == 300.0 and check.governing == "T" and not check.slender


def test_a_slender_leg_fails() -> None:
    shape = _angle()
    check = check_member(4, "leg", "L", shape, 151.0 * shape.r_min, FY, E, MemberDemand(1.0, "C"))
    assert check.slender and not check.ok


def test_unequal_angles_are_refused() -> None:
    from opensees_studio.core.sections import AngleShape, ElasticSection

    section = ElasticSection(
        id=1,
        name="L4X3",
        E=E,
        A=2.0,
        Iz=1.0,
        Iy=1.0,
        G=1.0,
        J=1.0,
        shape=AngleShape(d=4.0, b=3.0, t=0.25),
    )
    with pytest.raises(TowerCheckError, match="equal-leg"):
        member_shape(section)


def test_axial_force_signs() -> None:
    # Internal forces: N compression positive at both ends.
    assert _axial_tension(np.array([[5.0, 0, 0, 0, 0, 0, 4.0, 0, 0, 0, 0, 0]])) == (-5.0, -4.0)
    sets = [
        ("A", {7: np.array([[5.0] + [0.0] * 5 + [4.0] + [0.0] * 5])}),
        ("B", {7: np.array([[-3.0] + [0.0] * 5 + [-2.0] + [0.0] * 5])}),
    ]
    demand = member_demands([7], sets)[7]
    assert (demand.compression, demand.compression_by) == (5.0, "A")
    assert (demand.tension, demand.tension_by) == (3.0, "B")


# ──────────────────────────── poles ────────────────────────────
GOLDEN = Path(__file__).resolve().parents[1] / "data" / "tia222_pole_openxtorre.json"


def test_pole_strengths_match_openxtorre() -> None:
    # Written by openXtorre's own resistencias_poste_h (E = 29000 ksi, inches).
    rows = json.loads(GOLDEN.read_text(encoding="utf-8"))
    assert len(rows) == 100
    for sides, d, t, fy, height, *expected in rows:
        s = tia222.pole_strength(sides, d, t, fy, height, 29000.0)
        got = (s.axial, s.flexure, s.shear, s.torsion, s.flexural_yield)
        assert got == pytest.approx(expected, rel=1e-12), (sides, d, t, fy, height)


def test_pole_interaction_of_4_8_2() -> None:
    s = tia222.PoleStrength(100.0, 200.0, 50.0, 80.0, 1.0)
    assert tia222.pole_interaction(10.0, -40.0, 5.0, 8.0, s) == pytest.approx(
        0.1 + 0.2 + (0.1 + 0.1) ** 2
    )
    # Tension does not add to the axial term.
    assert tia222.pole_interaction(-10.0, 0.0, 0.0, 0.0, s) == 0.0


def test_a_polygon_outline_has_the_area_of_the_pole() -> None:
    shape = PolygonShape(sides=12, d=0.9, t=0.008)
    props = section_properties(hint_regions(shape, 3), plastic=False)
    area, inertia, _j = pole_properties(12, 0.9, 0.008)
    assert pytest.approx(area, rel=1e-12) == props.A
    assert props.Iz == pytest.approx(inertia, rel=1e-3)
    assert shape.circumradius == pytest.approx(0.45 / math.cos(math.pi / 12))


def test_the_governing_end_of_a_pole_member() -> None:
    shape = PoleShape(12, 30.0, 0.25)
    forces = [
        PoleForces(10.0, 500.0, 5.0, 0.0, "A"),
        PoleForces(10.0, 2000.0, 5.0, 0.0, "B"),
    ]
    check = check_pole(1, "P", shape, 65.0, 29000.0, 1200.0, forces)
    assert check is not None and check.forces.load_set == "B"
    strength = tia222.pole_strength(12, 30.0, 0.25, 65.0, 1200.0, 29000.0)
    assert check.ratio == pytest.approx(
        10 / strength.axial + 2000 / strength.flexure + (5 / strength.shear) ** 2
    )
    assert check_pole(1, "P", shape, 65.0, 29000.0, 1200.0, []) is None


def test_asce10_leg_and_brace_strengths() -> None:
    from opensees_studio.core.design import asce10

    shape = _angle()
    wt = (4.0 - 0.375) / 0.375  # 9.67 < (w/t)lim 13.3: Fa from Fy
    leg = check_member(
        5,
        "leg",
        "L",
        shape,
        76.0 * shape.r_min,
        FY,
        E,
        MemberDemand(30.0, "C"),
        standard="ASCE 10-15",
    )
    assert leg.klr == pytest.approx(76.0)
    assert leg.compression_strength == pytest.approx(
        asce10.angle_compression_stress(76.0, wt, FY, E) * 2.86
    )
    assert leg.tension_strength == pytest.approx(FY * 2.86)
    assert leg.limit == 150.0
    demand = MemberDemand(1.0, "C", 0.5, "T")
    brace = check_member(
        6, "diagonal", "L", shape, 100.0 * shape.r_min, FY, E, demand, standard="ASCE 10-15"
    )
    assert brace.klr == pytest.approx(110.0)  # Eq. 3.7-7
    assert brace.tension_strength == pytest.approx(0.9 * FY * 2.86)  # one leg bolted
    assert brace.limit == 200.0
    in_x = check_member(
        6,
        "diagonal",
        "L",
        shape,
        100.0 * shape.r_min,
        FY,
        E,
        demand,
        standard="ASCE 10-15",
        in_x=True,
    )
    assert in_x.klr == pytest.approx(105.0)  # Eq. 3.7-6
    long = 200.0 * shape.r_min
    one = check_member(7, "diagonal", "L", shape, long, FY, E, demand, standard="ASCE 10-15")
    two = check_member(
        7, "diagonal", "L", shape, long, FY, E, demand, standard="ASCE 10-15", multi_bolt=True
    )
    assert one.klr == pytest.approx(200.0) and two.klr == pytest.approx(169.2)
    # Example 2 of Appendix B: Fa 7.2 and 10.0 ksi at L/r = 200.
    assert one.compression_strength / 2.86 == pytest.approx(7.2, abs=0.05)
    assert two.compression_strength / 2.86 == pytest.approx(10.0, abs=0.05)
    tension_only = check_member(
        8,
        "diagonal",
        "L",
        shape,
        350.0 * shape.r_min,
        FY,
        E,
        MemberDemand(0.0, "", 5.0, "T"),
        standard="ASCE 10-15",
    )
    assert tension_only.limit == 500.0 and not tension_only.slender


def test_asce10_slender_angle_leg_uses_fcr_and_refuses_pipes() -> None:
    from opensees_studio.core.design import asce10

    shape = MemberShape("angle", 6.0, 0.3125, 3.65, 1.20)
    check = check_member(
        9,
        "leg",
        "L6X6X5/16",
        shape,
        180.0,
        FY,
        E,
        MemberDemand(10.0, "C"),
        standard="ASCE 10-15",
    )
    wt = (6.0 - 0.3125) / 0.3125
    assert wt > asce10.limiting_wt(FY)
    assert check.compression_strength == pytest.approx(
        asce10.angle_compression_stress(150.0, wt, FY, E) * 3.65
    )
    pipe = MemberShape("tube", 4.5, 0.237, 3.17, 1.51)
    with pytest.raises(TowerCheckError, match="round tubes"):
        check_member(
            10, "leg", "P4", pipe, 100.0, FY, E, MemberDemand(1.0, "C"), standard="ASCE 10-15"
        )
