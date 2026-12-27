"""Wind on signs, walls, lattices, chimneys and small towers: RNC-07 Art. 54, Casos II to V.

Every number is the regulation's, read from its pages RNC-07-48 to 50.
"""

from __future__ import annotations

import pytest

from opensees_studio.core.wind import KGF, WindError
from opensees_studio.core.wind_open import (
    rnc07_chimney_cp,
    rnc07_force,
    rnc07_is_wall,
    rnc07_lattice_cp,
    rnc07_oblique_eccentricity,
    rnc07_oblique_zones,
    rnc07_openings_factor,
    rnc07_parallel_zones,
    rnc07_shielding_factor,
    rnc07_sign_normal_cp,
    rnc07_small_tower_cp,
    rnc07_wall_normal_cp,
)


def test_tabla_10_a_low_sign_grows_with_its_length() -> None:
    # he/H < 0.2: 1.2 + 0.02 (d/he - 5).
    assert rnc07_sign_normal_cp(5.0, 1.0, 10.0) == pytest.approx(1.2)
    assert rnc07_sign_normal_cp(15.0, 1.0, 10.0) == pytest.approx(1.4)
    assert rnc07_sign_normal_cp(20.0, 1.0, 10.0) == pytest.approx(1.5)


def test_tabla_10_a_taller_sign_is_1_5() -> None:
    assert rnc07_sign_normal_cp(6.0, 3.0, 6.0) == 1.5  # he/H = 0.5


def test_tabla_10_beyond_its_range_is_2() -> None:
    assert rnc07_sign_normal_cp(25.0, 1.0, 10.0) == 2.0  # d/he > 20
    assert rnc07_sign_normal_cp(2.0, 3.0, 6.0) == 2.0  # d/he < 1, he/H >= 0.2
    # d/he < 1 with he/H < 0.2: the expression with the inverse ratio.
    assert rnc07_sign_normal_cp(0.5, 1.0, 10.0) == pytest.approx(1.2 + 0.02 * (2.0 - 5.0))


def test_a_sign_reaching_the_ground_is_a_wall() -> None:
    assert rnc07_is_wall(4.0, 5.0)
    assert not rnc07_is_wall(3.5, 5.0)
    assert rnc07_sign_normal_cp(10.0, 4.0, 5.0) == rnc07_wall_normal_cp(10.0, 5.0) == 1.2
    with pytest.raises(WindError, match="taller"):
        rnc07_is_wall(6.0, 5.0)


def test_tabla_10_walls() -> None:
    assert rnc07_wall_normal_cp(10.0, 2.0) == 1.2
    assert rnc07_wall_normal_cp(1.0, 2.0) == 2.0  # d/H < 1
    assert rnc07_wall_normal_cp(50.0, 2.0) == 2.0  # d/H > 20


def test_tablas_11_and_12_by_zones_from_the_windward_edge() -> None:
    oblique = rnc07_oblique_zones("sign", 1.0)
    assert [oblique.at(x) for x in (0.5, 3.0, 10.0)] == [3.0, 1.5, 0.75]
    wall = rnc07_oblique_zones("wall", 2.0)
    assert [wall.at(x) for x in (1.0, 5.0, 9.0)] == [2.4, 1.2, 0.6]
    parallel = rnc07_parallel_zones("sign", 1.0)
    assert [parallel.at(x) for x in (1.0, 3.0, 5.0)] == [1.2, 0.6, 0.3]
    assert [rnc07_parallel_zones("wall", 1.0).at(x) for x in (1, 3, 5)] == [1.0, 0.5, 0.25]


def test_the_45_degree_resultant_is_off_centre_at_least_d_over_10() -> None:
    # A sign 1 high and 2 long is all in the first zone: uniform, so d/10.
    assert rnc07_oblique_eccentricity("sign", 2.0, 1.0) == pytest.approx(0.2)
    # 10 long: zones 0-2 (3), 2-4 (1.5), 4-10 (0.75); resultant 31/9 from the edge.
    force = 3.0 * 2 + 1.5 * 2 + 0.75 * 6
    moment = 3.0 * 2 * 1 + 1.5 * 2 * 3 + 0.75 * 6 * 7
    assert moment / force == pytest.approx(31.0 / 9.0)
    assert rnc07_oblique_eccentricity("sign", 10.0, 1.0) == pytest.approx(5.0 - 31.0 / 9.0)


def test_openings_lattices_and_shielding() -> None:
    assert rnc07_openings_factor(1.0) == 1.0
    assert rnc07_openings_factor(0.5) == pytest.approx(0.75)
    assert rnc07_lattice_cp() == 2.0
    assert rnc07_lattice_cp(round_members=True) == 1.3
    assert rnc07_shielding_factor(0.3, 2.0) == pytest.approx(1.0 - 1.7 * (0.3 - 0.02))
    assert rnc07_shielding_factor(0.05, 10.0) == 1.0  # bounded: never more than open
    assert rnc07_shielding_factor(1.0, 0.0) == 0.0  # bounded: never pulled forwards


def test_tabla_13_interpolates_in_the_slenderness() -> None:
    assert rnc07_chimney_cp("square", 1.0) == 1.3
    assert rnc07_chimney_cp("square", 25.0) == 2.0
    assert rnc07_chimney_cp("square", 16.0) == pytest.approx(1.7)
    assert rnc07_chimney_cp("octagonal", 4.0) == pytest.approx(1.1)
    assert rnc07_chimney_cp("circular_rough", 7.0) == 0.8
    assert rnc07_chimney_cp("circular_smooth", 40.0) == 0.7  # end value beyond 25


def test_ec_31_small_towers() -> None:
    assert rnc07_small_tower_cp(0.2, width=0.6) == pytest.approx(2.9)
    assert rnc07_small_tower_cp(0.5, width=0.6) == 1.8  # 1.25, raised to 1.8
    assert rnc07_small_tower_cp(0.2, tubes=True, width=0.6) == pytest.approx(0.7 * 2.9)
    with pytest.raises(WindError, match="1 m"):
        rnc07_small_tower_cp(0.2, width=1.2)


def test_the_force_is_ec_30_times_the_area() -> None:
    # pz = 0.0479 Cp VD² kg/m².
    assert rnc07_force(1.5, 40.0, 10.0) == pytest.approx(0.0479 * 1.5 * 1600.0 * KGF * 10.0)


@pytest.mark.parametrize(
    "call",
    [
        lambda: rnc07_sign_normal_cp(0.0, 1.0, 5.0),
        lambda: rnc07_openings_factor(0.0),
        lambda: rnc07_openings_factor(1.2),
        lambda: rnc07_chimney_cp("oval", 3.0),
        lambda: rnc07_oblique_zones("roof", 1.0),
        lambda: rnc07_shielding_factor(0.3, -1.0),
        lambda: rnc07_force(1.0, 30.0, -1.0),
    ],
)
def test_numbers_that_are_not_a_wind_load_are_refused(call) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(WindError):
        call()
