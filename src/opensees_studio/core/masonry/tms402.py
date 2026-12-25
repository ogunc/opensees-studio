"""Strength design of reinforced masonry shear walls: TMS 402-16 chapter 9.

The formulas only, in any consistent units: ``psi`` is one psi in the stresses
used, because the shear strength of the masonry is written in ``sqrt(f'm)``
with f'm in psi. :mod:`.tms402_check` applies them to the walls of a project.

* **Flexure and axial load** (9.3.2): plane sections, the masonry at its
  maximum useful strain ``εmu`` (0.0025 concrete, 0.0035 clay) at the
  compression end, a stress block ``0.80 f'm`` over ``a = 0.80 c``, the bars
  elastic and perfectly plastic at ``fy``, the tensile strength of the masonry
  neglected. :func:`section_forces` gives ``(Pn, Mn)`` for one neutral axis
  depth and :func:`nominal_moment` the ``Mn`` that goes with an axial load.
* **Axial strength** (9.3.4.1.1): ``Pn = 0.80 [0.80 f'm (An - As) + fy As]``
  times ``1 - (h / 140 r)²`` up to ``h/r = 99`` and ``(70 r / h)²`` past it.
* **Shear** (9.3.4.1.2): ``Vn = (Vnm + Vns) γg`` with
  ``Vnm = [4.0 - 1.75 (Mu / Vu dv)] An sqrt(f'm) + 0.25 Pu`` (``Mu / Vu dv`` at
  most 1), ``Vns = 0.5 (Av / s) fy dv``, and at most ``6 An sqrt(f'm) γg``
  for ``Mu / Vu dv ≤ 0.25`` and ``4 An sqrt(f'm) γg`` from 1.0 on, straight
  between. ``γg`` is 1.0 for a wall grouted solid and 0.75 for one partially
  grouted.
* **Maximum flexural reinforcement** (9.3.3.2): with the masonry at ``εmu``
  and the extreme tension bar at ``α εy``, the section must still hold the
  axial load ``D + 0.75 L + 0.525 QE``; ``α`` is 1.5, 3 or 4
  (:func:`strain_multiple`).

The clauses and equations were checked against the text of TMS 402-16.

The same equations stand in the 2008 MSJC Code (3.3.3.5, 3.3.4.1), the edition
of the worked examples the tests reproduce (Taly 2011, Klingner 2010).
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

UnitKind = Literal["concrete", "clay"]
WallClass = Literal["ordinary", "intermediate", "special"]

#: Maximum useful compressive strain of the masonry (9.3.2 c).
EPS_MU: dict[str, float] = {"concrete": 0.0025, "clay": 0.0035}
#: Strength reduction factors (9.1.4).
PHI_FLEXURE = 0.9
PHI_SHEAR = 0.8
#: Es of the reinforcement, ksi (4.2.2).
ES_KSI = 29_000.0
#: γg of 9.3.4.1.2: grouted solid, partially grouted.
GAMMA_G = {"full": 1.0, "partial": 0.75}


@dataclass(frozen=True)
class Bar:
    """A vertical bar: its distance from the wall's start and its area."""

    x: float
    area: float


@dataclass(frozen=True)
class Section:
    """A wall in its own plane: length, thickness, bars and materials."""

    length: float
    thickness: float
    bars: tuple[Bar, ...]
    fm: float
    fy: float
    es: float
    eps_mu: float
    compression_steel: bool = True
    """Count the bars in compression (TMS 402 permits it for the maximum
    reinforcement; the worked examples count it in the strength too)."""

    @property
    def steel_area(self) -> float:
        return sum(b.area for b in self.bars)

    @property
    def eps_y(self) -> float:
        return self.fy / self.es

    def mirrored(self) -> Section:
        """The same wall bent the other way: the bars measured from its end."""
        bars = tuple(Bar(self.length - b.x, b.area) for b in reversed(self.bars))
        return Section(
            self.length,
            self.thickness,
            bars,
            self.fm,
            self.fy,
            self.es,
            self.eps_mu,
            self.compression_steel,
        )


def _bar_stress(section: Section, strain: float) -> float:
    stress = max(-section.fy, min(section.fy, section.es * strain))
    if stress > 0.0 and not section.compression_steel:
        return 0.0
    return stress


