"""Shared builders of the SEAOC 2012 IBC SSDM Vol. 1 storey examples (Design Examples 12 to 44).

The manual's examples about torsion, drift and P-delta give a storey's
stiffness, displacements or shears and nothing about the members. These
builders turn those numbers into models whose analysis gives them back, so the
program's own storey checks (torsional irregularity, Ax, θ, drift) run on a
real result:

* A **resisting element** (a shear wall or a moment frame line) is one column
  per storey, its floor joints held against rotation (``Rx``, ``Ry``) so it
  works as a shear spring: its lateral stiffness is exactly ``12 E I / h³``
  and ``I = k h³ / (12 E)`` gives the stiffness ``k`` the example needs. In 3D
  the column bends only in the element's own plane; out of it its stiffness is
  a millionth (a wall has none), and its torsional constant is as small, so a
  floor's torsion is resisted only by the lever arms of the elements, as in the
  manual's hand calculations.
* A **floor** is a rigid diaphragm whose retained node, at the centre of mass,
  carries the seismic mass (3D); in 2D the floor joint carries it.

Every derived number goes through :func:`portable` so the files regenerate
byte for byte. Only numbers and page references of the manual are used.
"""

from __future__ import annotations

import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

if __package__ is None or __package__ == "":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from opensees_studio.core import (
    ElasticBeamColumn,
    LinearTimeSeries,
    Node,
    Project,
    ProjectMeta,
    RigidDiaphragm,
    Storey,
    UnitSystem,
)
from opensees_studio.core.sections import ElasticSection
from opensees_studio.core.units import gravity
from opensees_studio.core.warehouse import portable

FT = 12.0  # in
G = gravity(UnitSystem.US_IN_KIP)  # in/s²
#: In-plane stiffness over out-of-plane (and torsional) stiffness of a resisting element.
SOFT = 1e-6

FIXED = (True,) * 6
#: A floor joint of a resisting element: free to translate, held against the
#: rotations that would let its column bend in double curvature (3D: Rx, Ry).
FLOOR_3D = (False, False, False, True, True, False)
#: The same in 2D (X-Z plane, DOFs Ux, Uz, Ry in storage slots 0, 2, 4).
FLOOR_2D = (False, False, False, False, True, False)


def inertia(stiffness: float, height: float, e: float) -> float:
    """``I`` of a column fixed against rotation at both ends whose lateral stiffness is ``stiffness``."""
    return portable(stiffness * height**3 / (12.0 * e))


@dataclass(frozen=True)
class Element:
    """A resisting element: a wall or frame line at plan point ``(x, y)`` (in)."""

    name: str
    x: float
    y: float
    axis: int
    """The global axis it resists: 0 = X, 1 = Y."""
    stiffness: tuple[float, ...]
    """Lateral stiffness of each storey, lowest first (kip/in)."""


@dataclass(frozen=True)
class Floor:
    """A floor: its seismic weight (kips), centre of mass (in) and plan size for the polar inertia (in)."""

    weight: float
    x: float
    y: float
    width: float
    depth: float


