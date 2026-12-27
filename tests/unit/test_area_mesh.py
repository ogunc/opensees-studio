"""Area objects: Run meshes a shell with a ``mesh_size`` and joins the frames on it."""

from __future__ import annotations

import itertools

import numpy as np
import pytest

from opensees_studio.core import ElasticBeamColumn, Node, Project
from opensees_studio.core.area_mesh import natural_coordinates, plan_area_grids
from opensees_studio.core.geometry.elements import ShellMITC4Element
from opensees_studio.core.mesh import pre_run_auto_mesh
from opensees_studio.core.sections import ElasticMembranePlateSection, ElasticSection


def _slab_with_beam(*, second_size: float | None = None) -> Project:
    nodes = [
        Node(id=1, coords=(0.0, 0.0, 3.0)),
        Node(id=2, coords=(6.0, 0.0, 3.0)),
        Node(id=3, coords=(6.0, 4.0, 3.0)),
        Node(id=4, coords=(0.0, 4.0, 3.0)),
        Node(id=5, coords=(2.5, 0.0, 3.0)),
        Node(id=6, coords=(2.5, 4.0, 3.0)),
    ]
    elements: list = [
        ShellMITC4Element(id=1, nodes=(1, 2, 3, 4), section_id=2, mesh_size=1.0),
        ElasticBeamColumn(id=2, nodes=(5, 6), section_id=1),
    ]
    if second_size is not None:
        nodes += [Node(id=7, coords=(9.0, 0.0, 3.0)), Node(id=8, coords=(9.0, 4.0, 3.0))]
        elements.append(
            ShellMITC4Element(id=3, nodes=(2, 7, 8, 3), section_id=2, mesh_size=second_size)
        )
    return Project(
        ndm=3,
        ndf=6,
        nodes=nodes,
        elements=elements,
        sections=[
            ElasticSection(id=1, E=1.0, A=1.0, Iz=1.0, Iy=1.0, G=1.0, J=1.0),
            ElasticMembranePlateSection(id=2, E=1.0, nu=0.2, h=0.2),
        ],
    )


def test_natural_coordinates_of_a_point_on_the_face() -> None:
    corners = [np.array(p, dtype=float) for p in ((0, 0, 0), (6, 0, 0), (6, 4, 0), (0, 4, 0))]
    assert natural_coordinates(np.array([3.0, 1.0, 0.0]), corners, 1e-6) == pytest.approx(
        (0.5, 0.25)
    )
    assert natural_coordinates(np.array([3.0, 1.0, 0.5]), corners, 1e-6) is None
    assert natural_coordinates(np.array([7.0, 1.0, 0.0]), corners, 1e-6) is None


def test_a_slab_with_a_beam_meshes_itself_and_shares_the_beam_nodes() -> None:
    project = _slab_with_beam()
    plan = pre_run_auto_mesh(project)
    assert 1 in plan.removed_element_ids and 2 in plan.removed_element_ids
    shells = [e for e in plan.new_elements if isinstance(e, ShellMITC4Element)]
    beams = [e for e in plan.new_elements if isinstance(e, ElasticBeamColumn)]
    # x: 0, 1, 2, 2.5, ... the beam line at 2.5 is a grid line; 4 m in 4 rows.
    coords = {n.id: n.coords for n in [*project.nodes, *plan.new_nodes]}
    xs = sorted({round(coords[n][0], 6) for e in shells for n in e.nodes})
    assert 2.5 in xs and max(b - a for a, b in itertools.pairwise(xs)) <= 1.0 + 1e-9
    assert len(beams) == 4  # split at y = 1, 2, 3
    shell_nodes = {n for e in shells for n in e.nodes}
    assert all(n in shell_nodes for e in beams for n in e.nodes)
    assert all(e.mesh_size is None for e in shells)
    assert sum(1 for e in shells) == len(xs[1:]) * 4


def test_two_areas_with_different_sizes_match_along_their_edge() -> None:
    project = _slab_with_beam(second_size=0.5)
    plan = pre_run_auto_mesh(project)
    coords = {n.id: n.coords for n in [*project.nodes, *plan.new_nodes]}
    shells = [e for e in plan.new_elements if isinstance(e, ShellMITC4Element)]
    left = {n for e in shells if max(coords[k][0] for k in e.nodes) <= 6.0 + 1e-9 for n in e.nodes}
    right = {n for e in shells if min(coords[k][0] for k in e.nodes) >= 6.0 - 1e-9 for n in e.nodes}
    on_edge = lambda ids: {n for n in ids if abs(coords[n][0] - 6.0) < 1e-9}  # noqa: E731
    assert on_edge(left) == on_edge(right)
    assert len(on_edge(left)) == 9  # the finer area's 0.5 spacing along y = 0 .. 4


def test_grids_follow_a_flipped_neighbour() -> None:
    project = _slab_with_beam(second_size=0.5)
    areas = [e for e in project.elements if isinstance(e, ShellMITC4Element)]
    # The second area listed the other way round along the shared edge.
    flipped = areas[1].model_copy(update={"nodes": (3, 8, 7, 2)})
    coords = {n.id: np.asarray(n.coords, dtype=float) for n in project.nodes}
    grids = plan_area_grids([areas[0], flipped], coords, 1e-6)
    assert len(grids[1][1]) == len(grids[3][1]) == 9


def test_a_project_without_area_objects_saves_unchanged() -> None:
    shell = ShellMITC4Element(id=1, nodes=(1, 2, 3, 4), section_id=2)
    assert "mesh_size" not in shell.model_dump(mode="json")
