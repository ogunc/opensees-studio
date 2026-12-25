"""Earthquake loads on rectangular liquid-containing concrete tanks (ACI 350.3-20).

The equivalent static method of Chapters 4, 5 and 9 for a rectangular tank
(Type 1) on the ground, for an earthquake along one plan direction. ``L`` is
the inside length along the earthquake, ``B`` the inside width across it,
``HL`` the liquid depth. Everything SI: m, kN, kN/m³, g = 9.81 m/s².
Equations checked against the text of ACI 350.3-20:

* 9.2.1: ``Wi/WL = tanh(0.866 L/HL) / (0.866 L/HL)`` and
  ``Wc/WL = 0.264 (L/HL) tanh(3.16 HL/L)``;
* 9.2.2 (EBP): ``hi/HL = 0.5 - 0.09375 L/HL`` below ``L/HL = 1.333``, else
  0.375; ``hc/HL = 1 - [cosh(3.16 HL/L) - 1] / [3.16 (HL/L) sinh(3.16 HL/L)]``;
* 9.2.3 (IBP): ``hi'/HL = 0.45`` below ``L/HL = 0.75``, else
  ``0.866 (L/HL) / (2 tanh(0.866 L/HL)) - 0.125``; ``hc'/HL`` as ``hc`` with
  2.01 in place of 1;
* 9.2.4: ``λ = √(3.16 g tanh(3.16 HL/L))``, ``ωc = λ/√L``, ``Tc = 2π/ωc``;
* R9.2.4 (a fixed-base, free-top cantilever wall of uniform thickness, per
  unit width): ``mw = Hw tw γc/g``, ``mi = (Wi/WL)(L/2) HL γL/g``,
  ``h = (hw mw + hi mi)/(mw + mi)`` with ``hw = Hw/2``, ``k = Ec/4 (tw/h)³``,
  ``Ti = 2π √((mw + mi)/k)`` (:func:`cantilever_wall_period`); otherwise the
  walls are taken as rigid, ``Ci = SDS``, which R9.2.4 allows as the
  conservative choice;
* 9.4: ``Ci = SDS`` up to ``Ts = SD1/SDS``, ``SD1/Ti ≤ SDS`` beyond,
  ``Cc = 1.5 SD1/Tc ≤ 1.5 SDS`` up to ``TL`` and ``1.5 SD1 TL/Tc²`` beyond,
  ``Ct = Ci``;
* 9.6.1: ``ε = 0.0151 (L/HL)² - 0.1908 (L/HL) + 1.021 ≤ 1``;
* 4.1.1: ``Pw = Ci I ε Ww/Ri``, ``Pr = Ci I Wr/Ri``, ``Pi = Ci I Wi/Ri``,
  ``Pc = Cc I Wc/Rc``; 4.1.2 ``V = √((Pi + Pw + Pr)² + Pc²)``; 4.1.3 the
  moments with the EBP and IBP heights;
* 4.1.4: ``üv = Ct I b/Ri ≥ 0.2 SDS``, ``b ≥ 2/3``;
* Chapter 8 and R8.1, the earthquake-induced earth pressure of level backfill
  (:func:`earth_pressure_force`): ``Peq = c (SDS/2.5) γ H² (I/R)`` per unit
  width of wall, ``c = 1`` for a non-yielding wall (R8.1b, the at-rest
  pressure 8.1 asks for) and ``3/8`` for a yielding one (R8.1a); its
  resultant at ``0.6 H`` (8.1, :func:`earth_per_height`). With ground water
  R8.1c to e multiply by ``Khw = γs/γb`` (ground water at grade); the
  increment of the water, ``c (SDS/2.5) γw hw² (I/R)``, acts at a third of
  the water depth (8.1, :func:`water_per_height`);
* R5.3.1: the linear distributions over the wall height of the impulsive and
  convective forces (:func:`impulsive_per_height`, :func:`convective_per_height`).

Tables 4.1.1a (``I``) and 4.1.1b (``Ri``, ``Rc``) are :data:`IMPORTANCE` and
:data:`RESPONSE_MODIFICATION`; its footnote lets a partially buried tank
interpolate ``Ri`` linearly between on grade and buried
(:func:`interpolated_ri`). No Qt, no OpenSees.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

G = 9.81

#: Table 4.1.1a: importance factor by risk category.
IMPORTANCE: dict[str, float] = {"I": 1.0, "II": 1.0, "III": 1.25, "IV": 1.5}

#: Table 4.1.1b: ``(Ri on or above grade, Ri buried, Rc)`` by structure type.
RESPONSE_MODIFICATION: dict[str, tuple[float, float, float]] = {
    "anchored flexible base": (3.25, 3.5, 1.0),
    "fixed or hinged base": (2.25, 3.25, 1.0),
    "unanchored": (1.5, 2.25, 1.0),
}

#: 4.1.4.1: the least ratio of vertical to horizontal acceleration.
MIN_VERTICAL_RATIO = 2.0 / 3.0


class Aci3503Error(ValueError):
    """Numbers that do not describe the tank or the site."""


def impulsive_ratio(l_over_h: float) -> float:
    """Eq. (9.2.1a): ``Wi/WL``."""
    x = 0.866 * l_over_h
    return math.tanh(x) / x


def convective_ratio(l_over_h: float) -> float:
    """Eq. (9.2.1b): ``Wc/WL``."""
    return 0.264 * l_over_h * math.tanh(3.16 / l_over_h)


def impulsive_height_ebp(l_over_h: float) -> float:
    """Eqs. (9.2.2a, b): ``hi/HL`` excluding the bottom pressure."""
    return 0.5 - 0.09375 * l_over_h if l_over_h < 1.333 else 0.375


def convective_height_ebp(l_over_h: float) -> float:
    """Eq. (9.2.2c): ``hc/HL`` excluding the bottom pressure."""
    x = 3.16 / l_over_h
    return 1.0 - (math.cosh(x) - 1.0) / (x * math.sinh(x))


def impulsive_height_ibp(l_over_h: float) -> float:
    """Eqs. (9.2.3a, b): ``hi'/HL`` including the bottom pressure."""
    if l_over_h < 0.75:
        return 0.45
    x = 0.866 * l_over_h
    return x / (2.0 * math.tanh(x)) - 0.125


