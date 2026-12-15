"""AISC 341-22 Section F3: links of eccentrically braced frames (EBF), I-shaped.

Strength (F3.5b.2), with ``αs Pr / Py`` the axial ratio (``αs`` 1.0 LRFD, 1.5 ASD):

    Alw = (d - 2 tf) tw                                       (F3-4)
    Vp  = 0.6 Fy Alw                     αs Pr/Py <= 0.15     (F3-2)
        = 0.6 Fy Alw sqrt(1 - (αs Pr/Py)^2)   otherwise       (F3-3)
    Mp  = Fy Z                           αs Pr/Py <= 0.15     (F3-8)
        = Fy Z (1 - αs Pr/Py) / 0.85          otherwise       (F3-9)
    Vn  = min(Vp, 2 Mp / e),   φv = 0.90, Ωv = 1.67           (F3-1, F3-7)

Length (F3.5b.3, only when ``αs Pr/Py > 0.15``), with ``ρ' = (Pr/Py)/(Vr/Vy)``:
``e <= 1.6 Mp/Vp`` for ``ρ' <= 0.5``, else ``1.6 Mp/Vp (1.15 - 0.3 ρ')``.

Rotation (F3.4a): at most 0.08 rad for ``e <= 1.6 Mp/Vp``, 0.02 rad for
``e >= 2.6 Mp/Vp``, linear between. The rotation is the inelastic part of the
design earthquake drift (F3.3), as in Commentary Figure C-F3.4:
``γp = (L/e) θp`` with ``θp = (Cd/Ie - 1) θe``, ``θe`` the elastic storey drift
ratio of the analysis.

Stiffeners (F3.5b.4) and the adjusted link shear of the capacity design
(F3.3: ``1.25 Ry Vn``, 0.88 of it for the beam outside the link) complete the
link. Box links are not covered. No Qt, no OpenSees.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from opensees_studio.core.design.aisc341 import Ductility, Method, alpha_s, limit

PHI_V = 0.90
OMEGA_V = 1.67
#: F3.3: strain hardening of an I-shaped link over its expected strength.
STRAIN_HARDENING = 1.25
#: F3.3 exception (a): the beam outside the link may take this share of it.
BEAM_OUTSIDE_FACTOR = 0.88
#: F3.5b.2: the axial ratio above which Vp and Mp are reduced.
AXIAL_LIMIT = 0.15
SHORT_LINK = 1.6
LONG_LINK = 2.6
#: F3.5b.4: no intermediate stiffeners beyond this many Mp/Vp.
NO_STIFFENER_LINK = 5.0
ROTATION_SHORT = 0.08
ROTATION_LONG = 0.02


@dataclass(frozen=True)
class LinkStrength:
    """F3.5b.2 for one axial force."""

    alw: float
    py: float
    vy: float
    """Shear yield strength 0.6 Fy Alw (F3-13)."""
    axial_ratio: float
    """``αs Pr / Py``."""
    vp: float
    mp: float
    vn: float
    governs: str
    """``"shear"`` (F3-1) or ``"flexure"`` (F3-7)."""

    @property
    def ratio_e(self) -> float:
        """``Mp / Vp``: the link lengths of F3 are multiples of it."""
        return self.mp / self.vp if self.vp > 0.0 else math.inf


def web_area(d: float, tf: float, tw: float) -> float:
    """F3-4: ``(d - 2 tf) tw``."""
    return (d - 2.0 * tf) * tw


def link_strength(
    *,
    d: float,
    tf: float,
    tw: float,
    area: float,
    z: float,
    fy: float,
    e: float,
    pr: float = 0.0,
    method: Method = "LRFD",
) -> LinkStrength:
    """Vp, Mp and Vn of an I-shaped link of length ``e`` under axial force ``pr``."""
    if e <= 0.0 or fy <= 0.0:
        raise ValueError("The link length and Fy must be positive.")
    alw = web_area(d, tf, tw)
    py = fy * area
    vy = 0.6 * fy * alw
    ratio = alpha_s(method) * abs(pr) / py if py > 0.0 else 0.0
    if ratio <= AXIAL_LIMIT:
        vp, mp = vy, fy * z
    else:
        vp = vy * math.sqrt(max(0.0, 1.0 - min(ratio, 1.0) ** 2))
        mp = fy * z * max(0.0, 1.0 - ratio) / 0.85
    flexure = 2.0 * mp / e
    if flexure < vp:
        return LinkStrength(alw, py, vy, ratio, vp, mp, flexure, "flexure")
    return LinkStrength(alw, py, vy, ratio, vp, mp, vp, "shear")


def available_shear(vn: float, method: str = "LRFD") -> float:
    """``φv Vn`` (LRFD) or ``Vn / Ωv`` (ASD)."""
    return PHI_V * vn if method == "LRFD" else vn / OMEGA_V


def length_limit(strength: LinkStrength, *, pr: float, vr: float) -> float | None:
    """F3-10/11: the longest link allowed, None when the axial force does not limit it."""
    if strength.axial_ratio <= AXIAL_LIMIT:
        return None
    rho = (abs(pr) / strength.py) / (abs(vr) / strength.vy) if vr and strength.py else math.inf
    base = SHORT_LINK * strength.ratio_e
    return base if rho <= 0.5 else base * (1.15 - 0.3 * rho)


def rotation_limit(e: float, ratio_e: float) -> float:
    """F3.4a: the allowed link rotation for a link of ``e = k Mp/Vp``."""
    k = e / ratio_e if ratio_e > 0.0 else math.inf
    if k <= SHORT_LINK:
        return ROTATION_SHORT
    if k >= LONG_LINK:
        return ROTATION_LONG
    share = (k - SHORT_LINK) / (LONG_LINK - SHORT_LINK)
    return ROTATION_SHORT + share * (ROTATION_LONG - ROTATION_SHORT)


@dataclass(frozen=True)
class LinkRotation:
    theta_e: float
    """Elastic storey drift ratio of the analysis, δxe / h."""
    theta_p: float
    """Inelastic storey drift ratio, (Cd/Ie - 1) θe."""
    bay: float
    gamma_p: float
    """Link rotation angle (L/e) θp."""


def link_rotation(theta_e: float, *, bay: float, e: float, cd: float, ie: float) -> LinkRotation:
    """Commentary Figure C-F3.4: the rotation of the link at the design drift."""
    theta_p = max(0.0, cd / ie - 1.0) * abs(theta_e)
    return LinkRotation(abs(theta_e), theta_p, bay, bay / e * theta_p)


@dataclass(frozen=True)
class Stiffeners:
    """F3.5b.4: what an I-shaped link needs, in the project's lengths."""

    end_width: float
    """Width of each of the two end stiffeners, (bf - 2 tw) / 2."""
    end_thickness: float
    spacing: float | None
    """Largest spacing of the intermediate stiffeners (F3.5b.4 (a) or (c)); None = none."""
    at_ends: bool
    """An intermediate stiffener 1.5 bf from each end (F3.5b.4 (b) or (c))."""
    both_sides: bool
    """Intermediate stiffeners on both sides of the web (d >= 25 in)."""
    width: float
    """Width of an intermediate stiffener, bf/2 - tw."""
    thickness: float
    end_offset: float
    """1.5 bf."""


