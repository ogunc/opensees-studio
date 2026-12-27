"""Earthquake loads on circular liquid-containing concrete tanks (ACI 350.3-20 9.3).

The equivalent static method of Chapters 4, 5 and 9 for a circular tank (Type
2) on the ground. ``D`` is the inside diameter, ``HL`` the liquid depth.
Everything SI: m, kN, kN/m³, MPa, g = 9.81 m/s². Equations checked against
the text of ACI 350.3-20:

* 9.3.1: ``Wi/WL = tanh(0.866 D/HL) / (0.866 D/HL)``,
  ``Wc/WL = 0.230 (D/HL) tanh(3.68 HL/D)``;
* 9.3.2 (EBP): ``hi/HL = 0.5 - 0.09375 D/HL`` below ``D/HL = 1.333``, else
  0.375; ``hc/HL = 1 - [cosh(3.68 HL/D) - 1] / [3.68 (HL/D) sinh(3.68 HL/D)]``;
* 9.3.3 (IBP): ``hi'/HL = 0.45`` below ``D/HL = 0.75``, else
  ``0.866 (D/HL) / (2 tanh(0.866 D/HL)) - 0.125``; ``hc'/HL`` with 2.01;
* 9.3.4 (Types 2.1 and 2.2, fixed or hinged base): ``ωi = Cl (1/HL)
  √(10³ Ec g / γc)``, ``Cl = Cw √(tw / 10 r)`` (``tw`` in mm, ``r`` the inside
  radius in m), ``Cw`` the polynomial in ``HL/D`` given for ``D/HL > 0.667``
  (with the misprinted ``1.034`` read as ``0.1034``, :func:`wall_coefficient`),
  ``Ti = 2π/ωi``; ``λ = √(3.68 g tanh(3.68 HL/D))``, ``Tc = 2π √D / λ``;
* 9.4: ``Ci = SDS`` up to ``Ts = SD1/SDS``, ``SD1/Ti ≤ SDS`` beyond;
  ``Cc`` as for a rectangular tank; ``Ct = SDS`` (9.4.3a);
* 9.6.2: ``ε = 0.0151 (D/HL)² - 0.1908 (D/HL) + 1.021 ≤ 1``;
* 4.1.1 to 4.1.4 as for a rectangular tank, with ``Ww`` the whole wall.

A tank whose period 9.3.4 cannot give (an anchored flexible or unanchored
base, Type 2.3, needs its cables and pads; ``D/HL ≤ 0.667`` is outside the
``Cw`` polynomial) is taken as rigid: ``Ci = SDS``, the top of the spectrum,
which R9.2.4 allows as the conservative choice. No Qt, no OpenSees.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from opensees_studio.core.tanks.aci350_3 import (
    MIN_VERTICAL_RATIO,
    Aci3503Error,
    G,
    TankForces,
    convective_coefficient,
    effective_mass_coefficient,
    impulsive_coefficient,
    impulsive_height_ebp,
    impulsive_height_ibp,
    impulsive_ratio,
)

#: Below this D/HL the polynomial for Cw of 9.3.4 is not given.
MIN_CW_RATIO = 0.667


def circular_convective_ratio(d_over_h: float) -> float:
    """Eq. (9.3.1b): ``Wc/WL``."""
    return 0.230 * d_over_h * math.tanh(3.68 / d_over_h)


def circular_convective_height_ebp(d_over_h: float) -> float:
    """Eq. (9.3.2c): ``hc/HL`` excluding the bottom pressure."""
    x = 3.68 / d_over_h
    return 1.0 - (math.cosh(x) - 1.0) / (x * math.sinh(x))


def circular_convective_height_ibp(d_over_h: float) -> float:
    """Eq. (9.3.3c): ``hc'/HL`` including the bottom pressure."""
    x = 3.68 / d_over_h
    return 1.0 - (math.cosh(x) - 2.01) / (x * math.sinh(x))


def circular_convective_period(diameter: float, depth: float) -> float:
    """Eqs. (9.3.4f to h): ``Tc = 2π √D / λ``, s."""
    lam = math.sqrt(3.68 * G * math.tanh(3.68 * depth / diameter))
    return 2.0 * math.pi * math.sqrt(diameter) / lam


def wall_coefficient(d_over_h: float) -> float:
    """``Cw`` of Fig. 9.3.4a, for ``D/HL > 0.667``.

    The text of ACI 350.3-20 prints ``- 1.034 (HL/D)²``, which makes ``Cw``
    negative; ``- 0.1034`` (as in 350.3-06) gives the curve of Fig. 9.3.4a on
    the same page (0.144 at 0.7, 0.164 at 1, 0.117 at 8), so that is used.
    """
    if d_over_h <= MIN_CW_RATIO:
        raise Aci3503Error("Cw of 9.3.4 is given for D/HL above 0.667 only.")
    x = 1.0 / d_over_h
    return 9.375e-2 + 0.2039 * x - 0.1034 * x**2 - 0.1253 * x**3 + 0.1267 * x**4 - 3.186e-2 * x**5


