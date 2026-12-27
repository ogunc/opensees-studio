"""TIA-222-H chapter 4 check of the members of a lattice tower and of a monopole.

A monopole's shaft (the ``Pole`` group) is checked by the interaction of 4.8.2,
``Pu/φPn + Mu/φMn + (Vu/φVn + Tu/φTn)²``, with the strengths of
:func:`opensees_studio.core.design.tia222.pole_strength`, at each end of each
member, ``Mu`` and ``Vu`` the resultants of both local axes. A guy of a guyed
mast (a ``Guys <strand>`` group) takes ``φ = 0.6`` times the breaking strength
of its strand (4.9.7).

Each member is checked axially, as the tower's members are designed: a leg with
``K = 1`` (``KL/r = L/r``, table 4-3), a diagonal or a horizontal with the
effective slenderness of tables 4-4 (angles) and 4-5 (round members), from
:func:`opensees_studio.core.design.tia222.bracing_klr`. ``L`` is the member's
own length, joint to joint: the half of an X diagonal is a member of its own,
and that is the ``L`` table 4-4 takes for it. ``r`` is the least radius of
gyration (``rz`` of a single angle). Compression is ``φc Pn``
(:func:`~opensees_studio.core.design.tia222.compression_strength`), tension
``φt Pn = 0.9 Fy Ag`` of the gross section, and ``KL/r`` is compared with the
recommended limit of 4.4.2.

With ``standard="ASCE 10-15"`` the legs and braces are checked by ASCE 10-15
chapter 3 instead (``Fa`` of 3.6/3.7 with ``KL/r`` of 3.7.4, ``Ft`` of 3.10, the
limits of 3.4; :mod:`opensees_studio.core.design.asce10`), with no resistance
factor: its design stresses go with the design-factored loads. Round tubes are
not covered by it and are refused.

Not checked here: the net section of bolted ends (4.6), bending of the legs
(4.8), the out-of-plane length of an X whose crossing does not brace it (table
4-6) and the bracing strength a panel point must give the leg (4.4.1).

Units are the project's: the strengths come out in its forces because the
formulas are dimensionally consistent. Pure: no Qt, no OpenSees.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

from opensees_studio.core.design import asce10, tia222
from opensees_studio.core.number_format import format_number

#: Member roles, keyed by a group's name up to its first space: the wizards' groups,
#: in English and as the Spanish interface names them (``data/i18n/es.json``).
ROLE_PREFIXES: dict[str, str] = {
    "Pole": "pole",
    "Poste": "pole",
    "Legs": "leg",
    "Patas": "leg",
    "Diagonals": "diagonal",
    "Diagonales": "diagonal",
    "Horizontals": "horizontal",
    "Horizontales": "horizontal",
    # Cross-arm chords and braces of a transmission tower are checked as braces
    # (eccentric ends), the safe side for the continuous chords.
    "Crossarm": "horizontal",
    "Cruceta": "horizontal",
}


#: The standards a lattice member can be checked against.
STANDARDS = ("TIA-222-H", "ASCE 10-15")


def group_role(name: str) -> str | None:
    """The role of a group's members from its name (``Legs L4X4X3_8`` is ``leg``)."""
    return ROLE_PREFIXES.get(name.partition(" ")[0])


class TowerCheckError(ValueError):
    """A member cannot be checked (no shape, an unequal angle, no length)."""


@dataclass(frozen=True)
class MemberShape:
    """What chapter 4 needs of a member's cross-section."""

    kind: tia222.MemberKind
    size: float
    """Angle leg ``b``, tube or bar diameter."""
    thickness: float
    """Angle or wall thickness; 0 for a solid bar."""
    area: float
    r_min: float

    @property
    def ratio(self) -> float:
        return tia222.local_ratio(self.kind, self.size, self.thickness or 1.0)


def equal_angle_rz(b: float, t: float) -> float:
    """Least radius of gyration (about the minor principal axis) of an equal-leg angle."""
    area, c, inertia = tia222.equal_angle_properties(b, t)
    horizontal = b * t * (b / 2.0 - c) * (t / 2.0 - c)
    vertical = (b - t) * t * (t / 2.0 - c) * ((b + t) / 2.0 - c)
    return math.sqrt((inertia - abs(horizontal + vertical)) / area)


