"""Self-supporting lattice telecom towers: projected areas, TIA-222-H wind, combinations."""

from __future__ import annotations

import math

import pytest

from opensees_studio.core import Project
from opensees_studio.core.lattice_tower import Bracing, LatticeTowerSpec, uniform_panels
from opensees_studio.core.towers import (
    Appurtenance,
    FeedLine,
    TowerError,
    TowerLoads,
    TowerWind,
    plan_tower,
)
from opensees_studio.core.towers.tia_wind import (
    FT,
    MPH,
    PSF,
    Exposure,
    WindDirection,
    direction_factors,
    gust_factor,
    kz,
    lattice_cf,
    velocity_pressure,
)

IN = 0.0254


def _straight(legs: int = 4) -> LatticeTowerSpec:
    return LatticeTowerSpec(
        legs=legs,
        base_width=2.0,
        top_width=2.0,
        taper_height=0.0,
        panels=uniform_panels(12.0, 4, Bracing.X),
    )


def _forces(plan, name: str) -> tuple[float, float, float]:  # type: ignore[no-untyped-def]
    pattern = next(p for p in plan.model.patterns if p.name == name)
    total = [0.0, 0.0, 0.0]
    for pattern_id, list_name, items in plan.model.pattern_loads:
        if pattern_id == pattern.id and list_name == "nodal_loads":
            for load in items:
                for k in range(3):
                    total[k] += load.forces[k]
    return total[0], total[1], total[2]


def test_the_wind_on_a_panel_is_tia_222_h_by_hand() -> None:
    wind = TowerWind(speed=45.0, exposure=Exposure.C, service_speed=None)
    plan = plan_tower(Project(), _straight(), loads=TowerLoads(wind=wind))
    top = plan.wind["WIND 0°"][-1]
    h, w = 3.0, 2.0
    # Legs L4X4 (4 in), X diagonals and the top horizontal L2X2 (2 in).
    flat = 2 * h * 4 * IN + 2 * math.hypot(h, w) * 2 * IN + w * 2 * IN
    e = flat / (h * w)
    assert top.solidity == pytest.approx(e)
    v = 45.0 / MPH
    qz = velocity_pressure(kz(10.5 / FT, Exposure.C), 1.0, 1.0, v) * PSF
    assert top.qz == pytest.approx(qz)
    expected = qz * gust_factor(12.0 / FT) * lattice_cf(e, 4) * flat
    assert top.force == pytest.approx(expected)
    # The diagonal wind: Df = Dr = 1 + 0.75 ε.
    diagonal = plan.wind["WIND 45°"][-1]
    df, _dr = direction_factors(4, WindDirection.DIAGONAL, e)
    assert diagonal.force == pytest.approx(df * expected)
    # Every panel's force reaches the legs, along +Y for 0°.
    fx, fy, fz = _forces(plan, "WIND 0°")
    assert fy == pytest.approx(sum(r.force for r in plan.wind["WIND 0°"]))
    assert fx == pytest.approx(0.0, abs=1e-9) and fz == 0.0
    fx, fy, _ = _forces(plan, "WIND 45°")
    assert fx == pytest.approx(fy)


def test_appurtenances_and_feed_lines() -> None:
    antenna = Appurtenance("Panels", 12.0, 0.8, 0.4, 0.25, count=3, azimuth=90.0, ka=0.8)
    line = FeedLine(0.0, 12.0, 0.1, 0.03)
    wind = TowerWind(speed=45.0, service_speed=None)
    bare = plan_tower(Project(), _straight(3), loads=TowerLoads(wind=wind))
    plan = plan_tower(
        Project(),
        _straight(3),
        loads=TowerLoads(wind=wind, appurtenances=(antenna,), feed_lines=(line,)),
    )
    _fx, _fy, fz = _forces(plan, "DEAD")
    assert fz == pytest.approx(-(3 * 0.25 + 0.03 * 12.0) * 1000.0)
    top = plan.wind["WIND 0°"][-1]
    assert top.epa == pytest.approx(bare.wind["WIND 0°"][-1].epa + 0.1 * 3.0)
    # Wind at 0° sees the side of antennas facing 90°: 3 × 0.8 × 0.4.
    gh = gust_factor(12.0 / FT)
    qz_top = velocity_pressure(kz(12.0 / FT, Exposure.C), 1.0, 1.0, 45.0 / MPH) * PSF
    _x, fy, _z = _forces(plan, "WIND 0°")
    assert fy == pytest.approx(sum(r.force for r in plan.wind["WIND 0°"]) + qz_top * gh * 0.96)
    # At 90° the wind sees their front, along +X.
    fx, _y, _z = _forces(plan, "WIND 90°")
    assert fx == pytest.approx(sum(r.force for r in plan.wind["WIND 90°"]) + qz_top * gh * 1.92)


def test_the_cases_and_combinations() -> None:
    plan = plan_tower(Project(), _straight(3), loads=TowerLoads(wind=TowerWind(speed=40.0)))
    names = [c.name for c in plan.model.cases]
    assert names[0] == "DEAD" and "WIND 60°" in names and "WIND SERVICE 90°" in names
    combos = {c.name: c for c in plan.model.combinations}
    assert "1.2D + 1.0 WIND 0°" in combos and "0.9D + 1.0 WIND 90°" in combos
    assert "1.0D + 1.0 WIND SERVICE 60°" in combos
    assert len(combos["TIA-222-H strength envelope"].terms) == 6
    assert plan.model.workspace == "tower"
    assert {g.name.split(" ")[0] for g in plan.model.groups} == {"Legs", "Diagonals", "Horizontals"}
    only_dead = plan_tower(Project(), _straight(), loads=TowerLoads())
    assert [c.name for c in only_dead.model.combinations] == ["1.2D"]


def test_bad_inputs_are_refused() -> None:
    with pytest.raises(TowerError, match="3D frame model"):
        plan_tower(Project(ndm=2, ndf=3), _straight())
    with pytest.raises(TowerError, match="not on the tower"):
        plan_tower(
            Project(),
            _straight(),
            loads=TowerLoads(appurtenances=(Appurtenance("A", 20.0, 1.0, 1.0, 0.1),)),
        )
    with pytest.raises(TowerError, match="feed line"):
        plan_tower(
            Project(), _straight(), loads=TowerLoads(feed_lines=(FeedLine(5.0, 2.0, 0.1, 0.1),))
        )
    with pytest.raises(TowerError, match="wind speed"):
        plan_tower(Project(), _straight(), loads=TowerLoads(wind=TowerWind(speed=0.0)))
    with pytest.raises(TowerError, match="3 or 4 legs"):
        plan_tower(Project(), LatticeTowerSpec(5, 2.0, 2.0, 0.0, uniform_panels(6.0, 2)))
