"""ACI 350.3-20, rectangular tanks: the equations of Chapters 4 and 9 by hand."""

from __future__ import annotations

import itertools
import math

import pytest

from opensees_studio.core.tanks.aci350_3 import (
    Aci3503Error,
    RectangularTankSeismic,
    cantilever_wall_period,
    convective_coefficient,
    convective_height_ebp,
    convective_height_ibp,
    convective_per_height,
    convective_period,
    convective_ratio,
    earth_per_height,
    earth_pressure_force,
    effective_mass_coefficient,
    impulsive_coefficient,
    impulsive_height_ebp,
    impulsive_height_ibp,
    impulsive_per_height,
    impulsive_ratio,
    interpolated_ri,
    rectangular_tank_forces,
    water_per_height,
)


@pytest.mark.parametrize(
    ("ratio", "wi", "wc"),
    # Read off Fig. 9.2.1 (two decimals).
    [(0.5, 0.94, 0.13), (2.0, 0.54, 0.48), (8.0, 0.14, 0.79)],
)
def test_effective_weights_match_fig_9_2_1(ratio: float, wi: float, wc: float) -> None:
    assert impulsive_ratio(ratio) == pytest.approx(wi, abs=0.01)
    assert convective_ratio(ratio) == pytest.approx(wc, abs=0.01)


def test_heights_match_figs_9_2_2_and_9_2_3() -> None:
    assert impulsive_height_ebp(1.0) == pytest.approx(0.5 - 0.09375)
    assert impulsive_height_ebp(2.0) == 0.375
    assert convective_height_ebp(2.0) == pytest.approx(0.58, abs=0.01)
    assert convective_height_ebp(0.5) == pytest.approx(0.84, abs=0.01)
    assert impulsive_height_ibp(0.5) == 0.45
    assert impulsive_height_ibp(8.0) == pytest.approx(3.33, abs=0.03)
    assert convective_height_ibp(8.0) == pytest.approx(6.8, abs=0.1)


def test_convective_period_matches_fig_9_2_4() -> None:
    # L/HL = 2: 2π/λ = 0.65 in inch-pound units (L in ft); the same tank in metres.
    feet = 0.3048
    length = 20.0 * feet
    assert convective_period(length, length / 2.0) == pytest.approx(
        0.65 * math.sqrt(20.0), rel=0.01
    )


def test_epsilon_and_convective_coefficient() -> None:
    assert effective_mass_coefficient(2.0) == pytest.approx(0.0151 * 4 - 0.1908 * 2 + 1.021)
    assert effective_mass_coefficient(0.1) == 1.0
    assert convective_coefficient(0.4, 1.0, 2.0, 8.0) == pytest.approx(0.3)
    assert convective_coefficient(0.4, 0.1, 2.0, 8.0) == pytest.approx(0.15)
    assert convective_coefficient(0.4, 1.0, 10.0, 8.0) == pytest.approx(1.5 * 0.4 * 8.0 / 100.0)


def test_the_distributions_carry_half_the_force_at_its_height() -> None:
    depth, n = 4.0, 4000
    dy = depth / n
    for h, per in ((1.5, impulsive_per_height), (2.2, convective_per_height)):
        ys = [(k + 0.5) * dy for k in range(n)]
        values = [per(100.0, depth, h, y) for y in ys]
        assert sum(values) * dy == pytest.approx(50.0, rel=1e-6)
        assert sum(v * y for v, y in zip(values, ys, strict=True)) * dy == pytest.approx(
            50.0 * h, rel=1e-4
        )
    # A high convective centre (h ≥ 2/3 HL) loads only the top.
    assert convective_per_height(100.0, depth, 3.0, 0.5) == 0.0
    ys = [(k + 0.5) * dy for k in range(n)]
    total = sum(convective_per_height(100.0, depth, 3.0, y) for y in ys) * dy
    assert total == pytest.approx(50.0, rel=1e-3)


def test_forces_by_hand() -> None:
    tank = RectangularTankSeismic(
        length=12.0,
        width=8.0,
        liquid_depth=4.0,
        wall_height=5.0,
        wall_thickness=0.3,
        sds=1.0,
        sd1=0.6,
        importance=1.25,
        ri=2.25,
        roof_weight=200.0,
    )
    f = rectangular_tank_forces(tank)
    wl = 9.81 * 12 * 8 * 4
    assert f.liquid_weight == pytest.approx(wl)
    assert f.wi == pytest.approx(impulsive_ratio(3.0) * wl)
    k = 1.0 * 1.25 / 2.25
    assert f.pi == pytest.approx(k * f.wi)
    assert f.pr == pytest.approx(k * 200.0)
    eps = effective_mass_coefficient(3.0)
    assert f.pw == pytest.approx(k * eps * 24 * 0.3 * 8 * 5)
    assert f.pw_all == pytest.approx(k * eps * 24 * 0.3 * 5 * 2 * (8 + 12))
    assert f.pc == pytest.approx(convective_coefficient(0.6, 1.0, f.tc, 8.0) * 1.25 * f.wc)
    assert f.base_shear == pytest.approx(math.hypot(f.pi + f.pw_all + f.pr, f.pc))
    assert f.vertical_acceleration == pytest.approx(1.0 * 1.25 * (2 / 3) / 2.25)
    low = rectangular_tank_forces(
        RectangularTankSeismic(
            length=12, width=8, liquid_depth=4, wall_height=5, wall_thickness=0.3,
            sds=0.3, sd1=0.2, ri=3.5,
        )
    )  # fmt: skip
    assert low.vertical_acceleration == pytest.approx(0.2 * 0.3)


