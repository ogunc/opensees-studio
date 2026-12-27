"""What the joint checks share: bolts, block shear, plates in compression and fillets.

AISC 360-22 Chapter J. :mod:`flange_plates`, :mod:`gusset_plate` and :mod:`hss_joints`
build their :class:`Check` lists with these; :mod:`chapter_j` keeps the single limit
states with their calculation steps. Consistent units; ``inch`` is one inch in them.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from opensees_studio.core.design.aisc360 import Method, _critical_stress
from opensees_studio.core.design.end_plate import Check

#: φ and the Ω of the same limit state (Ω = 1.5 / φ, rounded as the Specification does).
OMEGA = {0.75: 2.00, 0.90: 1.67, 0.95: 1.58, 1.00: 1.50}


@dataclass(frozen=True)
class Limit(Check):
    """A dimension or a range of applicability: it is met or not, its ratio is no strength."""


def available(nominal: float, phi: float, method: Method) -> float:
    """``φ Rn`` or ``Rn / Ω``."""
    return nominal * phi if method == "LRFD" else nominal / OMEGA[phi]


@dataclass(frozen=True)
class Bolt:
    """One bolt in standard holes."""

    diameter: float
    fnv: float
    inch: float

    @property
    def hole(self) -> float:
        """Table J3.3: 1/16 in over the bolt, 1/8 in from 1 in on."""
        extra = 0.125 if self.diameter >= 0.999 * self.inch else 0.0625
        return self.diameter + extra * self.inch

    @property
    def net_hole(self) -> float:
        """B4.3b: the hole and 1/16 in more, for net areas."""
        return self.hole + 0.0625 * self.inch

    def shear(self, planes: int = 1) -> float:
        """J3-1, nominal."""
        return planes * self.fnv * math.pi * self.diameter**2 / 4.0

    def bearing(self, clear: float, thickness: float, fu: float) -> float:
        """The lesser of J3-6a and J3-6c, nominal, for the clear distance ``clear``."""
        return min(2.4 * self.diameter, 1.2 * max(clear, 0.0)) * thickness * fu


@dataclass(frozen=True)
class Ply:
    """A connected part: thickness, Fu and end distance of its first bolt (None: no end)."""

    thickness: float
    fu: float
    edge: float | None = None


def bolt_group(
    bolt: Bolt, *, lines: int, rows: int, spacing: float, plies: list[Ply], planes: int = 1
) -> float:
    """Nominal strength of a concentric bolt group (J3.7 commentary).

    Each bolt gives the least of its shear and of the bearing and tearout of every ply; the
    end bolts tear out towards the edge, the others towards the next hole.
    """
    shear = bolt.shear(planes)
    inner = spacing - bolt.hole
    total = 0.0
    for row in range(rows):
        strengths = [shear]
        for ply in plies:
            end = row == 0 and ply.edge is not None
            clear = float(ply.edge or 0.0) - bolt.hole / 2.0 if end else inner
            strengths.append(bolt.bearing(clear, ply.thickness, ply.fu))
        total += lines * min(strengths)
    return total


def block_shear(
    fy: float, fu: float, *, thickness: float, agv: float, anv: float, ant: float
) -> float:
    """J4-5 with ``Ubs = 1``; the three areas are given as lengths."""
    tension = fu * max(ant, 0.0)
    return thickness * min(0.60 * fu * max(anv, 0.0) + tension, 0.60 * fy * agv + tension)


def bolted_block_shear(
    bolt: Bolt,
    fy: float,
    fu: float,
    *,
    thickness: float,
    lines: int,
    rows: int,
    spacing: float,
    gage: float,
    end: float,
    sides: tuple[float, ...],
    inner: bool = True,
) -> float:
    """The weakest block of a rectangular bolt pattern loaded along its lines.

    ``sides`` are the distances from the outer lines to the free edges beside them (none for
    a pattern in the middle of a wide plate, one for an angle leg, two for a plate).
    ``inner`` is False when something behind the plate (a web) holds what is between the lines.
    """
    dh = bolt.net_hole
    length = (rows - 1) * spacing + end
    net = length - (rows - 0.5) * dh
    width = (lines - 1) * gage
    blocks: list[float] = []

    def add(planes: int, tension: float) -> None:
        blocks.append(
            block_shear(
                fy,
                fu,
                thickness=thickness,
                agv=planes * length,
                anv=planes * net,
                ant=tension,
            )
        )

    if lines > 1 and inner:
        add(2, width - (lines - 1) * dh)
    if len(sides) == 2 and lines > 1:
        add(2, sum(sides) - dh)
    if sides and (inner or lines == 1):
        add(1, width + min(sides) - (lines - 0.5) * dh)
    return min(blocks) if blocks else math.inf


def plate_compression(fy: float, e: float, area: float, thickness: float, length: float) -> float:
    """J4.4, nominal: ``Fy Ag`` up to KL/r = 25, else E3. ``length`` includes K."""
    slenderness = length / (thickness / math.sqrt(12.0))
    if slenderness <= 25.0:
        return fy * area
    return _critical_stress(fy, math.pi**2 * e / slenderness**2) * area


def fillet(fexx: float, leg: float, length: float, *, kds: float = 1.0) -> float:
    """J2-4, nominal."""
    return 0.60 * fexx * math.sqrt(0.5) * leg * length * kds


def minimum_fillet(thinner: float, inch: float) -> float:
    """Table J2.4: the least leg of a fillet for the thinner part joined."""
    for limit, leg in ((0.25, 0.125), (0.5, 0.1875), (0.75, 0.25)):
        if thinner <= limit * inch * 1.0001:
            return leg * inch
    return 0.3125 * inch


def flange_force(m: float, n: float, arm: float) -> float:
    """The larger flange force of a moment and an axial force carried by the two flanges."""
    return abs(m) / arm + abs(n) / 2.0


__all__ = [
    "OMEGA",
    "Bolt",
    "Check",
    "Limit",
    "Ply",
    "available",
    "block_shear",
    "bolt_group",
    "bolted_block_shear",
    "fillet",
    "flange_force",
    "minimum_fillet",
    "plate_compression",
]
