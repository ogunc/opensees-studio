"""Two-way slabs without beams: design strips, reinforcement and deflection, ACI 318-19.

Everything works in **N, mm, MPa**; a strip moment is N·mm over the strip's
whole width. The service (:mod:`services.slab_design`) integrates the moments of
the shell model across each strip; this module turns them into steel and checks
the slab. Two-way shear at the columns is :mod:`.two_way_shear`.

**Strips** (8.4.1.5 and 8.4.1.6). A column strip extends ``min(l1, l2)/4`` on
each side of the column line; the middle strip is the rest of the panel.

**Direct design method** (8.10), for a flat plate (no beams, ``αf = 0``, no
edge beam, ``βt = 0``) and as the check of the integrated moments:
``Mo = qu l2 ln² / 8`` (8.10.3.2) split by Table 8.10.4.2 (end span 0.26 /
0.52 / 0.70, interior span 0.65 / 0.35) and given to the column strip by
8.10.5: 1.00 of the exterior negative (``βt = 0``), 0.75 of the interior
negative and 0.60 of the positive moment (``αf1 l2/l1 = 0``).

**Reinforcement** (8.5, 8.6, 8.7). ``As`` from ``φ Mn = Mu`` with ``φ = 0.9``
(a tension-controlled section; :func:`footing.flexural_strength` reports the
actual φ), at least ``0.0018 Ag`` (Table 24.4.3.2 for Grade 420 and above,
via 8.6.1.1), and bars at most ``min(2h, 450 mm)`` apart (8.7.2.2).

**Deflection** (24.2). ``Mcr = fr Ig / yt`` with ``fr = 0.62 λ √f'c``
(19.2.3.1), ``Icr`` of the cracked transformed section with
``n = Es / Ec``, ``Ec = 4700 √f'c`` (19.2.2.1), and
``Ie = Icr / (1 - ((2/3) Mcr / Ma)² (1 - Icr / Ig))`` when ``Ma > (2/3) Mcr``,
otherwise ``Ig`` (Table 24.2.3.5). A continuous span takes the average of the
positive and negative sections (24.2.3.7). The shell model is elastic with the
gross section, so its deflection is scaled by ``Ig / Ie`` of the strip; the
long-term part multiplies the sustained deflection by
``λΔ = ξ / (1 + 50 ρ')`` (24.2.4.1.1), ``ξ = 2.0`` at five years or more.
The limits are Table 24.2.2.

No Qt, no OpenSees.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal

from opensees_studio.core.design.footing import ES, min_steel_ratio, required_steel
from opensees_studio.core.design.two_way_shear import sqrt_fc

PHI_FLEXURE = 0.9

# Table 8.10.4.2, flat plate without edge beam; interior span from 8.10.4.1.
END_SPAN = {"exterior_negative": 0.26, "positive": 0.52, "interior_negative": 0.70}
INTERIOR_SPAN = {"interior_negative": 0.65, "positive": 0.35}

# 8.10.5.1, 8.10.5.2 and 8.10.5.5 with αf1 l2/l1 = 0 and βt = 0.
COLUMN_STRIP_SHARE = {"exterior_negative": 1.00, "interior_negative": 0.75, "positive": 0.60}

#: Table 24.2.2: the deflection a member may have, as a fraction of the span.
DEFLECTION_LIMITS: dict[str, tuple[float, str]] = {
    "roof_live": (1.0 / 180.0, "Flat roof, immediate live (L/180)"),
    "floor_live": (1.0 / 360.0, "Floor, immediate live (L/360)"),
    "sensitive": (1.0 / 480.0, "Supports elements likely to be damaged (L/480)"),
    "insensitive": (1.0 / 240.0, "Supports elements not likely to be damaged (L/240)"),
}


def column_strip_half_width(l1: float, l2: float) -> float:
    """Width of the column strip on one side of the column line (8.4.1.5)."""
    return min(l1, l2) / 4.0


def static_moment(qu: float, l2: float, ln: float) -> float:
    """``Mo = qu l2 ln² / 8`` (8.10.3.2): ``qu`` in N/mm², lengths in mm."""
    return qu * l2 * ln**2 / 8.0


@dataclass(frozen=True)
class StripMoment:
    """One critical section of a span: its total moment and its two strips."""

    section: str
    total: float
    column_strip: float
    middle_strip: float


def ddm_moments(mo: float, span: Literal["end", "interior"]) -> list[StripMoment]:
    """The direct design method's moments of one span of a flat plate."""
    factors = END_SPAN if span == "end" else INTERIOR_SPAN
    out = []
    for section, factor in factors.items():
        total = factor * mo
        column = COLUMN_STRIP_SHARE[section] * total
        out.append(StripMoment(section, total, column, total - column))
    return out


