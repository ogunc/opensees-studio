"""Geometry of a quadrilateral fibre patch (``patch quad``), without OpenSees.

:func:`quad_problem` is the check a :class:`~opensees_studio.core.sections.QuadPatch`
runs on its corners. :func:`quad_cells` cuts a patch into fibres the way OpenSees'
``QuadPatch`` and ``QuadCell`` do: the patch is the bilinear image of the square
[-1, 1]², cut into ``n_ij`` by ``n_jk`` equal squares, J-K outer and I-J inner;
each cell is the quadrilateral of its four mapped corners, with the area and the
centroid of the two triangles I-J-K and I-K-L. ``tests/integration`` compares the
fibres with the ones OpenSeesPy reports, fibre by fibre.

No Qt, no OpenSees.
"""

from __future__ import annotations

from collections.abc import Sequence

Point = tuple[float, float]


def _cross(o: Point, a: Point, b: Point) -> float:
    return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])


def _segments_cross(p1: Point, p2: Point, q1: Point, q2: Point) -> bool:
    """The open segments p1-p2 and q1-q2 cross at one interior point."""
    d1, d2 = _cross(q1, q2, p1), _cross(q1, q2, p2)
    d3, d4 = _cross(p1, p2, q1), _cross(p1, p2, q2)
    return d1 * d2 < 0.0 and d3 * d4 < 0.0


def quad_problem(corners: Sequence[Point]) -> str:
    """Why four corners I, J, K, L do not make a patch; ``""`` when they do."""
    pts = [(float(y), float(z)) for y, z in corners]
    if len(pts) != 4:
        return "A quadrilateral patch has four corners."
    if _segments_cross(pts[0], pts[1], pts[2], pts[3]) or _segments_cross(
        pts[1], pts[2], pts[3], pts[0]
    ):
        return "The corners of the quadrilateral patch cross: give them in order around it."
    area = 0.5 * sum(
        pts[a][0] * pts[(a + 1) % 4][1] - pts[(a + 1) % 4][0] * pts[a][1] for a in range(4)
    )
    scale = max(max(abs(y), abs(z)) for y, z in pts)
    if area == 0.0 or abs(area) <= 1e-12 * max(scale * scale, 1e-300):
        return "The quadrilateral patch has no area."
    if area < 0.0:
        return (
            "The corners of the quadrilateral patch turn clockwise; "
            "give them counter-clockwise (I, J, K, L), as OpenSees reads them."
        )
    for a in range(4):
        if _cross(pts[a - 1], pts[a], pts[(a + 1) % 4]) < -1e-12 * scale * scale:
            return "The quadrilateral patch has a re-entrant corner; split it in two."
    return ""


def _mapped(corners: Sequence[Point], xi: float, eta: float) -> Point:
    n = (
        (1.0 - xi) * (1.0 - eta) / 4.0,
        (1.0 + xi) * (1.0 - eta) / 4.0,
        (1.0 + xi) * (1.0 + eta) / 4.0,
        (1.0 - xi) * (1.0 + eta) / 4.0,
    )
    y = 0.0
    z = 0.0
    for s in range(4):
        y += n[s] * corners[s][0]
        z += n[s] * corners[s][1]
    return y, z


def quad_cells(corners: Sequence[Point], n_ij: int, n_jk: int) -> list[tuple[float, float, float]]:
    """``(y, z, area)`` of each fibre of a quadrilateral patch, in OpenSees' order."""
    d_xi = 2.0 / n_ij
    d_eta = 2.0 / n_jk
    out: list[tuple[float, float, float]] = []
    for j in range(n_jk):
        for i in range(n_ij):
            xi0, xi1 = -1.0 + d_xi * i, -1.0 + d_xi * (i + 1)
            eta0, eta1 = -1.0 + d_eta * j, -1.0 + d_eta * (j + 1)
            p0 = _mapped(corners, xi0, eta0)
            p1 = _mapped(corners, xi1, eta0)
            p2 = _mapped(corners, xi1, eta1)
            p3 = _mapped(corners, xi0, eta1)
            a1 = _cross(p0, p1, p2) / 2.0
            a2 = _cross(p0, p2, p3) / 2.0
            area = a1 + a2
            y = (a1 * (p0[0] + p1[0] + p2[0]) + a2 * (p0[0] + p2[0] + p3[0])) / 3.0 / area
            z = (a1 * (p0[1] + p1[1] + p2[1]) + a2 * (p0[1] + p2[1] + p3[1])) / 3.0 / area
            out.append((y, z, area))
    return out
