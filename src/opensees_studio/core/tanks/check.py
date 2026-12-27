"""AWWA D100-21 check of the tower of a cross-braced elevated tank (ASD).

The members are those of the groups the Elevated Tank wizard writes:
``Columns …``, ``Struts …`` and ``Rods …`` (or their Spanish names).

* **Columns and struts** (pipes): ``fa/Fa + fb/Fb ≤ 1`` (Eq 3-6) in
  compression, with ``Fa = FL Kj`` (Eq 3-7, ``K = 1``, ``L`` the member's own
  length) and ``Fb = FL`` (Eq 3-8); ``FL`` is the lesser of that of a
  structural column (Sec. 3.4.2: 15 or 18 ksi) and that of the pipe's wall as a
  cylinder by Method 1 (Sec. 3.4.3.1, ``R`` the outside radius). In tension,
  ``fa + fb`` against the tension stress of Table 5 and ``fb`` against ``Fb``.
  ``KL/r`` is compared with 120 for a column (it carries the contents) and 175
  for a strut (Sec. 3.4.2.2).
* **Rods**: the tension on the gross area against Table 5 (rods with upset or
  enlarged ends, Sec. 13.3.3.5; the area of the plain rod is the smaller one).
* A combination with wind or earthquake takes the one-third increase of
  Sec. 3.3.3.
* A strut pinned at both ends adds the moment of its own weight at
  mid-span, ``w L² / 8``, to the axial force of the load set (Sec. 3.3.4: a
  strut is a beam-column).

Not checked: the eccentricity of the dead-load deflection of a strut and its
ultimate check against the yield of the rods (3.3.4), the width-to-thickness
limits of shapes other than pipes (3.2.1), the eccentricity of the rods at the
columns (4.4.3), connections, splices and anchors.

Stresses here are in pascals; the service converts the project's. Pure: no Qt,
no OpenSees.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from opensees_studio.core.number_format import format_number
from opensees_studio.core.tanks import awwa_d100 as d100

#: Member roles, keyed by a group's name up to its first space, in English and
#: as the Spanish interface names them (``data/i18n/es.json``).
ROLE_PREFIXES: dict[str, str] = {
    "Columns": "column",
    "Columnas": "column",
    "Struts": "strut",
    "Puntales": "strut",
    "Rods": "rod",
    "Tensores": "rod",
}

#: The greatest KL/r of each role (Sec. 3.4.2.2).
SLENDERNESS_LIMITS: dict[str, float] = {
    "column": d100.MAX_SLENDERNESS_GRAVITY,
    "strut": d100.MAX_SLENDERNESS_LATERAL,
}

#: A pattern whose name starts so is wind or earthquake (the planner's names).
LATERAL_PREFIXES: tuple[str, ...] = ("WIND", "EQ")


def group_role(name: str) -> str | None:
    """The role of a group's members from its name (``Columns Pipe12STD`` is ``column``)."""
    return ROLE_PREFIXES.get(name.partition(" ")[0])


class TankCheckError(ValueError):
    """A member cannot be checked."""


@dataclass(frozen=True)
class LoadSet:
    """The forces of one member in one load set, at one point, SI (N, N·m)."""

    name: str
    axial: float
    """Tension positive."""
    moment: float
    """Resultant bending moment, magnitude."""
    lateral: bool


@dataclass(frozen=True)
class PipeProperties:
    """What the check needs of a pipe, SI."""

    od: float
    t: float
    area: float
    inertia: float

    @property
    def r(self) -> float:
        return math.sqrt(self.inertia / self.area)

    @property
    def modulus(self) -> float:
        return self.inertia / (self.od / 2.0)


@dataclass(frozen=True)
class TankMemberCheck:
    """The governing load set of one member (stresses in Pa)."""

    element_id: int
    role: str
    section: str
    length: float
    """m."""
    klr: float
    limit: float
    fa: float
    """Axial stress, tension positive."""
    allowable_axial: float
    """``Fa`` in compression, the tension stress in tension (with the increase)."""
    fb: float
    allowable_bending: float
    """``Fb`` (with the increase); 0 for a rod."""
    ratio: float
    governing: str
    lateral: bool

    @property
    def slender(self) -> bool:
        return self.klr > self.limit + 1e-9

    @property
    def ok(self) -> bool:
        return self.ratio <= 1.0 + 1e-9 and not self.slender