@dataclass(frozen=True)
class StripSteel:
    """The reinforcement one strip section needs."""

    mu: float
    width: float
    d: float
    required: float
    """From strength, mm²."""
    minimum: float
    """``0.0018 Ag``, mm²."""
    max_spacing: float
    bars: int
    """Bars of the chosen area at the larger of strength, minimum and spacing."""
    per_rib: int | None = None
    """Bars in each rib of a ribbed slab; None for a solid one."""

    @property
    def area(self) -> float:
        return max(self.required, self.minimum)


def strip_steel(
    mu: float, width: float, h: float, d: float, fc: float, fy: float, bar_area: float
) -> StripSteel:
    """The bars a strip of ``width`` needs for ``|mu|`` (8.5 to 8.7)."""
    required = required_steel(abs(mu), width, d, fc, fy)
    minimum = min_steel_ratio(fy) * width * h
    spacing = min(2.0 * h, 450.0)
    by_area = math.ceil(max(required, minimum) / bar_area - 1e-9) if math.isfinite(required) else 0
    by_spacing = math.ceil(width / spacing - 1e-9)
    return StripSteel(
        mu=mu,
        width=width,
        d=d,
        required=required,
        minimum=minimum,
        max_spacing=spacing,
        bars=max(by_area, by_spacing),
    )


def modulus_of_concrete(fc: float) -> float:
    """``Ec = 4700 √f'c`` (19.2.2.1.b), MPa."""
    return 4700.0 * math.sqrt(fc)


def cracking_moment(width: float, h: float, fc: float, lam: float = 1.0) -> float:
    """``Mcr = 0.62 λ √f'c Ig / (h/2)`` (19.2.3.1, 24.2.3.5), N·mm."""
    ig = width * h**3 / 12.0
    return 0.62 * lam * sqrt_fc(fc) * ig / (h / 2.0)


def cracked_inertia(width: float, d: float, steel: float, fc: float) -> float:
    """``Icr`` of a singly reinforced rectangle, mm⁴."""
    n = ES / modulus_of_concrete(fc)
    a, b, c = width / 2.0, n * steel, -n * steel * d
    kd = (-b + math.sqrt(b * b - 4.0 * a * c)) / (2.0 * a)
    return width * kd**3 / 3.0 + n * steel * (d - kd) ** 2


def effective_inertia(ma: float, mcr: float, ig: float, icr: float) -> float:
    """``Ie`` of Table 24.2.3.5 (ACI 318-19), mm⁴."""
    ma = abs(ma)
    if ma <= 2.0 / 3.0 * mcr:
        return ig
    return min(ig, icr / (1.0 - (2.0 / 3.0 * mcr / ma) ** 2 * (1.0 - icr / ig)))


def long_term_factor(rho_compression: float = 0.0, xi: float = 2.0) -> float:
    """``λΔ = ξ / (1 + 50 ρ')`` (24.2.4.1.1)."""
    return xi / (1.0 + 50.0 * rho_compression)


@dataclass(frozen=True)
class StripDeflection:
    """The cracked, long-term deflection of one strip against its limit."""

    ig: float
    ie: float
    immediate: float
    """Under the full service load, cracked, mm."""
    live: float
    """Immediate deflection due to the live load, mm."""
    long_term: float
    """Live plus the long-term part of the sustained load, mm."""
    span: float
    limit_kind: str

    @property
    def live_limit(self) -> float:
        kind = "roof_live" if self.limit_kind == "roof_live" else "floor_live"
        return DEFLECTION_LIMITS[kind][0] * self.span

    @property
    def long_term_limit(self) -> float:
        kind = self.limit_kind if self.limit_kind in ("sensitive", "insensitive") else "sensitive"
        return DEFLECTION_LIMITS[kind][0] * self.span


def strip_deflection(
    *,
    elastic_total: float,
    elastic_sustained: float,
    ig: float,
    ie: float,
    span: float,
    limit_kind: str = "sensitive",
    rho_compression: float = 0.0,
) -> StripDeflection:
    """Scale the gross-section deflections of the model by ``Ig / Ie``."""
    scale = ig / ie
    total = abs(elastic_total) * scale
    sustained = abs(elastic_sustained) * scale
    live = max(total - sustained, 0.0)
    return StripDeflection(
        ig=ig,
        ie=ie,
        immediate=total,
        live=live,
        long_term=live + long_term_factor(rho_compression) * sustained,
        span=span,
        limit_kind=limit_kind,
    )


__all__ = [
    "COLUMN_STRIP_SHARE",
    "DEFLECTION_LIMITS",
    "END_SPAN",
    "INTERIOR_SPAN",
    "StripDeflection",
    "StripMoment",
    "StripSteel",
    "column_strip_half_width",
    "cracked_inertia",
    "cracking_moment",
    "ddm_moments",
    "effective_inertia",
    "long_term_factor",
    "modulus_of_concrete",
    "static_moment",
    "strip_deflection",
    "strip_steel",
]
