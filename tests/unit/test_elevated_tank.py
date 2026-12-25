"""The cross-braced elevated tank planner (AWWA D100-21)."""

from __future__ import annotations

import math

import pytest

from opensees_studio.core import Project
from opensees_studio.core.default_materials import default_materials
from opensees_studio.core.tanks import awwa_d100 as d100
from opensees_studio.core.tanks.elevated import (
    ElevatedTankSpec,
    TankError,
    TankLoads,
    TankSeismic,
    TankWind,
    plan_elevated_tank,
)


def _project() -> Project:
    project = Project(ndm=3, ndf=6)
    project.materials.extend(default_materials(1, project.meta.units))
    return project


def _pattern_loads(model, name: str):  # type: ignore[no-untyped-def]
    pattern = next(p for p in model.patterns if p.name == name)
    return [
        load for pid, _kind, items in model.pattern_loads if pid == pattern.id for load in items
    ]


def test_geometry_counts_and_groups():
    spec = ElevatedTankSpec(columns=6, panels=4)
    plan = plan_elevated_tank(_project(), spec)
    members = plan.tank.members
    assert len(members["columns"]) == 6 * 4
    assert len(members["struts"]) == 6 * 3  # no strut at the base or under the tank ring
    assert len(members["rods"]) == 6 * 4 * 2
    assert len(members["tank"]) == 6 + 6 + 2
    assert [g.name for g in plan.model.groups] == [
        "Columns Pipe12STD",
        "Struts Pipe5STD",
        "Rods Ø25.4 mm",
        "Tank Rigid",
    ]
    rods = [e for e in plan.model.elements if e.id in members["rods"]]
    assert all(e.tension_only for e in rods)
    feet = {n.id: n for n in plan.model.nodes if n.id in plan.tank.column_feet}
    assert all(n.restraint[:3] == (True, True, True) for n in feet.values())
    radii = sorted(round(math.hypot(*n.coords[:2]), 9) for n in feet.values())
    assert radii == [4.0] * 6
    assert plan.model.workspace == "tank"


def test_spec_is_checked():
    with pytest.raises(TankError):
        plan_elevated_tank(_project(), ElevatedTankSpec(columns=3))
    with pytest.raises(TankError):
        plan_elevated_tank(_project(), ElevatedTankSpec(top_radius=5.0, base_radius=4.0))
    with pytest.raises(TankError):
        plan_elevated_tank(_project(), ElevatedTankSpec(water_depth=7.0))
    with pytest.raises(TankError):
        plan_elevated_tank(_project(), ElevatedTankSpec(), rod_diameter=0.015)
    with pytest.raises(TankError):
        plan_elevated_tank(Project(ndm=2, ndf=3), ElevatedTankSpec())


def test_water_and_tank_weight():
    spec = ElevatedTankSpec(tank_diameter=7.0, water_depth=5.0, tank_height=6.0)
    plan = plan_elevated_tank(_project(), spec, loads=TankLoads(tank_weight=120.0))
    water = math.pi * 7.0**2 / 4.0 * 5.0 * 9.80665
    assert plan.summary.water_weight == pytest.approx(water)
    (load,) = _pattern_loads(plan.model, "WATER")
    assert load.node_id == plan.tank.water_node
    assert load.forces[2] == pytest.approx(-water * 1000.0)
    node = next(n for n in plan.model.nodes if n.id == plan.tank.water_node)
    assert node.coords[2] == pytest.approx(20.0 + 2.5)
    dead = _pattern_loads(plan.model, "DEAD")
    assert dead[0].node_id == plan.tank.shell_node
    assert dead[0].forces[2] == pytest.approx(-120_000.0)