def section_forces(section: Section, c: float) -> tuple[float, float]:
    """``(Pn, Mn)`` with the neutral axis ``c`` from the wall's start.

    Compression is positive; the moment is about the wall's centre, positive
    when it compresses the start.
    """
    half = section.length / 2.0
    a = min(0.80 * c, section.length)
    block = 0.80 * section.fm * a * section.thickness
    p = block
    m = block * (half - a / 2.0)
    for bar in section.bars:
        strain = section.eps_mu * (c - bar.x) / c
        force = bar.area * _bar_stress(section, strain)
        p += force
        m += force * (half - bar.x)
    return p, m


def squash_load(section: Section) -> float:
    """``Pn`` of the section with the whole length compressed."""
    steel = section.steel_area * section.fy if section.compression_steel else 0.0
    return 0.80 * section.fm * section.length * section.thickness + steel


@dataclass(frozen=True)
class Flexure:
    """The nominal moment for one axial load, and the strains that go with it."""

    pn: float
    mn: float
    c: float
    steel_strain: float
    """Strain of the extreme tension bar (positive in tension)."""


def nominal_moment(section: Section, axial: float) -> Flexure | None:
    """``Mn`` that goes with the axial load ``axial`` (compression positive).

    None when the axial load is more than the section can carry, or a
    tension the bars cannot.
    """
    if not section.bars and axial < 0.0:
        return None
    low, high = 1e-9 * section.length, 1e3 * section.length
    if axial > section_forces(section, high)[0] or axial < section_forces(section, low)[0]:
        return None
    for _ in range(200):
        mid = 0.5 * (low + high)
        if section_forces(section, mid)[0] < axial:
            low = mid
        else:
            high = mid
        if high - low < 1e-12 * section.length:
            break
    c = 0.5 * (low + high)
    p, m = section_forces(section, c)
    extreme = max((b.x for b in section.bars), default=section.length)
    return Flexure(p, m, c, section.eps_mu * (extreme - c) / c)


def axial_strength(
    section: Section, height: float, *, steel: bool | None = None
) -> tuple[float, float]:
    """``(Pn, h/r)`` of 9.3.4.1.1; ``height`` the effective height."""
    r = section.thickness / math.sqrt(12.0)
    slender = height / r
    use_steel = section.compression_steel if steel is None else steel
    a_s = section.steel_area if use_steel else 0.0
    an = section.length * section.thickness
    base = 0.80 * (0.80 * section.fm * (an - a_s) + section.fy * a_s)
    if slender <= 99.0:
        return base * (1.0 - (height / (140.0 * r)) ** 2), slender
    return base * (70.0 * r / height) ** 2, slender


@dataclass(frozen=True)
class Shear:
    vnm: float
    vns: float
    vn_max: float
    vn: float
    ratio_m_vd: float
    """``Mu / Vu dv`` as used (between 0 and 1)."""


def shear_strength(
    *,
    an: float,
    fm: float,
    mu: float,
    vu: float,
    dv: float,
    pu: float,
    av: float,
    s: float,
    fy: float,
    psi: float,
    gamma_g: float = 1.0,
) -> Shear:
    """The nominal shear strength of 9.3.4.1.2."""
    ratio = abs(mu) / (abs(vu) * dv) if vu != 0.0 else 1.0
    ratio = min(max(ratio, 0.0), 1.0)
    root = math.sqrt(fm / psi) * psi
    vnm = (4.0 - 1.75 * ratio) * an * root + 0.25 * max(pu, 0.0)
    vns = 0.5 * av / s * fy * dv if s > 0.0 else 0.0
    limit = 6.0 if ratio <= 0.25 else 6.0 - 2.0 * (ratio - 0.25) / 0.75
    vn_max = limit * an * root * gamma_g
    return Shear(vnm, vns, vn_max, min((vnm + vns) * gamma_g, vn_max), ratio)


def strain_multiple(wall_class: WallClass, ratio_m_vd: float) -> float:
    """``α`` of 9.3.3.2 for in-plane loads.

    For ``Mu / Vu dv ≥ 1``: 1.5 ordinary (9.3.3.2.1), 3 intermediate
    (9.3.3.2.2), 4 special walls (9.3.3.2.3). Below 1 a wall has no limit only
    when it is designed with ``R ≤ 1.5`` (9.3.3.2.4); every reinforced shear
    wall of ASCE 7 Table 12.2-1 has ``R ≥ 2``, so it takes the 1.5 of
    9.3.3.2.1, whatever its class.
    """
    if ratio_m_vd >= 1.0:
        return {"ordinary": 1.5, "intermediate": 3.0, "special": 4.0}[wall_class]
    return 1.5


