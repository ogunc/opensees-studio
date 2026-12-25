"""Plane and solid elements whose joints are given in the wrong order.

OpenSees takes the corners of a quad or a triangle counter-clockwise (in the X-Z plane, X to
the right and Z up) and those of a brick as the bottom face, counter-clockwise from above,
then the top one. It does not check it: given the other way round the element has a negative
area or volume, so a negative stiffness, and the solve ends with every displacement of the
wrong sign and no message. With two corners swapped the element crosses itself and the
result is only wrong. Check Model and Run ask here first.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import numpy as np

PLANE = ("Quad", "Tri31")
SOLID = ("Brick",)


def _corner_measures(kind: str, points: np.ndarray) -> np.ndarray:
    """Twice the area, or the volume, spanned by the edges at each corner: all positive when
    the joints go round the right way."""
    n = 4 if kind in SOLID else len(points)
    out = []
    for face in range(len(points) // n):
        for k in range(n):
            here = points[face * n + k]
            forward = points[face * n + (k + 1) % n] - here
            back = points[face * n + (k - 1) % n] - here
            if kind in SOLID:
                along = points[(1 - face) * n + k] - here
                out.append(float(np.dot(np.cross(forward, back), along)) * (1 - 2 * face))
            else:
                out.append(float(forward[0] * back[2] - forward[2] * back[0]))
    return np.asarray(out)


def order_problem(element: Any, points: Mapping[int, np.ndarray]) -> str | None:
    """What is wrong with the joints of ``element``, or None."""
    kind = element.type
    if kind not in PLANE + SOLID or any(n not in points for n in element.nodes):
        return None
    corners = np.array([points[n] for n in element.nodes], dtype=float)
    size = float(np.ptp(corners, axis=0).max())
    measures = _corner_measures(kind, corners)
    least = 1e-9 * size ** (3 if kind in SOLID else 2)
    if (measures > least).all():
        return None
    if (np.abs(measures) <= least).all():
        return (
            "has no "
            + ("volume" if kind in SOLID else "area")
            + ": its joints are in a line or a plane"
        )
    if (measures < -least).all():
        return "has its joints in the opposite order: it would deform against its loads"
    return "has its joints in an order that crosses itself, or a corner that folds inwards"


def turned_round(element: Any) -> tuple[int, ...]:
    """The joints of ``element`` for its mirror image, which a mirror turns the other way."""
    nodes = tuple(element.nodes)
    if element.type not in PLANE + SOLID:
        return nodes
    n = 4 if element.type in SOLID else len(nodes)
    faces = [nodes[k : k + n] for k in range(0, len(nodes), n)]
    return tuple(node for face in faces for node in (face[0], *reversed(face[1:])))


def order_hint(element: Any) -> str:
    if element.type in SOLID:
        return (
            "Give the bottom face counter-clockwise seen from above, then the top face in the "
            "same order."
        )
    return "Give the joints counter-clockwise, seen with X to the right and Z up."


def order_findings(project: Any) -> list[Any]:
    """The findings Analyze → Check Model lists."""
    from opensees_studio.core.model_check import Finding, Severity

    points = {n.id: np.asarray(n.coords, dtype=float) for n in project.nodes}
    return [
        Finding(
            Severity.ERROR,
            "joint_order",
            f"Element {element.id} ({element.type}) {problem}.",
            node_ids=tuple(element.nodes),
            element_ids=(element.id,),
            hint=order_hint(element),
        )
        for element in project.elements
        if (problem := order_problem(element, points)) is not None
    ]


__all__ = ["order_findings", "order_hint", "order_problem", "turned_round"]
