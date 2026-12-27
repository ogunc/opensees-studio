"""AASHTO LRFD Section 6 check of the axial members of a truss bridge.

The members are those of the groups the truss bridge and footbridge wizards
write: chords, end posts, verticals and diagonals are primary members, the top
and bottom lateral bracing and the struts secondary ones (6.8.4, 6.9.3). Floor
beams and stringers are flexural members and are not checked here.

Each member is checked axially with the largest compression and tension the
combinations give it (:mod:`opensees_studio.core.design.aashto6`):

* compression: ``φc Pn`` of 6.9.4.1 about both axes at ``KL``, ``L`` the
  member's length joint to joint and ``K`` of 4.6.2.5 (0.750 bolted or welded,
  0.875 pinned); slender elements by 6.9.4.2; single angles by 6.9.4.4 with
  ``L/rx``, the angle connected by one leg; ``KL/r ≤ 120`` (140 secondary);
* tension: ``min(φy Fy Ag, φu Fu An Rp U)`` of 6.8.2.1 with the ``An/Ag``,
  ``Rp`` and ``U`` the user gives (holes and shear lag are not modelled);
  ``L/r ≤ 200`` (240 secondary).

W shapes (flanges ``bf/2``, web ``d - 2tf``), rectangular HSS (cold-formed
walls ``B - 3t``), round HSS and pipes, and angles, with HSS walls at
``0.93 t`` (6.12.1.2.4). Torsional buckling of a W shape needs a torsional
length longer than the flexural one (Table 6.9.4.1.1-1) and is not checked; the
bending of the continuous chords (6.9.2.2) is not either.

Units are the project's. Pure: no Qt, no OpenSees.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

from opensees_studio.core.design import aashto6

#: Group name prefixes (the wizards' labels, English and Spanish) -> member class.
ROLE_PREFIXES: dict[str, str] = {
    "Top chords": "primary",
    "Bottom chords": "primary",
    "End posts": "primary",
    "Verticals": "primary",
    "Diagonals": "primary",
    "Bottom bracing": "secondary",
    "Top bracing": "secondary",
    "Struts": "secondary",
    "Cuerdas superiores": "primary",
    "Cuerdas inferiores": "primary",
    "Postes extremos": "primary",
    "Montantes": "primary",
    "Diagonales": "primary",
    "Arriostre inferior": "secondary",
    "Arriostre superior": "secondary",
    "Puntales": "secondary",
}


def group_class(name: str) -> str | None:
    """``primary`` or ``secondary`` from a group's name (``Top chords W14X120``)."""
    for prefix, kind in ROLE_PREFIXES.items():
        if name == prefix or name.startswith(prefix + " "):
            return kind
    return None


class BridgeCheckError(ValueError):
    """A member cannot be checked here (its shape)."""


@dataclass(frozen=True)
class AxialShape:
    kind: str
    """``ishape``, ``tube``, ``round`` or ``angle``."""
    area: float
    r_x: float
    r_y: float
    elements: tuple[aashto6.PlateElement, ...] = ()
    diameter: float = 0.0
    thickness: float = 0.0
    angle_rx: float = 0.0
    """Geometric axis parallel to a leg (6.9.4.4)."""

    @property
    def r_min(self) -> float:
        return min(self.r_x, self.r_y)


def _equal_angle_geometric_r(b: float, t: float) -> float:
    from opensees_studio.core.design.tia222 import equal_angle_properties

    area, _c, inertia = equal_angle_properties(b, t)
    return math.sqrt(inertia / area)


def axial_shape(section: Any) -> AxialShape:
    """What 6.8 and 6.9 need of an elastic section with a W, HSS, pipe or angle shape hint."""
    shape = getattr(section, "shape", None)
    kind = getattr(shape, "kind", None)
    name = getattr(section, "name", "") or f"#{getattr(section, 'id', '?')}"
    area = float(section.A)
    iz = float(section.Iz)
    iy = float(section.Iy if section.Iy is not None else section.Iz)
    rz, ry = math.sqrt(iz / area), math.sqrt(iy / area)
    if kind == "ishape":
        d, bf, tw, tf = (float(getattr(shape, k)) for k in ("d", "bf", "tw", "tf"))
        return AxialShape(
            "ishape",
            area,
            rz,
            ry,
            (
                aashto6.PlateElement(aashto6.ROLLED_FLANGE, bf / 2.0, tf, 4),
                aashto6.PlateElement(aashto6.ROLLED_WEB, d - 2.0 * tf, tw, 1),
            ),
        )
    if kind == "tube":
        d, b = float(shape.d), float(shape.b)  # type: ignore[union-attr]
        t = aashto6.HSS_DESIGN_THICKNESS * float(shape.t)  # type: ignore[union-attr]
        return AxialShape(
            "tube",
            area,
            rz,
            ry,
            (
                aashto6.PlateElement(aashto6.COLD_FORMED_HSS_WALL, d - 3.0 * t, t, 2),
                aashto6.PlateElement(aashto6.COLD_FORMED_HSS_WALL, b - 3.0 * t, t, 2),
            ),
        )
    if kind == "pipe":
        od = float(shape.od)  # type: ignore[union-attr]
        t = aashto6.HSS_DESIGN_THICKNESS * float(shape.t)  # type: ignore[union-attr]
        return AxialShape("round", area, rz, ry, diameter=od, thickness=t)
    if kind == "angle":
        b, d, t = float(shape.b), float(shape.d), float(shape.t)  # type: ignore[union-attr]
        if not math.isclose(b, d, rel_tol=1e-6):
            raise BridgeCheckError(f"Section {name}: only equal-leg angles are checked here.")
        from opensees_studio.core.towers.check import equal_angle_rz

        rmin = equal_angle_rz(b, t)
        return AxialShape(
            "angle",
            area,
            rmin,
            rmin,
            (aashto6.PlateElement(aashto6.ANGLE_LEG, b, t, 2),),
            angle_rx=_equal_angle_geometric_r(b, t),
        )
    raise BridgeCheckError(
        f"Section {name} is not a W shape, an HSS, a pipe or an angle: not checked here."
    )


