"""AISC 342-22 Tables C2.2 and C3.6, against the formulas of the text."""

from __future__ import annotations

import math

import pytest

from opensees_studio.core.design import aisc342
from opensees_studio.core.design.aisc360 import IShape

W24X84 = IShape(
    name="W24X84",
    A=24.7,
    d=24.1,
    bf=9.02,
    tw=0.47,
    tf=0.77,
    Ix=2370.0,
    Iy=94.4,
    Zx=224.0,
    Zy=32.6,
    Sx=196.0,
    Sy=20.9,
    rx=9.79,
    ry=1.95,
    J=3.7,
    Cw=12800.0,
)


def test_beam_line_1_and_line_2() -> None:
    ty = 0.01
    compact = aisc342.beam_limits(ty, [(5.0, 7.0, 9.0)])
    assert (compact.a, compact.b, compact.c) == pytest.approx((0.09, 0.11, 0.6))
    assert (compact.io, compact.ls, compact.cp) == pytest.approx((0.0225, 0.09, 0.11))
    assert compact.table == "C2.2 line 1"
    slender = aisc342.beam_limits(ty, [(10.0, 7.0, 9.0)])
    assert (slender.a, slender.b, slender.c) == pytest.approx((0.04, 0.06, 0.2))
    assert (slender.io, slender.ls, slender.cp) == pytest.approx((0.01, 0.03, 0.04))


def test_beam_interpolates_and_the_worst_element_governs() -> None:
    ty = 0.01
    half = aisc342.beam_limits(ty, [(8.0, 7.0, 9.0), (1.0, 2.0, 3.0)])
    assert half.a == pytest.approx(0.065)
    assert half.cp == pytest.approx(0.075)  # (11 + 4) / 2 θy
    assert half.ls == pytest.approx(0.06)  # (9 + 3) / 2 θy
    assert half.io == pytest.approx(0.01625)
    assert half.table.startswith("C2.2 line 3")


def test_column_line_1_is_the_formula_of_table_c3_6() -> None:
    p, h_tw, l_ry = 0.2, 30.0, 60.0
    limits = aisc342.column_limits(
        theta_y=0.005, h_tw=h_tw, bf_2tf=5.0, l_ry=l_ry, pg_ratio=p, elements=[(5.0, 7.0, 9.0)]
    )
    a = 5.5 * h_tw**-0.95 * l_ry**-0.5 * (1 - p) ** 2.4
    b = 20.0 * h_tw**-0.9 * l_ry**-0.5 * (1 - p) ** 3.4
    assert limits.a == pytest.approx(min(a, 0.07))
    assert limits.b == pytest.approx(min(b, 0.07))
    assert limits.c == pytest.approx(0.4 - 0.4 * p)
    assert (limits.io, limits.ls, limits.cp) == pytest.approx((0.5 * limits.a, 0.75 * b, b))


def test_column_line_2_and_the_elastic_limit() -> None:
    p, h_tw, l_ry, bf = 0.3, 50.0, 80.0, 9.0
    limits = aisc342.column_limits(
        theta_y=0.005, h_tw=h_tw, bf_2tf=bf, l_ry=l_ry, pg_ratio=p, elements=[(10.0, 7.0, 9.0)]
    )
    a = 1.2 * (1 - p) ** 1.2 / (1.4 * l_ry + 0.1 * h_tw + 0.9 * bf) - 0.0023
    b = 2.5 * (1 - p) ** 1.8 / (0.1 * l_ry + 0.2 * h_tw + 2.7 * bf) - 0.0097
    assert limits.a == pytest.approx(max(a, 0.0))
    assert limits.b == pytest.approx(max(b, 0.0))
    assert limits.c == pytest.approx(0.5 - 0.5 * p)
    heavy = aisc342.column_limits(
        theta_y=0.005, h_tw=h_tw, bf_2tf=bf, l_ry=l_ry, pg_ratio=0.65, elements=[]
    )
    assert heavy.elastic
    assert heavy.state(0.0) == "IO"
    assert heavy.state(0.001) == ">CP"


def test_column_in_tension() -> None:
    ty = 0.004
    low = aisc342.column_limits(
        theta_y=ty, h_tw=30.0, bf_2tf=5.0, l_ry=60.0, pg_ratio=-0.1, elements=[]
    )
    assert (low.io, low.ls, low.cp) == pytest.approx((ty, 9 * ty, 11 * ty))
    high = aisc342.column_limits(
        theta_y=ty, h_tw=30.0, bf_2tf=5.0, l_ry=60.0, pg_ratio=-0.3, elements=[]
    )
    factor = 1 - 5 * 0.3 / 3
    assert (high.io, high.ls, high.cp) == pytest.approx(
        (0.25 * ty, 13.5 * factor * ty, 16.5 * factor * ty)
    )


def test_expected_column_moment_eq_c3_5_and_c3_6() -> None:
    assert aisc342.expected_column_moment(100.0, 0.1) == pytest.approx(95.0)
    assert aisc342.expected_column_moment(100.0, 0.4) == pytest.approx(9 / 8 * 60.0)


def test_states_and_plastic_rotation() -> None:
    limits = aisc342.beam_limits(0.01, [(5.0, 7.0, 9.0)])
    assert limits.state(0.02) == "IO"
    assert limits.state(0.05) == "LS"
    assert limits.state(0.10) == "CP"
    assert limits.state(0.12) == ">CP"
    # An end that turned 0.03 rad under MCE: θy of it is elastic.
    assert aisc342.plastic_rotation(0.03, 500.0, 500.0, 0.01) == pytest.approx(0.02)
    assert aisc342.plastic_rotation(0.004, 200.0, 500.0, 0.01) == 0.0


def test_section_elements_of_a_w_shape() -> None:
    e, fye = 29000.0, 55.0
    elements = aisc342.section_elements(W24X84, role="beam", e=e, fye=fye, pg_ratio=0.0)
    flange, web = elements
    assert flange[0] == pytest.approx(W24X84.flange_ratio)
    assert flange[1] == pytest.approx(0.30 * math.sqrt(e / fye))
    assert flange[2] == pytest.approx(0.38 * math.sqrt(e / fye))
    assert web[1] == pytest.approx(2.5 * math.sqrt(e / fye))
