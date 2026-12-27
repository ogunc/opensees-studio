"""Shear and face moments of SMF beams at their plastic hinges (AISC 358-22 2.4).

A beam of a special moment frame develops ``Mpr`` at a plastic hinge at each
end. The shear at the hinge is

    Vh = 2 Mpr / Lh + Vgravity                         AISC 358 Eq. 2.4-3

where ``Lh`` is the distance between the hinges, ``L - dc1/2 - dc2/2 - 2 Sh``
(the beam's centre-line length less half the depth of each column and the
hinge offset ``Sh`` at each end), and ``Vgravity`` is the shear at the hinge
under ``1.2D + 0.5L + 0.2S``. The face moment is ``Mf = Mpr + Vh Sh``
(Eq. 2.4-4); the panel zone takes the sum of the face moments of the beams of
a joint (AISC 341-22 E3.6e.1), the column-beam moment ratio projects them to
the column centre line (E3.4a).

Gravity is read from the analysis: the static cases whose name gives role D,
L or S (``DEAD``, ``LIVE``, ``SNOW``) with 1.2, 0.5 and 0.2, at the hinge's
own station. No Qt, no OpenSees.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from opensees_studio.core.analysis import StaticCase
from opensees_studio.core.combinations import guess_load_role
from opensees_studio.services.steel_demands import _GRID, Alternative, Field

#: AISC 358-22 Eq. 2.4-3: the factors of ``1.2D + f1 L + 0.2S`` (f1 = 0.5).
GRAVITY_FACTORS: dict[str, float] = {"D": 1.2, "L": 0.5, "S": 0.2}


def gravity_alternative(project: Any, fields: Field | dict[int, Field]) -> Alternative:
    """``1.2D + 0.5L + 0.2S`` over the static cases with results, by their role."""
    out: Alternative = {}
    for case in project.analyses:
        if not isinstance(case, StaticCase) or case.id not in fields:
            continue
        factor = GRAVITY_FACTORS.get(guess_load_role(case.name or "") or "")
        if factor is not None:
            out[case.id] = factor
    return out


def shear_at(
    fields: dict[int, Field],
    alternative: Alternative,
    element: Any,
    node_id: int,
    distance: float,
    length: float,
    component: str = "V2",
) -> float:
    """The shear ``component`` of ``alternative`` at ``distance`` from ``node_id`` along ``element``.

    The sign is the one of the diagram, measured from the element's first node.
    ``component`` is the beam's strong-axis shear (``V2`` in 2D, ``V2`` or ``V3`` in 3D).
    """
    if length <= 0.0:
        return 0.0
    along = min(max(distance / length, 0.0), 1.0)
    if element.nodes[0] != node_id:
        along = 1.0 - along
    total = 0.0
    for cid, factor in alternative.items():
        values = fields.get(cid, {}).get(component, {}).get(element.id)
        if values is not None:
            total += factor * float(np.interp(along, _GRID, values))
    return total


def hinge_length(length: float, dc_near: float, dc_far: float, sh: float) -> float:
    """``Lh``: the distance between the plastic hinges, never below a tiny length."""
    return max(length - 0.5 * (dc_near + dc_far) - 2.0 * sh, 1e-9)


def gravity_shear_at_hinge(
    fields: dict[int, Field],
    gravity: Alternative,
    element: Any,
    node_id: int,
    *,
    length: float,
    dc_near: float,
    sh: float,
    component: str = "V2",
) -> float:
    """``|Vgravity|`` at the hinge next to ``node_id`` (``dc/2 + Sh`` from the node)."""
    if not gravity:
        return 0.0
    distance = 0.5 * dc_near + sh
    return abs(shear_at(fields, gravity, element, node_id, distance, length, component))


def hinge_shear(
    mpr: float,
    *,
    length: float,
    dc_near: float,
    dc_far: float,
    sh: float,
    gravity_near: float,
    gravity_far: float = 0.0,
) -> float:
    """Eq. 2.4-3: ``2 Mpr / Lh`` plus the larger gravity shear of the two hinges.

    The seismic and gravity shears add at one end and subtract at the other;
    Vh is the larger value (the AISC 358 user note).
    """
    lh = hinge_length(length, dc_near, dc_far, sh)
    return 2.0 * mpr / lh + max(abs(gravity_near), abs(gravity_far))


def column_depth_at(
    members: dict[int, tuple[Any, str, float, float]], project: Any, node_id: int
) -> float:
    """The depth of the deepest I-shaped column at ``node_id`` (0 without one)."""
    depths = [
        depth
        for element in project.elements
        if node_id in getattr(element, "nodes", ())
        for _shape, role, _length, depth in [members.get(element.id, (None, "", 0.0, 0.0))]
        if role == "column"
    ]
    return max(depths, default=0.0)


def mechanism_column_shear(sum_mf: float, column_lengths: list[float]) -> float:
    """The column shear that balances the face moments of a joint.

    With the inflection points at mid-height, ``Vc (ht + hb) / 2 = sum Mf`` at an
    intermediate joint and ``Vc hb / 2 = sum Mf`` at the roof, the ``Vc`` that
    AISC 341 E3.6e subtracts from ``sum Mf / (db - tbf)`` (SEAOC Vol. 4 p. 33).
    """
    height = sum(length for length in column_lengths if length > 0.0)
    if height <= 0.0:
        return 0.0
    return 2.0 * sum_mf / height
