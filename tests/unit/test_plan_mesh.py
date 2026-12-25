"""The plan mesher: exact area, conforming cells, openings, inner lines, refusals."""

from __future__ import annotations

import itertools
import math

import pytest

from opensees_studio.core.plan_mesh import (
    PlanMesh,
    PlanMeshError,
    boundary_loops,
    mesh_plan,
    polygon_area,
)


def _rect(x0: float, y0: float, x1: float, y1: float) -> list[tuple[float, float]]:
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def _ring(x: float, y: float, r: float, n: int) -> list[tuple[float, float]]:
    return [
        (x + r * math.cos(2 * math.pi * k / n), y + r * math.sin(2 * math.pi * k / n))
        for k in range(n)
    ]


def _edges(mesh: PlanMesh) -> dict[tuple[int, int], int]:
    out: dict[tuple[int, int], int] = {}
    for cell in mesh.cells:
        for pair in itertools.pairwise((*cell, cell[0])):
            out[pair] = out.get(pair, 0) + 1
    return out


CASES = {
    "two openings": (_rect(0, 0, 12, 8), [_rect(3, 2, 5, 4.3), _rect(8.1, 5, 9, 6)]),
    "L with a round opening": (
        [(0, 0), (12, 0), (12, 5), (6, 5), (6, 10), (0, 10)],
        [_ring(3, 7, 1, 16)],
    ),
    "skew": ([(0, 0), (10, 1), (12, 7), (2, 9)], [_rect(4, 3, 6, 5)]),
    "ring": (_ring(0, 0, 5, 40), [_ring(0, 0, 1, 16)]),
    "clockwise": (_rect(0, 0, 6, 4)[::-1], [_rect(2, 1, 3, 2)[::-1]]),
    "acute triangle": ([(0, 0), (10, 0), (10, 3)], []),
}


@pytest.mark.parametrize("name", CASES)
def test_the_cells_cover_the_slab_once_and_meet_edge_to_edge(name: str) -> None:
    outline, openings = CASES[name]
    mesh = mesh_plan(outline, openings, size=0.5)
    net = abs(polygon_area(outline)) - sum(abs(polygon_area(o)) for o in openings)
    assert mesh.area == pytest.approx(net, rel=1e-9)
    corners = [[mesh.points[k] for k in cell] for cell in mesh.cells]
    assert all(polygon_area(c) > 0.0 for c in corners)  # counter-clockwise, none degenerate
    # No directed edge is used twice, and the free edges are the outline and the openings.
    assert set(_edges(mesh).values()) == {1}
    assert len(boundary_loops(mesh.cells)) == 1 + len(openings)
    longest = max(math.dist(a, b) for c in corners for a, b in itertools.pairwise((*c, c[0])))
    assert longest <= 2.0 * 0.5
    assert mesh.quads > 5 * mesh.triangles


def test_a_rectilinear_slab_is_all_rectangles_even_turned() -> None:
    for angle in (0.0, 0.3):
        c, s = math.cos(angle), math.sin(angle)

        def turn(points, c=c, s=s):  # type: ignore[no-untyped-def]
            return [(x * c - y * s, x * s + y * c) for x, y in points]

        mesh = mesh_plan(turn(_rect(0, 0, 12, 8)), [turn(_rect(3, 2, 5, 4.3))], size=0.5)
        assert mesh.triangles == 0
        for cell in mesh.cells:
            p = [mesh.points[k] for k in cell]
            assert math.dist(p[0], p[2]) == pytest.approx(math.dist(p[1], p[3]), rel=1e-6)


def test_fixed_points_and_lines_are_followed() -> None:
    column, beam = (4.13, 3.07), ((0.0, 1.0), (8.0, 5.0))
    mesh = mesh_plan(_rect(0, 0, 8, 6), size=0.5, fixed=[column, (20.0, 0.0)], lines=[beam])
    assert min(math.dist(column, p) for p in mesh.points) < 1e-9
    assert max(p[0] for p in mesh.points) == 8.0  # a point off the slab is ignored
    # The beam is a chain of cell edges: its length is that of the edges lying on it.
    length = 0.0
    for a, b in _edges(mesh):
        p, q = mesh.points[a], mesh.points[b]
        if all(abs(x * 0.5 + 1.0 - y) < 1e-6 for x, y in (p, q)):
            length += math.dist(p, q) / 2.0  # both cells beside it
    assert length == pytest.approx(math.dist(*beam))


def test_a_line_is_followed_only_on_the_slab() -> None:
    mesh = mesh_plan(
        _rect(0, 0, 8, 6), [_rect(3, 2, 5, 4)], size=0.5, lines=[((-2.0, 3.0), (10.0, 3.0))]
    )
    assert mesh.area == pytest.approx(44.0)
    assert mesh.triangles == 0


def test_the_edge_of_a_shell_that_stays_gets_no_joint() -> None:
    mesh = mesh_plan(_rect(0, 0, 4, 4), size=0.5, whole_lines=[((0.0, 0.0), (2.0, 0.0))])
    on_edge = sorted(p[0] for p in mesh.points if abs(p[1]) < 1e-9)
    assert on_edge[:3] == pytest.approx([0.0, 2.0, 2.5])
    assert mesh.area == pytest.approx(16.0)


def test_the_same_input_gives_the_same_mesh() -> None:
    outline, openings = CASES["L with a round opening"]
    assert mesh_plan(outline, openings, size=0.4) == mesh_plan(outline, openings, size=0.4)


@pytest.mark.parametrize(
    ("outline", "openings", "size", "message"),
    [
        ([(0, 0), (1, 0)], [], 0.5, "three points"),
        ([(0, 0), (4, 4), (4, 0), (0, 4)], [], 0.5, "crosses"),
        (_rect(0, 0, 4, 4), [_rect(3, 1, 5, 2)], 0.5, "notch"),
        (_rect(0, 0, 4, 4), [_rect(6, 1, 7, 2)], 0.5, "outside"),
        (_rect(0, 0, 9, 9), [_rect(1, 1, 4, 4), _rect(3, 3, 6, 6)], 0.5, "one opening"),
        (_rect(0, 0, 9, 9), [_rect(1, 1, 6, 6), _rect(3, 3, 4, 4)], 0.5, "inside the other"),
        (_rect(0, 0, 4, 4), [], 0.0, "positive"),
        (_rect(0, 0, 4, 4), [], 0.001, "larger cell size"),
        ([(0, 0), (4, 0), (float("nan"), 4)], [], 0.5, "not a number"),
    ],
)
def test_what_cannot_be_meshed_is_refused(outline, openings, size, message) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(PlanMeshError, match=message):
        mesh_plan(outline, openings, size=size)
