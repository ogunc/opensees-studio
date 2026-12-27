"""The capacity-limited seismic load effect of an SCBF (AISC 341-22 F2.3), from one analysis.

F2.3 asks for the forces in the columns, beams and connections when every brace
reaches its expected strength: (a) every brace at its expected strength in
tension or compression, (b) the braces in compression at their post-buckling
strength. Multiplying the whole seismic field by the largest ``expected /
analysis`` ratio (set by a lightly loaded brace near the roof) multiplies every
column by the roof's ratio, far more than the mechanism can deliver.

Columns are found by statics, as SEAOC 2012 SSDM Vol. 4 Example 2 does (Tables
2-8 and 2-9): each brace pulls (tension) or pushes (compression) the joints at
its ends with its expected force; the vertical component at a column joint goes
down that column line, the one at a beam joint (a chevron or two-storey X)
reaches the columns at the ends of the beam line by the lever rule (simply
supported beams). A column's axial force is the sum of what reaches its line at
and above its top. Its moments and shears keep the analysis value (exception
(a) of F2.3 lets the flexure from drift be neglected).

A beam line (the beams of one level of a frame, end to end) takes the axial
force of statics too: the horizontal components of the expected brace forces
at its joints enter the line, and the diaphragm takes their sum back spread
evenly along it (SEAOC Vol. 4 p. 60, "474 kips / 3 per beam"). The moments and
shears of a beam take the largest ratio of the braces at its joints (at least
1); the unbalanced vertical load of a V or inverted-V beam under analysis (b)
is not added.

The result is a field of its own (a pseudo case) that the member check adds to
the gravity terms of the load set. No Qt, no OpenSees.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import numpy as np

from opensees_studio.core.plane import VERTICAL_AXIS
from opensees_studio.services.steel_demands import Alternative, Field


def seismic_field(
    fields: Mapping[int, Field], seismic: Alternative, element_ids: list[int]
) -> Field:
    """The seismic terms of one load set summed into one field."""
    out: Field = {}
    for cid, factor in seismic.items():
        for component, values in fields.get(cid, {}).items():
            target = out.setdefault(component, {})
            for eid in element_ids:
                array = values.get(eid)
                if array is None:
                    continue
                target[eid] = target.get(eid, 0.0) + factor * np.asarray(array, dtype=float)
    return out


def _beam_reactions(
    project: Any,
    node: int,
    force: float,
    roles: Mapping[int, str],
    column_nodes: set[int],
) -> list[tuple[int, float]]:
    """``force`` at a beam joint split to the column joints at the ends of its beam line."""
    coords = {n.id: np.asarray(n.coords, dtype=float) for n in project.nodes}
    beams = [e for e in project.elements if roles.get(e.id) == "beam" and node in e.nodes[:2]]
    ends: list[tuple[int, float]] = []
    for beam in beams:
        previous, current = node, beam.nodes[1] if beam.nodes[0] == node else beam.nodes[0]
        distance = float(np.linalg.norm(coords[current] - coords[previous]))
        seen = {node}
        while current not in column_nodes:
            seen.add(current)
            following = [
                e
                for e in project.elements
                if roles.get(e.id) == "beam"
                and current in e.nodes[:2]
                and previous not in e.nodes[:2]
            ]
            if not following:
                break
            nxt = (
                following[0].nodes[1] if following[0].nodes[0] == current else following[0].nodes[0]
            )
            if nxt in seen:
                break
            distance += float(np.linalg.norm(coords[nxt] - coords[current]))
            previous, current = current, nxt
        if current in column_nodes:
            ends.append((current, distance))
    if len(ends) == 1:
        return [(ends[0][0], force)]
    if len(ends) >= 2:
        (left, a), (right, b) = ends[0], ends[1]
        span = a + b
        if span > 0.0:
            return [(left, force * b / span), (right, force * a / span)]
    return []


def column_axial(
    project: Any,
    forces: Mapping[int, float],
    roles: Mapping[int, str],
) -> dict[int, float]:
    """Column id → the axial force (tension positive) the brace ``forces`` give it by statics.

    ``forces`` maps each brace to its signed expected force, tension positive.
    """
    coords = {n.id: np.asarray(n.coords, dtype=float) for n in project.nodes}
    elements = {e.id: e for e in project.elements}
    columns = [eid for eid, role in roles.items() if role == "column"]
    column_nodes = {nid for eid in columns for nid in elements[eid].nodes[:2]}
    # Vertical force on each joint, positive upwards.
    lift: dict[int, float] = {}
    for eid, force in forces.items():
        a, b = elements[eid].nodes[0], elements[eid].nodes[1]
        length = float(np.linalg.norm(coords[b] - coords[a]))
        if length <= 0.0:
            continue
        for here, there in ((a, b), (b, a)):
            up = force * float(coords[there][VERTICAL_AXIS] - coords[here][VERTICAL_AXIS]) / length
            if here in column_nodes:
                lift[here] = lift.get(here, 0.0) + up
            else:
                for nid, share in _beam_reactions(project, here, up, roles, column_nodes):
                    lift[nid] = lift.get(nid, 0.0) + share
    out: dict[int, float] = {}
    for eid in columns:
        a, b = elements[eid].nodes[0], elements[eid].nodes[1]
        upper = b if coords[b][VERTICAL_AXIS] >= coords[a][VERTICAL_AXIS] else a
        lower = a if upper == b else b
        # The joints of the column line at and above its top.
        total = 0.0
        current, below = upper, lower
        seen = {lower}
        while current not in seen:
            seen.add(current)
            total += lift.get(current, 0.0)
            nxt = next(
                (
                    other
                    for cid in columns
                    if current in elements[cid].nodes[:2]
                    for other in elements[cid].nodes[:2]
                    if other != current
                    and coords[other][VERTICAL_AXIS] > coords[current][VERTICAL_AXIS]
                ),
                None,
            )
            if nxt is None:
                break
            below, current = current, nxt
        out[eid] = total
    del below
    return out


def _beam_lines(project: Any, roles: Mapping[int, str]) -> list[list[Any]]:
    """The beams joined end to end, one list per line."""
    beams = [e for e in project.elements if roles.get(e.id) == "beam"]
    by_node: dict[int, list[Any]] = {}
    for beam in beams:
        for nid in beam.nodes[:2]:
            by_node.setdefault(nid, []).append(beam)
    lines: list[list[Any]] = []
    seen: set[int] = set()
    for beam in beams:
        if beam.id in seen:
            continue
        line, stack = [], [beam]
        seen.add(beam.id)
        while stack:
            current = stack.pop()
            line.append(current)
            for nid in current.nodes[:2]:
                for other in by_node[nid]:
                    if other.id not in seen:
                        seen.add(other.id)
                        stack.append(other)
        lines.append(line)
    return lines


def beam_axial(
    project: Any,
    forces: Mapping[int, float],
    roles: Mapping[int, str],
    grid: np.ndarray,
) -> dict[int, np.ndarray]:
    """Beam id → axial force at the ``grid`` stations by statics of its beam line."""
    coords = {n.id: np.asarray(n.coords, dtype=float) for n in project.nodes}
    elements = {e.id: e for e in project.elements}
    pulls: dict[int, np.ndarray] = {}
    for eid, force in forces.items():
        a, b = elements[eid].nodes[0], elements[eid].nodes[1]
        vector = coords[b] - coords[a]
        length = float(np.linalg.norm(vector))
        if length <= 0.0:
            continue
        for here, sign in ((a, 1.0), (b, -1.0)):
            pulls[here] = pulls.get(here, np.zeros(3)) + sign * force * vector / length
    out: dict[int, np.ndarray] = {}
    for line in _beam_lines(project, roles):
        first = line[0]
        direction = coords[first.nodes[1]] - coords[first.nodes[0]]
        norm = float(np.linalg.norm(direction))
        if norm <= 0.0:
            continue
        direction = direction / norm
        nodes = {nid for beam in line for nid in beam.nodes[:2]}
        origin = coords[first.nodes[0]]
        position = {nid: float(np.dot(coords[nid] - origin, direction)) for nid in nodes}
        start, end = min(position.values()), max(position.values())
        span = end - start
        if span <= 0.0:
            continue
        along = sorted(
            (position[nid], float(np.dot(pulls[nid], direction))) for nid in nodes if nid in pulls
        )
        total = sum(h for _s, h in along)

        inside = np.clip(grid, 1e-6, 1.0 - 1e-6)
        for beam in line:
            si, sj = position[beam.nodes[0]], position[beam.nodes[1]]
            out[beam.id] = np.array(
                [_line_axial(si + t * (sj - si), along, total, start, span) for t in inside]
            )
    return out


def _line_axial(
    s: float, along: list[tuple[float, float]], total: float, start: float, span: float
) -> float:
    """Axial force (tension positive) at ``s`` of a beam line: what entered before it,
    less the diaphragm's even share, taken with the opposite sign."""
    entering = sum(h for p, h in along if p < s)
    return -(entering - total * (s - start) / span)