def convective_height_ibp(l_over_h: float) -> float:
    """Eq. (9.2.3c): ``hc'/HL`` including the bottom pressure."""
    x = 3.16 / l_over_h
    return 1.0 - (math.cosh(x) - 2.01) / (x * math.sinh(x))


def convective_period(length: float, depth: float) -> float:
    """Eqs. (9.2.4d to f): ``Tc = 2π √L / λ``, s."""
    lam = math.sqrt(3.16 * G * math.tanh(3.16 * depth / length))
    return 2.0 * math.pi * math.sqrt(length) / lam


def effective_mass_coefficient(l_over_h: float) -> float:
    """Eq. (9.6.1): ``ε`` of the walls of a nonflexible-base rectangular tank."""
    return min(0.0151 * l_over_h**2 - 0.1908 * l_over_h + 1.021, 1.0)


def impulsive_coefficient(sds: float, sd1: float, ti: float) -> float:
    """Eqs. (9.4.1a to c): ``Ci``; ``ti = 0`` stands for rigid walls (``SDS``)."""
    if ti <= 0.0 or sds <= 0.0 or ti <= sd1 / sds:
        return sds
    return min(sd1 / ti, sds)


def cantilever_wall_period(
    length: float,
    depth: float,
    wall_height: float,
    thickness: float,
    ec_mpa: float,
    concrete_unit_weight: float,
    liquid_unit_weight: float,
) -> float:
    """R9.2.4: ``Ti`` of a fixed-base, free-top wall of uniform thickness, s (SI).

    Per unit width of the wall across the earthquake: ``mw = Hw tw γc/g``,
    ``mi = (Wi/WL)(L/2) HL γL/g``, the height ``h`` of the two masses,
    ``k = Ec/4 (tw/h)³`` (``Ec`` in kPa) and ``Ti = 2π √(m/k)``.
    """
    lh = length / depth
    mw = wall_height * thickness * concrete_unit_weight / G
    mi = impulsive_ratio(lh) * length / 2.0 * depth * liquid_unit_weight / G
    h = (wall_height / 2.0 * mw + impulsive_height_ebp(lh) * depth * mi) / (mw + mi)
    k = ec_mpa * 1e3 / 4.0 * (thickness / h) ** 3
    return 2.0 * math.pi * math.sqrt((mw + mi) / k)


def interpolated_ri(on_grade: float, buried: float, fraction: float) -> float:
    """Table 4.1.1b footnote: ``Ri`` of a partially buried tank, linear between the two.

    ``fraction`` is the part of the liquid depth below the ground (1 or more:
    buried, the maximum liquid surface at or below the ground).
    """
    f = min(max(fraction, 0.0), 1.0)
    return on_grade + (buried - on_grade) * f


#: R8.1: the factor of a yielding wall (R8.1a, c); a non-yielding one takes 1.
YIELDING_WALL_FACTOR = 3.0 / 8.0