def test_wind_on_the_tank_and_members():
    spec = ElevatedTankSpec()
    wind = TankWind(speed=45.0)
    plan = plan_elevated_tank(_project(), spec, loads=TankLoads(wind=wind))
    names = [p.name for p in plan.model.patterns]
    assert names[-4:] == ["WIND 0°", "WIND 45°", "WIND 180°", "WIND 225°"]
    loads = _pattern_loads(plan.model, "WIND 0°")
    shell = next(load for load in loads if load.node_id == plan.tank.shell_node)
    qz = d100.velocity_pressure(45.0, 23.0)
    cf = d100.force_coefficient("smooth", length=6.0, diameter=7.0, qz=qz)
    assert cf == 0.5
    expected = d100.design_wind_pressure(qz, cf) * 7.0 * 6.0
    assert shell.forces[0] == pytest.approx(expected)
    assert shell.forces[1] == pytest.approx(0.0, abs=1e-6)
    total = sum(load.forces[0] for load in loads)
    assert total / 1000.0 == pytest.approx(plan.summary.wind_base_shear["WIND 0°"])
    assert total > expected  # the members add to the tank
    opposite = sum(load.forces[0] for load in _pattern_loads(plan.model, "WIND 180°"))
    assert opposite == pytest.approx(-total)


def test_earthquake_is_ai_times_the_weight_with_the_tank_full():
    seismic = TankSeismic(ss=1.0, s1=0.4, site_class="D", risk_category=4)
    plan = plan_elevated_tank(_project(), ElevatedTankSpec(), loads=TankLoads(seismic=seismic))
    sds, sd1 = d100.design_accelerations("D", 1.0, 0.4)
    ai = 0.7 * sds * 1.5 / 3.0
    assert plan.summary.ai == pytest.approx(ai)
    assert plan.summary.av == pytest.approx(0.48 * sds)
    shear = sum(load.forces[0] for load in _pattern_loads(plan.model, "EQ 0°"))
    assert shear / 1000.0 == pytest.approx(ai * plan.summary.seismic_weight)
    assert plan.summary.seismic_weight > plan.summary.water_weight + 100.0
    vertical = sum(load.forces[2] for load in _pattern_loads(plan.model, "EQ V"))
    assert -vertical / 1000.0 == pytest.approx(plan.summary.av * plan.summary.seismic_weight)
    with_period = plan_elevated_tank(
        _project(),
        ElevatedTankSpec(),
        loads=TankLoads(seismic=TankSeismic(ss=1.0, s1=0.4, period=1.2)),
    )
    assert with_period.summary.ai == pytest.approx(0.7 * sd1 / 1.2 * 1.5 / 3.0)


def test_no_earthquake_below_the_threshold():
    plan = plan_elevated_tank(
        _project(), ElevatedTankSpec(), loads=TankLoads(seismic=TankSeismic(ss=0.1, s1=0.03))
    )
    assert not any(p.name.startswith("EQ") for p in plan.model.patterns)
    assert any("Sec. 3.1.7.1" in note for note in plan.model.notes)


def test_combinations_are_newton_cases():
    loads = TankLoads(wind=TankWind(speed=45.0), seismic=TankSeismic(ss=1.0, s1=0.4))
    plan = plan_elevated_tank(_project(), ElevatedTankSpec(), loads=loads)
    names = [c.name for c in plan.model.combinations]
    assert names[0] == "D + WATER"
    assert "D + WIND 45°" in names
    assert "D + WATER + EQ 180° - 0.4 EQ V" in names
    assert names[-1] == "AWWA D100 wind and earthquake envelope"
    assert len(names) == 1 + 8 + 8 + 1
    comb_cases = [c for c in plan.model.cases if c.name.startswith("Comb: ")]
    assert len(comb_cases) == 17
    eq = next(c for c in comb_cases if c.name == "Comb: D + WATER + EQ 0° - 0.4 EQ V")
    by_id = {p.id: p.name for p in plan.model.patterns}
    factors = {by_id[pid]: eq.factor_of(k) for k, pid in enumerate(eq.pattern_ids)}
    assert factors == pytest.approx({"DEAD": 1.0, "WATER": 1.0, "EQ 0°": 1.0, "EQ V": -0.4})


def test_regenerates_the_same_model():
    loads = TankLoads(wind=TankWind(speed=45.0), seismic=TankSeismic(ss=1.0, s1=0.4))
    a = plan_elevated_tank(_project(), ElevatedTankSpec(columns=5), loads=loads)
    b = plan_elevated_tank(_project(), ElevatedTankSpec(columns=5), loads=loads)
    assert [n.coords for n in a.model.nodes] == [n.coords for n in b.model.nodes]
    assert a.model.pattern_loads == b.model.pattern_loads