def critical_axial_capacity(section: Section, alpha: float) -> float:
    """The axial load the section holds at the critical strain of 9.3.3.2.

    The masonry at ``εmu`` and the extreme tension bar at ``α εy``; the bars
    in compression count (9.3.3.2 e). The flexural reinforcement is within
    the limit while this is at least the axial load of the check.
    """
    if not section.bars:
        return math.inf
    d = max(b.x for b in section.bars)
    c = section.eps_mu / (section.eps_mu + alpha * section.eps_y) * d
    full = Section(
        section.length,
        section.thickness,
        section.bars,
        section.fm,
        section.fy,
        section.es,
        section.eps_mu,
        True,
    )
    return section_forces(full, c)[0]


def bar_layout(
    length: float, cover: float, spacing: float, area: float, end_area: float = 0.0
) -> tuple[Bar, ...]:
    """Vertical bars from ``cover`` to ``length - cover`` at most ``spacing`` apart.

    The two end bars take ``end_area`` when it is given.
    """
    span = max(length - 2.0 * cover, 0.0)
    count = max(math.ceil(span / spacing - 1e-9), 1) + 1 if span > 0.0 else 1
    if count == 1:
        return (Bar(length / 2.0, end_area or area),)
    step = span / (count - 1)
    bars = [Bar(cover + i * step, area) for i in range(count)]
    if end_area > 0.0:
        bars[0] = Bar(bars[0].x, end_area)
        bars[-1] = Bar(bars[-1].x, end_area)
    return tuple(bars)


def interaction_points(section: Section, count: int = 40) -> list[tuple[float, float]]:
    """``(Pn, Mn)`` from pure tension to the squash load, for a diagram."""
    points: list[tuple[float, float]] = []
    for i in range(1, count + 1):
        c = section.length * (i / count) ** 2 * 1.25
        points.append(section_forces(section, c))
    return points


def spacing_limit(
    wall_class: WallClass, length: float, height: float, inch: float
) -> tuple[float, float]:
    """Largest spacing of the ``(vertical, horizontal)`` bars, running bond.

    Special walls: the smallest of ``L/3``, ``h/3`` and 48 in. both ways
    (7.3.2.6 a, b). Intermediate walls: 48 in. for the vertical bars
    (7.3.2.5) and the 120 in. of 7.3.2.3.1 for the bond beams. Ordinary walls:
    120 in. both ways (7.3.2.3.1).
    """
    if wall_class == "special":
        limit = min(length / 3.0, height / 3.0, 48.0 * inch)
        return limit, limit
    if wall_class == "intermediate":
        return 48.0 * inch, 120.0 * inch
    return 120.0 * inch, 120.0 * inch


def special_ratios_ok(rho_v: float, rho_h: float, rho_h_required: float = 0.0) -> bool:
    """7.3.2.6 (c), running bond: each direction at least 0.0007, their sum
    at least 0.002, and the vertical at least a third of the shear
    reinforcement required (``rho_h_required``)."""
    tol = 1e-12
    return (
        rho_v >= 0.0007 - tol
        and rho_h >= 0.0007 - tol
        and rho_v + rho_h >= 0.002 - tol
        and rho_v >= rho_h_required / 3.0 - tol
    )


def required_shear_ratio(
    *, vu: float, phi: float, vnm: float, gamma_g: float, fy: float, dv: float, thickness: float
) -> float:
    """``Av / (s t)`` that Equation 9-21 needs for ``φ Vn ≥ vu`` (0 when the
    masonry alone is enough)."""
    vns = vu / (phi * gamma_g) - vnm
    if vns <= 0.0:
        return 0.0
    return vns / (0.5 * fy * dv) / thickness


def total_area(bars: Sequence[Bar]) -> float:
    return sum(b.area for b in bars)


__all__ = [
    "EPS_MU",
    "ES_KSI",
    "GAMMA_G",
    "PHI_FLEXURE",
    "PHI_SHEAR",
    "Bar",
    "Flexure",
    "Section",
    "Shear",
    "UnitKind",
    "WallClass",
    "axial_strength",
    "bar_layout",
    "critical_axial_capacity",
    "interaction_points",
    "nominal_moment",
    "required_shear_ratio",
    "section_forces",
    "shear_strength",
    "spacing_limit",
    "special_ratios_ok",
    "squash_load",
    "strain_multiple",
    "total_area",
]