def earth_pressure_force(
    sds: float, unit_weight: float, height: float, importance: float, r: float, yielding: bool
) -> float:
    """R8.1a, b: ``Peq = c (SDS/2.5) γ H² (I/R)``, kN per metre of wall."""
    c = YIELDING_WALL_FACTOR if yielding else 1.0
    return c * sds / 2.5 * unit_weight * height**2 * importance / r


def earth_per_height(force: float, height: float, y: float) -> float:
    """The pressure (kPa) of ``force`` (kN/m) at ``y`` over ``0 ≤ y ≤ H``: linear,
    ``(0.4 + 1.2 y/H) Peq/H``, so the resultant is at ``0.6 H`` (8.1)."""
    if not 0.0 <= y <= height or height <= 0.0:
        return 0.0
    return (0.4 + 1.2 * y / height) * force / height


def water_per_height(force: float, depth: float, y: float) -> float:
    """The pressure (kPa) of ``force`` (kN/m) at ``y``: triangular, largest at the
    base, ``2 P/hw (1 - y/hw)``, so the resultant is at a third of ``hw`` (8.1)."""
    if not 0.0 <= y <= depth or depth <= 0.0:
        return 0.0
    return 2.0 * force / depth * (1.0 - y / depth)


def convective_coefficient(sd1: float, sds: float, tc: float, tl: float) -> float:
    """Eqs. (9.4.2a, b): ``Cc``."""
    if tc <= tl:
        return min(1.5 * sd1 / tc, 1.5 * sds)
    return 1.5 * sd1 * tl / tc**2


def impulsive_per_height(force: float, depth: float, h: float, y: float) -> float:
    """R5.3.1 linear distribution of half the impulsive force, kN/m of height.

    ``(P/2) [4HL - 6h - (6HL - 12h)(y/HL)] / HL²``, for ``0 ≤ y ≤ HL``.
    """
    if not 0.0 <= y <= depth:
        return 0.0
    slope = (6.0 * depth - 12.0 * h) * y / depth
    return (force / 2.0) * (4.0 * depth - 6.0 * h - slope) / depth**2


def convective_per_height(force: float, depth: float, h: float, y: float) -> float:
    """R5.3.1 linear distribution of half the convective force, kN/m of height (≥ 0)."""
    if not 0.0 <= y <= depth:
        return 0.0
    if h < 2.0 * depth / 3.0:
        return max(impulsive_per_height(force, depth, h, y), 0.0)
    if y <= 3.0 * h - 2.0 * depth:
        return 0.0
    return force * (y + 2.0 * depth - 3.0 * h) / (9.0 * (depth - h) ** 2)


@dataclass(frozen=True)
class RectangularTankSeismic:
    """The tank, its liquid and the site, for one earthquake direction (SI)."""

    length: float
    """L, inside, along the earthquake, m."""
    width: float
    """B, inside, across it, m."""
    liquid_depth: float
    """HL, m."""
    wall_height: float
    """Hw, m."""
    wall_thickness: float
    """tw, m."""
    sds: float
    sd1: float
    tl: float = 8.0
    """Long-period transition TL, s (ASCE/SEI 7 maps)."""
    importance: float = 1.0
    ri: float = 2.25
    rc: float = 1.0
    vertical_ratio: float = MIN_VERTICAL_RATIO
    concrete_unit_weight: float = 24.0
    liquid_unit_weight: float = 9.81
    roof_weight: float = 0.0
    """Wr, kN (the roof's own weight and its dead load)."""
    ec: float | None = None
    """Ec of the walls, MPa, for Ti of R9.2.4 (cantilever walls); ``None``: rigid walls."""
    earth_force: float = 0.0
    """Peg on the wall across the earthquake (its whole width), kN, for 4.1.2."""
    earth_moment: float = 0.0
    """Meg of that force about the base, kN·m, for 4.1.3."""

    def check(self) -> None:
        if min(self.length, self.width, self.liquid_depth, self.wall_height) <= 0.0:
            raise Aci3503Error(
                "The tank's length, width, liquid depth and wall height must be positive."
            )
        if self.liquid_depth > self.wall_height + 1e-12:
            raise Aci3503Error("The liquid cannot be deeper than the walls are high.")
        if self.sds < 0.0 or self.sd1 < 0.0 or self.tl <= 0.0:
            raise Aci3503Error("SDS and SD1 cannot be negative, TL must be positive.")
        if min(self.importance, self.ri, self.rc) <= 0.0:
            raise Aci3503Error("I, Ri and Rc must be positive.")
        if self.vertical_ratio < MIN_VERTICAL_RATIO - 1e-12:
            raise Aci3503Error("4.1.4.1: the vertical to horizontal ratio b is at least 2/3.")