def plan_model(
    *,
    name: str,
    description: str,
    heights: Sequence[float],
    floors: Sequence[Floor],
    elements: Sequence[Element],
    e: float,
) -> Project:
    """A 3D model with one rigid diaphragm per floor and the resisting elements as storey springs.

    ``heights`` are the storey heights (in), lowest first. Node ids: the base
    and floor joints of each element, then the retained node of each floor.
    """
    levels = [0.0]
    for h in heights:
        levels.append(levels[-1] + h)
    nodes: list[Node] = []
    sections: list[ElasticSection] = []
    columns: list[ElasticBeamColumn] = []
    for element in elements:
        below = None
        for k, z in enumerate(levels):
            nid = len(nodes) + 1
            nodes.append(
                Node(
                    id=nid,
                    name=f"{element.name}-{k}",
                    coords=(element.x, element.y, z),
                    restraint=FIXED if k == 0 else FLOOR_3D,
                )
            )
            if below is not None:
                h = heights[k - 1]
                big = inertia(element.stiffness[k - 1], h, e)
                small = portable(big * SOFT)
                sid = len(sections) + 1
                # At 0° a vertical member's Iz resists Y and its Iy resists X.
                iz, iy = (big, small) if element.axis == 1 else (small, big)
                sections.append(
                    ElasticSection(
                        id=sid,
                        name=f"{element.name} storey {k}",
                        E=e,
                        A=1000.0,
                        Iz=iz,
                        Iy=iy,
                        G=portable(0.4 * e),
                        J=small,
                    )
                )
                columns.append(
                    ElasticBeamColumn(
                        id=len(columns) + 1,
                        name=f"{element.name}{k}",
                        nodes=(below, nid),
                        section_id=sid,
                    )
                )
            below = nid
    storeys = [
        Storey(id=k, name=f"Level {k}", elevation=z) for k, z in enumerate(levels[1:], start=1)
    ]
    retained: list[int] = []
    for k, floor in enumerate(floors, start=1):
        m = portable(floor.weight / G)
        polar = portable(m * (floor.width**2 + floor.depth**2) / 12.0)
        nid = len(nodes) + 1
        nodes.append(
            Node(
                id=nid,
                name=f"CM{k}",
                coords=(floor.x, floor.y, levels[k]),
                mass=(m, m, 0.0, 0.0, 0.0, polar),
            )
        )
        retained.append(nid)
    return Project(
        meta=ProjectMeta(name=name, description=description, units=UnitSystem.US_IN_KIP),
        ndm=3,
        ndf=6,
        storeys=storeys,
        nodes=nodes,
        sections=sections,
        elements=columns,
        diaphragms=[
            RigidDiaphragm(id=s.id, name=f"D{s.id}", retained_node=r, storey_id=s.id)
            for s, r in zip(storeys, retained, strict=True)
        ],
        time_series=[LinearTimeSeries(id=1, name="Ramp")],
    )


def stick_model(
    *,
    name: str,
    description: str,
    heights: Sequence[float],
    weights: Sequence[float],
    stiffness: Sequence[float],
    e: float,
) -> Project:
    """A 2D shear-type stick: one column per storey of the given lateral stiffness, a joint per floor.

    Node ``k + 1`` is level ``k`` (node 1 the base); element ``k`` is storey ``k``.
    The floor joints carry the seismic mass ``weight / g`` along X.
    """
    nodes = [Node(id=1, name="Base", coords=(0.0, 0.0, 0.0), restraint=FIXED)]
    sections: list[ElasticSection] = []
    columns: list[ElasticBeamColumn] = []
    z = 0.0
    for k, (h, w, kk) in enumerate(zip(heights, weights, stiffness, strict=True), start=1):
        z += h
        m = portable(w / G)
        nodes.append(
            Node(
                id=k + 1,
                name=f"L{k}",
                coords=(0.0, 0.0, z),
                restraint=FLOOR_2D,
                mass=(m, 0.0, 0.0, 0.0, 0.0, 0.0),
            )
        )
        sections.append(
            ElasticSection(id=k, name=f"Storey {k}", E=e, A=10_000.0, Iz=inertia(kk, h, e))
        )
        columns.append(ElasticBeamColumn(id=k, name=f"S{k}", nodes=(k, k + 1), section_id=k))
    storeys = [
        Storey(id=k, name=f"Level {k}", elevation=n.coords[2])
        for k, n in enumerate(nodes[1:], start=1)
    ]
    return Project(
        meta=ProjectMeta(name=name, description=description, units=UnitSystem.US_IN_KIP),
        ndm=2,
        ndf=3,
        storeys=storeys,
        nodes=nodes,
        sections=sections,
        elements=columns,
        time_series=[LinearTimeSeries(id=1, name="Ramp")],
    )


__all__ = [
    "FT",
    "Element",
    "Floor",
    "G",
    "inertia",
    "plan_model",
    "stick_model",
]
