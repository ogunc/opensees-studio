"""End forces of a corotational truss, in the layout a ``truss`` gives.

``corotTruss`` answers no ``localForce``; its ``eleForce`` is global, so taking
it in its place put the global X component where the axial force belongs. Its
``axialForce`` is the force along the bar in its current position, and this
module lays it out as ``truss`` lays out ``localForce``: ``[-N, 0, N, 0]`` in 2D
and ``[-N, 0, 0, N, 0, 0]`` in 3D (tension positive), which is what the result
viewers read for a truss element.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np

from opensees_studio.core import CorotTrussElement


def corot_truss_ids(project: Any) -> frozenset[int]:
    """The ids of the corotational trusses of ``project``."""
    return frozenset(el.id for el in project.elements if isinstance(el, CorotTrussElement))


def truss_layout(axial: Any, ndm: int) -> np.ndarray:
    """``[-N, 0, (0,) N, 0, (0)]`` for an axial force or a column of them (one row each)."""
    n = np.atleast_1d(np.asarray(axial, dtype=float))
    out = np.zeros((n.size, 2 * ndm))
    out[:, 0] = -n
    out[:, ndm] = n
    return out


def element_end_forces(ops: Any, element_id: int, corot_ids: frozenset[int], ndm: int) -> Any:
    """``localForce`` when the element answers it, the axial layout for a corotational truss,
    else the global ``eleForce`` (a zeroLength element)."""
    try:
        forces = ops.eleResponse(element_id, "localForce")
    except Exception:
        forces = []
    if forces:
        return forces
    if element_id in corot_ids:
        return list(truss_layout(ops.eleResponse(element_id, "axialForce"), ndm)[0])
    return ops.eleForce(element_id)


def record_axial_forces(ops: Any, stage: Path, ids: list[int], precision: int) -> Path | None:
    """One recorder of the axial force of the bars ``ids`` (time first); None without bars."""
    if not ids:
        return None
    path = stage / "elements_axialForce.out"
    ops.recorder(
        "Element", "-file", str(path), "-precision", precision, "-time", "-ele", *ids, "axialForce"
    )
    return path


def axial_histories(table: np.ndarray, ids: list[int], ndm: int) -> dict[int, np.ndarray]:
    """Each bar's end-force history from the table of :func:`record_axial_forces`."""
    return {eid: truss_layout(table[:, 1 + k], ndm) for k, eid in enumerate(ids)}
