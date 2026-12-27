"""Accidental torsion of a response spectrum: a static torque on every floor.

The spectrum of a 3D model carries the torsion of the eccentricity the model
has. The *accidental* one (ASCE 7 §12.8.4.2 and NSCM 9.8: 5 % of the floor's
dimension across the load; RNC-07 Art. 32 d: 10 %) is applied statically, which
ASCE 7 §12.9.1.5 allows: the floor force along the excitation, combined over
the modes with the case's own rule, times ``ratio x L``, ``L`` the floor's
extent across the excitation. The absolute response to those torques is added to
the spectrum's peaks.

The floors and the way a torque reaches the model are the ones of the
equivalent lateral force generator (:mod:`core.equivalent_lateral`): the
project's storeys, or every elevation with mass; a moment at the diaphragm's
retained node, or forces shared by mass on a floor without one. The torques of
all the floors turn the same way, which is the unfavourable sense.

This module is part of ``core``: no Qt, no OpenSees.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

import numpy as np

from opensees_studio.core.equivalent_lateral import ElfLevel, ElfResult, floor_levels, nodal_forces
from opensees_studio.core.mass_source import effective_nodal_masses
from opensees_studio.core.plane import VERTICAL_AXIS
from opensees_studio.core.storeys import base_elevation, elevation_tolerance

if TYPE_CHECKING:
    from opensees_studio.core.project import Project

OFF_FLOOR_SHARE = 0.05
"""Share of the lateral mass off the floors above which the user is told."""


@dataclass(frozen=True)
class FloorTorque:
    """The accidental torque of one floor under one direction of excitation."""

    floor: str
    elevation: float
    force: float
    """Peak force of the floor along the excitation, combined over the modes."""
    eccentricity: float
    """``ratio x L``, a length."""
    torque: float
    """About the vertical axis, magnitude."""


def spectrum_floors(project: Project, direction: int) -> list[ElfLevel]:
    """The floors that take a torque under an excitation along DOF ``direction``, lowest first.

    Empty when there is none to take: a 2D model, or a direction other than X and Y.
    """
    if project.ndm != 3 or direction not in (1, 2):
        return []
    axis = direction - 1
    masses = effective_nodal_masses(project)
    base = base_elevation(project)
    out = []
    for level in floor_levels(project, masses, axis):
        mass = sum(float(masses[n][axis]) for n in level.nodes if n in masses)
        if mass > 0.0:
            out.append(
                ElfLevel(
                    level.name, level.elevation, level.elevation - base, mass, 0.0, level.nodes
                )
            )
    return out


def mass_off_floors(project: Project, direction: int, floors: Sequence[ElfLevel]) -> float:
    """Share (0..1) of the mass above the base along ``direction`` that is on no floor."""
    axis = direction - 1
    held = {n for floor in floors for n in floor.nodes}
    limit = base_elevation(project) + elevation_tolerance(project)
    total = off = 0.0
    masses = effective_nodal_masses(project)
    for node in project.nodes:
        mass = float(masses[node.id][axis]) if node.id in masses else 0.0
        if mass <= 0.0 or float(node.coords[VERTICAL_AXIS]) <= limit:
            continue
        total += mass
        if node.id not in held:
            off += mass
    return off / total if total > 0.0 else 0.0


def accidental_torques(
    project: Project,
    direction: int,
    floors: Sequence[ElfLevel],
    forces: Sequence[float],
    ratio: float,
) -> tuple[dict[int, np.ndarray], list[FloorTorque]]:
    """Nodal loads (6 global components) of the torques ``force x ratio x L``, and their table.

    ``forces`` is the peak force of each of ``floors`` along ``direction``. The
    loads have no resultant force, only a moment about the vertical axis.
    """
    axis = direction - 1
    across = 1 - axis
    masses = effective_nodal_masses(project)
    coords: Mapping[int, np.ndarray] = {
        n.id: np.asarray(n.coords, dtype=float) for n in project.nodes
    }
    total: dict[int, np.ndarray] = {}
    table: list[FloorTorque] = []
    for floor, force in zip(floors, forces, strict=True):
        level = ElfLevel(
            floor.name, floor.elevation, floor.height, floor.weight, abs(float(force)), floor.nodes
        )
        result = ElfResult("", axis, 0.0, floor.weight, 0.0, level.force, [level])
        centred = nodal_forces(project, result, 0, ratio, masses=masses)
        moved = nodal_forces(project, result, 1, ratio, masses=masses)
        moment = 0.0
        for nid, vector in moved.items():
            load = np.asarray(vector) - np.asarray(centred.get(nid, np.zeros(6)))
            if not np.any(load):
                continue
            total[nid] = total.get(nid, np.zeros(6)) + load
            x, y = coords[nid][0], coords[nid][1]
            moment += x * load[1] - y * load[0] + load[5]
        width = [float(coords[n][across]) for n in floor.nodes if n in coords]
        table.append(
            FloorTorque(
                floor=floor.name,
                elevation=floor.elevation,
                force=level.force,
                eccentricity=ratio * (max(width) - min(width)) if width else 0.0,
                torque=abs(float(moment)),
            )
        )
    return total, table


__all__ = [
    "OFF_FLOOR_SHARE",
    "FloorTorque",
    "accidental_torques",
    "mass_off_floors",
    "spectrum_floors",
]