def test_bad_numbers_are_refused() -> None:
    with pytest.raises(Aci3503Error):
        rectangular_tank_forces(
            RectangularTankSeismic(
                length=12, width=8, liquid_depth=6, wall_height=5, wall_thickness=0.3,
                sds=1.0, sd1=0.5,
            )
        )  # fmt: skip


def test_the_period_of_a_cantilever_wall_by_hand() -> None:
    # R9.2.4 per metre of wall: a 4.15 m wall 0.25 m thick, 3.5 m of liquid, L 9.3 m.
    lh = 9.3 / 3.5
    mw = 4.15 * 0.25 * 23.56 / 9.81
    mi = impulsive_ratio(lh) * 9.3 / 2.0 * 3.5 * 11.28 / 9.81
    h = (0.5 * 4.15 * mw + impulsive_height_ebp(lh) * 3.5 * mi) / (mw + mi)
    assert h == pytest.approx(1.494, abs=1e-3)
    k = 26_400e3 / 4.0 * (0.25 / h) ** 3
    ti = cantilever_wall_period(9.3, 3.5, 4.15, 0.25, 26_400.0, 23.56, 11.28)
    assert ti == pytest.approx(2.0 * math.pi * math.sqrt((mw + mi) / k))
    assert ti == pytest.approx(0.1156, abs=1e-4)


def test_flexible_walls_lower_ci_past_ts() -> None:
    tall = RectangularTankSeismic(
        length=20.0,
        width=10.0,
        liquid_depth=6.0,
        wall_height=6.5,
        wall_thickness=0.25,
        sds=1.0,
        sd1=0.3,
        ec=20_000.0,
    )
    f = rectangular_tank_forces(tall)
    assert f.ti > 0.3
    assert f.ci == pytest.approx(impulsive_coefficient(1.0, 0.3, f.ti))
    assert f.ci == pytest.approx(0.3 / f.ti)
    rigid = rectangular_tank_forces(
        RectangularTankSeismic(
            length=20.0,
            width=10.0,
            liquid_depth=6.0,
            wall_height=6.5,
            wall_thickness=0.25,
            sds=1.0,
            sd1=0.3,
        )
    )
    assert (rigid.ti, rigid.ci) == (0.0, 1.0)


def test_ri_of_a_partially_buried_tank() -> None:
    assert interpolated_ri(2.25, 3.25, 0.0) == 2.25
    assert interpolated_ri(2.25, 3.25, 0.5) == pytest.approx(2.75)
    assert interpolated_ri(2.25, 3.25, 4.0) == 3.25


def test_the_earth_pressure_of_r8_1() -> None:
    # R8.1b: SDS 1.0, γ 18, H 3, I 1.25, Ri 2.25; R8.1a takes 3/8 of it.
    non_yielding = earth_pressure_force(1.0, 18.0, 3.0, 1.25, 2.25, yielding=False)
    assert non_yielding == pytest.approx(0.4 * 18.0 * 9.0 * 1.25 / 2.25)
    yielding = earth_pressure_force(1.0, 18.0, 3.0, 1.25, 2.25, yielding=True)
    assert yielding == pytest.approx(3 / 8 * non_yielding)
    ys = [3.0 * i / 300 for i in range(301)]
    p = [earth_per_height(10.0, 3.0, y) for y in ys]
    total = sum((a + b) / 2 * 0.01 for a, b in itertools.pairwise(p))
    moment = sum(
        (a * y0 + b * y1) / 2 * 0.01 for a, b, y0, y1 in zip(p, p[1:], ys, ys[1:], strict=False)
    )
    assert total == pytest.approx(10.0, rel=1e-4)
    assert moment / total == pytest.approx(0.6 * 3.0, rel=1e-3)
    w = [water_per_height(10.0, 3.0, y) for y in ys]
    total = sum((a + b) / 2 * 0.01 for a, b in itertools.pairwise(w))
    moment = sum(
        (a * y0 + b * y1) / 2 * 0.01 for a, b, y0, y1 in zip(w, w[1:], ys, ys[1:], strict=False)
    )
    assert total == pytest.approx(10.0, rel=1e-4)
    assert moment / total == pytest.approx(1.0, rel=1e-3)
    assert earth_per_height(10.0, 3.0, 3.5) == 0.0
