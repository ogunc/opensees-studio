"""The array ratios of a member check are the scalar check's, to the last bit."""

from __future__ import annotations

import numpy as np
import pytest

from opensees_studio.core.aisc import get_shape
from opensees_studio.core.design import aisi_s100
from opensees_studio.core.design.aisc360 import Demand, IShape, Steel, StrengthMemo, check_member
from opensees_studio.core.design.station_ratios import aisc_ratios, aisi_ratios
from opensees_studio.core.sections.cold_formed import ColdFormedShape
from opensees_studio.services.steel_stations import (
    MemberSetup,
    screen,
    station_check,
    station_demand,
)

A992 = Steel(Fy=50.0, E=29000.0, G=11200.0, Fu=65.0)
COLD = Steel(Fy=55.0, E=29500.0, G=11346.0, Fu=70.0)
FT = 12.0


def _w14() -> IShape:
    s = get_shape("W14X99")
    return IShape(
        "W14X99", s.area, s.d, s.bf, s.tw, s.tf, s.ix, s.iy, s.zx, s.zy, s.sx, s.sy, s.rx,
        s.ry, s.j, s.cw,
    )  # type: ignore[arg-type]  # fmt: skip


def _demands(scale: float, count: int = 200) -> tuple[np.ndarray, ...]:
    rng = np.random.default_rng(7)
    axial = rng.uniform(-400.0, 200.0, count) * scale
    axial[:3] = (0.0, -0.0, 1e-12)
    return (
        axial,
        rng.uniform(-3000.0, 3000.0, count) * scale,
        rng.uniform(-900.0, 900.0, count) * scale,
        rng.uniform(-30.0, 30.0, count) * scale,
        rng.uniform(-8.0, 8.0, count) * scale,
        rng.choice([1.0, 1.14, 1.67], count),
    )


def _bitwise(arrays: dict[str, np.ndarray], i: int, ratios: dict[str, float]) -> None:
    for name, value in ratios.items():
        assert arrays[name][i] == value, name
    for name, column in arrays.items():
        if name not in ratios:
            assert np.isnan(column[i]), name


@pytest.mark.parametrize(("method", "p_delta"), [("LRFD", False), ("ASD", True)])
def test_the_aisc_arrays_are_the_scalar_check(method: str, p_delta: bool) -> None:
    shape = _w14()
    lengths = {"length_x": 14 * FT, "length_y": 14 * FT, "length_ltb": 7 * FT}
    arrays = _demands(1.0)
    memo: StrengthMemo = {}
    found = aisc_ratios(shape, A992, method, *arrays, p_delta=p_delta, memo=memo, **lengths)
    assert found is not None
    for i in range(len(arrays[0])):
        demand = Demand(*(float(a[i]) for a in arrays))
        check = check_member(
            shape, A992, method, demand, p_delta=p_delta, memo=memo, records=False, **lengths
        )
        _bitwise(found, i, check.ratios)


@pytest.mark.parametrize("sheeted_side", [0.0, 1.0, -1.0])
def test_the_aisi_arrays_are_the_scalar_check(sheeted_side: float) -> None:
    member = aisi_s100.cold_formed_member(
        ColdFormedShape(profile="CS", d=9.0, bf=2.5, t=0.059, r=0.1875, lip=0.773), COLD.E
    )
    lengths = {"length_x": 96.0, "length_y": 48.0, "length_ltb": 48.0}
    arrays = _demands(0.01)
    sheeted = sheeted_side * arrays[1] >= 0.0 if sheeted_side else None
    memo: StrengthMemo = {}
    found = aisi_ratios(
        member, COLD, "LRFD", *arrays, sheeted=sheeted, p_delta=True, memo=memo, **lengths
    )
    assert found is not None
    for i in range(len(arrays[0])):
        demand = Demand(*(float(a[i]) for a in arrays))
        extra = {} if sheeted is None else {"sheeted": bool(sheeted[i])}
        check = aisi_s100.check_member(
            member, COLD, "LRFD", demand, p_delta=True, memo=memo, records=False,
            **extra, **lengths,
        )  # fmt: skip
        _bitwise(found, i, check.ratios)


def test_a_zero_strength_leaves_the_member_to_the_scalar_check() -> None:
    arrays = _demands(1.0, 5)
    found = aisc_ratios(
        _w14(), A992, "LRFD", *arrays, length_x=14 * FT, length_y=0.0, length_ltb=7 * FT,
        p_delta=True,
    )  # fmt: skip
    assert found is None


def test_the_screen_gives_what_the_station_loop_gives() -> None:
    setup = MemberSetup(
        shape=_w14(), cold=False, steel=A992, method="LRFD", length_x=14 * FT,
        length_y=14 * FT, length_ltb=7 * FT, k_x=1.0, k_y=1.0, net_area=None, shear_lag=1.0,
        p_delta=True, memo={}, ksi=1.0, inch=1.0, sheeted_side=0.0, m_major="M3",
        m_minor="M2", v_major="V2", v_minor="V3", about_major=True,
    )  # fmt: skip
    rng = np.random.default_rng(3)
    plan = [
        (
            {
                "N": rng.uniform(-300.0, 150.0, 25),
                "M3": rng.uniform(-2500.0, 2500.0, 25),
                "M2": rng.uniform(-500.0, 500.0, 25),
                "V2": rng.uniform(-20.0, 20.0, 25),
                "V3": rng.uniform(-5.0, 5.0, 25),
            },
            cb,
        )
        for cb in (1.0, 1.3, 1.0, 2.1)
    ]
    found = screen(setup, plan)
    assert found is not None
    largest: dict[str, tuple[float, int, int]] = {}
    worst: tuple[float, int, int] | None = None
    for alternative, (values, cb) in enumerate(plan):
        rows = {name: array.tolist() for name, array in values.items()}
        for k in range(25):
            check = station_check(setup, station_demand(setup, rows, k, cb), records=False)
            for name, value in check.ratios.items():
                if name not in largest or value > largest[name][0]:
                    largest[name] = (value, alternative, k)
            ratio = max(check.ratios.values())
            if worst is None or ratio > worst[0]:
                worst = (ratio, alternative, k)
    assert found == (largest, worst)
