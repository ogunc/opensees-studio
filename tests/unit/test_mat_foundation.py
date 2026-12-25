"""The shear of a mat (core.design.mat_foundation) and its layout, without a solver."""

from __future__ import annotations

import json
import math

import numpy as np
import pytest

from opensees_studio.core.design import two_way_shear
from opensees_studio.core.design.mat_foundation import (
    CONCRETE_WEIGHT,
    mat_punching,
    mat_section,
    one_way_strength,
)
from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.services.mat_strips import inside_lengths

FAR = (1e5, 1e5, 1e5, 1e5)


def test_a_column_inside_has_the_closed_section_of_a_slab() -> None:
    section = mat_section(400.0, 600.0, 500.0, FAR)
    slab = two_way_shear.critical_section(400.0, 600.0, 500.0, "interior")
    other = two_way_shear.critical_section(600.0, 400.0, 500.0, "interior")
    assert section.b0 == pytest.approx(slab.b0)
    assert section.centroid == pytest.approx((0.0, 0.0))
    assert section.polar() == pytest.approx((slab.jc, other.jc))
    assert section.arms() == pytest.approx((slab.c_ab, other.c_ab))
    assert section.alpha_s == 40.0


@pytest.mark.parametrize("side", range(4))
def test_a_column_flush_with_an_edge_has_the_slabs_edge_section(side: int) -> None:
    edges = [1e5] * 4
    edges[side] = 200.0
    section = mat_section(400.0, 400.0, 500.0, tuple(edges))  # type: ignore[arg-type]
    slab = two_way_shear.critical_section(400.0, 400.0, 500.0, "edge")
    along = side // 2
    assert section.b0 == pytest.approx(slab.b0)
    assert section.polar()[along] == pytest.approx(slab.jc)
    assert section.alpha_s == 30.0


def test_a_corner_column_has_two_sides_and_a_far_edge_does_not_open_it() -> None:
    section = mat_section(400.0, 400.0, 500.0, (200.0, 1e5, 1e5, 200.0))
    assert section.sides == (False, True, True, False)
    assert section.b0 == pytest.approx(2 * (400.0 + 250.0))
    assert section.alpha_s == 20.0
    # The open section is the shorter one only while the overhang is short: 2 e < b.
    assert sum(mat_section(400.0, 400.0, 500.0, (890.0, 1e5, 1e5, 1e5)).sides) == 3
    assert sum(mat_section(400.0, 400.0, 500.0, (910.0, 1e5, 1e5, 1e5)).sides) == 4


def test_the_soil_inside_the_section_helps_less_the_weight_of_the_concrete() -> None:
    options = {
        "moment_x": 0.0, "moment_y": 0.0, "cx": 500.0, "cy": 500.0, "h": 800.0, "d": 700.0,
        "edges": FAR, "fc": 28.0,
    }  # fmt: skip
    check = mat_punching(load=2.0e6, pressure=0.1, **options)  # type: ignore[arg-type]
    inside = (0.1 - 1.2 * CONCRETE_WEIGHT * 800.0) * 1200.0**2
    assert check.vu == pytest.approx(2.0e6 - inside)
    assert check.stress == pytest.approx(check.vu / (4 * 1200.0 * 700.0))
    size = math.sqrt(2.0 / (1.0 + 0.004 * 700.0))
    assert check.phi_vc == pytest.approx(0.75 * 0.33 * size * math.sqrt(28.0))
    free = mat_punching(load=2.0e6, pressure=0.1, keep_size_effect=False, **options)  # type: ignore[arg-type]
    assert free.phi_vc == pytest.approx(check.phi_vc / size)


def test_the_moment_is_about_the_centroid_of_an_open_section() -> None:
    options = {
        "moment_y": 0.0, "pressure": 0.0, "cx": 400.0, "cy": 400.0, "h": 600.0, "d": 500.0,
        "edges": (200.0, 1e5, 1e5, 1e5), "fc": 28.0,
    }  # fmt: skip
    section = mat_section(400.0, 400.0, 500.0, (200.0, 1e5, 1e5, 1e5))
    gx = section.centroid[0]
    assert gx > 0.0
    weight = 1.2 * CONCRETE_WEIGHT * 600.0 * section.b1 * section.b2
    middle = (section.x0 + section.x1) / 2.0
    check = mat_punching(load=1.0e6, moment_x=0.0, **options)  # type: ignore[arg-type]
    assert check.mx == pytest.approx(-gx * 1.0e6 + (middle - gx) * weight)
    # The moment that brings the load over the centroid leaves plain shear.
    even = mat_punching(load=1.0e6, moment_x=-check.mx, **options)  # type: ignore[arg-type]
    assert even.mx == pytest.approx(0.0, abs=1.0)
    assert even.stress == pytest.approx(even.vu / (section.b0 * 500.0))


def test_one_way_strength_follows_the_steel_and_its_cap() -> None:
    d, width = 700.0, 3000.0
    steel = 0.004 * width * d
    size = math.sqrt(2.0 / (1.0 + 0.004 * d))
    expected = 0.75 * 0.66 * size * 0.004 ** (1 / 3) * math.sqrt(28.0) * width * d
    assert one_way_strength(width, d, steel, 28.0) == pytest.approx(expected)
    heavy = one_way_strength(width, 250.0, 0.35 * width * 250.0, 28.0)
    assert heavy == pytest.approx(0.75 * 0.42 * math.sqrt(28.0) * width * 250.0)


def test_the_length_of_a_cut_inside_each_shell() -> None:
    square = np.array([[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]])
    plans = np.array(
        [square, square + np.array([1.0, 0.0]), square[::-1], square + np.array([5.0, 5.0])]
    )
    lengths = inside_lengths(np.array([-1.0, 0.5]), np.array([3.0, 0.5]), plans)
    assert lengths == pytest.approx([1.0, 1.0, 1.0, 0.0])
    slanted = inside_lengths(np.array([0.0, 0.0]), np.array([2.0, 2.0]), plans[:1])
    assert slanted == pytest.approx([math.sqrt(2.0)])


def test_settings_without_mats_save_as_before() -> None:
    assert "mats" not in json.loads(DesignSettings().model_dump_json())
