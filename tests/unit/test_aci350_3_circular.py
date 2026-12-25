"""ACI 350.3-20 9.3: the earthquake of a circular tank."""

from __future__ import annotations

import math

import pytest

from opensees_studio.core.tanks.aci350_3 import Aci3503Error, impulsive_ratio
from opensees_studio.core.tanks.aci350_3_circular import (
    CircularTankSeismic,
    circular_convective_height_ebp,
    circular_convective_height_ibp,
    circular_convective_period,
    circular_convective_ratio,
    circular_impulsive_period,
    circular_tank_forces,
    impulsive_coefficient,
    wall_coefficient,
)


@pytest.mark.parametrize(
    ("d_over_h", "wi", "wc"),
    [(0.5, 0.94, 0.115), (1.0, 0.81, 0.23), (2.0, 0.54, 0.44), (8.0, 0.145, 0.79)],
)
def test_the_mass_ratios_follow_fig_9_3_1(d_over_h: float, wi: float, wc: float) -> None:
    assert impulsive_ratio(d_over_h) == pytest.approx(wi, abs=0.01)
    assert circular_convective_ratio(d_over_h) == pytest.approx(wc, abs=0.01)


def test_the_heights_follow_figs_9_3_2_and_9_3_3() -> None:
    assert circular_convective_height_ebp(0.5) == pytest.approx(0.86, abs=0.01)
    assert circular_convective_height_ebp(1.0) == pytest.approx(0.74, abs=0.01)
    assert circular_convective_height_ebp(8.0) == pytest.approx(0.51, abs=0.01)
    assert circular_convective_height_ibp(8.0) == pytest.approx(5.1, abs=0.05)


def test_the_wall_coefficient_follows_fig_9_3_4a() -> None:
    # Fig. 9.3.4a (the printed 1.034 of the text is read as 0.1034).
    for d_over_h, cw in ((1.0, 0.164), (1.5, 0.1675), (3.0, 0.147), (8.0, 0.117)):
        assert wall_coefficient(d_over_h) == pytest.approx(cw, abs=0.002)
    with pytest.raises(Aci3503Error):
        wall_coefficient(0.6)


def test_the_periods() -> None:
    # Fig. 9.3.4b: 2 pi / lambda is 0.58 (US) at D/HL = 1, times 1.811 in SI.
    d = 10.0
    assert circular_convective_period(d, d) / math.sqrt(d) == pytest.approx(0.578 * 1.811, rel=0.01)
    # Eq. (9.3.4a, b) by hand: Cl = Cw sqrt(tw[mm] / 10 r[m]).
    cl = wall_coefficient(12.0 / 3.5) * math.sqrt(300.0 / (10.0 * 6.0))
    omega = cl / 3.5 * math.sqrt(1e3 * 25000.0 * 9.81 / 24.0)
    assert circular_impulsive_period(12.0, 3.5, 0.3, 25000.0, 24.0) == pytest.approx(
        2.0 * math.pi / omega
    )
    assert impulsive_coefficient(1.0, 0.6, 0.3) == 1.0
    assert impulsive_coefficient(1.0, 0.6, 1.2) == pytest.approx(0.5)


def test_the_forces_by_hand() -> None:
    tank = CircularTankSeismic(
        diameter=12.0,
        liquid_depth=3.5,
        wall_height=4.0,
        wall_thickness=0.3,
        sds=0.9,
        sd1=0.5,
        importance=1.25,
        ri=2.25,
        ec=25000.0,
    )
    f = circular_tank_forces(tank)
    wl = 9.81 * math.pi * 36.0 * 3.5
    assert f.liquid_weight == pytest.approx(wl)
    assert f.ci == 0.9 and f.ti > 0.0  # a stiff concrete wall: on the plateau
    assert f.pi == pytest.approx(0.9 * 1.25 / 2.25 * impulsive_ratio(12.0 / 3.5) * wl)
    tc = circular_convective_period(12.0, 3.5)
    assert f.cc == pytest.approx(min(1.5 * 0.5 / tc, 1.5 * 0.9))
    assert f.pc == pytest.approx(f.cc * 1.25 * circular_convective_ratio(12.0 / 3.5) * wl)
    wall = 24.0 * math.pi * 12.3 * 0.3 * 4.0
    assert f.pw == pytest.approx(0.9 * 1.25 / 2.25 * f.epsilon * wall)
    assert f.vertical_acceleration == pytest.approx(max(0.9 * 1.25 * 2 / 3 / 2.25, 0.18))
    assert f.base_shear == pytest.approx(math.hypot(f.pi + f.pw, f.pc))
