"""File → New Model → Soil Block: a block of brick elements on a fixed base.

A box ``length_x × length_y × depth`` with its top at Z = 0, cut into
``nx × ny × nz`` bricks (:class:`~core.geometry.elements.BrickElement`) of one
``nDMaterial``: an elastic soil (``ElasticIsotropic``) by default, which the
user may replace with a multi-yield soil of the material catalog. The base is
fixed; the sides are on rollers (each side held normal to itself, the
boundary of a soil column under its own weight) or free. The self weight is a
body force ``b3 = -ρ g`` on every brick, so it acts in every load case;
``gravity`` False leaves it out.

The 2D form (``ny`` = 0) is a plane-strain quad mesh in the X-Z plane of an
``ndm 2, ndf 2`` model, its sides on rollers in X.

Pure: :func:`plan_soil_block` returns the nodes, elements and material, and
the window inserts them in one undo step.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from opensees_studio.core.geometry.elements import BrickElement, QuadElement
from opensees_studio.core.geometry.node import Node
from opensees_studio.core.materials import ElasticIsotropic
from opensees_studio.core.units import (
    UnitSystem,
    density_scale,
    gravity,
    stress_scale,
)

#: The default soil in SI: E 50 MPa, ν 0.3, ρ 1800 kg/m³.
SOIL_E_PA = 50.0e6
SOIL_NU = 0.3
SOIL_RHO_KG_M3 = 1800.0


@dataclass(frozen=True)
class SoilBlockSpec:
    """What the user asks for, in the project's lengths."""

    length_x: float = 20.0
    length_y: float = 20.0
    depth: float = 10.0
    nx: int = 10
    ny: int = 10
    """Bricks along Y; 0 for the 2D plane-strain form."""
    nz: int = 5
    variant: str = "stdBrick"
    sides: str = "rollers"
    """``"rollers"`` or ``"free"``."""
    gravity: bool = True


@dataclass
class SoilBlockPlan:
    nodes: list[Node] = field(default_factory=list)
    elements: list[BrickElement | QuadElement] = field(default_factory=list)
    material: ElasticIsotropic | None = None

    def summary(self) -> str:
        return f"{len(self.nodes)} joints, {len(self.elements)} solid elements"


def default_soil(material_id: int, units: UnitSystem) -> ElasticIsotropic:
    """The elastic soil of a new block, in ``units``."""
    return ElasticIsotropic(
        id=material_id,
        name="Soil",
        E=SOIL_E_PA * stress_scale(UnitSystem.SI_M_N, units),
        nu=SOIL_NU,
        rho=SOIL_RHO_KG_M3 * density_scale(UnitSystem.SI_M_N, units),
    )


Restraint = tuple[bool, bool, bool, bool, bool, bool]


def _restraint(on_base: bool, at_x: bool, at_y: bool, spec: SoilBlockSpec) -> Restraint:
    if on_base:
        return (True, True, True, True, True, True)
    rollers = spec.sides == "rollers"
    return (rollers and at_x, rollers and at_y, False, False, False, False)


def plan_soil_block(
    spec: SoilBlockSpec,
    units: UnitSystem,
    *,
    first_node: int = 1,
    first_element: int = 1,
    material: ElasticIsotropic | None = None,
    material_id: int = 1,
) -> SoilBlockPlan:
    """The block of ``spec``; a new elastic soil unless ``material`` is given."""
    if spec.nx < 1 or spec.nz < 1 or spec.ny < 0:
        raise ValueError("A soil block needs at least one element along X and Z.")
    if min(spec.length_x, spec.depth) <= 0.0 or (spec.ny and spec.length_y <= 0.0):
        raise ValueError("The block's sizes must be positive.")
    soil = material or default_soil(material_id, units)
    weight = soil.rho * gravity(units) if spec.gravity else 0.0
    plan = SoilBlockPlan(material=None if material is not None else soil)
    dx, dz = spec.length_x / spec.nx, spec.depth / spec.nz
    xs = [i * dx for i in range(spec.nx + 1)]
    zs = [-spec.depth + k * dz for k in range(spec.nz + 1)]
    if spec.ny == 0:
        ids: dict[tuple[int, int], int] = {}
        nid = first_node
        for k, z in enumerate(zs):
            for i, x in enumerate(xs):
                at_x = i in (0, spec.nx)
                plan.nodes.append(
                    Node(
                        id=nid,
                        coords=(x, 0.0, z),
                        restraint=_restraint(k == 0, at_x, False, spec),
                    )
                )
                ids[(i, k)] = nid
                nid += 1
        eid = first_element
        for k in range(spec.nz):
            for i in range(spec.nx):
                plan.elements.append(
                    QuadElement(
                        id=eid,
                        nodes=(ids[(i, k)], ids[(i + 1, k)], ids[(i + 1, k + 1)], ids[(i, k + 1)]),
                        thickness=1.0,
                        material_id=soil.id,
                        behaviour="PlaneStrain2D",
                        b2=-weight,
                    )
                )
                eid += 1
        return plan
    dy = spec.length_y / spec.ny
    ys = [j * dy for j in range(spec.ny + 1)]
    ids3: dict[tuple[int, int, int], int] = {}
    nid = first_node
    for k, z in enumerate(zs):
        for j, y in enumerate(ys):
            for i, x in enumerate(xs):
                restraint = _restraint(k == 0, i in (0, spec.nx), j in (0, spec.ny), spec)
                plan.nodes.append(Node(id=nid, coords=(x, y, z), restraint=restraint))
                ids3[(i, j, k)] = nid
                nid += 1
    eid = first_element
    for k in range(spec.nz):
        for j in range(spec.ny):
            for i in range(spec.nx):
                bottom = (
                    ids3[(i, j, k)],
                    ids3[(i + 1, j, k)],
                    ids3[(i + 1, j + 1, k)],
                    ids3[(i, j + 1, k)],
                )
                top = tuple(
                    ids3[(a, b, k + 1)] for a, b in ((i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1))
                )
                plan.elements.append(
                    BrickElement(
                        id=eid,
                        variant=spec.variant,  # type: ignore[arg-type]
                        nodes=(*bottom, *top),  # type: ignore[arg-type]
                        material_id=soil.id,
                        b3=-weight,
                    )
                )
                eid += 1
    return plan


__all__ = [
    "SOIL_E_PA",
    "SOIL_NU",
    "SOIL_RHO_KG_M3",
    "SoilBlockPlan",
    "SoilBlockSpec",
    "default_soil",
    "plan_soil_block",
]
