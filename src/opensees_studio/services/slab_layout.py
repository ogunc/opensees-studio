"""Design strips and columns of a slab laid out from its column grid (ACI 318-19 8.4.1.5).

The columns are the vertical frame members that end at the slab's elevation.
Their X and Y coordinates make the column lines; along each line runs a column
strip ``min(l1, l2)/4`` wide on each side (``l2`` the spacing to the next line
on that side, ``l1`` the spans along the strip), and between two lines a
middle strip fills the rest. A column on the first or last line of a direction
is at a free edge in that direction; on both, it is a corner.

No Qt, no OpenSees.
"""

from __future__ import annotations

import itertools
from typing import Any, Literal

import numpy as np

from opensees_studio.core.design.slab_model import SlabColumnSpec, SlabStripSpec
from opensees_studio.core.storeys import elevation_tolerance


def _lines(values: list[float], tol: float) -> list[float]:
    lines: list[float] = []
    for v in sorted(values):
        if not lines or v - lines[-1] > tol:
            lines.append(v)
    return lines


def slab_columns(project: Any, elevation: float) -> dict[int, tuple[float, float]]:
    """Joint id → plan position of every column top (or bottom) at ``elevation``."""
    tol = elevation_tolerance(project)
    coords = {n.id: np.asarray(n.coords, dtype=float) for n in project.nodes}
    out: dict[int, tuple[float, float]] = {}
    for element in project.elements:
        nodes = tuple(element.nodes)
        if len(nodes) != 2:
            continue
        a, b = coords[nodes[0]], coords[nodes[1]]
        axis = b - a
        length = float(np.linalg.norm(axis))
        if length == 0.0 or abs(axis[2]) / length < 0.9:
            continue
        for nid, point in ((nodes[0], a), (nodes[1], b)):
            if abs(point[2] - elevation) <= tol:
                out[nid] = (float(point[0]), float(point[1]))
    return out


def auto_layout(
    project: Any, elevation: float, column_size: float
) -> tuple[list[SlabStripSpec], list[SlabColumnSpec]]:
    """Strips along every column line and between them, and every column."""
    columns = slab_columns(project, elevation)
    if not columns:
        return [], []
    tol = elevation_tolerance(project)
    xs = _lines([p[0] for p in columns.values()], tol)
    ys = _lines([p[1] for p in columns.values()], tol)
    strips: list[SlabStripSpec] = []
    for direction, along, across in (("X", xs, ys), ("Y", ys, xs)):
        if len(along) < 2:
            continue
        span = min(b - a for a, b in itertools.pairwise(along))
        start, end = along[0], along[-1]

        def point(s: float, c: float, d: str = direction) -> tuple[float, float]:
            return (s, c) if d == "X" else (c, s)

        halves: list[tuple[float, float]] = []
        for k, line in enumerate(across):
            below = line - across[k - 1] if k > 0 else 0.0
            above = across[k + 1] - line if k + 1 < len(across) else 0.0
            # Left of a strip along +X is +Y; along +Y it is -X.
            side_plus = min(span, above) / 4.0 if above else 0.0
            side_minus = min(span, below) / 4.0 if below else 0.0
            left, right = (side_plus, side_minus) if direction == "X" else (side_minus, side_plus)
            halves.append((side_minus, side_plus))
            strips.append(
                SlabStripSpec(
                    name=f"CS {direction} {k + 1}",
                    start=point(start, line),
                    end=point(end, line),
                    width_left=left,
                    width_right=right,
                    kind="column",
                )
            )
        for k in range(len(across) - 1):
            low = across[k] + halves[k][1]
            high = across[k + 1] - halves[k + 1][0]
            if high - low <= tol:
                continue
            middle = (low + high) / 2.0
            strips.append(
                SlabStripSpec(
                    name=f"MS {direction} {k + 1}",
                    start=point(start, middle),
                    end=point(end, middle),
                    width_left=(high - low) / 2.0,
                    width_right=(high - low) / 2.0,
                    kind="middle",
                )
            )
    specs: list[SlabColumnSpec] = []
    for nid, (x, y) in sorted(columns.items()):
        edge_x = len(xs) > 1 and (abs(x - xs[0]) <= tol or abs(x - xs[-1]) <= tol)
        edge_y = len(ys) > 1 and (abs(y - ys[0]) <= tol or abs(y - ys[-1]) <= tol)
        position: Literal["interior", "edge_x", "edge_y", "corner"] = (
            "corner"
            if edge_x and edge_y
            else "edge_x"
            if edge_x
            else "edge_y"
            if edge_y
            else "interior"
        )
        specs.append(
            SlabColumnSpec(node_id=nid, c_x=column_size, c_y=column_size, position=position)
        )
    return strips, specs


__all__ = ["auto_layout", "slab_columns"]
