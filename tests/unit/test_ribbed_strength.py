"""One rib of a ribbed slab against sums done by hand (N, mm, MPa)."""

from __future__ import annotations

import math
from dataclasses import replace

import pytest

from opensees_studio.core.design.ribbed_strength import (
    Rib,
    rib_cracked_inertia,
    rib_minimum_steel,
    rib_required_steel,
    rib_shear_strength,
    rib_stiffness_ratio,
    rib_strength,
)

FC, FY, D = 28.0, 420.0, 260.0
#: Topping 600 x 50 on a web 120 x 250.
AREA = 600 * 50 + 120 * 250
CENTROID = (30_000 * 275 + 30_000 * 125) / AREA
INERTIA = (
    600 * 50**3 / 12
    + 30_000 * (275 - CENTROID) ** 2
    + 120 * 250**3 / 12
    + 30_000 * (CENTROID - 125) ** 2
)
RIB = Rib(600.0, 120.0, 120.0, 50.0, 300.0, AREA, CENTROID, INERTIA)


def test_sagging_with_the_block_in_the_topping() -> None:
    steel = 400.0
    a = steel * FY / (0.85 * FC * 600)
    assert a < 50
    expected = 0.9 * steel * FY * (D - a / 2)
    assert rib_strength(steel, RIB, D, FC, FY, sags=True) == pytest.approx(expected)
    assert rib_required_steel(expected, RIB, D, FC, FY) == pytest.approx(steel)


def test_sagging_with_the_block_in_the_rib() -> None:
    steel = 1900.0
    flange = 0.85 * FC * (600 - 120) * 50
    a = (steel * FY - flange) / (0.85 * FC * 120)
    assert a > 50
    mn = flange * (D - 25) + (steel * FY - flange) * (D - a / 2)
    strain = 0.003 * (D * 0.85 / a - 1)
    phi = min(0.9, 0.65 + 0.25 * (strain - FY / 200_000) / 0.003)
    assert rib_strength(steel, RIB, D, FC, FY, sags=True) == pytest.approx(phi * mn)
    assert rib_required_steel(0.9 * mn, RIB, D, FC, FY) == pytest.approx(steel)


def test_hogging_takes_the_bottom_of_a_tapered_rib() -> None:
    tapered = replace(RIB, bottom=100.0, web=130.0)
    a = 200 * FY / (0.85 * FC * 100)
    expected = 0.9 * 200 * FY * (D - a / 2)
    assert rib_strength(200.0, tapered, D, FC, FY, sags=False) == pytest.approx(expected)
    assert rib_required_steel(-expected, tapered, D, FC, FY) == pytest.approx(200.0)
    assert math.isinf(rib_required_steel(-1e9, tapered, D, FC, FY))


def test_minimum_steel() -> None:
    assert rib_minimum_steel(0.0, RIB, D, FC, FY) == 0.0
    least = 1.4 / FY * 120 * D  # 1.4 > 0.25 √28
    assert rib_minimum_steel(500.0, RIB, D, FC, FY) == pytest.approx(least)
    assert rib_minimum_steel(30.0, RIB, D, FC, FY) == pytest.approx(40.0)  # 9.6.1.3
    waffle = replace(RIB, two_way=True)
    assert rib_minimum_steel(30.0, waffle, D, FC, FY) == pytest.approx(0.0018 * AREA)


def test_shear_without_stirrups() -> None:
    size = math.sqrt(2 / (1 + 0.004 * D))
    stress = 0.66 * size * (400 / (120 * D)) ** (1 / 3) * math.sqrt(FC)
    expected = 0.75 * 1.1 * stress * 120 * D
    assert rib_shear_strength(400.0, RIB, D, FC) == pytest.approx(expected)
    beam = replace(RIB, joist=False)
    assert rib_shear_strength(400.0, beam, D, FC) == pytest.approx(expected / 1.1)
    assert rib_shear_strength(0.0, RIB, D, FC) == 0.0


def test_cracked_stiffness() -> None:
    # With little steel the neutral axis is in the topping: a rectangle 600 wide.
    n = 200_000 / (4700 * math.sqrt(FC))
    steel = 400.0
    x = (-n * steel + math.sqrt((n * steel) ** 2 + 2 * 600 * n * steel * D)) / 600
    assert x < 50
    by_hand = 600 * x**3 / 3 + n * steel * (D - x) ** 2
    assert rib_cracked_inertia(steel, RIB, D, FC, sags=True) == pytest.approx(by_hand)
    # With a lot of it, the axis is in the rib and the first moments still balance.
    heavy = 2500.0
    icr = rib_cracked_inertia(heavy, RIB, D, FC, sags=True)
    x = 60.0
    for _ in range(60):
        x -= (60 * x * x + 480 * 50 * (x - 25) - n * heavy * (D - x)) / (
            120 * x + 480 * 50 + n * heavy
        )
    assert x > 50
    top = 480 * 50**3 / 12 + 480 * 50 * (x - 25) ** 2 + 120 * x**3 / 3
    assert icr == pytest.approx(top + n * heavy * (D - x) ** 2)
    assert rib_stiffness_ratio(1.0, steel, RIB, D, FC, 1.0) == 1.0
    assert rib_stiffness_ratio(40e6, steel, RIB, D, FC, 1.0) < 0.6
