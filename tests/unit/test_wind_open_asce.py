"""ASCE 7-22 Chapter 29 force coefficients, read from the standard's figures."""

from __future__ import annotations

import pytest

from opensees_studio.core import wind_open_asce as asce
from opensees_studio.core.wind import WindError, asce7_velocity_pressure


def test_kd_of_table_26_6_1() -> None:
    assert asce.asce7_kd("open_sign") == 0.85
    assert asce.asce7_kd("trussed_tower") == 0.85
    assert asce.asce7_kd("chimney_square") == 0.90
    assert asce.asce7_kd("chimney_round") == 1.0
    with pytest.raises(WindError):
        asce.asce7_kd("bridge")


def test_force_is_qz_kd_g_cf_af() -> None:
    qz = asce7_velocity_pressure(10.0, 40.0, "C", kd=1.0)
    force = asce.asce7_other_force(qz, 1.8, 6.0, kd=0.85)
    assert force == pytest.approx(qz * 0.85 * 0.85 * 1.8 * 6.0)
    # the 7-16 form (Kd inside qz) gives the same force
    qz_716 = asce7_velocity_pressure(10.0, 40.0, "C", kd=0.85)
    assert force == pytest.approx(qz_716 * 0.85 * 1.8 * 6.0)


@pytest.mark.parametrize(
    ("aspect", "clearance", "cf"),
    [
        (1.0, 1.0, 1.45),
        (2.0, 0.5, 1.70),
        (45.0, 0.16, 1.95),
        (10.0, 0.9, 1.40),
        (0.05, 0.7, 1.90),
        (100.0, 1.0, 1.30),  # beyond the last column
        (1.0, 0.05, 1.80),  # below the last row
    ],
)
def test_cases_a_and_b_on_the_table(aspect: float, clearance: float, cf: float) -> None:
    s = 2.0
    assert asce.asce7_solid_sign_cf(aspect * s, s, s / clearance) == pytest.approx(cf)


def test_cases_a_and_b_interpolate() -> None:
    # B/s = 3 between 2 (1.70) and 4 (1.70) at s/h 0.5; s/h 0.6 between 0.5 and 0.7 at B/s 1
    assert asce.asce7_solid_sign_cf(3.0, 1.0, 2.0) == pytest.approx(1.70)
    assert asce.asce7_solid_sign_cf(1.0, 1.0, 1.0 / 0.6) == pytest.approx((1.75 + 1.65) / 2)
    assert asce.asce7_solid_sign_eccentricity(10.0) == pytest.approx(2.0)
    with pytest.raises(WindError):
        asce.asce7_solid_sign_cf(4.0, 3.0, 2.0)


def test_case_c_regions_on_the_table() -> None:
    regions = asce.asce7_solid_sign_case_c(10.0, 1.0, 5.0)
    assert [(a, b) for a, b, _ in regions] == [(0, 1), (1, 2), (2, 3), (3, 10)]
    assert [cf for *_, cf in regions] == pytest.approx([3.75, 2.45, 1.85, 0.95])
    wide = asce.asce7_solid_sign_case_c(45.0, 1.0, 5.0)
    assert [cf for *_, cf in wide] == pytest.approx([4.30, 2.55, 1.95, 1.85, 1.85, 1.10, 0.55])
    assert asce.asce7_solid_sign_case_c(1.5, 1.0, 5.0) == []
    two = asce.asce7_solid_sign_case_c(4.0, 2.0, 10.0)
    assert two == [(0.0, 2.0, pytest.approx(2.25)), (2.0, 4.0, pytest.approx(1.50))]


def test_case_c_reductions() -> None:
    base = asce.asce7_solid_sign_case_c(6.0, 1.0, 5.0)
    corner = asce.asce7_solid_sign_case_c(6.0, 1.0, 5.0, return_corner=1.0)
    assert corner[0][2] == pytest.approx(0.75 * base[0][2])
    assert corner[1][2] == pytest.approx(base[1][2])
    high = asce.asce7_solid_sign_case_c(6.0, 1.0, 1.0)
    assert high[0][2] == pytest.approx(0.8 * 3.30)
    assert asce.asce7_return_corner_factor(2.5) == 0.60
    assert asce.asce7_return_corner_factor(0.65) == pytest.approx(0.825)


def test_case_c_interpolates_between_columns() -> None:
    regions = asce.asce7_solid_sign_case_c(2.5, 1.0, 5.0)
    assert [(a, b) for a, b, _ in regions] == [(0, 1), (1, 2), (2, 2.5)]
    assert [cf for *_, cf in regions] == pytest.approx([2.425, 1.60, 1.325])


def test_openings_factor() -> None:
    assert asce.asce7_solid_openings_factor(0.8) == pytest.approx(1 - 0.2**1.5)
    with pytest.raises(WindError):
        asce.asce7_solid_openings_factor(0.6)


def test_chimneys() -> None:
    assert asce.asce7_chimney_cf("square_normal", 7.0) == 1.4
    assert asce.asce7_chimney_cf("square_diagonal", 25.0) == 1.5
    assert asce.asce7_chimney_cf("octagonal", 4.0) == pytest.approx(1.1)
    assert asce.asce7_chimney_cf("round_very_rough", 30.0) == 1.2
    assert asce.asce7_round_section(1.0, 20.0) == "round_subcritical"
    assert asce.asce7_round_section(2.0, 20.0, "rough") == "round_rough"
    with pytest.raises(WindError):
        asce.asce7_chimney_cf("triangular", 4.0)


def test_open_signs() -> None:
    assert asce.asce7_open_sign_cf(0.05) == 2.0
    assert asce.asce7_open_sign_cf(0.2) == 1.8
    assert asce.asce7_open_sign_cf(0.5) == 1.6
    assert asce.asce7_open_sign_cf(0.2, round_members=True, flow=2.0) == 1.3
    assert asce.asce7_open_sign_cf(0.5, round_members=True, flow=6.0) == 1.1
    with pytest.raises(WindError):
        asce.asce7_open_sign_cf(0.75)


def test_trussed_towers() -> None:
    assert asce.asce7_tower_cf(0.2, faces=4) == pytest.approx(4 * 0.04 - 5.9 * 0.2 + 4.0)
    assert asce.asce7_tower_cf(0.2, faces=3) == pytest.approx(3.4 * 0.04 - 4.7 * 0.2 + 3.4)
    flat = asce.asce7_tower_cf(0.2, faces=4)
    assert asce.asce7_tower_cf(0.2, faces=4, round_members=True) == pytest.approx(
        flat * (0.51 * 0.04 + 0.57)
    )
    assert asce.asce7_tower_cf(0.2, faces=4, diagonal=True) == pytest.approx(flat * 1.15)
    assert asce.asce7_tower_cf(0.5, faces=4, diagonal=True) == pytest.approx(
        asce.asce7_tower_cf(0.5, faces=4) * 1.2
    )
    with pytest.raises(WindError):
        asce.asce7_tower_cf(0.2, faces=3, diagonal=True)
    assert asce.solidity([0.5, 0.3], 4.0) == pytest.approx(0.2)
