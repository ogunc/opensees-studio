"""Footings, pile caps and pedestals as prisms to draw (project units), under the supports.

The 3D view draws every saved footing (isolated and combined), pile cap and
pedestal from these solids: a pedestal runs from the support down to the top of
the footing, the footing ``thickness`` below that. A pile is a stub of
``PILE_STUB`` diameters, its real length being unknown here. Pure geometry: no
Qt, no VTK.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

PILE_STUB = 6.0
"""Drawn length of a pile, in diameters."""


@dataclass(frozen=True)
class FootingSolid:
    """A box or a prism to draw (project units)."""

    kind: str
    """``footing`` (a pile cap too), ``pedestal`` or ``pile``."""
    x: tuple[float, float]
    y: tuple[float, float]
    z: tuple[float, float]
    label: str = ""
    outline: tuple[tuple[float, float], ...] = ()
    """Plan of the prism; empty for the box of ``x`` and ``y``."""


def _prism(
    kind: str, outline: list[tuple[float, float]], z: tuple[float, float], label: str = ""
) -> FootingSolid:
    xs, ys = zip(*outline, strict=True)
    return FootingSolid(
        kind, (min(xs), max(xs)), (min(ys), max(ys)), z, label, outline=tuple(outline)
    )


def _cap_solids(design: Any, support: tuple[float, float, float]) -> list[FootingSolid]:
    """A pile cap, its pedestal and the stubs of its piles."""
    x, y, z = support
    top = z + design.thickness if design.support_at_base else z - design.pedestal_height
    bottom = top - design.thickness
    ox, oy = x - design.offset_x, y - design.offset_y
    out = [
        _prism(
            "footing",
            [(ox + px, oy + py) for px, py in design.polygon()],
            (bottom, top),
            f"Node {design.node_id}",
        )
    ]
    if design.pedestal_height > 0.0:
        out.append(
            FootingSolid(
                "pedestal",
                (x - design.column_x / 2.0, x + design.column_x / 2.0),
                (y - design.column_y / 2.0, y + design.column_y / 2.0),
                (top, top + design.pedestal_height),
            )
        )
    half = design.pile_size / 2.0
    if design.pile_shape == "round":
        angles = [2.0 * math.pi * k / 16 for k in range(16)]
        section = [(half * math.cos(a), half * math.sin(a)) for a in angles]
    else:
        section = [(-half, -half), (half, -half), (half, half), (-half, half)]
    out += [
        _prism(
            "pile",
            [(ox + px + sx, oy + py + sy) for sx, sy in section],
            (bottom - PILE_STUB * design.pile_size, bottom),
        )
        for px, py in design.piles
    ]
    return out


def footing_solids(project: Any, settings: Any) -> list[FootingSolid]:
    """The saved footings, pile caps and their pedestals under the supports."""
    if settings is None:
        return []
    nodes = {n.id: n.coords for n in project.nodes}
    out: list[FootingSolid] = []
    skip = {n for c in settings.combined_footings for n in c.node_ids}
    skip |= {c.node_id for c in settings.pile_caps}
    for cap in settings.pile_caps:
        if cap.node_id in nodes:
            x, y, z = (float(v) for v in nodes[cap.node_id][:3])
            out += _cap_solids(cap, (x, y, z))
    for d in settings.footings:
        if d.node_id not in nodes or d.node_id in skip:
            continue
        x, y, z = (float(v) for v in nodes[d.node_id][:3])
        top = z - d.pedestal_height
        cx, cy = x - d.offset_x, y - d.offset_y
        out.append(
            FootingSolid(
                "footing",
                (cx - d.length_x / 2.0, cx + d.length_x / 2.0),
                (cy - d.width_y / 2.0, cy + d.width_y / 2.0),
                (top - d.thickness, top),
                f"Node {d.node_id}",
            )
        )
        if d.pedestal_height > 0.0:
            out.append(
                FootingSolid(
                    "pedestal",
                    (x - d.column_x / 2.0, x + d.column_x / 2.0),
                    (y - d.column_y / 2.0, y + d.column_y / 2.0),
                    (top, z),
                )
            )
    for c in settings.combined_footings:
        cols = [col for col in c.columns if col.node_id in nodes]
        if not cols:
            continue
        top = min(float(nodes[col.node_id][2]) - col.pedestal_height for col in cols)
        out.append(
            FootingSolid(
                "footing",
                (c.center_x - c.length_x / 2.0, c.center_x + c.length_x / 2.0),
                (c.center_y - c.width_y / 2.0, c.center_y + c.width_y / 2.0),
                (top - c.thickness, top),
                c.name,
            )
        )
        for col in cols:
            x, y, z = (float(v) for v in nodes[col.node_id][:3])
            if z > top:
                out.append(
                    FootingSolid(
                        "pedestal",
                        (x - col.column_x / 2.0, x + col.column_x / 2.0),
                        (y - col.column_y / 2.0, y + col.column_y / 2.0),
                        (top, z),
                    )
                )
    return out
