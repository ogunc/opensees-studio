"""Reading influence lines out of an influence-line run, and a vehicle's extremes.

An :class:`~opensees_studio.services.results.InfluenceLineResults` holds every
response at every stop. :func:`influence_line` picks one of them — a joint's
displacement, a support's reaction, or a member's end force in the force
diagram's sign convention (end j reversed, as everywhere a diagram is drawn) —
and scales it to a **unit** load acting in the sense of the case's load, so an
axle of ``P`` produces ``P`` times it. :func:`vehicle_envelope` hands that line
to :func:`core.influence.moving_load_envelope`, and :func:`hl93_envelope` to
the HL-93 load of AASHTO LRFD (:mod:`core.bridges.aashto_lrfd`) in the
project's units, and :func:`maintenance_vehicle_envelope` to the H5 or H10
maintenance vehicle of the AASHTO pedestrian bridge Guide
(:mod:`core.bridges.pedestrian`).

No Qt. OpenSees is not needed: the results come in.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Literal

import numpy as np

from opensees_studio.core.bridges import aashto_lrfd, pedestrian
from opensees_studio.core.influence import MovingLoadEnvelope, moving_load_envelope
from opensees_studio.core.plane import dof_indices
from opensees_studio.core.units import metres_per_unit, newtons_per_unit
from opensees_studio.services.element_forces import AXIAL_SIGN
from opensees_studio.services.results import InfluenceLineResults

Quantity = Literal["displacement", "reaction", "force"]

#: Member force component → localForce index at end i (3D, 2D); end j adds 6 / 3.
FORCE_COMPONENTS: dict[str, tuple[int, int | None]] = {
    "N": (0, 0),
    "V2": (1, 1),
    "V3": (2, None),
    "T": (3, None),
    "M2": (4, None),
    "M3": (5, 2),
}


def influence_line(
    project: Any,
    results: InfluenceLineResults,
    quantity: Quantity,
    target: int,
    component: str,
    *,
    end: Literal["i", "j"] = "i",
) -> np.ndarray:
    """One response at every stop, for a unit load in the sense of the case's load.

    ``component`` is a DOF label of the model (``Ux``, ``Uz``, ``Ry`` …) for a
    displacement or a reaction, and one of :data:`FORCE_COMPONENTS` for a
    member force.

    Raises:
        KeyError: the joint, member or component has no result.
    """
    scale = 1.0 / abs(results.load)
    if quantity in ("displacement", "reaction"):
        table = results.node_disp if quantity == "displacement" else results.node_reaction
        if target not in table:
            raise KeyError(f"Joint {target} has no result.")
        labels = dof_labels(project)
        if component not in labels:
            raise KeyError(f"{component} is not a DOF of this model ({', '.join(labels)}).")
        return np.asarray(table[target][:, labels.index(component)], dtype=float) * scale
    if target not in results.element_forces:
        raise KeyError(f"Member {target} has no end forces.")
    forces = np.asarray(results.element_forces[target], dtype=float)
    three_d = forces.shape[1] >= 12
    index = FORCE_COMPONENTS.get(component, (None, None))[0 if three_d else 1]
    if index is None:
        raise KeyError(f"{component} is not a force of a {'3D' if three_d else '2D'} member.")
    # The diagram's sign: tension positive, and OpenSees reports end j's force with
    # the opposite sense (services.element_forces.diagram_sign).
    sign = AXIAL_SIGN if component == "N" else 1.0
    if end == "i":
        return sign * forces[:, index] * scale
    offset = 6 if three_d else 3
    return -sign * forces[:, index + offset] * scale


def dof_labels(project: Any) -> list[str]:
    names = ("Ux", "Uy", "Uz", "Rx", "Ry", "Rz")
    return [names[slot] for slot in dof_indices(project.ndm, project.ndf)]


def vehicle_envelope(
    results: InfluenceLineResults, line: Sequence[float] | np.ndarray, axles: Sequence[Any]
) -> MovingLoadEnvelope:
    """The extremes of ``line`` (a unit influence line) under ``axles``, both ways."""
    return moving_load_envelope(results.distances, line, axles)


def hl93_envelope(
    project: Any,
    results: InfluenceLineResults,
    line: Sequence[float] | np.ndarray,
    *,
    lanes: int = 1,
    im: float = 0.33,
    negative_moment: bool = False,
) -> tuple[aashto_lrfd.LiveLoadEnvelope, float]:
    """The HL-93 extremes of ``line`` (a unit influence line) in the project's units.

    One lane by Art. 3.6.1.3.1 (:func:`core.bridges.aashto_lrfd.hl93_envelope`),
    then times ``lanes`` and the multiple presence factor of ``lanes`` loaded
    lanes, as if every lane loaded this line alike (a line model of the whole
    deck). Returns the one-lane envelope and that factor ``lanes · m``.

    Raises:
        ValueError: the case's load is not a downward unit load along Z, the
            sense the axles act in.
    """
    if results.direction != "Z" or results.load >= 0.0:
        raise ValueError("HL-93 acts downward: the case's load must be negative along Z.")
    metres = metres_per_unit(project.meta.units)
    newtons = newtons_per_unit(project.meta.units)
    env = aashto_lrfd.hl93_envelope(
        np.asarray(results.distances, dtype=float) * metres,
        np.asarray(line, dtype=float),
        im=im,
        negative_moment=negative_moment,
    )
    one_lane = aashto_lrfd.LiveLoadEnvelope(
        maximum=env.maximum / newtons,
        minimum=env.minimum / newtons,
        governs_maximum=env.governs_maximum,
        governs_minimum=env.governs_minimum,
    )
    return one_lane, lanes * aashto_lrfd.multiple_presence(lanes)


def maintenance_vehicle_envelope(
    project: Any,
    results: InfluenceLineResults,
    line: Sequence[float] | np.ndarray,
    vehicle: str,
) -> MovingLoadEnvelope:
    """The extremes of ``line`` under the maintenance vehicle ``vehicle`` (H5 or H10).

    AASHTO Guide Specifications for Pedestrian Bridges Art. 3.2: one vehicle
    (axles 0.2 W and 0.8 W, 14 ft apart), no dynamic load allowance; the result
    is unfactored, in the project's units. It enters Strength I only, never
    together with the pedestrian load.

    Raises:
        ValueError: the case's load is not a downward unit load along Z.
        KeyError: ``vehicle`` is not one of Table 3.2-1.
    """
    if results.direction != "Z" or results.load >= 0.0:
        raise ValueError(
            "The maintenance vehicle acts downward: the case's load must be negative along Z."
        )
    metres = metres_per_unit(project.meta.units)
    newtons = newtons_per_unit(project.meta.units)
    axles = [
        aashto_lrfd.Axle(a.load / newtons, a.offset / metres)
        for a in pedestrian.vehicle_named(vehicle).axles
    ]
    return vehicle_envelope(results, line, axles)
