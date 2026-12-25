"""How the part of a strip on one shell section is designed: solid, ribbed or its topping.

:mod:`.slab_design` integrates the moment of a strip over the shells of each
section apart; what that moment does depends on the section:

* :class:`SolidPart`: a slab of one thickness (:mod:`core.design.slab`).
* :class:`RibbedPart`: ribs along the strip, each a T section
  (:mod:`core.design.ribbed_strength`). The number of ribs is the width over
  their spacing.
* the **topping** of a one-way slab, across its ribs: a solid slab as thin as the
  topping with its steel at mid-depth.

Everything in N and mm. No Qt, no OpenSees.
"""

from __future__ import annotations

import math
from collections.abc import Collection
from dataclasses import dataclass, replace
from typing import Any

from opensees_studio.core.design import slab
from opensees_studio.core.design.footing import flexural_strength
from opensees_studio.core.design.ribbed_strength import (
    Rib,
    rib_minimum_steel,
    rib_required_steel,
    rib_shear_strength,
    rib_stiffness_ratio,
    rib_strength,
)
from opensees_studio.core.design.slab_model import RibbedSlab
from opensees_studio.core.geometry.elements import SHELL_ELEMENT_CLASSES
from opensees_studio.core.ribbed_slab import is_joist_construction, rib_section
from opensees_studio.core.slab_outline import local_axis_angle
from opensees_studio.core.units import UnitSystem


@dataclass(frozen=True)
class SolidPart:
    """A solid slab of thickness ``h`` with its steel at ``d``."""

    h: float
    d: float
    bar: float
    """Area of one bar."""
    fc: float
    fy: float
    lam: float = 1.0
    suffix: str = ""
    """What the row's name adds to the strip's."""

    def steel(self, mu: float, width: float, *, sags: bool) -> slab.StripSteel:
        """The bars over ``width`` for a moment of size ``mu``, at the face it pulls."""
        return slab.strip_steel(mu, width, self.h, self.d, self.fc, self.fy, self.bar)

    def strength(self, steel: slab.StripSteel, *, sags: bool) -> float:
        """``φ Mn`` over the steel's width."""
        return flexural_strength(steel.bars * self.bar, steel.width, self.d, self.fc, self.fy)[0]

    def stiffness_ratio(self, ma: float, width: float, bars: int) -> float:
        """``Ie / Ig`` under the service moment ``ma``."""
        gross = width * self.h**3 / 12.0
        icr = slab.cracked_inertia(width, self.d, bars * self.bar, self.fc)
        mcr = slab.cracking_moment(width, self.h, self.fc, self.lam)
        return slab.effective_inertia(ma, mcr, gross, icr) / gross

    def inertia(self, width: float) -> float:
        """``Ig`` over ``width``."""
        return width * self.h**3 / 12.0


@dataclass(frozen=True)
class RibbedPart:
    """Ribs along the strip."""

    rib: Rib
    d: float
    bar: float
    fc: float
    fy: float
    lam: float = 1.0
    suffix: str = ""

    def ribs(self, width: float) -> float:
        """Ribs in ``width``, not rounded: a strip's edge may run through one."""
        return width / self.rib.spacing

    def steel(self, mu: float, width: float, *, sags: bool) -> slab.StripSteel:
        ribs = self.ribs(width)
        each_mu = mu / ribs if sags else -mu / ribs
        required = rib_required_steel(each_mu, self.rib, self.d, self.fc, self.fy)
        minimum = rib_minimum_steel(required, self.rib, self.d, self.fc, self.fy)
        least = 1 if sags else 0  # one bottom bar runs through (8.8.1.6, 9.8.1.6)
        area = max(required, minimum)
        each = math.ceil(area / self.bar - 1e-9) if math.isfinite(area) else 0
        each = max(each, least)
        return slab.StripSteel(
            mu=mu,
            width=width,
            d=self.d,
            required=required * ribs,
            minimum=minimum * ribs,
            max_spacing=self.rib.spacing,
            bars=math.ceil(each * ribs - 1e-9),
            per_rib=each,
        )

    def strength(self, steel: slab.StripSteel, *, sags: bool) -> float:
        area = (steel.per_rib or 0) * self.bar
        each = rib_strength(area, self.rib, self.d, self.fc, self.fy, sags=sags)
        return each * self.ribs(steel.width)

    def shear_strength(self, per_rib: int) -> float:
        """``φ Vc`` of one rib with ``per_rib`` bars in tension."""
        return rib_shear_strength(per_rib * self.bar, self.rib, self.d, self.fc, self.lam)

    def stiffness_ratio(self, ma: float, width: float, bars: int) -> float:
        ribs = self.ribs(width)
        each = bars * self.bar / ribs
        return rib_stiffness_ratio(ma / ribs, each, self.rib, self.d, self.fc, self.lam)

    def inertia(self, width: float) -> float:
        return self.rib.inertia * self.ribs(width)


Part = SolidPart | RibbedPart


def ribs_direction(project: Any, slab_ribs: RibbedSlab, elements: Collection[int]) -> float | None:
    """Degrees from global X to the ribs of the shells ``elements`` of that section."""
    coords = {n.id: n.coords for n in project.nodes}
    for element in project.elements:
        if (
            element.id in elements
            and isinstance(element, SHELL_ELEMENT_CLASSES)
            and element.section_id == slab_ribs.section_id
        ):
            angle = local_axis_angle([coords[n][:2] for n in element.nodes])
            return (angle + (90.0 if slab_ribs.ribs_along == "y" else 0.0)) % 180.0
    return None


def ribbed_part(
    ribs: RibbedSlab, solid: SolidPart, angle: float, scale: float, units: UnitSystem
) -> tuple[Part, float]:
    """The part of a ribbed section in a strip at ``angle`` degrees from its ribs.

    Also how far the strip is from the ribs it is designed with, degrees.
    ``solid`` is the design's solid slab: its bars, materials and cover.
    ``scale`` is the project's length unit in mm.
    """
    off = abs((angle + 90.0) % 180.0 - 90.0)  # 0 along the ribs, 90 across
    across = off > 45.0
    if across and ribs.across is None:
        h = ribs.topping * scale
        return replace(solid, h=h, d=h / 2.0, suffix="topping"), 90.0 - off
    section = rib_section(ribs, across=across)
    taper = ribs.rib_width_top - ribs.rib_width
    depth = ribs.depth * scale
    rib = Rib(
        spacing=section.spacing * scale,
        bottom=section.width * scale,
        web=(section.width + taper / 2.0) * scale,
        topping=ribs.topping * scale,
        depth=depth,
        area=section.area * scale**2,
        centroid=section.centroid * scale,
        inertia=section.inertia * scale**4,
        two_way=ribs.across is not None,
        joist=is_joist_construction(ribs, units),
    )
    part = RibbedPart(
        rib, solid.d + depth - solid.h, solid.bar, solid.fc, solid.fy, solid.lam, "ribs"
    )
    return part, 90.0 - off if across else off


__all__ = ["Part", "RibbedPart", "SolidPart", "ribbed_part", "ribs_direction"]
