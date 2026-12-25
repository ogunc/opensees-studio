"""Slabs of any outline: planned, read back from their shells, and planned again."""

from __future__ import annotations

import pytest

from opensees_studio.core import (
    ElasticBeamColumn,
    ElasticMembranePlateSection,
    ElasticSection,
    Node,
    Project,
)
from opensees_studio.core.geometry.elements import ShellMITC4Element
from opensees_studio.core.plan_mesh import polygon_area
from opensees_studio.core.slab_outline import (
    SlabOutline,
    SlabOutlineError,
    SlabPlan,
    SlabZone,
    circle,
    local_axis_angle,
    outline_of_joints,
    plan_slab,
    read_slab,
    rectangle,
    with_opening,
    with_solid_heads,
)

FIXED = (True,) * 6
Z = 3.0


def _project() -> Project:
    """Four columns, a beam across the middle and a wall stub on one edge."""
    project = Project(ndm=3, ndf=6)
    project.sections += [
        ElasticMembranePlateSection(id=1, E=25e9, nu=0.2, h=0.2),
        ElasticSection(id=2, E=25e9, A=0.16, Iz=2e-3, Iy=2e-3, G=10e9, J=3e-3),
        ElasticMembranePlateSection(id=3, E=25e9, nu=0.2, h=0.4),
    ]
    for k, (x, y) in enumerate([(0, 0), (8, 0), (8, 6), (0, 6)]):
        project.nodes += [
            Node(id=2 * k + 1, coords=(x, y, 0.0), restraint=FIXED),
            Node(id=2 * k + 2, coords=(x, y, Z)),
        ]
        project.elements.append(
            ElasticBeamColumn(id=k + 1, nodes=(2 * k + 1, 2 * k + 2), section_id=2)
        )
    project.elements.append(ElasticBeamColumn(id=5, nodes=(2, 4), section_id=2))
    return project


def _apply(project: Project, plan: SlabPlan) -> None:
    gone, removed = set(plan.removed_node_ids), set(plan.mesh.removed_element_ids)
    project.nodes[:] = [n for n in project.nodes if n.id not in gone] + plan.mesh.new_nodes
    project.elements[:] = [e for e in project.elements if e.id not in removed]
    project.elements.extend(plan.mesh.new_elements)


SLAB = SlabOutline(
    elevation=Z,
    outline=tuple(rectangle((4.0, 3.0), 8.0, 6.0)),
    section_id=1,
    size=0.5,
    openings=(tuple(rectangle((4.0, 3.0), 2.0, 1.0)),),
)


def test_a_new_slab_stands_on_the_columns_there_are() -> None:
    project = _project()
    plan = plan_slab(project, SLAB)
    corners = {n for e in plan.mesh.new_elements for n in e.nodes}
    assert {2, 4, 6, 8} <= corners and not {1, 3, 5, 7} & corners
    assert plan.triangles == 0 and plan.quads == 16 * 12 - 4 * 2
    assert plan.area == pytest.approx(46.0)
    assert not plan.removed_node_ids


def test_reading_a_slab_gives_back_what_was_planned() -> None:
    project = _project()
    zoned = SlabOutline(
        elevation=Z,
        outline=((0.0, 0.0), (8.0, 0.0), (8.0, 4.0), (5.0, 6.0), (0.0, 6.0)),
        section_id=1,
        size=0.5,
        openings=(tuple(circle((2.0, 4.0), 1.2, 0.5)),),
        zones=(SlabZone(tuple(rectangle((7.0, 1.0), 2.0, 2.0)), 3),),
        formulation="ShellDKGQ",
    )
    plan = plan_slab(project, zoned)
    _apply(project, plan)
    read = read_slab(project, plan.element_ids)
    assert read.section_id == 1 and read.formulation == "ShellDKGQ"
    assert abs(polygon_area(read.outline)) == pytest.approx(abs(polygon_area(zoned.outline)))
    assert len(read.outline) == 5 and len(read.openings) == 1
    assert read.area == pytest.approx(zoned.area)
    (zone,) = read.zones
    assert zone.section_id == 3 and abs(polygon_area(zone.outline)) == pytest.approx(4.0)
    assert read.size == pytest.approx(0.5, rel=0.1)


def test_an_opening_cut_in_a_meshed_slab_replaces_its_shells() -> None:
    project = _project()
    first = plan_slab(project, SLAB)
    _apply(project, first)
    slab = with_opening(read_slab(project, first.element_ids), rectangle((1.5, 1.5), 1.0, 1.0))
    second = plan_slab(project, slab, first.element_ids)
    assert second.quads == first.quads - 4
    assert second.mesh.removed_element_ids == first.element_ids
    # Every new shell comes from the one under it, so the loads follow.
    assert sum(len(v) for v in second.mesh.replacements.values()) == second.quads
    # The joints stay where the mesh is the same; only the opening's inner one goes.
    assert not second.mesh.new_nodes and len(second.removed_node_ids) == 1
    _apply(project, second)
    assert {n for e in project.elements for n in e.nodes} == {n.id for n in project.nodes}
    assert read_slab(project, second.element_ids).area == pytest.approx(45.0)


