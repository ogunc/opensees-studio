"""The outline of a reinforced concrete member's section: rectangle, T, L or circle.

What the shear and torsion of ACI 318-19 need besides the fibres: the web width
and the depth (22.5), the area and perimeter of the outline (``Acp``, ``pcp``,
22.7.4) and of the closed stirrup (``Aoh``, ``ph``, 22.7.6.1). The depth runs
along local y and the width along local z, as the Concrete Section Wizard
builds them. Any unit, no Qt, no OpenSees.
"""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class RectGeometry:
    """A rectangle, or the web of a T or an L: depth ``h`` along y, width ``b`` along z."""

    h: float
    b: float
    yc: float
    """Centre of the rectangle (of the web); the fibres' origin of a rectangle is about 0."""
    zc: float
    cover: float
    """From the face to the outside of the longitudinal bars."""
    hf: float = 0.0
    """Flange thickness (0: a rectangle)."""
    overhangs: tuple[float, float] = (0.0, 0.0)
    """Flange beyond the web, towards -z and towards +z."""
    flange_side: float = 1.0
    """+1: the flange is at the +y face; -1: at the -y face."""

    @property
    def flanged(self) -> bool:
        return self.hf > 0.0 and max(self.overhangs) > 0.0

    @property
    def bf(self) -> float:
        """Total flange width (the web's without a flange)."""
        return self.b + sum(self.overhangs) if self.flanged else self.b

    @property
    def gross_area(self) -> float:
        return self.b * self.h + (self.bf - self.b) * self.hf

    def compression_width(self, side: float) -> float:
        """Width of the face compressed when the ``side`` (+1 or -1) of y is in compression."""
        return self.bf if self.flanged and side == self.flange_side else self.b

    def torsion_outline(self) -> tuple[float, float]:
        """``(Acp, pcp)``: the web with the overhangs of 9.2.4.4, or alone when that gives more.

        Each overhang counts up to the projection of the beam below (or above) the
        flange and to four times its thickness.
        """
        area, perimeter = self.b * self.h, 2.0 * (self.b + self.h)
        if not self.flanged:
            return area, perimeter
        limit = min(self.h - self.hf, 4.0 * self.hf)
        overhang = sum(min(o, limit) for o in self.overhangs)
        with_flange = area + overhang * self.hf, perimeter + 2.0 * overhang
        if with_flange[0] ** 2 / with_flange[1] < area**2 / perimeter:
            return area, perimeter
        return with_flange

    def stirrup_outline(self, tie: float) -> tuple[float, float]:
        """``(Aoh, ph)`` of the centreline of a closed stirrup of diameter ``tie`` in the web."""
        inset = 2.0 * (self.cover - tie / 2.0)
        x, y = self.b - inset, self.h - inset
        return x * y, 2.0 * (x + y)


@dataclass(frozen=True)
class CircGeometry:
    """A solid circle of diameter ``diameter``."""

    diameter: float
    yc: float
    zc: float
    cover: float
    """From the face to the outside of the longitudinal bars."""

    @property
    def h(self) -> float:
        return self.diameter

    @property
    def b(self) -> float:
        return self.diameter

    @property
    def gross_area(self) -> float:
        return math.pi * self.diameter**2 / 4.0

    def torsion_outline(self) -> tuple[float, float]:
        return self.gross_area, math.pi * self.diameter

    def stirrup_outline(self, tie: float) -> tuple[float, float]:
        inner = self.diameter - 2.0 * (self.cover - tie / 2.0)
        return math.pi * inner**2 / 4.0, math.pi * inner


RcGeometry = RectGeometry | CircGeometry

__all__ = ["CircGeometry", "RcGeometry", "RectGeometry"]
