"""TIA-222-H wind, pinned against openXtorre's own Rust functions."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from opensees_studio.core.towers.tia_wind import (
    Exposure,
    Feature,
    TiaWindError,
    WindDirection,
    appurtenance_epa,
    corner_cf,
    direction_factors,
    gust_factor,
    ka_inside,
    ke,
    kz,
    kzt_method1,
    kzt_method2,
    lattice_cf,
    lattice_epa,
    pole_cf,
    round_reduction,
    velocity_pressure,
    wind_directions,
)

GOLDEN = json.loads(
    (Path(__file__).parents[1] / "data" / "tia222_wind_openxtorre.json").read_text("utf-8")
)
REL = 1e-12


def test_kz_and_ke() -> None:
    for exposure, z, base, expected in GOLDEN["kz"]:
        assert kz(z, Exposure(exposure), base) == pytest.approx(expected, rel=REL)
    for zs, expected in GOLDEN["ke"]:
        assert ke(zs) == pytest.approx(expected, rel=REL)


def test_kzt_by_both_methods() -> None:
    for exposure, category, z, crest, expected in GOLDEN["kzt1"]:
        assert kzt_method1(z, Exposure(exposure), category, crest) == pytest.approx(
            expected, rel=REL
        )
    for exposure, feature, h, length, x, z, downwind, expected in GOLDEN["kzt2"]:
        got = kzt_method2(z, Exposure(exposure), Feature(feature), h, length, x, downwind=downwind)
        assert got == pytest.approx(expected, rel=REL)


def test_velocity_pressure() -> None:
    for _e, _z, v, pole, service, ks, kz_, kzt, ke_, expected in GOLDEN["qz"]:
        got = velocity_pressure(kz_, kzt, ke_, v, pole=pole, service=service, ks=ks)
        assert got == pytest.approx(expected, rel=REL)


def test_round_members_and_poles() -> None:
    for e, c, ice, expected in GOLDEN["rr"]:
        assert round_reduction(e, c, ice=ice) == pytest.approx(expected, rel=REL)
    for sides, c, lines, ice, expected in GOLDEN["pole_cf"]:
        assert pole_cf(sides, c, with_lines=lines, ice=ice) == pytest.approx(expected, rel=REL)
    for sides, ratio, expected in GOLDEN["corner_cf"]:
        assert corner_cf(sides, ratio, 1.2, 0.6) == pytest.approx(expected, rel=REL)


def test_gust_factor() -> None:
    assert gust_factor(100.0) == pytest.approx(0.85)
    assert gust_factor(450.0) == pytest.approx(0.85)
    assert gust_factor(600.0) == pytest.approx(0.85 + 0.15 * (600 / 150 - 3))
    assert gust_factor(900.0) == pytest.approx(1.0)
    assert gust_factor(900.0, guyed=True) == 0.85
    assert gust_factor(100.0, pole=True) == 1.10


def test_lattice_coefficients() -> None:
    assert lattice_cf(0.2, 4) == pytest.approx(4 * 0.04 - 5.9 * 0.2 + 4)
    assert lattice_cf(0.2, 3) == pytest.approx(3.4 * 0.04 - 4.7 * 0.2 + 3.4)
    assert direction_factors(4, WindDirection.DIAGONAL, 0.2) == pytest.approx((1.15, 1.15))
    assert direction_factors(4, WindDirection.DIAGONAL, 0.4) == pytest.approx((1.2, 1.2))
    assert direction_factors(3, WindDirection.SIXTY, 0.2) == (0.8, 1.0)
    assert direction_factors(3, WindDirection.NINETY, 0.2) == (0.85, 1.0)
    assert [a for _d, a in wind_directions(3)] == [0.0, 60.0, 90.0]
    cf, epa = lattice_epa(2.0, 1.0, 10.0, 4, WindDirection.NORMAL, rr=0.6)
    assert cf == pytest.approx(lattice_cf(0.3, 4))
    assert epa == pytest.approx(cf * (2.0 + 0.6))
    with pytest.raises(TiaWindError):
        lattice_epa(1.0, 0.0, 0.0, 4, WindDirection.NORMAL)
    with pytest.raises(TiaWindError):
        lattice_cf(0.2, 5)


def test_appurtenances() -> None:
    assert appurtenance_epa(4.0, 2.0, 0.0, count=3) == pytest.approx(12.0)
    assert appurtenance_epa(4.0, 2.0, 90.0) == pytest.approx(2.0)
    assert appurtenance_epa(4.0, 2.0, 45.0, ka=0.8) == pytest.approx(0.8 * 3.0)
    assert ka_inside(0.2) == 0.6 and ka_inside(0.5) == 0.5