@dataclass(frozen=True)
class RectangularTankForces:
    """What :func:`rectangular_tank_forces` computes, kN, m, s."""

    liquid_weight: float
    wi: float
    wc: float
    hi: float
    hc: float
    hi_ibp: float
    hc_ibp: float
    tc: float
    ci: float
    cc: float
    ct: float
    epsilon: float
    wall_weight: float
    """Ww' of one wall across the earthquake."""
    pw: float
    """Pw' of one wall across the earthquake (4.1.1b)."""
    pw_all: float
    """Pw of every wall (4.1.1a)."""
    pr: float
    pi: float
    pc: float
    base_shear: float
    moment_ebp: float
    moment_ibp: float
    vertical_acceleration: float
    """üv, in g."""
    ti: float = 0.0
    """Ti of the walls with the liquid, s; 0 when the walls are taken as rigid."""


#: The forces of a tank of either shape (a circular tank's ``wall_weight`` and
#: ``pw`` are those of the whole wall).
TankForces = RectangularTankForces


def rectangular_tank_forces(tank: RectangularTankSeismic) -> RectangularTankForces:
    """The dynamic forces of 4.1 on a rectangular tank."""
    tank.check()
    lh = tank.length / tank.liquid_depth
    wl = tank.liquid_unit_weight * tank.length * tank.width * tank.liquid_depth
    wi, wc = impulsive_ratio(lh) * wl, convective_ratio(lh) * wl
    hl = tank.liquid_depth
    tc = convective_period(tank.length, hl)
    ti = 0.0
    if tank.ec is not None:
        ti = cantilever_wall_period(
            tank.length,
            hl,
            tank.wall_height,
            tank.wall_thickness,
            tank.ec,
            tank.concrete_unit_weight,
            tank.liquid_unit_weight,
        )
    ci = impulsive_coefficient(tank.sds, tank.sd1, ti)
    cc = convective_coefficient(tank.sd1, tank.sds, tc, tank.tl)
    ct = ci
    eps = effective_mass_coefficient(lh)
    one_wall = tank.concrete_unit_weight * tank.wall_thickness * tank.width * tank.wall_height
    side_wall = tank.concrete_unit_weight * tank.wall_thickness * tank.length * tank.wall_height
    all_walls = 2.0 * (one_wall + side_wall)
    k = ci * tank.importance / tank.ri
    pw, pw_all = k * eps * one_wall, k * eps * all_walls
    pr = k * tank.roof_weight
    pi = k * wi
    pc = cc * tank.importance / tank.rc * wc
    hi, hc = impulsive_height_ebp(lh) * hl, convective_height_ebp(lh) * hl
    hi_ibp, hc_ibp = impulsive_height_ibp(lh) * hl, convective_height_ibp(lh) * hl
    hw, hr = tank.wall_height / 2.0, tank.wall_height
    peg, meg = tank.earth_force, tank.earth_moment
    base_shear = math.sqrt((pi + pw_all + pr) ** 2 + pc**2 + peg**2)
    moment_ebp = math.sqrt((pi * hi + pw_all * hw + pr * hr) ** 2 + (pc * hc) ** 2 + meg**2)
    moment_ibp = math.sqrt((pi * hi_ibp + pw_all * hw + pr * hr) ** 2 + (pc * hc_ibp) ** 2 + meg**2)
    uv = max(ct * tank.importance * tank.vertical_ratio / tank.ri, 0.2 * tank.sds)
    return RectangularTankForces(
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
        wall_weight=one_wall,
        pw=pw,
        pw_all=pw_all,
        pr=pr,
        pi=pi,
        pc=pc,
        base_shear=base_shear,
        moment_ebp=moment_ebp,
        moment_ibp=moment_ibp,
        vertical_acceleration=uv,
        ti=ti,
    )


__all__ = [
    "IMPORTANCE",
    "MIN_VERTICAL_RATIO",
    "RESPONSE_MODIFICATION",
    "YIELDING_WALL_FACTOR",
    "Aci3503Error",
    "G",
    "RectangularTankForces",
    "RectangularTankSeismic",
    "TankForces",
    "cantilever_wall_period",
    "convective_coefficient",
    "convective_height_ebp",
    "convective_height_ibp",
    "convective_per_height",
    "convective_period",
    "convective_ratio",
    "earth_per_height",
    "earth_pressure_force",
    "effective_mass_coefficient",
    "impulsive_coefficient",
    "impulsive_height_ebp",
    "impulsive_height_ibp",
    "impulsive_per_height",
    "impulsive_ratio",
    "interpolated_ri",
    "rectangular_tank_forces",
    "water_per_height",
]
