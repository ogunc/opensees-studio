"""AISC 360-22 H3 torsion of HSS, and the edition switch of the member check."""

from __future__ import annotations

import math
from dataclasses import replace

import pytest

from opensees_studio.core.design import aisc360_torsion as h3
from opensees_studio.core.design.aisc360 import Demand, Steel, check_member
from opensees_studio.core.design.aisc360_shapes import RectHSS, RoundHSS

E, FY = 29000.0, 50.0  # ksi
STEEL = Steel(Fy=FY, Fu=62.0, E=E, G=11200.0)


def _square(b: float, t: float) -> RectHSS:
    area = 4 * (b - t) * t
    inertia = (b**4 - (b - 2 * t) ** 4) / 12
    z = (b**3 - (b - 2 * t) ** 3) / 4
    s = inertia / (b / 2)
    r = math.sqrt(inertia / area)
    return RectHSS("HSS", area, b, b, t, inertia, inertia, z, z, s, s, r, r, 2 * inertia)


def test_the_torsional_constant_is_the_user_note() -> None:
    hss = _square(8.0, 0.465)
    expected = 2 * (8 - 0.465) ** 2 * 0.465 - 4.5 * (4 - math.pi) * 0.465**3
    assert h3.torsional_constant(hss) == pytest.approx(expected)
    pipe = RoundHSS("P", 1.0, 6.0, 0.2, 1.0, 1.0, 1.0, 1.0, 1.0)
    assert h3.torsional_constant(pipe) == pytest.approx(math.pi * 5.8**2 * 0.2 / 2)


@pytest.mark.parametrize(
    ("t", "equation"),
    [(0.465, "H3-3"), (0.125, "H3-4"), (0.08, "H3-5")],
)
def test_rectangular_hss_critical_stress_by_wall_slenderness(t: float, equation: str) -> None:
    hss = _square(8.0, t)
    fcr, eq = h3.critical_stress(hss, FY, E, 120.0)
    ratio = (8.0 - 3 * t) / t
    root = math.sqrt(E / FY)
    expected = {
        "H3-3": 0.6 * FY,
        "H3-4": 0.6 * FY * 2.45 * root / ratio,
        "H3-5": 0.458 * math.pi**2 * E / ratio**2,
    }[equation]
    assert eq == equation and fcr == pytest.approx(expected)


def test_a_stocky_pipe_yields_in_torsion() -> None:
    pipe = RoundHSS("P", 1.0, 6.0, 0.4, 1.0, 1.0, 1.0, 1.0, 1.0)
    fcr, eq = h3.critical_stress(pipe, FY, E, 120.0)
    assert fcr == pytest.approx(0.6 * FY) and "0.6 Fy" in eq


def test_h3_6_squares_the_shear_and_torsion_terms() -> None:
    ratio, eq = h3.combined_ratio(0.2, 0.3, 0.1, 0.1, -0.15, 0.25)
    assert eq == "H3-6" and ratio == pytest.approx(0.6 + (0.15 + 0.25) ** 2)


def _check(edition: str, torsion: float):  # type: ignore[no-untyped-def]
    demand = Demand(-50.0, 300.0, 100.0, 10.0, 5.0, torsion=torsion)
    return check_member(
        _square(8.0, 0.465),
        replace(STEEL, edition=edition),
        "LRFD",
        demand,
        length_x=120.0,
        length_y=120.0,
        length_ltb=120.0,
    )


def test_360_16_ignores_torsion() -> None:
    check = _check("AISC 360-16", 400.0)
    assert "Torsion" not in check.ratios


def test_360_22_adds_torsion_and_h3_6_above_twenty_percent() -> None:
    hss = _square(8.0, 0.465)
    tc = 0.9 * 0.6 * FY * h3.torsional_constant(hss)
    low = _check("AISC 360-22", 0.1 * tc)
    assert low.ratios["Torsion"] == pytest.approx(0.1)
    assert "P-M-V-T interaction" not in low.ratios
    high = _check("AISC 360-22", 0.5 * tc)
    assert high.ratios["Torsion"] == pytest.approx(0.5)
    r = high.ratios
    expected = (
        r["Compression"]
        + r["Major flexure"]
        + r["Minor flexure"]
        + (max(r["Major shear"], r["Minor shear"]) + 0.5) ** 2
    )
    assert r["P-M-V-T interaction"] == pytest.approx(expected)
    assert any(c.name == "Torsion" for c in high.checks)


def test_the_default_editions_leave_the_saved_settings_unchanged() -> None:
    from opensees_studio.core.design.settings import ConcreteDesign, DesignSettings

    assert "code" not in ConcreteDesign().model_dump()
    assert ConcreteDesign(code="ACI 318-25").model_dump()["code"] == "ACI 318-25"
    assert DesignSettings().code == "AISC 360-22"
