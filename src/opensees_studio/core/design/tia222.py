"""TIA-222-H strength of lattice tower members (chapter 4).

This is a port of the member strengths of openXtorre ("Torre Estudio", by the
same author, AGPL-3.0, ``src/calc.rs``), whose tower checks are compared there
with five tnxTower calculation reports. The formulas are dimensionally
consistent, so every function works in one consistent unit system: pass ``E``
and the stresses in the same units (ksi with inches, MPa with millimetres…).

Members of a lattice tower are single equal-leg angles, round tubes (pipes) and
solid round bars:

* :func:`effective_yield` is ``F'y`` of 4.5.4.1: angles by the flat width over
  the thickness ``w/t`` (``w = b - 2t``), tubes by ``D/t``; a solid bar keeps
  ``Fy``.
* :func:`compression_strength` is ``φc Pn``. An angle takes
  ``Fcr = (1 - 0.25 F'y/Fe) F'y`` while ``KL/r ≤ 4.44 √(E/F'y)`` and ``Fe``
  beyond, with ``φc = 1.0``, as openXtorre does; tubes and bars take the AISC
  curve (``0.658^(F'y/Fe) F'y`` up to ``4.71 √(E/F'y)``, ``0.877 Fe`` beyond)
  with ``φc = 0.9``. ``KL/r`` is formed with the least radius of gyration.
* :func:`bracing_klr` is the effective slenderness of diagonals and horizontals
  of tables 4-4 (angles, normal framing eccentricity) and 4-5 (round members
  welded to the legs), from ``L/r`` and whether the member is part of an X
  (crossing at mid-length, one end eccentric) and, for ``L/r ≥ 120``, whether
  its ends have more than one bolt.
* :func:`tension_strength` is ``φt Pn = 0.9 Fy Ag``.
* :func:`slenderness_limit` is the recommended ``KL/r`` limit of 4.4.2.
* :func:`panel_bracing_force` is the bracing strength of 4.4.1: the strength
  ``Ps`` a panel point must provide to the leg and the force ``Pr`` it takes in
  one face (table 4-1).
* :func:`pole_strength` and :func:`pole_interaction` are the strengths of a
  monopole's round or polygonal shaft and the interaction of 4.8.2.
* :func:`flexural_strength` is ``φb Mn`` (``φb = 0.9``): a solid bar ``Fy Z``,
  a tube by 4.7.2 and an angle ``1.5 My`` about a geometric axis (AISC 360 F10).

⚠ The clause numbers and the factors follow openXtorre; they have not yet been
read again against the text of TIA-222-H here.

No Qt, no OpenSees.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal

MemberKind = Literal["angle", "tube", "solid_round"]
MemberRole = Literal["leg", "brace", "redundant"]

#: Resistance factor of a single angle in compression (openXtorre, TIA-222-H 4.5.4.1).
PHI_C_ANGLE = 1.0
#: Resistance factor of tubes and solid bars in compression, and of flexure and tension.
PHI = 0.9


def _check_positive(**values: float) -> None:
    for name, value in values.items():
        if not math.isfinite(value) or value <= 0.0:
            raise ValueError(f"{name} must be positive, got {value!r}")


def equal_angle_properties(b: float, t: float) -> tuple[float, float, float]:
    """Area, centroid from the back of a leg and moment of inertia about a geometric axis.

    The angle is two rectangles, fillets and toe rounding left out, as openXtorre
    takes it.
    """
    _check_positive(b=b, t=t)
    if 2.0 * t >= b:
        raise ValueError(f"an angle leg {b!r} must be wider than twice its thickness {t!r}")
    area = t * (2.0 * b - t)
    y = (b * b + b * t - t * t) / (2.0 * (2.0 * b - t))
    inertia = (t * (b - y) ** 3 + b * y**3 - (b - t) * (y - t) ** 3) / 3.0
    return area, y, inertia


def local_ratio(kind: MemberKind, d: float, t: float) -> float:
    """``w/t`` of an angle (``w = b - 2t``), ``D/t`` of a tube, 0 for a solid bar."""
    if kind == "solid_round":
        return 0.0
    _check_positive(d=d, t=t)
    if kind == "angle":
        return max(d - 2.0 * t, 0.0) / t
    return d / t


def effective_yield(kind: MemberKind, ratio: float, fy: float, e: float) -> float:
    """``F'y`` in compression (4.5.4.1) of an angle (``ratio = w/t``) or a tube (``ratio = D/t``)."""
    _check_positive(fy=fy, E=e)
    if kind == "solid_round":
        return fy
    if not math.isfinite(ratio) or ratio < 0.0:
        raise ValueError(f"the width-to-thickness ratio must not be negative, got {ratio!r}")
    if kind == "angle":
        root = math.sqrt(e / fy)
        if ratio <= 0.47 * root:
            return fy
        if ratio <= 0.85 * root:
            return (1.677 - 0.677 * ratio / (0.47 * root)) * fy
        return 0.0332 * math.pi**2 * e / ratio**2
    if ratio <= 0.114 * e / fy:
        return fy
    if ratio <= 0.448 * e / fy:
        return (0.0379 * e / (ratio * fy) + 2.0 / 3.0) * fy
    return 0.337 * e / ratio