def test_supports_along_an_edge_stay_when_the_cells_get_smaller() -> None:
    project = Project(ndm=3, ndf=6)
    project.sections.append(ElasticMembranePlateSection(id=1, E=25e9, nu=0.2, h=0.2))
    pinned = (True, True, True, False, False, False)
    for k, (x, y) in enumerate([(0, 0), (4, 0), (4, 4), (0, 4)], start=1):
        project.nodes.append(
            Node(id=k, coords=(x, y, 0.0), restraint=pinned if k < 3 else (False,) * 6)
        )
    project.elements.append(ShellMITC4Element(id=1, nodes=(1, 4, 3, 2), section_id=1, mesh_size=1))
    slab = read_slab(project, [1])
    assert slab.size == 1.0
    plan = plan_slab(project, slab, [1])
    held = {n.coords[:2] for n in plan.mesh.new_nodes if n.restraint == pinned}
    assert held == {(1.0, 0.0), (2.0, 0.0), (3.0, 0.0)}
    # The original faced down, and so do the cells.
    xy = {n.id: n.coords[:2] for n in (*project.nodes, *plan.mesh.new_nodes)}
    assert all(polygon_area([xy[n] for n in e.nodes]) < 0.0 for e in plan.mesh.new_elements)


def test_what_cannot_be_built_says_why() -> None:
    project = _project()
    first = plan_slab(project, SLAB)
    _apply(project, first)
    with pytest.raises(SlabOutlineError, match="already covers"):
        plan_slab(project, SLAB)
    with pytest.raises(SlabOutlineError, match="Section 9"):
        plan_slab(project, SlabOutline(Z, SLAB.outline, 9, 0.5), first.element_ids)
    with pytest.raises(SlabOutlineError, match="one elevation"):
        outline_of_joints(project, [1, 2, 3])
    with pytest.raises(SlabOutlineError, match="Select the shells"):
        read_slab(project, [1])
    apart = [
        e.id for e in project.elements if e.id in {first.element_ids[0], first.element_ids[-1]}
    ]
    with pytest.raises(SlabOutlineError, match="separate parts"):
        read_slab(project, apart)


def test_the_outline_of_selected_joints_goes_around_them() -> None:
    elevation, outline = outline_of_joints(_project(), [8, 2, 6, 4])
    assert elevation == Z
    assert polygon_area(outline) == pytest.approx(48.0) and len(outline) == 4


def test_a_circle_keeps_its_area() -> None:
    assert polygon_area(circle((1.0, 2.0), 1.2, 0.25)) == pytest.approx(0.36 * 3.141592653589793)


def _angles(project: Project, plan) -> set[int]:  # type: ignore[no-untyped-def]
    xy = {n.id: n.coords[:2] for n in (*project.nodes, *plan.mesh.new_nodes)}
    return {
        round(local_axis_angle([xy[n] for n in e.nodes]) % 180.0) for e in plan.mesh.new_elements
    }


@pytest.mark.parametrize("angle", [0.0, 90.0])
def test_local_axis_1_follows_the_angle(angle: float) -> None:
    project = Project(ndm=3, ndf=6)
    project.sections.append(ElasticMembranePlateSection(id=1, E=25e9, nu=0.2, h=0.2))
    slab = SlabOutline(0.0, tuple(rectangle((3.0, 2.0), 6.0, 4.0)), 1, 0.5, axis_angle=angle)
    plan = plan_slab(project, slab)
    assert _angles(project, plan) == {round(angle)}
    project.nodes += plan.mesh.new_nodes
    project.elements += plan.mesh.new_elements
    assert read_slab(project, plan.element_ids).axis_angle == angle


def test_solid_heads_at_the_columns() -> None:
    project = Project(ndm=3, ndf=6)
    project.sections += [
        ElasticMembranePlateSection(id=1, E=25e9, nu=0.2, h=0.2),
        ElasticMembranePlateSection(id=2, E=25e9, nu=0.2, h=0.3),
        ElasticSection(id=3, E=25e9, A=0.1, Iz=1e-3, Iy=1e-3, G=1e10, J=1e-3),
    ]
    for k, (x, y) in enumerate(((0, 0), (6, 0), (6, 6), (0, 6), (3, 3))):
        project.nodes += [
            Node(id=k + 1, coords=(x, y, 0.0)),
            Node(id=k + 11, coords=(x, y, 3.0)),
        ]
        project.elements.append(ElasticBeamColumn(id=k + 1, nodes=(k + 1, k + 11), section_id=3))
    slab = SlabOutline(3.0, tuple(rectangle((3.0, 3.0), 6.0, 6.0)), 1, 0.5)
    headed = with_solid_heads(project, slab, 1.6, 2)
    plan = plan_slab(project, headed)
    xy = {n.id: n.coords[:2] for n in (*project.nodes, *plan.mesh.new_nodes)}
    heads = sum(
        abs(polygon_area([xy[n] for n in e.nodes]))
        for e in plan.mesh.new_elements
        if e.section_id == 2
    )
    assert heads == pytest.approx(1.6**2 + 4 * 0.8**2)  # whole inside, a quarter at the corners
    # Read back and made smaller, the old heads go, the clipped ones too.
    project.nodes += plan.mesh.new_nodes
    project.elements += plan.mesh.new_elements
    again = with_solid_heads(project, read_slab(project, plan.element_ids), 1.0, 2)
    assert len(again.zones) == 5
    with pytest.raises(SlabOutlineError, match="No column"):
        with_solid_heads(Project(ndm=3, ndf=6), slab, 1.0, 2)
