"""The circular concrete tank planner (ACI 350-20, phase T5)."""

from __future__ import annotations

import math

import numpy as np
import pytest

from opensees_studio.core import Project
from opensees_studio.core.tanks.circular import CircularTankSpec
from opensees_studio.core.tanks.concrete import (
    ConcreteTankError,
    ConcreteTankLoads,
    plan_concrete_tank,
)


def _normal(coords: dict[int, np.ndarray], nodes: tuple[int, ...]) -> np.ndarray:
    x1, x2, x3, x4 = (coords[i] for i in nodes)
    return np.cross(x2 + x3 - x1 - x4, x3 + x4 - x1 - x2)


def test_the_mesh_rings_the_wall_and_grids_the_slabs() -> None:
    spec = CircularTankSpec(diameter=10.0, wall_height=4.0, water_depth=3.5, mesh_size=1.0)
    assert spec.around() == 32 and spec.around() % 8 == 0
    assert math.pi * 10.0 / spec.around() <= 1.0
    assert spec.rings() == 3
    plan = plan_concrete_tank(Project(ndm=3, ndf=6), spec)
    tank = plan.tank
    nz = len(spec.mesh_z()) - 1
    assert len(tank.members["walls"]) == 32 * nz
    assert len(tank.members["bottom"]) == 8 * 8 + 32 * 3 == len(tank.members["roof"])
    assert len(plan.model.elements) == spec.shell_count()
    coords = {n.id: np.asarray(n.coords) for n in tank.nodes}
    elements = {e.id: e for e in tank.elements}
    for e in tank.members["walls"]:
        normal = _normal(coords, elements[e].nodes)
        centre = np.mean([coords[i] for i in elements[e].nodes], axis=0)
        assert np.dot(normal[:2], centre[:2]) > 0.0 and abs(normal[2]) < 1e-9
    for e in tank.members["bottom"] + tank.members["roof"]:
        assert _normal(coords, elements[e].nodes)[2] > 0.0
    # Every joint of the wall is on the circle.
    rim = {i for e in tank.members["walls"] for i in elements[e].nodes}
    assert all(math.hypot(*coords[i][:2]) == pytest.approx(5.0) for i in rim)
    # The centre held in X and Y, the joint on +X in Y: no more.
    held = {tuple(n.coords): n.restraint[:2] for n in tank.nodes if any(n.restraint)}
    assert held == {(0.0, 0.0, 0.0): (True, True), (5.0, 0.0, 0.0): (False, True)}
    # The liquid presses on every wall shell, outwards.
    assert tank.cell_walls == {0: [(e, 1) for e in tank.members["walls"]]}


def test_the_plan_of_a_buried_circular_tank() -> None:
    project = Project(ndm=3, ndf=6)
    spec = CircularTankSpec(
        diameter=12.0, mesh_size=1.0, backfill_height=3.0, groundwater_height=1.5
    )
    plan = plan_concrete_tank(project, spec, loads=ConcreteTankLoads(roof_live=0.0))
    model = plan.model
    assert [c.name for c in model.cases] == ["DEAD", "WATER", "SOIL", "GROUND WATER"]
    names = [c.name for c in model.combinations]
    assert "1.4(D + F)" in names and "0.9D + 1.2F + 1.6H" in names
    assert not any("[" in n for n in names)  # one cell: no partial filling
    r = 6.0
    assert plan.summary.capacity == pytest.approx(math.pi * r**2 * 3.5)
    assert plan.summary.uplift == pytest.approx(9.81 * (1.5 + 0.175) * math.pi * (r + 0.15) ** 2)
    assert plan.summary.concrete_weight == pytest.approx(
        24.0 * (math.pi * 12.0 * 4.0 * 0.30 + math.pi * r**2 * (0.35 + 0.20))
    )
    assert "Circular concrete tank, diameter 12" in model.notes[0]
    model.apply(project)
    project.validate_references()


@pytest.mark.parametrize(
    "spec",
    [
        CircularTankSpec(diameter=0.0),
        CircularTankSpec(water_depth=5.0),
        CircularTankSpec(diameter=0.5, wall_thickness=0.3),
        CircularTankSpec(mesh_size=0.0),
        CircularTankSpec(diameter=200.0, mesh_size=0.1),
    ],
)
def test_the_circular_spec_is_checked(spec: CircularTankSpec) -> None:
    with pytest.raises(ConcreteTankError):
        plan_concrete_tank(Project(ndm=3, ndf=6), spec)


def test_the_earthquake_of_a_circular_tank_is_planned() -> None:
    from opensees_studio.core.tanks.concrete_seismic import SEISMIC_CASES, ConcreteTankSeismic

    project = Project(ndm=3, ndf=6)
    loads = ConcreteTankLoads(seismic=ConcreteTankSeismic(structure="unanchored"))
    plan = plan_concrete_tank(project, CircularTankSpec(mesh_size=1.0), loads=loads)
    model = plan.model
    assert [c.name for c in model.cases][-4:] == list(SEISMIC_CASES)
    assert not any(any(n.restraint) for n in model.nodes)
    seismic = plan.summary.seismic
    assert seismic is not None and (seismic.ri, seismic.rc) == (1.5, 1.0)
    # An unanchored base: Ti is not computed, the walls are taken as rigid.
    assert seismic.forces["X"].ti == 0.0 and seismic.forces["X"].ci == 1.0
    combos = {c.name: c for c in model.combinations}
    assert combos["EQ X"].combination_type == "SRSS" and "1.2(D + F) + 1.0EY" in combos
    model.apply(project)
    project.validate_references()