def member_shape(section: Any) -> MemberShape:
    """The chapter 4 shape of an AISC angle, pipe or solid round section."""
    shape = getattr(section, "shape", None)
    kind = getattr(shape, "kind", None)
    name = getattr(section, "name", "") or f"#{getattr(section, 'id', '?')}"
    area = float(section.A)
    if kind == "angle":
        b, d, t = float(shape.b), float(shape.d), float(shape.t)  # type: ignore[union-attr]
        if not math.isclose(b, d, rel_tol=1e-6):
            raise TowerCheckError(f"Section {name}: chapter 4 here takes equal-leg angles only.")
        return MemberShape("angle", b, t, area, equal_angle_rz(b, t))
    if kind == "pipe":
        od, t = float(shape.od), float(shape.t)  # type: ignore[union-attr]
        di = od - 2.0 * t
        return MemberShape("tube", od, t, area, math.sqrt(od**2 + di**2) / 4.0)
    if kind == "circ" and float(getattr(shape, "r_inner", 1.0)) == 0.0:
        d = 2.0 * float(shape.r_outer)  # type: ignore[union-attr]
        return MemberShape("solid_round", d, 0.0, area, d / 4.0)
    raise TowerCheckError(
        f"Section {name} is not an angle, a pipe or a solid round bar: chapter 4 does not check it."
    )


@dataclass(frozen=True)
class MemberDemand:
    """The largest axial forces of a member over the combinations (both positive)."""

    compression: float = 0.0
    compression_by: str = ""
    tension: float = 0.0
    tension_by: str = ""


@dataclass(frozen=True)
class MemberCheck:
    element_id: int
    role: str
    section: str
    length: float
    klr: float
    limit: float
    compression: float
    compression_strength: float
    tension: float
    tension_strength: float
    governing: str
    """The combination that gives the larger ratio."""

    @property
    def compression_ratio(self) -> float:
        return self.compression / self.compression_strength

    @property
    def tension_ratio(self) -> float:
        return self.tension / self.tension_strength

    @property
    def ratio(self) -> float:
        return max(self.compression_ratio, self.tension_ratio)

    @property
    def slender(self) -> bool:
        return self.klr > self.limit + 1e-9

    @property
    def ok(self) -> bool:
        return self.ratio <= 1.0 + 1e-9 and not self.slender


def check_member(
    element_id: int,
    role: str,
    section_name: str,
    shape: MemberShape,
    length: float,
    fy: float,
    e: float,
    demand: MemberDemand,
    *,
    in_x: bool = False,
    multi_bolt: bool = False,
    standard: str = "TIA-222-H",
    ksi: float = 1.0,
) -> MemberCheck:
    """Axial check of one member of ``role`` (``leg``, ``diagonal`` or ``horizontal``).

    ``standard`` is TIA-222-H chapter 4 or ASCE 10-15 chapter 3
    (:func:`_asce10_strengths`); ``ksi`` is one ksi in the project's stresses,
    which ASCE 10's ``w/t`` limits need.
    """
    if length <= 0.0:
        raise TowerCheckError(f"Member {element_id} has no length.")
    l_over_r = length / shape.r_min
    compressed = demand.compression > 0.0
    if standard == "ASCE 10-15":
        klr, phi_pn, phi_tn, limit = _asce10_strengths(
            role,
            shape,
            l_over_r,
            fy,
            e,
            ksi,
            in_x=in_x,
            multi_bolt=multi_bolt,
            tension_only=not compressed and demand.tension > 0.0,
        )
    else:
        if role == "leg":
            klr = l_over_r
        else:
            klr = tia222.bracing_klr(shape.kind, l_over_r, in_x=in_x, multi_bolt=multi_bolt)
        phi_pn = tia222.compression_strength(shape.kind, shape.area, fy, klr, e, ratio=shape.ratio)
        phi_tn = tia222.tension_strength(shape.area, fy)
        limit = tia222.slenderness_limit(
            "leg" if role == "leg" else "brace", tension=not compressed and demand.tension > 0.0
        )
    governing = (
        demand.compression_by
        if demand.compression / phi_pn >= demand.tension / phi_tn
        else demand.tension_by
    )
    return MemberCheck(
        element_id=element_id,
        role=role,
        section=section_name,
        length=length,
        klr=klr,
        limit=limit,
        compression=demand.compression,
        compression_strength=phi_pn,
        tension=demand.tension,
        tension_strength=phi_tn,
        governing=governing,
    )