def critical_stress(kind: MemberKind, fy_eff: float, klr: float, e: float) -> float:
    """``Fcr`` of a member whose effective yield is ``fy_eff`` (``KL/r`` below 1 is taken as 1)."""
    _check_positive(fy_eff=fy_eff, E=e)
    klr = max(klr, 1.0)
    fe = math.pi**2 * e / klr**2
    if kind == "angle":
        if fe >= math.pi**2 / 4.44**2 * fy_eff:
            return (1.0 - 0.25 * fy_eff / fe) * fy_eff
        return fe
    if klr <= 4.71 * math.sqrt(e / fy_eff):
        return float(0.658 ** (fy_eff / fe)) * fy_eff
    return 0.877 * fe


def compression_strength(
    kind: MemberKind, area: float, fy: float, klr: float, e: float, *, ratio: float = 0.0
) -> float:
    """``φc Pn`` of a tower member of gross area ``area``, ``KL/r`` with the least radius."""
    _check_positive(area=area)
    fy_eff = effective_yield(kind, ratio, fy, e)
    phi = PHI_C_ANGLE if kind == "angle" else PHI
    return phi * critical_stress(kind, fy_eff, klr, e) * area


def bracing_klr(kind: MemberKind, l_over_r: float, *, in_x: bool, multi_bolt: bool) -> float:
    """Effective ``KL/r`` of a diagonal or horizontal (tables 4-4 and 4-5).

    Angles: below ``L/r = 120`` the normal framing eccentricity at both ends
    (one end in an X), ``60 + 0.5 L/r`` (``30 + 0.75 L/r`` in an X); from 120
    the end restraint, ``L/r`` with one bolt, ``46.2 + 0.615 L/r`` with several
    (``28.6 + 0.762 L/r`` in an X). Round members: ``K = 1`` below 80, falling
    linearly to 0.70 (0.75 in an X) at 120 and constant beyond.
    """
    if not math.isfinite(l_over_r) or l_over_r < 0.0:
        raise ValueError(f"L/r must not be negative, got {l_over_r!r}")
    lr = l_over_r
    if kind == "angle":
        if lr < 120.0:
            return 30.0 + 0.75 * lr if in_x else 60.0 + 0.5 * lr
        if not multi_bolt:
            return lr
        return 28.6 + 0.762 * lr if in_x else 46.2 + 0.615 * lr
    k_low, k_span = (0.75, 0.25) if in_x else (0.70, 0.30)
    if lr < 80.0:
        k = 1.0
    elif lr <= 120.0:
        k = k_low + k_span * (120.0 - lr) / 40.0
    else:
        k = k_low
    return k * lr


def tension_strength(area: float, fy: float) -> float:
    """``φt Pn = 0.9 Fy Ag`` (yielding of the gross section)."""
    _check_positive(area=area, fy=fy)
    return PHI * fy * area


def slenderness_limit(role: MemberRole, *, tension: bool) -> float:
    """Recommended ``KL/r`` limit (4.4.2): 300 in tension, legs 150, redundants 250, others 200."""
    if tension:
        return 300.0
    return {"leg": 150.0, "redundant": 250.0}.get(role, 200.0)


def panel_bracing_force(
    leg_klr: float, leg_force: float, faces: int, *, angle_legs: bool, slope: float = 0.0
) -> tuple[float, float]:
    """``(Pr, Ps)``: bracing a panel point gives the leg (4.4.1) and what one face takes.

    ``Ps = [1.5 + (KL/r - 60)/60] Fs / 100``, between 1.5 % and 2.5 % of the leg
    force ``Fs``. ``Pr`` is ``Ps`` times 0.707 (square tower) or 0.577
    (triangular) with angle legs, 1.0 or 1.15 with round legs, divided by the
    cosine of the leg's slope from the vertical (radians) when it passes 15°.
    """
    if faces not in (3, 4):
        raise ValueError(f"a lattice tower has 3 or 4 faces, not {faces!r}")
    percent = min(max(1.5 + (leg_klr - 60.0) / 60.0, 1.5), 2.5)
    ps = percent / 100.0 * max(leg_force, 0.0)
    factors = {(4, True): 0.707, (3, True): 0.577, (4, False): 1.0, (3, False): 1.15}
    factor = factors[faces, angle_legs]
    tilt = math.cos(slope) if slope > math.radians(15.0) else 1.0
    return factor * ps / tilt, ps


def tube_nominal_moment(d: float, t: float, fy: float, e: float) -> float:
    """``Mn`` of a round tube (4.7.2): ``Fy Z`` while compact, then reduced by ``D/t``."""
    _check_positive(d=d, t=t, fy=fy, E=e)
    di = max(d - 2.0 * t, 0.0)
    s = math.pi * (d**4 - di**4) / (32.0 * d)
    z = (d**3 - di**3) / 6.0
    dt = d / t
    if dt <= 0.0714 * e / fy:
        return fy * z
    if dt <= 0.309 * e / fy:
        return (0.0207 * e / (dt * fy) + 1.0) * fy * s
    return 0.330 * e / dt * s