@dataclass(frozen=True)
class AxialDemand:
    compression: float = 0.0
    compression_by: str = ""
    tension: float = 0.0
    tension_by: str = ""


@dataclass(frozen=True)
class TensionOptions:
    net_ratio: float = 1.0
    """An/Ag."""
    rp: float = 1.0
    u: float = 1.0


@dataclass
class BridgeMemberCheck:
    element_id: int
    member_class: str
    section: str
    length: float
    demand: AxialDemand
    klr: float
    """KL/r in compression ((KL/r)eff of a single angle)."""
    lr: float
    """L/r in tension."""
    compression_resistance: float
    tension_resistance: float
    equation: str
    notes: list[str] = field(default_factory=list)

    @property
    def limits(self) -> tuple[float, float]:
        return aashto6.SLENDERNESS_LIMITS[self.member_class]

    @property
    def ratio(self) -> float:
        out = 0.0
        if self.demand.compression > 0.0:
            out = max(out, self.demand.compression / self.compression_resistance)
        if self.demand.tension > 0.0:
            out = max(out, self.demand.tension / self.tension_resistance)
        return out

    @property
    def slenderness_ok(self) -> bool:
        comp, tens = self.limits
        ok = True
        if self.demand.compression > 0.0:
            ok = ok and self.klr <= comp
        if self.demand.tension > 0.0:
            ok = ok and self.lr <= tens
        return ok

    @property
    def passes(self) -> bool:
        return self.ratio <= 1.0 and self.slenderness_ok


def check_member(
    element_id: int,
    member_class: str,
    section_name: str,
    shape: AxialShape,
    length: float,
    fy: float,
    fu: float,
    e: float,
    demand: AxialDemand,
    *,
    k: float = aashto6.K_BOLTED_OR_WELDED,
    tension: TensionOptions | None = None,
) -> BridgeMemberCheck:
    """6.8 and 6.9 for one member."""
    if length <= 0.0:
        raise BridgeCheckError(f"Member {element_id} has no length.")
    options = tension or TensionOptions()
    notes: list[str] = []
    if shape.kind == "angle":
        # 6.9.4.4: flexural buckling with (KL/r)eff; its actual L/rz (K = 1.0 of
        # 4.6.2.5) is held to the 6.9.3 limit.
        klr_eff = aashto6.angle_effective_slenderness(length, shape.angle_rx)
        pn, aeff = aashto6.plate_compression(fy, e, shape.area, klr_eff, shape.elements)
        klr = max(klr_eff, length / shape.r_min)
        equation = "6.9.4.4"
    elif shape.kind == "round":
        klr = k * length / shape.r_min
        pn = aashto6.round_tube_compression(fy, e, shape.area, klr, shape.diameter, shape.thickness)
        aeff = aashto6.round_tube_area(e, fy, shape.area, shape.diameter, shape.thickness)
        equation = "6.9.4.1.1" if aeff == shape.area else "6.9.4.2.2c"
    else:
        klr = k * length / shape.r_min
        pn, aeff = aashto6.plate_compression(fy, e, shape.area, klr, shape.elements)
        equation = "6.9.4.1.1" if aeff == shape.area else "6.9.4.2.2"
    if aeff < shape.area:
        notes.append(f"Slender elements: Aeff = {aeff / shape.area:.3f} Ag.")
    yielding, fracture = aashto6.tension_resistance(
        fy, fu, shape.area, an=options.net_ratio * shape.area, rp=options.rp, u=options.u
    )
    return BridgeMemberCheck(
        element_id,
        member_class,
        section_name,
        length,
        demand,
        klr,
        length / shape.r_min,
        aashto6.PHI_C * pn,
        min(yielding, fracture),
        equation,
        notes,
    )


@dataclass
class BridgeCheckReport:
    checks: list[BridgeMemberCheck]
    notes: list[str] = field(default_factory=list)

    @property
    def failing(self) -> list[BridgeMemberCheck]:
        return [c for c in self.checks if not c.passes]

    @property
    def governing(self) -> BridgeMemberCheck | None:
        return max(self.checks, key=lambda c: c.ratio, default=None)


__all__ = [
    "ROLE_PREFIXES",
    "AxialDemand",
    "AxialShape",
    "BridgeCheckError",
    "BridgeCheckReport",
    "BridgeMemberCheck",
    "TensionOptions",
    "axial_shape",
    "check_member",
    "group_class",
]