def node_factors(project: Any, ratios: Mapping[int, float]) -> dict[int, float]:
    """Joint → the largest ``r`` of the braces that end there (at least 1)."""
    elements = {e.id: e for e in project.elements}
    out: dict[int, float] = {}
    for eid, ratio in ratios.items():
        for nid in elements[eid].nodes[:2]:
            out[nid] = max(out.get(nid, 1.0), ratio, 1.0)
    return out


def capacity_field(
    project: Any,
    seismic: Field,
    forces: Mapping[int, float],
    ratios: Mapping[int, float],
    roles: Mapping[int, str],
) -> Field:
    """F2.3 for one load set and one analysis: the capacity-limited seismic field.

    ``forces`` maps each brace to its signed expected force (tension positive),
    ``ratios`` to ``expected / analysis force``; ``roles`` maps every frame
    element to ``column``, ``beam`` or ``brace``. Braces are left out (they are
    the fuse, checked against the analysis).
    """
    axial = column_axial(project, forces, roles)
    factors = node_factors(project, ratios)
    beams: dict[int, np.ndarray] | None = None
    elements = {e.id: e for e in project.elements}
    out: Field = {}
    for component, values in seismic.items():
        target: dict[int, np.ndarray] = {}
        for eid, array in values.items():
            role = roles.get(eid)
            if role is None or role == "brace":
                continue
            if role == "column":
                target[eid] = np.full_like(array, axial[eid]) if component == "N" else array
            elif component == "N" and role == "beam":
                if beams is None:
                    beams = beam_axial(project, forces, roles, np.linspace(0.0, 1.0, len(array)))
                target[eid] = beams.get(eid, array)
            else:
                factor = max(factors.get(nid, 1.0) for nid in elements[eid].nodes[:2])
                target[eid] = factor * array
        out[component] = target
    return out
