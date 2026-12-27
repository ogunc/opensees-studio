"""Special plate shear walls (SPSW), AISC 341-22 F5, with the strip model of AISC Design Guide 20.

Pure formulas, in any consistent units (the tests use kips and inches). The web
yields in tension at the angle ``alpha`` measured from the vertical. F5.5b
gives the shear strength of a panel; the forces the yielding webs put on the
horizontal and vertical boundary elements (HBE, VBE) are those of the tension
field, ``Ry Fy tw`` per unit length, which F5.3b asks the boundary elements to
resist (capacity-limited seismic load effect). The angle, the strip areas and
the boundary-element loads follow Design Guide 20 (2nd printing, Sections 3.3
and 3.5): the angle equation is that of AISC 341-05 (17-2), which 341-22 dropped
in favour of "α may be taken as 45°" and keeps in its commentary.

No Qt, no OpenSees.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

#: F5.5b: shear yielding of the web.
PHI_V = 0.90
OMEGA_V = 1.67
#: F5.4a: minimum stiffness coefficient of the boundary elements.
STIFFNESS = 0.0031
#: DG20 3.3.1: least number of strips per panel.
MIN_STRIPS = 10


def tension_field_angle(
    *, tw: float, length: float, height: float, ab: float, ac: float, ic: float
) -> float:
    """``alpha`` (radians, from the vertical) of AISC 341-05 Eq. 17-2 / DG20 Eq. 3-17.

    ``length`` and ``height`` are between the centrelines of the VBE and of the HBE;
    ``ab`` the HBE area, ``ac`` and ``ic`` the VBE area and in-plane moment of inertia.
    """
    top = 1.0 + tw * length / (2.0 * ac)
    bottom = 1.0 + tw * height * (1.0 / ab + height**3 / (360.0 * ic * length))
    return math.atan((top / bottom) ** 0.25)


def web_shear_strength(*, fy: float, tw: float, lcf: float, alpha: float) -> float:
    """Nominal panel shear strength ``Vn = 0.42 Fy tw Lcf sin 2α`` (F5-1)."""
    return 0.42 * fy * tw * lcf * math.sin(2.0 * alpha)


def available_shear(vn: float, method: str) -> float:
    return PHI_V * vn if method == "LRFD" else vn / OMEGA_V


@dataclass(frozen=True)
class Strips:
    """The strips of one panel (DG20 Eqs. 3-18 and 3-19)."""

    count: int
    spacing: float
    """Horizontal spacing of the strip ends along an HBE, ``(L + h tan α)/n``."""
    area: float
    """Area of one strip, ``(L cos α + h sin α) tw / n``."""


def strips(
    *, tw: float, length: float, height: float, alpha: float, count: int = MIN_STRIPS
) -> Strips:
    count = max(int(count), 1)
    return Strips(
        count=count,
        spacing=(length + height * math.tan(alpha)) / count,
        area=(length * math.cos(alpha) + height * math.sin(alpha)) * tw / count,
    )


def vbe_minimum_inertia(*, tw: float, height: float, length: float) -> float:
    """F5.4a: ``Ic ≥ 0.0031 tw h⁴ / L``."""
    return STIFFNESS * tw * height**4 / length


def hbe_minimum_inertia(*, tw_below: float, tw_above: float, height: float, length: float) -> float:
    """F5.4a: ``Ib ≥ 0.0031 L⁴ / h`` times the difference of the webs below and above."""
    return STIFFNESS * abs(tw_below - tw_above) * length**4 / height


@dataclass(frozen=True)
class Panel:
    """One web plate: thickness, angle, clear length between VBE flanges, storey height."""

    tw: float
    alpha: float
    lcf: float
    height: float


@dataclass(frozen=True)
class HbeLoads:
    """F5.3b loads of the yielding webs on one HBE (DG20 3.5.2.2)."""

    w: float
    """Net vertical load per unit length, ``Ry Fy (tb cos²αb - ta cos²αa)`` (down positive)."""
    axial_vbe: float
    """Axial force from the VBE resisting the inward pull, ``Σ 0.5 Ry Fy sin²α tw hc``."""
    axial_web: float
    """Axial force from the webs along the HBE, ``0.5 Ry Fy (tb sin 2αb - ta sin 2αa) Lcf``."""

    @property
    def axial_max(self) -> float:
        """Next to the VBE in tension: ``P(VBE) + 0.5 P(web)`` (DG20 Eq. 5-20)."""
        return self.axial_vbe + 0.5 * self.axial_web

    @property
    def axial_min(self) -> float:
        return self.axial_vbe - 0.5 * self.axial_web


def hbe_loads(ry_fy: float, below: Panel | None, above: Panel | None) -> HbeLoads:
    """The tension field on an HBE between the panel ``below`` and the one ``above``."""

    def part(panel: Panel | None) -> tuple[float, float, float]:
        if panel is None:
            return 0.0, 0.0, 0.0
        return (
            ry_fy * panel.tw * math.cos(panel.alpha) ** 2,
            0.5 * ry_fy * math.sin(panel.alpha) ** 2 * panel.tw * panel.height,
            0.5 * ry_fy * panel.tw * math.sin(2.0 * panel.alpha) * panel.lcf,
        )

    wb, vb, pb = part(below)
    wa, va, pa = part(above)
    return HbeLoads(w=wb - wa, axial_vbe=vb + va, axial_web=pb - pa)


def hinge_moment(mpr: float, axial: float, py: float) -> float:
    """``Mpr*`` reduced for axial force (DG20 Eqs. 3-41, 3-42, LRFD)."""
    ratio = abs(axial) / py if py > 0.0 else 0.0
    if ratio < 0.2:
        return mpr * (1.0 - 0.5 * ratio)
    return max(0.0, 9.0 / 8.0 * mpr * (1.0 - ratio))


def hbe_shear(
    *, mpr_left: float, mpr_right: float, lh: float, point: float, w: float, lcf: float
) -> float:
    """``Vu = (Mpr*,l + Mpr*,r)/Lh + P/2 + w Lcf / 2`` (DG20 Eq. 3-43)."""
    return (mpr_left + mpr_right) / lh + 0.5 * point + 0.5 * w * lcf


def hbe_simple_moment(*, w: float, lh: float, point: float = 0.0) -> float:
    """Simple-span moment between the hinges, ``w Lh²/8 + P Lh/4`` (DG20 Eq. 3-57)."""
    return w * lh**2 / 8.0 + point * lh / 4.0


@dataclass(frozen=True)
class VbeLoads:
    """F5.3b loads of one storey's web on its VBE (DG20 3.5.2.3)."""

    horizontal: float
    """Inward load per unit height, ``Ry Fy tw sin²α``."""
    vertical: float
    """Vertical load per unit height, ``0.5 Ry Fy tw sin 2α``."""
    moment: float
    """Fixed-end moment of the storey, ``Ry Fy sin²α tw hc² / 12`` (Eq. 3-65)."""
    shear: float
    """``0.5 Ry Fy sin²α tw hc`` (Eq. 3-62)."""
    axial: float
    """Vertical force of the storey, ``0.5 Ry Fy sin 2α tw hc``."""


def vbe_loads(ry_fy: float, panel: Panel) -> VbeLoads:
    s2 = math.sin(panel.alpha) ** 2
    horizontal = ry_fy * panel.tw * s2
    vertical = 0.5 * ry_fy * panel.tw * math.sin(2.0 * panel.alpha)
    return VbeLoads(
        horizontal=horizontal,
        vertical=vertical,
        moment=horizontal * panel.height**2 / 12.0,
        shear=0.5 * horizontal * panel.height,
        axial=vertical * panel.height,
    )


__all__ = [
    "MIN_STRIPS",
    "OMEGA_V",
    "PHI_V",
    "HbeLoads",
    "Panel",
    "Strips",
    "VbeLoads",
    "available_shear",
    "hbe_loads",
    "hbe_minimum_inertia",
    "hbe_shear",
    "hbe_simple_moment",
    "hinge_moment",
    "strips",
    "tension_field_angle",
    "vbe_loads",
    "vbe_minimum_inertia",
    "web_shear_strength",
]
