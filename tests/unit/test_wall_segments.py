"""Piers and spandrels: which shells a label gathers, their axes, cuts and resultants."""

from __future__ import annotations

import numpy as np
import pytest

from opensees_studio.core import (
    ElasticMembranePlateSection,
    Node,
    Project,
    ShellDKGTElement,
    ShellMITC4Element,
    Storey,
)
from opensees_studio.core.mesh import pre_run_auto_mesh
from opensees_studio.core.wall_segments import segment_forces, wall_labels, wall_segments
from opensees_studio.services.results import StaticResults
from opensees_studio.services.wall_forces import wall_force_table


def _model(panels, storeys=(3.0, 6.0), h=0.2):  # type: ignore[no-untyped-def]
    """Shells from ``(corners, labels)``, with joints shared by position."""
    project = Project(ndm=3, ndf=6)
    project.sections.append(ElasticMembranePlateSection(id=1, E=2.5e10, nu=0.2, h=h))
    ids: dict[tuple[float, ...], int] = {}
    for corners, labels in panels:
        for c in corners:
            if c not in ids:
                ids[c] = len(ids) + 1
                project.nodes.append(Node(id=ids[c], coords=c))
        nodes = tuple(ids[c] for c in corners)
        cls = ShellMITC4Element if len(nodes) == 4 else ShellDKGTElement
        project.elements.append(
            cls(id=len(project.elements) + 1, nodes=nodes, section_id=1, **labels)
        )
    project.storeys = [
        Storey(id=k + 1, name=f"S{k + 1}", elevation=z) for k, z in enumerate(storeys)
    ]
    return project


def _xz(x0: float, x1: float, z0: float, z1: float, y: float = 0.0):  # type: ignore[no-untyped-def]
    return ((x0, y, z0), (x1, y, z0), (x1, y, z1), (x0, y, z1))


def test_a_pier_is_split_by_storey_and_measured() -> None:
    p1 = {"pier": "P1"}
    project = _model(
        [
            (_xz(0, 2, 0, 1.5), p1),
            (_xz(2, 4, 0, 1.5), p1),
            (_xz(0, 4, 1.5, 3), p1),
            (_xz(0, 4, 3, 6), p1),
            (_xz(5, 6, 0, 3), {}),
        ]
    )
    segments = wall_segments(project)
    assert [(s.label, s.storey, s.element_ids) for s in segments] == [
        ("P1", "S1", (1, 2, 3)),
        ("P1", "S2", (4,)),
    ]
    first = segments[0]
    assert first.axes == ((0, 0, 1), (1, 0, 0), (0, 1, 0))
    assert first.start.length == pytest.approx(4.0)
    assert first.start.thickness == pytest.approx(0.2)
    assert first.start.centre == pytest.approx((2, 0, 0))
    assert first.end.centre == pytest.approx((2, 0, 3))
    assert first.span == pytest.approx(3.0)
    assert first.flat
    assert wall_labels(project, "pier") == ["P1"]


def test_a_model_without_storeys_has_one_pier_over_the_height() -> None:
    project = _model([(_xz(0, 4, 0, 3), {"pier": "P"}), (_xz(0, 4, 3, 6), {"pier": "P"})], ())
    (segment,) = wall_segments(project)
    assert segment.storey == ""
    assert segment.span == pytest.approx(6.0)


def test_spandrels_are_the_connected_sets_and_may_cross_the_floor() -> None:
    s = {"spandrel": "S1"}
    project = _model([(_xz(2, 3, 2.2, 3), s), (_xz(2, 3, 3, 3.5), s), (_xz(2, 3, 5.2, 6), s)])
    low, high = wall_segments(project)
    assert (low.storey, low.element_ids) == ("S1", (1, 2))
    assert (high.storey, high.element_ids) == ("S2", (3,))
    assert low.axes == ((1, 0, 0), (0, 0, 1), (0, -1, 0))
    assert low.start.length == pytest.approx(1.3)  # the depth
    assert low.span == pytest.approx(1.0)


def test_a_flanged_pier_takes_its_longest_leg_and_its_centroid() -> None:
    p = {"pier": "L"}
    flange = ((0, 0, 0), (0, 2, 0), (0, 2, 3), (0, 0, 3))
    project = _model([(_xz(0, 6, 0, 3), p), (flange, p)], (3.0,))
    (segment,) = wall_segments(project)
    assert not segment.flat
    assert segment.axes[1] == (1, 0, 0)
    # Areas 6t at x = 3 and 2t at (0, 1).
    assert segment.start.centre == pytest.approx((2.25, 0.25, 0))


def test_slabs_with_a_label_are_ignored() -> None:
    slab = ((0, 0, 3), (4, 0, 3), (4, 4, 3), (0, 4, 3))
    assert wall_segments(_model([(slab, {"pier": "P1"})])) == []


def test_the_resultant_is_about_the_centroid_and_continuous() -> None:
    """Forces of a panel in equilibrium under P, V and the moment V h at its base."""
    project = _model([(_xz(0, 4, 0, 3), {"pier": "P1"})], (3.0,))
    p, v = 100.0, 30.0
    couple = v * 3.0 / 4.0  # vertical pair at x = 0 and 4 that holds the base moment
    rows = np.zeros((4, 6))
    rows[0, :3] = (-v / 2, 0, p / 2 - couple)  # base joints push up and against the load
    rows[1, :3] = (-v / 2, 0, p / 2 + couple)
    rows[2, :3] = (v / 2, 0, -p / 2)
    rows[3, :3] = (v / 2, 0, -p / 2)
    (segment,) = wall_segments(project)
    found = segment_forces(project, [segment], {1: rows.ravel()})[segment.key]
    # axes: 1 up, 2 = +X, 3 = +Y; a positive M3 turns 1 towards 2.
    assert found[:3] == pytest.approx([p, -v, 0])
    assert found[6:9] == pytest.approx([p, -v, 0])
    assert abs(found[5]) == pytest.approx(v * 3.0)
    assert found[11] == pytest.approx(0.0, abs=1e-12)
    # dM3/dx1 = -V2 of the frame diagrams.
    assert found[11] - found[5] == pytest.approx(-found[1] * 3.0)
    assert segment_forces(project, [segment], {}) == {}


def test_the_mesh_of_an_area_keeps_its_labels() -> None:
    project = _model([(_xz(0, 4, 0, 3), {"pier": "P1", "mesh_size": 1.0})], (3.0,))
    plan = pre_run_auto_mesh(project)
    assert len(plan.new_elements) == 12
    assert {e.pier for e in plan.new_elements} == {"P1"}


def test_a_shell_without_labels_saves_as_before() -> None:
    shell = ShellMITC4Element(id=1, nodes=(1, 2, 3, 4), section_id=1)
    assert not {"pier", "spandrel"} & set(shell.model_dump())
    tri = ShellDKGTElement(id=1, nodes=(1, 2, 3), section_id=1, pier="P1")
    assert tri.model_dump()["pier"] == "P1"


def test_the_table_says_when_a_wall_has_no_forces() -> None:
    project = _model([(_xz(0, 4, 0, 3), {"pier": "P1"})], (3.0,))
    table = wall_force_table(StaticResults(1, "D", 1), project)
    assert table is not None and table.rows == []
    assert any("run the case again" in n for n in table.notes)
    project.elements[0].pier = None
    assert wall_force_table(StaticResults(1, "D", 1), project) is None
