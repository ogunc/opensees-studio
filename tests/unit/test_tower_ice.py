"""TIA-222-H ice on towers (core.towers.tia_ice and the tower, monopole and guyed planners)."""

from __future__ import annotations

import json
import math
from pathlib import Path

import pytest

from opensees_studio.core import Project
from opensees_studio.core.default_materials import default_materials
from opensees_studio.core.lattice_tower import Bracing, LatticeTowerSpec, uniform_panels
from opensees_studio.core.towers import (
    Appurtenance,
    FeedLine,
    TowerError,
    TowerIce,
    TowerLoads,
    TowerWind,
    member_width,
    plan_tower,
)
from opensees_studio.core.towers.guyed import GuyLevel, plan_guyed
from opensees_studio.core.towers.monopole import MonopoleSpec, PoleSegment, plan_monopole
from opensees_studio.core.towers.tia_ice import (
    ICE_DENSITY,
    ice_area,
    ice_importance,
    ice_thickness,
)
from opensees_studio.core.towers.tia_wind import FT, Exposure, kzt_method1

GOLDEN = Path(__file__).resolve().parents[1] / "data" / "tia222_ice_openxtorre.json"

SPEC = LatticeTowerSpec(
    legs=3,
    base_width=4.5,
    top_width=1.5,
    taper_height=24.0,
    panels=uniform_panels(30.0, 10, Bracing.X),
)
ICE = TowerIce(thickness=0.025, speed=13.4, risk_category=3)
WIND = TowerWind(speed=45.0, exposure=Exposure.C, service_speed=None)
ANTENNAS = Appurtenance("Panels", 29.5, 0.85, 0.35, 0.25, 6, 0.0, 0.8, 1.0, 0.45, 0.2)
LINES = FeedLine(0.0, 29.5, 0.15, 0.05, epa_ice=0.2, ice_weight=0.03)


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


def test_ice_thickness_is_openxtorre_s() -> None:
    rows = json.loads(GOLDEN.read_text(encoding="utf-8"))
    assert len(rows) == 144
    for category, t, z, _topo, _hc, kzt, importance, expected in rows:
        assert ice_importance(category) == importance
        assert ice_thickness(t, z, category, kzt) == pytest.approx(expected, rel=1e-14, abs=1e-15)


def test_ice_by_hand() -> None:
    # 1 in at 33 ft in category II is 1 in; Kiz caps at 1.4.
    assert ice_thickness(1.0, 33.0, 2) == pytest.approx(1.0)
    assert ice_thickness(1.0, 1e6, 2) == pytest.approx(1.4)
    assert ice_area(2.0, 1.0) == pytest.approx(3.0 * math.pi)
    assert pytest.approx(8797, rel=1e-3) == ICE_DENSITY  # 56 lb/ft³
    with pytest.raises(ValueError, match="risk category"):
        ice_importance(5)


def test_the_tower_gets_an_ice_case_and_its_combinations() -> None:
    project = _project()
    loads = TowerLoads(wind=WIND, ice=ICE, appurtenances=(ANTENNAS,), feed_lines=(LINES,))
    plan = plan_tower(project, SPEC, loads=loads)
    model = plan.model
    names = [c.name for c in model.cases]
    assert names == [
        "DEAD",
        "WIND 0°",
        "WIND 60°",
        "WIND 90°",
        "WIND ICE 0°",
        "WIND ICE 60°",
        "WIND ICE 90°",
        "ICE",
    ]
    assert [r.kind for r in plan.runs] == ["strength"] * 3 + ["ice"] * 3
    assert plan.runs[3].speed == ICE.speed
    ice_case = next(c for c in model.cases if c.name == "ICE")
    combination = next(c for c in model.combinations if c.name == "1.2D + 1.0Di + 1.0 WIND ICE 0°")
    factors = {t.ref_id: t.factor for t in combination.terms}
    assert factors[ice_case.id] == 1.0
    assert sorted(factors.values()) == [1.0, 1.0, 1.2]

    # The weight of the ice, member by member, by hand.
    scratch = project.model_copy(deep=True)
    plan.model.apply(scratch)
    sections = {s.id: s for s in scratch.sections}
    coords = {n.id: n.coords for n in scratch.nodes}
    expected = 0.0
    for element in plan.tower.elements:
        width, _round = member_width(sections[element.section_id])
        i, j = element.nodes
        z_ft = (coords[i][2] + coords[j][2]) / 2.0 / FT
        t = ice_thickness(0.025, z_ft, 3, kzt_method1(z_ft, Exposure.C, 1, 0.0))
        expected += ICE_DENSITY * ice_area(width, t) * math.dist(coords[i], coords[j])
    expected += 6 * 0.2e3 + 0.03e3 * 29.5
    assert -_total(model, "ICE", 2) == pytest.approx(expected, rel=1e-9)