def flexural_strength(kind: MemberKind, d: float, t: float, fy: float, e: float) -> float:
    """``φb Mn`` of a tower member: ``d`` is the bar or tube diameter or the angle leg."""
    _check_positive(d=d, fy=fy)
    if kind == "solid_round":
        mn = fy * d**3 / 6.0
    elif kind == "tube":
        mn = tube_nominal_moment(d, t, fy, e)
    else:
        _area, y, inertia = equal_angle_properties(d, t)
        mn = 1.5 * fy * inertia / (d - y)
    return PHI * mn


# ──────────────────────────── poles (monopoles) ────────────────────────────
@dataclass(frozen=True)
class PoleStrength:
    """Design strengths of a pole section (TIA-222-H 4.5.4.1, 4.7, 4.8.2)."""

    axial: float
    """``φPn``."""
    flexure: float
    """``φMn``."""
    shear: float
    """``φVn``."""
    torsion: float
    """``φTn``."""
    flexural_yield: float
    """``F'y`` in flexure (``Mn / S`` of a round tube)."""


#: Table 4-8: (limit of λ, k0, k1, k2) per number of sides, from the most sides down.
_POLYGON_TABLE = (
    (18, 0.759, 1.27, 1.560, 0.245),
    (16, 0.836, 1.27, 1.578, 0.233),
    (12, 0.992, 1.26, 1.611, 0.220),
    (0, 1.10, 1.24, 1.578, 0.194),
)

#: Torsion constant factor of a polygon, ``C = m t (D - t)²``, per number of sides.
_POLYGON_TORSION = ((18, 1.58), (16, 1.59), (12, 1.61), (0, 1.66))


def pole_strength(
    sides: int, d: float, t: float, fy: float, height: float, e: float
) -> PoleStrength:
    """Strengths of a round (``sides`` 0, or more than 18) or polygonal tube.

    ``d`` is the outer diameter of a round tube or the width across the flats
    of a polygon, ``height`` the height of the pole (shear and torsion buckling
    of a round tube). A port of openXtorre's ``resistencias_poste_h``: a polygon
    takes ``F'y`` of table 4-8 with an inside bend radius of ``1.5 t``
    (``w = tan(π/n) (D - 5 t)``), its axial strength with ``min(F'y, Fy)``, its
    extreme fibre at a corner, and ``φVn = 0.9 · 0.6 Fy A / 2``.
    """
    _check_positive(d=d, t=t, fy=fy, height=height, E=e)
    dt = d / t
    if sides == 0 or sides > 18:
        di = max(d - 2.0 * t, 0.0)
        area = math.pi / 4.0 * (d * d - di * di)
        fy_axial = effective_yield("tube", dt, fy, e)
        base = max(math.sqrt(height / d * math.pow(dt, 1.25)), 1e-9)
        fnv = min(max(1.60 * e / base, 0.78 * e / math.pow(dt, 1.5)), 0.6 * fy)
        fnt = min(max(1.23 * e / base, 0.60 * e / math.pow(dt, 1.5)), 0.6 * fy)
        ct = 1.57 * t * (d - t) ** 2
        mn = tube_nominal_moment(d, t, fy, e)
        s = math.pi * (d**4 - di**4) / (32.0 * d)
        return PoleStrength(
            PHI * fy_axial * area, PHI * mn, PHI * 0.5 * fnv * area, 0.95 * fnt * ct, mn / s
        )
    if sides < 3:
        raise ValueError(f"a polygonal pole has at least 3 sides, not {sides!r}")
    n = float(sides)
    tg = math.tan(math.pi / n)
    apothem = (d - t) / 2.0
    side = 2.0 * apothem * tg
    area = n * side * t
    inertia = n * t * (apothem * apothem * side + side**3 / 12.0) / 2.0
    s = inertia / (d / 2.0 / math.cos(math.pi / n))
    w = tg * (d - 5.0 * t)
    lam = math.sqrt(fy / e) * w / t
    _n, lim, k0, k1, k2 = next(row for row in _POLYGON_TABLE if sides >= row[0])
    fyp = k0 * fy if lam < lim else max(k1 * fy * (1.0 - k2 * lam), 0.1 * fy)
    m = next(f for limit, f in _POLYGON_TORSION if sides >= limit)
    ct = m * t * (d - t) ** 2
    return PoleStrength(
        PHI * min(fyp, fy) * area,
        PHI * fyp * s,
        PHI * 0.6 * fy * area / 2.0,
        0.95 * 0.6 * fy * ct,
        fyp,
    )


def pole_interaction(
    axial: float, moment: float, shear: float, torque: float, strength: PoleStrength
) -> float:
    """``Pu/φPn + Mu/φMn + (Vu/φVn + Tu/φTn)²`` of 4.8.2 (compression only counts)."""
    return (
        max(axial, 0.0) / strength.axial
        + abs(moment) / strength.flexure
        + (abs(shear) / strength.shear + abs(torque) / strength.torsion) ** 2
    )