def circular_impulsive_period(
    diameter: float, depth: float, thickness: float, ec_mpa: float, unit_weight: float
) -> float:
    """Eqs. (9.3.4a to c), SI: ``Ti`` of a fixed- or hinged-base wall, s.

    ``thickness`` in m (the code's ``tw`` is in mm), ``ec_mpa`` in MPa,
    ``unit_weight`` ``γc`` in kN/m³.
    """
    cl = wall_coefficient(diameter / depth) * math.sqrt(
        thickness * 1000.0 / (10.0 * diameter / 2.0)
    )
    omega = cl / depth * math.sqrt(1e3 * ec_mpa * G / unit_weight)
    return 2.0 * math.pi / omega


@dataclass(frozen=True)
class CircularTankSeismic:
    """The tank, its liquid and the site (SI)."""

    diameter: float
    """D, inside, m."""
    liquid_depth: float
    wall_height: float
    wall_thickness: float
    sds: float
    sd1: float
    tl: float = 8.0
    importance: float = 1.0
    ri: float = 2.25
    rc: float = 1.0
    vertical_ratio: float = MIN_VERTICAL_RATIO
    concrete_unit_weight: float = 24.0
    liquid_unit_weight: float = 9.81
    roof_weight: float = 0.0
    """Wr, kN."""
    ec: float | None = None
    """Ec of the wall, MPa, for Ti of 9.3.4; ``None``: rigid walls (``Ci = SDS``)."""

    def check(self) -> None:
        if min(self.diameter, self.liquid_depth, self.wall_height, self.wall_thickness) <= 0.0:
            raise Aci3503Error(
                "The tank's diameter, liquid depth, wall height and thickness must be positive."
            )
        if self.liquid_depth > self.wall_height + 1e-12:
            raise Aci3503Error("The liquid cannot be deeper than the walls are high.")
        if self.sds < 0.0 or self.sd1 < 0.0 or self.tl <= 0.0:
            raise Aci3503Error("SDS and SD1 cannot be negative, TL must be positive.")
        if min(self.importance, self.ri, self.rc) <= 0.0:
            raise Aci3503Error("I, Ri and Rc must be positive.")
        if self.vertical_ratio < MIN_VERTICAL_RATIO - 1e-12:
            raise Aci3503Error("4.1.4.1: the vertical to horizontal ratio b is at least 2/3.")


def circular_tank_forces(tank: CircularTankSeismic) -> TankForces:
    """The dynamic forces of 4.1 on a circular tank."""
    tank.check()
    d, hl = tank.diameter, tank.liquid_depth
    dh = d / hl
    wl = tank.liquid_unit_weight * math.pi * d**2 / 4.0 * hl
    wi, wc = impulsive_ratio(dh) * wl, circular_convective_ratio(dh) * wl
    ti = 0.0
    if tank.ec is not None and dh > MIN_CW_RATIO:
        ti = circular_impulsive_period(
            d, hl, tank.wall_thickness, tank.ec, tank.concrete_unit_weight
        )
    ci = impulsive_coefficient(tank.sds, tank.sd1, ti)
    tc = circular_convective_period(d, hl)
    cc = convective_coefficient(tank.sd1, tank.sds, tc, tank.tl)
    ct = tank.sds
    eps = effective_mass_coefficient(dh)
    wall = (
        tank.concrete_unit_weight
        * math.pi
        * (d + tank.wall_thickness)
        * tank.wall_thickness
        * tank.wall_height
    )
    k = ci * tank.importance / tank.ri
    pw = k * eps * wall
    pr = k * tank.roof_weight
    pi = k * wi
    pc = cc * tank.importance / tank.rc * wc
    hi, hc = impulsive_height_ebp(dh) * hl, circular_convective_height_ebp(dh) * hl
    hi_ibp, hc_ibp = impulsive_height_ibp(dh) * hl, circular_convective_height_ibp(dh) * hl
    hw, hr = tank.wall_height / 2.0, tank.wall_height
    return TankForces(
        liquid_weight=wl,
        wi=wi,
        wc=wc,
        hi=hi,
        hc=hc,
        hi_ibp=hi_ibp,
        hc_ibp=hc_ibp,
        tc=tc,
        ci=ci,
        cc=cc,
        ct=ct,
        epsilon=eps,
        wall_weight=wall,
        pw=pw,
        pw_all=pw,
        pr=pr,
        pi=pi,
        pc=pc,
        base_shear=math.hypot(pi + pw + pr, pc),
        moment_ebp=math.hypot(pi * hi + pw * hw + pr * hr, pc * hc),
        moment_ibp=math.hypot(pi * hi_ibp + pw * hw + pr * hr, pc * hc_ibp),
        vertical_acceleration=max(
            ct * tank.importance * tank.vertical_ratio / tank.ri, 0.2 * tank.sds
        ),
        ti=ti,
    )


__all__ = [
    "MIN_CW_RATIO",
    "CircularTankSeismic",
    "circular_convective_height_ebp",
    "circular_convective_height_ibp",
    "circular_convective_period",
    "circular_convective_ratio",
    "circular_impulsive_period",
    "circular_tank_forces",
    "impulsive_coefficient",
    "wall_coefficient",
]
