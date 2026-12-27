"""Strength and stiffness of one rib of a ribbed or waffle slab, ACI 318-19.

Everything is in **N, mm, MPa** and for **one rib** with its share of topping.

* **Sagging**: a T section. The flange is the rib spacing, at most ``bw + 16 hf``
  (Table 6.3.2.1). **Hogging**: the rib's bottom, the narrowest width of a
  tapered rib, is in compression.
* **Minimum steel** where the analysis asks for tension: 9.6.1.2 for one-way
  ribs, ``max(0.25 √f'c, 1.4) bw d / fy`` or a third more than the strength needs
  (9.6.1.3); ``0.0018 Ag`` for two-way joists (8.6.1.1).
* **Shear** without stirrups: ``Vc = 0.66 λs λ ρw^(1/3) √f'c bw d``, at most
  ``0.42 λ √f'c bw d`` (Table 22.5.5.1 (c), 22.5.5.1.1), 10 % more in joist
  construction (8.8.1.5, 9.8.1.5), ``φ = 0.75``. ``bw`` is the mean width of the rib.
* **Stiffness** for the deflection: ``Ig`` and ``Mcr`` of the T section, whose
  tension face differs with the sign of the moment, and ``Icr`` of the T.

No Qt, no OpenSees.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from opensees_studio.core.design.footing import ES, beta1, min_steel_ratio, required_steel
from opensees_studio.core.design.slab import (
    PHI_FLEXURE,
    cracked_inertia,
    effective_inertia,
    modulus_of_concrete,
)
from opensees_studio.core.design.two_way_shear import sqrt_fc

PHI_SHEAR = 0.75


@dataclass(frozen=True)
class Rib:
    """One rib with the topping of its spacing, mm."""

    spacing: float
    bottom: float
    """Width at the bottom."""
    web: float
    """Mean width."""
    topping: float
    depth: float
    """Topping and rib."""
    area: float
    centroid: float
    """From the bottom."""
    inertia: float
    two_way: bool = False
    joist: bool = True
    """Within the limits of 8.8 or 9.8."""

    @property
    def flange(self) -> float:
        """Effective width of the topping (Table 6.3.2.1)."""
        return min(self.spacing, self.web + 16.0 * self.topping)


def rib_required_steel(mu: float, rib: Rib, d: float, fc: float, fy: float) -> float:
    """``As`` for ``0.9 Mn = |mu|``; ``mu`` positive when it sags; inf when it cannot."""
    if mu <= 0.0:
        return required_steel(-mu, rib.bottom, d, fc, fy)
    flat = required_steel(mu, rib.flange, d, fc, fy)
    if flat * fy / (0.85 * fc * rib.flange) <= rib.topping:
        return flat
    overhang = 0.85 * fc * (rib.flange - rib.web) * rib.topping
    rest = mu - PHI_FLEXURE * overhang * (d - rib.topping / 2.0)
    return overhang / fy + required_steel(rest, rib.web, d, fc, fy)


def rib_strength(steel: float, rib: Rib, d: float, fc: float, fy: float, *, sags: bool) -> float:
    """``φ Mn`` with ``steel`` at the tension face, φ by 21.2.2."""
    if steel <= 0.0:
        return 0.0
    tension = steel * fy
    width = rib.flange if sags else rib.bottom
    a = tension / (0.85 * fc * width)
    mn = tension * (d - a / 2.0)
    if sags and a > rib.topping:
        overhang = 0.85 * fc * (rib.flange - rib.web) * rib.topping
        a = (tension - overhang) / (0.85 * fc * rib.web)
        mn = overhang * (d - rib.topping / 2.0) + (tension - overhang) * (d - a / 2.0)
    c = a / beta1(fc)
    if c >= d:
        return 0.0
    strain, yielding = 0.003 * (d - c) / c, fy / ES
    phi = min(max(0.65 + 0.25 * (strain - yielding) / 0.003, 0.65), 0.90)
    return phi * mn


def rib_minimum_steel(required: float, rib: Rib, d: float, fc: float, fy: float) -> float:
    """The least steel where ``required`` is not zero."""
    if required <= 0.0:
        return 0.0
    if rib.two_way:
        return min_steel_ratio(fy) * rib.area
    least = max(0.25 * sqrt_fc(fc), 1.4) / fy * rib.web * d
    return min(least, 4.0 / 3.0 * required)


def rib_shear_strength(steel: float, rib: Rib, d: float, fc: float, lam: float = 1.0) -> float:
    """``φ Vc`` of a rib without stirrups, with ``steel`` in tension there."""
    size = min(math.sqrt(2.0 / (1.0 + 0.004 * d)), 1.0)
    ratio = steel / (rib.web * d)
    stress = min(0.66 * size * float(ratio ** (1.0 / 3.0)), 0.42) * lam * sqrt_fc(fc)
    return PHI_SHEAR * (1.1 if rib.joist else 1.0) * stress * rib.web * d


def rib_cracked_inertia(steel: float, rib: Rib, d: float, fc: float, *, sags: bool) -> float:
    """``Icr`` of the transformed cracked section."""
    if not sags:
        return cracked_inertia(rib.bottom, d, steel, fc)
    n = ES / modulus_of_concrete(fc)
    b, bw, hf = rib.flange, rib.web, rib.topping
    x = (-n * steel + math.sqrt((n * steel) ** 2 + 2.0 * b * n * steel * d)) / b
    if x > hf:  # the neutral axis is in the rib
        half, linear = bw / 2.0, (b - bw) * hf + n * steel
        constant = -(b - bw) * hf**2 / 2.0 - n * steel * d
        x = (-linear + math.sqrt(linear**2 - 4.0 * half * constant)) / (2.0 * half)
    hollow = (b - bw) * max(x - hf, 0.0) ** 3 / 3.0
    return b * x**3 / 3.0 - hollow + n * steel * (d - x) ** 2


def rib_stiffness_ratio(
    ma: float, steel: float, rib: Rib, d: float, fc: float, lam: float
) -> float:
    """``Ie / Ig`` of a rib under ``ma`` (positive when it sags), Table 24.2.3.5."""
    sags = ma > 0.0
    tension_face = rib.centroid if sags else rib.depth - rib.centroid
    mcr = 0.62 * lam * sqrt_fc(fc) * rib.inertia / tension_face
    icr = min(rib_cracked_inertia(steel, rib, d, fc, sags=sags), rib.inertia)
    return effective_inertia(ma, mcr, rib.inertia, icr) / rib.inertia


__all__ = [
    "PHI_SHEAR",
    "Rib",
    "rib_cracked_inertia",
    "rib_minimum_steel",
    "rib_required_steel",
    "rib_shear_strength",
    "rib_stiffness_ratio",
    "rib_strength",
]
