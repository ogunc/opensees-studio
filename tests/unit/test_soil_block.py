"""Soil blocks and the faces of solids (#450)."""

from __future__ import annotations

import pytest

from opensees_studio.core import BrickElement, Project, Tri31Element
from opensees_studio.core.geometry.faces import element_faces
from opensees_studio.core.soil_block import SoilBlockSpec, default_soil, plan_soil_block
from opensees_studio.core.units import UnitSystem, gravity


def test_the_block_has_its_joints_bricks_and_boundaries() -> None:
    spec = SoilBlockSpec(length_x=4.0, length_y=2.0, depth=3.0, nx=4, ny=2, nz=3)
    plan = plan_soil_block(spec, UnitSystem.SI_M_N, first_node=10, first_element=5)
    assert len(plan.nodes) == 5 * 3 * 4 and len(plan.elements) == 24
    assert plan.nodes[0].id == 10 and plan.elements[0].id == 5
    soil = plan.material
    assert soil is not None and soil.E == 50e6 and soil.rho == 1800.0
    base = [n for n in plan.nodes if n.coords[2] == pytest.approx(-3.0)]
    assert all(all(n.restraint) for n in base)
    top_middle = next(n for n in plan.nodes if n.coords == (2.0, 1.0, 0.0))
    assert not any(top_middle.restraint)
    side = next(n for n in plan.nodes if n.coords == (0.0, 1.0, 0.0))
    assert side.restraint[:3] == (True, False, False)
    brick = plan.elements[0]
    assert isinstance(brick, BrickElement)
    assert brick.b3 == pytest.approx(-1800.0 * gravity(UnitSystem.SI_M_N))
    # The project takes them and refuses nothing.
    Project(ndm=3, ndf=3, nodes=plan.nodes, materials=[soil], elements=plan.elements)


def test_units_scale_the_default_soil() -> None:
    soil = default_soil(1, UnitSystem.SI_MM_N)
    assert pytest.approx(50.0) == soil.E  # MPa in N, mm
    assert soil.rho == pytest.approx(1.8e-9)  # t/mm³


def test_free_sides_and_no_gravity() -> None:
    spec = SoilBlockSpec(nx=2, ny=2, nz=1, sides="free", gravity=False)
    plan = plan_soil_block(spec, UnitSystem.SI_M_N)
    assert all(e.b3 == 0.0 for e in plan.elements)  # type: ignore[union-attr]
    assert not any(any(n.restraint) for n in plan.nodes if n.coords[2] == 0.0)


def test_bad_specs_are_refused() -> None:
    with pytest.raises(ValueError):
        plan_soil_block(SoilBlockSpec(nx=0), UnitSystem.SI_M_N)
    with pytest.raises(ValueError):
        plan_soil_block(SoilBlockSpec(depth=0.0), UnitSystem.SI_M_N)


def test_only_outer_faces_of_bricks_are_drawn_and_triangles_get_four_corners() -> None:
    plan = plan_soil_block(SoilBlockSpec(nx=2, ny=1, nz=1), UnitSystem.SI_M_N)
    faces = element_faces(plan.elements)
    assert len(faces) == 10  # two bricks: 12 faces less the shared pair
    assert {eid for eid, _ in faces} == {1, 2}
    tri = Tri31Element(id=9, nodes=(1, 2, 3), thickness=1.0, material_id=1)
    assert element_faces([tri]) == [(9, (1, 2, 3, 3))]


def test_brick_faces_point_outwards() -> None:
    import numpy as np

    plan = plan_soil_block(SoilBlockSpec(nx=1, ny=1, nz=1), UnitSystem.SI_M_N)
    coords = {n.id: np.array(n.coords) for n in plan.nodes}
    centre = np.mean(list(coords.values()), axis=0)
    for _, face in element_faces(plan.elements):
        a, b, c, _d = (coords[i] for i in face)
        normal = np.cross(b - a, c - a)
        mid = np.mean([coords[i] for i in face], axis=0)
        assert float(normal @ (mid - centre)) > 0.0
