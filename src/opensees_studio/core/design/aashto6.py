"""AASHTO LRFD Bridge Design Specifications, 9th ed. (2020), Section 6: axial members.

The factored axial resistances of a steel member, in any consistent units (the
formulas are dimensionless in ``E/Fy``):

* tension, 6.8.2.1: ``Pr = min(φy Fy Ag, φu Fu An Rp U)`` with ``φy = 0.95`` and
  ``φu = 0.80`` (6.5.4.2); ``Rp`` 0.90 for holes punched full size, 1.0 drilled
  or reamed; ``U`` the shear lag factor of 6.8.2.2;
* compression, 6.9.4.1.1: ``Po = Fy Ag``; ``Pn = 0.658^(Po/Pe) Po`` while
  ``Po/Pe ≤ 2.25``, else ``0.877 Pe``, ``Pe = π² E Ag/(KL/r)²`` (6.9.4.1.2),
  ``φc = 0.95``;
* slender elements, 6.9.4.2: ``b/t > λr`` of Table 6.9.4.2.1-1 makes
  ``Pn = Fcr Aeff`` with ``Fcr = Pcr/Ag`` and ``Aeff = Ag - Σ(b - be) t``,
  ``be = b[(1 - c1 √(Fel/Fcr)) √(Fel/Fcr) - c3]`` past ``λr √(Fy/Fcr)``,
  ``Fel = (c2 λr/(b/t))² Fy`` with ``c1``, ``c2``, ``c3`` of Table 6.9.4.2.2b-1
  (its ``c2`` is Eq. 6.9.4.2.2b-3 to two decimals); round tubes by 6.9.4.2.2c;
* single angles, 6.9.4.4: flexural buckling with
  ``(KL/r)eff = 72 + 0.75 L/rx`` up to ``L/rx = 80``, ``32 + 1.25 L/rx``
  beyond it (equal legs, or unequal connected by the longer leg);
* slenderness, 6.8.4 and 6.9.3: ``L/r ≤ 200`` (primary) or 240 (secondary) in
  tension, ``KL/r ≤ 120`` or 140 in compression.

HSS walls are taken at the design thickness ``0.93 t`` (6.12.1.2.4) by the
caller. No Qt, no OpenSees.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

PHI_Y = 0.95
PHI_U = 0.80
PHI_C = 0.95
PHI_F = 1.00
#: 6.12.1.2.4: HSS not produced to ASTM A1085.
HSS_DESIGN_THICKNESS = 0.93
#: 4.6.2.5: compression members of trusses.
K_BOLTED_OR_WELDED = 0.750
K_PINNED = 0.875

#: 6.9.3 and 6.8.4: (compression, tension) limits.
SLENDERNESS_LIMITS: dict[str, tuple[float, float]] = {
    "primary": (120.0, 200.0),
    "secondary": (140.0, 240.0),
}


class AashtoError(ValueError):
    """Numbers outside what Section 6 covers here."""


@dataclass(frozen=True)
class ElementKind:
    """A row of Tables 6.9.4.2.1-1 and 6.9.4.2.2b-1."""

    name: str
    lambda_r: float
    """Coefficient of ``√(E/Fy)``."""
    c1: float
    c2: float
    """As Table 6.9.4.2.2b-1 lists it: Eq. 6.9.4.2.2b-3 rounded to two decimals."""
    c3: float

    @property
    def c2_equation(self) -> float:
        """Eq. 6.9.4.2.2b-3."""
        return (1.0 - math.sqrt(1.0 - 4.0 * self.c1 * (1.0 + self.c3))) / (2.0 * self.c1)


ROLLED_FLANGE = ElementKind("flange of a rolled I-section", 0.56, 0.22, 1.49, 0.0)
ROLLED_WEB = ElementKind("web of a rolled I-section", 1.49, 0.18, 1.31, 0.0)
ANGLE_LEG = ElementKind("outstanding leg of a single angle", 0.45, 0.22, 1.49, 0.0)
COLD_FORMED_HSS_WALL = ElementKind("wall of a cold-formed rectangular HSS", 1.28, 0.22, 1.49, 0.0)
HOT_FORMED_HSS_WALL = ElementKind("wall of a hot-formed rectangular HSS", 1.40, 0.20, 1.38, 0.0)


@dataclass(frozen=True)
class PlateElement:
    kind: ElementKind
    b: float
    t: float
    count: int = 1


def tension_resistance(
    fy: float, fu: float, ag: float, *, an: float | None = None, rp: float = 1.0, u: float = 1.0
) -> tuple[float, float]:
    """``(φy Fy Ag, φu Fu An Rp U)`` of Eqs. 6.8.2.1-1 and -2 (``An = Ag`` when not given)."""
    if fy <= 0.0 or fu <= 0.0 or ag <= 0.0:
        raise AashtoError("Fy, Fu and Ag must be positive.")
    net = ag if an is None else an
    if not 0.0 < net <= ag:
        raise AashtoError("The net area is positive and at most the gross area.")
    if not 0.0 < rp <= 1.0 or not 0.0 < u <= 1.0:
        raise AashtoError("Rp and U are between 0 and 1.")
    return PHI_Y * fy * ag, PHI_U * fu * net * rp * u


def nominal_compression(fy: float, e: float, ag: float, klr: float) -> float:
    """Pn of Eqs. 6.9.4.1.1-1 and -2 for flexural buckling at ``KL/r``."""
    if klr <= 0.0:
        raise AashtoError("KL/r must be positive.")
    po = fy * ag
    pe = math.pi**2 * e * ag / klr**2
    if po / pe <= 2.25:
        return float(0.658 ** (po / pe)) * po
    return 0.877 * pe


def limiting_ratio(kind: ElementKind, e: float, fy: float) -> float:
    """``λr`` of Table 6.9.4.2.1-1."""
    return kind.lambda_r * math.sqrt(e / fy)


def effective_width(element: PlateElement, e: float, fy: float, fcr: float) -> float:
    """``be`` of Eqs. 6.9.4.2.2b-1 and -2."""
    lam = limiting_ratio(element.kind, e, fy)
    ratio = element.b / element.t
    if ratio <= lam * math.sqrt(fy / fcr):
        return element.b
    fel = (element.kind.c2 * lam / ratio) ** 2 * fy
    root = math.sqrt(fel / fcr)
    return element.b * ((1.0 - element.kind.c1 * root) * root - element.kind.c3)


def is_slender(elements: Sequence[PlateElement], e: float, fy: float) -> bool:
    """Any element past its ``λr`` (6.9.4.2.1)."""
    return any(p.b / p.t > limiting_ratio(p.kind, e, fy) for p in elements)


def plate_compression(
    fy: float, e: float, ag: float, klr: float, elements: Sequence[PlateElement]
) -> tuple[float, float]:
    """``(Pn, Aeff)``: 6.9.4.1.1, or 6.9.4.2.2a-1 and -3 with slender elements."""
    pcr = nominal_compression(fy, e, ag, klr)
    if not is_slender(elements, e, fy):
        return pcr, ag
    fcr = pcr / ag
    aeff = ag - sum((p.b - effective_width(p, e, fy, fcr)) * p.t * p.count for p in elements)
    return fcr * aeff, aeff


def round_tube_area(e: float, fy: float, ag: float, d: float, t: float) -> float:
    """``Aeff`` of Eqs. 6.9.4.2.2c-1 and -2."""
    ratio = d / t
    if ratio <= 0.11 * e / fy:
        return ag
    if ratio <= 0.45 * e / fy:
        return (0.038 * e / (fy * ratio) + 2.0 / 3.0) * ag
    raise AashtoError(f"D/t = {ratio:.1f} is above 0.45 E/Fy: 6.9.4.2.2c does not cover it.")


def round_tube_compression(fy: float, e: float, ag: float, klr: float, d: float, t: float) -> float:
    """Pn of a round tube or round HSS (6.9.4.2.2a-1 with 6.9.4.2.2c)."""
    pcr = nominal_compression(fy, e, ag, klr)
    return pcr / ag * round_tube_area(e, fy, ag, d, t)


def angle_effective_slenderness(length: float, rx: float) -> float:
    """``(KL/r)eff`` of Eqs. 6.9.4.4-1 and -2 (equal legs, or unequal through the longer leg)."""
    ratio = length / rx
    return 72.0 + 0.75 * ratio if ratio <= 80.0 else 32.0 + 1.25 * ratio


__all__ = [
    "ANGLE_LEG",
    "COLD_FORMED_HSS_WALL",
    "HOT_FORMED_HSS_WALL",
    "HSS_DESIGN_THICKNESS",
    "K_BOLTED_OR_WELDED",
    "K_PINNED",
    "PHI_C",
    "PHI_F",
    "PHI_U",
    "PHI_Y",
    "ROLLED_FLANGE",
    "ROLLED_WEB",
    "SLENDERNESS_LIMITS",
    "AashtoError",
    "ElementKind",
    "PlateElement",
    "angle_effective_slenderness",
    "effective_width",
    "is_slender",
    "limiting_ratio",
    "nominal_compression",
    "plate_compression",
    "round_tube_area",
    "round_tube_compression",
    "tension_resistance",
]