def pipe_allowables(pipe: PipeProperties, fy: float, length: float) -> tuple[float, float, float]:
    """``(KL/r, Fa, Fb)`` of a pipe column or strut, in Pa, without the increase."""
    fl = min(d100.structural_fl(fy), d100.shell_fl((pipe.od / 2.0) / pipe.t, fy))
    klr = length / pipe.r
    return klr, d100.axial_allowable(klr, fl), fl


def check_pipe(
    element_id: int,
    role: str,
    section: str,
    pipe: PipeProperties,
    fy: float,
    length: float,
    sets: list[LoadSet],
) -> TankMemberCheck | None:
    """Eq 3-6 for a column or strut over its load sets; None without any."""
    if not sets:
        return None
    if length <= 0.0:
        raise TankCheckError(f"Member {element_id} has no length.")
    klr, fa_allow, fb_allow = pipe_allowables(pipe, fy, length)
    ft_allow = d100.allowable_tension(fy, "structural")
    best: TankMemberCheck | None = None
    for load in sets:
        increase = d100.WIND_SEISMIC_INCREASE if load.lateral else 1.0
        fa = load.axial / pipe.area
        fb = load.moment / pipe.modulus
        if fa < 0.0:
            axial_allow = fa_allow * increase
            ratio = -fa / axial_allow + fb / (fb_allow * increase)
        else:
            axial_allow = ft_allow * increase
            ratio = max((fa + fb) / axial_allow, fb / (fb_allow * increase))
        if best is None or ratio > best.ratio:
            best = TankMemberCheck(
                element_id=element_id,
                role=role,
                section=section,
                length=length,
                klr=klr,
                limit=SLENDERNESS_LIMITS[role],
                fa=fa,
                allowable_axial=axial_allow,
                fb=fb,
                allowable_bending=fb_allow * increase,
                ratio=ratio,
                governing=load.name,
                lateral=load.lateral,
            )
    return best


def check_rod(
    element_id: int,
    section: str,
    area: float,
    fy: float,
    length: float,
    sets: list[LoadSet],
) -> TankMemberCheck | None:
    """The tension of a rod against Table 5 over its load sets; None without any."""
    if not sets:
        return None
    allow = d100.allowable_tension(fy, "rod")
    worst = max(
        sets,
        key=lambda s: (
            max(s.axial, 0.0) / (allow * (d100.WIND_SEISMIC_INCREASE if s.lateral else 1))
        ),
    )
    increase = d100.WIND_SEISMIC_INCREASE if worst.lateral else 1.0
    fa = max(worst.axial, 0.0) / area
    return TankMemberCheck(
        element_id=element_id,
        role="rod",
        section=section,
        length=length,
        klr=0.0,
        limit=math.inf,
        fa=fa,
        allowable_axial=allow * increase,
        fb=0.0,
        allowable_bending=0.0,
        ratio=fa / (allow * increase),
        governing=worst.name,
        lateral=worst.lateral,
    )


@dataclass
class TankCheckReport:
    members: list[TankMemberCheck]
    notes: list[str] = field(default_factory=list)

    @property
    def failing(self) -> list[TankMemberCheck]:
        return [m for m in self.members if not m.ok]

    @property
    def max_ratio(self) -> float:
        return max((m.ratio for m in self.members), default=0.0)

    def summary(self) -> str:
        if not self.members:
            return "no tank member checked"
        return (
            f"{len(self.members)} members, {len(self.failing)} failing, "
            f"largest ratio {format_number(self.max_ratio)}"
        )


__all__ = [
    "LATERAL_PREFIXES",
    "ROLE_PREFIXES",
    "LoadSet",
    "PipeProperties",
    "TankCheckError",
    "TankCheckReport",
    "TankMemberCheck",
    "check_pipe",
    "check_rod",
    "group_role",
    "pipe_allowables",
]