def stiffeners(
    *, d: float, bf: float, tw: float, e: float, ratio_e: float, gamma_p: float, inch: float
) -> Stiffeners:
    """F3.5b.4 for a link rotation ``gamma_p`` (the spacing of (a) is interpolated in it)."""
    k = e / ratio_e if ratio_e > 0.0 else math.inf
    minimum = 0.375 * inch
    spacing: float | None = None
    if k < LONG_LINK:
        tight, loose = 30.0 * tw - d / 5.0, 52.0 * tw - d / 5.0
        gamma = min(max(gamma_p, ROTATION_LONG), ROTATION_SHORT)
        share = (gamma - ROTATION_LONG) / (ROTATION_SHORT - ROTATION_LONG)
        spacing = loose + share * (tight - loose)
    at_ends = SHORT_LINK < k < NO_STIFFENER_LINK
    return Stiffeners(
        end_width=(bf - 2.0 * tw) / 2.0,
        end_thickness=max(0.75 * tw, minimum),
        spacing=spacing,
        at_ends=at_ends,
        both_sides=d >= 25.0 * inch,
        width=bf / 2.0 - tw,
        thickness=max(tw, minimum),
        end_offset=1.5 * bf,
    )


def adjusted_shear(vn: float, ry: float) -> float:
    """F3.3: the adjusted link shear strength of an I-shaped link, 1.25 Ry Vn."""
    return STRAIN_HARDENING * ry * vn


@dataclass(frozen=True)
class SlendernessCheck:
    element: str
    case: int
    ductility: str
    ratio: float
    limit: float

    @property
    def ok(self) -> bool:
        return self.ratio <= self.limit + 1e-9


def link_slenderness(
    *,
    flange_ratio: float,
    web_ratio: float,
    e: float,
    ratio_e: float,
    elastic: float,
    ry: float,
    fy: float,
    ca_value: float,
) -> list[SlendernessCheck]:
    """F3.5b.1: highly ductile link, flanges moderately ductile for ``e <= 1.6 Mp/Vp``."""
    flange: Ductility = "moderate" if e <= SHORT_LINK * ratio_e * (1.0 + 1e-9) else "high"
    return [
        SlendernessCheck(
            "Flange", 7, flange, flange_ratio, limit(7, elastic, ry, fy, ductility=flange)
        ),
        SlendernessCheck(
            "Web",
            13,
            "high",
            web_ratio,
            limit(13, elastic, ry, fy, ductility="high", ca_value=ca_value),
        ),
    ]


__all__ = [
    "BEAM_OUTSIDE_FACTOR",
    "LinkRotation",
    "LinkStrength",
    "SlendernessCheck",
    "Stiffeners",
    "adjusted_shear",
    "available_shear",
    "length_limit",
    "link_rotation",
    "link_slenderness",
    "link_strength",
    "rotation_limit",
    "stiffeners",
    "web_area",
]