def _asce10_strengths(
    role: str,
    shape: MemberShape,
    l_over_r: float,
    fy: float,
    e: float,
    ksi: float,
    *,
    in_x: bool,
    multi_bolt: bool,
    tension_only: bool,
) -> tuple[float, float, float, float]:
    """``(KL/r, Fa A, Ft A, limit)`` of ASCE 10-15 chapter 3 for an angle or a solid bar.

    A leg takes ``KL/r = L/r`` (Eq. 3.7-4). A brace is eccentric at both ends
    (Eq. 3.7-7), or at its leg end only when it is half of an X whose crossing
    holds it (3.7-6, Example 7); beyond ``L/r = 120`` its ends are unrestrained
    with one bolt (3.7-8) and partially restrained with more (3.7-10, or 3.7-9
    at the leg end only for half an X). An angle's ``w/t`` is ``(b - t)/t``: the
    section table has no fillet radius, so the flat width is taken a fillet too
    wide, which is safe. Tension is ``Fy`` on the gross area for a leg (bolted in
    both legs) and ``0.9 Fy`` for a brace bolted by one leg (3.10.2); the holes
    are not deducted.
    """
    if shape.kind == "tube":
        raise TowerCheckError(
            "ASCE 10-15 has no local buckling rule for round tubes: check them with TIA-222-H."
        )
    if role == "leg":
        klr = l_over_r
    elif in_x:
        klr = asce10.bracing_klr(
            l_over_r, eccentricity="one_end", restraint="one_end" if multi_bolt else "none"
        )
    else:
        klr = asce10.bracing_klr(
            l_over_r, eccentricity="both_ends", restraint="both_ends" if multi_bolt else "none"
        )
    if shape.kind == "angle":
        wt = asce10.angle_flat_width_ratio(shape.size, shape.thickness)
        fa = asce10.angle_compression_stress(klr, wt, fy, e, ksi=ksi)
    else:
        fa = asce10.column_stress(klr, fy, e)
    one_leg = shape.kind == "angle" and role != "leg"
    ft = asce10.tension_stress(fy, one_leg=one_leg)
    if tension_only:
        limit = asce10.slenderness_limit("tension_only")
    else:
        limit = asce10.slenderness_limit("leg" if role == "leg" else "other")
    return klr, fa * shape.area, ft * shape.area, limit


@dataclass(frozen=True)
class PoleShape:
    """A monopole shaft: ``sides`` 0 for a round tube, ``d`` across the flats or outer diameter."""

    sides: int
    d: float
    t: float


def pole_shape(section: Any) -> PoleShape:
    """The shaft of a pipe or regular-polygon section."""
    shape = getattr(section, "shape", None)
    kind = getattr(shape, "kind", None)
    if kind == "pipe":
        return PoleShape(0, float(shape.od), float(shape.t))  # type: ignore[union-attr]
    if kind == "polygon":
        return PoleShape(int(shape.sides), float(shape.d), float(shape.t))  # type: ignore[union-attr]
    name = getattr(section, "name", "") or f"#{getattr(section, 'id', '?')}"
    raise TowerCheckError(f"Section {name} is not a round or polygonal tube: not a pole shaft.")


@dataclass(frozen=True)
class PoleForces:
    """Forces at one end of a pole member in one load set (magnitudes, compression positive)."""

    axial: float
    moment: float
    shear: float
    torque: float
    load_set: str


@dataclass(frozen=True)
class PoleCheck:
    """The governing interaction of 4.8.2 of one pole member."""

    element_id: int
    section: str
    shape: PoleShape
    strength: tia222.PoleStrength
    forces: PoleForces

    @property
    def ratio(self) -> float:
        f = self.forces
        return tia222.pole_interaction(f.axial, f.moment, f.shear, f.torque, self.strength)

    @property
    def ok(self) -> bool:
        return self.ratio <= 1.0 + 1e-9


def check_pole(
    element_id: int,
    section_name: str,
    shape: PoleShape,
    fy: float,
    e: float,
    pole_height: float,
    forces: list[PoleForces],
) -> PoleCheck | None:
    """The end and load set with the largest 4.8.2 interaction; None without forces."""
    if not forces:
        return None
    strength = tia222.pole_strength(shape.sides, shape.d, shape.t, fy, pole_height, e)
    worst = max(
        forces,
        key=lambda f: tia222.pole_interaction(f.axial, f.moment, f.shear, f.torque, strength),
    )
    return PoleCheck(element_id, section_name, shape, strength, worst)


@dataclass(frozen=True)
class GuyCheck:
    """A guy's largest tension against ``φ`` times its breaking strength (4.9.7)."""

    element_id: int
    strand: str
    tension: float
    tension_by: str
    strength: float

    @property
    def ratio(self) -> float:
        return self.tension / self.strength

    @property
    def ok(self) -> bool:
        return self.ratio <= 1.0 + 1e-9


@dataclass
class TowerCheckReport:
    members: list[MemberCheck]
    notes: list[str]
    poles: list[PoleCheck] = field(default_factory=list)
    guys: list[GuyCheck] = field(default_factory=list)

    @property
    def all_checks(self) -> list[MemberCheck | PoleCheck | GuyCheck]:
        checks: list[MemberCheck | PoleCheck | GuyCheck] = [*self.members]
        checks.extend(self.poles)
        checks.extend(self.guys)
        return checks

    @property
    def failing(self) -> list[MemberCheck | PoleCheck | GuyCheck]:
        return [m for m in self.all_checks if not m.ok]

    @property
    def max_ratio(self) -> float:
        return max((m.ratio for m in self.all_checks), default=0.0)

    @property
    def checked(self) -> int:
        return len(self.all_checks)

    def summary(self) -> str:
        if not self.checked:
            return "no tower member checked"
        return (
            f"{self.checked} members, {len(self.failing)} failing, "
            f"largest ratio {format_number(self.max_ratio)}"
        )