def test_the_wind_on_ice_sees_wider_members() -> None:
    project = _project()
    same = TowerIce(thickness=0.025, speed=WIND.speed, risk_category=2)
    plan = plan_tower(project, SPEC, loads=TowerLoads(wind=WIND, ice=same))
    dry, iced = plan.wind["WIND 0°"], plan.wind["WIND ICE 0°"]
    for a, b in zip(dry, iced, strict=True):
        assert b.solidity > a.solidity
        assert b.force > a.force
    assert _total(plan.model, "WIND ICE 0°", 1) > _total(plan.model, "WIND 0°", 1)


def test_no_ice_in_risk_category_one_and_none_without_wind() -> None:
    project = _project()
    plan = plan_tower(
        project, SPEC, loads=TowerLoads(wind=WIND, ice=TowerIce(0.025, 13.4, risk_category=1))
    )
    assert not any("ICE" in c.name for c in plan.model.cases)
    assert any("No ice" in n for n in plan.model.notes)
    with pytest.raises(TowerError, match="Ice needs the wind"):
        plan_tower(project, SPEC, loads=TowerLoads(ice=ICE))
    with pytest.raises(TowerError, match="thickness"):
        plan_tower(project, SPEC, loads=TowerLoads(wind=WIND, ice=TowerIce(0.02, 0.0)))


def test_the_monopole_carries_the_ice_on_its_shaft() -> None:
    project = _project()
    spec = MonopoleSpec(
        segments=(PoleSegment(12.0, 0.7, 0.5, 0.008), PoleSegment(12.0, 0.52, 0.35, 0.006, 1.0)),
        sides=12,
    )
    antennas = Appurtenance("Panels", 22.0, 0.85, 0.35, 0.25, 6, 0.0, 0.8, 1.0, 0.45, 0.2)
    loads = TowerLoads(wind=WIND, ice=ICE, appurtenances=(antennas,))
    plan = plan_monopole(project, spec, loads=loads)
    names = [c.name for c in plan.model.cases]
    assert "ICE" in names and "WIND ICE 0°" in names
    pole = plan.pole
    heights = [n.coords[2] for n in pole.nodes]
    expected = 6 * 0.2e3
    for k, element in enumerate(pole.elements):
        z_ft = (heights[k] + heights[k + 1]) / 2.0 / FT
        t = ice_thickness(0.025, z_ft, 3, 1.0)
        expected += (
            ICE_DENSITY * ice_area(pole.diameters[element.id], t) * (heights[k + 1] - heights[k])
        )
    assert -_total(plan.model, "ICE", 2) == pytest.approx(expected, rel=1e-9)
    assert any(c.name.startswith("Comb: 1.2D + 1.0Di") for c in plan.model.cases)
    assert plan.wind["WIND ICE 0°"] > 0.0


def test_the_guys_add_their_ice_to_the_mast() -> None:
    spec = LatticeTowerSpec(
        legs=3,
        base_width=1.0,
        top_width=1.0,
        taper_height=0.0,
        panels=uniform_panels(30.0, 20, Bracing.X),
    )
    guys = (GuyLevel(30.0, 18.0, "EHS 1/2"),)
    dry = plan_guyed(Project(), spec, guys, loads=TowerLoads(wind=WIND, ice=ICE))
    bare = plan_tower(Project(), spec, loads=TowerLoads(wind=WIND, ice=ICE), guyed=True)
    extra = _total(dry.model, "ICE", 2) - _total(bare.model, "ICE", 2)
    coords = {n.id: n.coords for n in dry.model.nodes}
    guy_elements = [e for e in dry.model.elements if e.id in dry.guys]
    assert len(guy_elements) == 3
    t = ice_thickness(0.025, 15.0 / FT, 3, 1.0)
    expected = sum(
        0.5 * ICE_DENSITY * ice_area(0.0127, t) * math.dist(*(coords[n] for n in e.nodes))
        for e in guy_elements
    )
    assert -extra == pytest.approx(expected, rel=1e-9)
    # Wind on ice blows on the guys too.
    on_guys = _total(dry.model, "WIND ICE 0°", 1) - _total(bare.model, "WIND ICE 0°", 1)
    assert on_guys > 0.0
