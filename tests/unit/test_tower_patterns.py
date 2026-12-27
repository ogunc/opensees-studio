"""TIA-222-H 3.7 pattern loads on lattice towers and guyed masts (core.towers.plan)."""

from __future__ import annotations

import pytest

from opensees_studio.core import Project
from opensees_studio.core.default_materials import default_materials
from opensees_studio.core.lattice_tower import Bracing, LatticeTowerSpec, uniform_panels
from opensees_studio.core.towers import (
    Appurtenance,
    Exposure,
    TowerLoads,
    TowerWind,
    plan_tower,
)
from opensees_studio.core.towers.guyed import GuyLevel, plan_guyed
from opensees_studio.core.towers.plan import mean_pressure_factor, pattern_zones

FT = 0.3048
TAPERED = LatticeTowerSpec(
    legs=3,
    base_width=4.5,
    top_width=1.5,
    taper_height=24.0,
    panels=uniform_panels(30.0, 10, Bracing.X),
)
STRAIGHT = LatticeTowerSpec(
    legs=3,
    base_width=1.0,
    top_width=1.0,
    taper_height=0.0,
    panels=uniform_panels(90.0, 30, Bracing.X),
)


def _project() -> Project:
    project = Project(ndm=3, ndf=6)
    project.materials.extend(default_materials(1, project.meta.units))
    return project


def _total(model, name: str, k: int) -> float:  # type: ignore[no-untyped-def]
    pattern = next(p for p in model.patterns if p.name == name)
    return sum(
        load.forces[k]
        for pid, _kind, items in model.pattern_loads
        if pid == pattern.id
        for load in items
    )


def test_the_zones() -> None:
    assert [mean_pressure_factor(e) for e in Exposure] == [0.55, 0.60, 0.65]
    m = 1.0 / FT
    assert pattern_zones(TAPERED, None, m) == [
        ("above apex", 24.0, 30.0),
        ("below apex", 0.0, 24.0),
    ]
    assert pattern_zones(STRAIGHT, None, m) == []
    # Three spans, the top one 30 m (98 ft) long: one zone each.
    assert pattern_zones(STRAIGHT, [30.0, 60.0], m) == [
        ("top span", 60.0, 90.0),
        ("2nd span", 30.0, 60.0),
        ("3rd span", 0.0, 30.0),
    ]
    # Two spans, or no span over 80 ft: none.
    assert pattern_zones(STRAIGHT, [45.0], m) == []
    short = LatticeTowerSpec(
        legs=3,
        base_width=1.0,
        top_width=1.0,
        taper_height=0.0,
        panels=uniform_panels(60.0, 20, Bracing.X),
    )
    assert pattern_zones(short, [20.0, 40.0], m) == []


def test_the_pattern_cases_scale_the_wind_in_their_zone() -> None:
    antennas = Appurtenance("Panels", 29.5, 0.85, 0.35, 0.25, 6)
    loads = TowerLoads(
        wind=TowerWind(45.0, service_speed=None, patterns=True), appurtenances=(antennas,)
    )
    plan = plan_tower(_project(), TAPERED, loads=loads)
    full = plan.wind["WIND 0°"]
    above = plan.wind["WIND 0° pattern above apex"]
    below = plan.wind["WIND 0° pattern below apex"]
    for a, b, c in zip(full, above, below, strict=True):
        inside_above = a.z > 24.0
        assert b.force == pytest.approx(a.force * (0.6 if inside_above else 1.0))
        assert c.force == pytest.approx(a.force * (1.0 if inside_above else 0.6))
    # The antennas at 29.5 m are above the apex.
    wind = plan.wind
    total = _total(plan.model, "WIND 0°", 1)
    panels = sum(s.force for s in wind["WIND 0°"])
    on_antennas = total - panels
    assert _total(plan.model, "WIND 0° pattern above apex", 1) == pytest.approx(
        0.6 * on_antennas + sum(s.force for s in above)
    )
    names = {c.name for c in plan.model.combinations}
    assert "1.2D + 1.0 WIND 0° pattern above apex" in names
    assert "0.9D + 1.0 WIND 0° pattern above apex" not in names
    assert len([r for r in plan.runs if r.kind == "pattern"]) == 6


def test_no_pattern_cases_unless_asked() -> None:
    plan = plan_tower(_project(), TAPERED, loads=TowerLoads(wind=TowerWind(45.0)))
    assert not any("pattern" in c.name for c in plan.model.cases)


def test_the_guys_keep_their_full_wind_in_a_pattern() -> None:
    guys = (GuyLevel(30.0, 30.0), GuyLevel(60.0, 40.0))
    loads = TowerLoads(wind=TowerWind(45.0, service_speed=None, patterns=True))
    plan = plan_guyed(_project(), STRAIGHT, guys, loads=loads)
    mast = plan_tower(
        _project(),
        STRAIGHT,
        loads=loads,
        guyed=True,
        guy_elevations=[30.0, 60.0],
    )
    for name in ("WIND 0°", "WIND 0° pattern top span"):
        on_guys = _total(plan.model, name, 1) - _total(mast.model, name, 1)
        assert on_guys > 0.0
        if name == "WIND 0°":
            full = on_guys
    assert on_guys == pytest.approx(full)
    assert any(c.name == "Comb: 1.2D + 1.0 WIND 0° pattern 3rd span" for c in plan.model.cases)
