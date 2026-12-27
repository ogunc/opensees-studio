"""ACI 369.1-22 permissible plastic rotations of concrete beams and columns (ASCE 41-23 Ch. 10).

ASCE 41-23 Chapter 10 takes the modeling parameters and acceptance criteria of
reinforced concrete from ACI CODE-369.1-22. This module holds the tables a
pushover of a concrete moment frame needs, read from the page images of the code:

- **Table 4.2.2.2.2a**, beams: ``a``, ``b`` and ``c`` from the shear span
  ``MyE / (VMCyDE d)``, the stirrups ``ρt fytE / f'cE`` and the ratio of the shear
  strength to the shear at flexural yielding ``VBeamOE / VMCyDE``, with ``θyE = 0.008``
  (4.2.2.2.3); or the beam is controlled by a splice, or by the embedment of its
  bars into the joint;
- **Table 4.2.2.2.2b**, columns, and **4.2.2.2.2c**, circular columns with
  spirals or seismic hoops: from ``NUD / (Ag f'cE)``, ``ρt`` and ``VMCyDE / VColOE``;
- IO, LS and CP are ``0.15a ≤ 0.005``, ``0.5b`` and ``0.7b`` (0, ``0.5b`` and
  ``0.7b`` where a splice controls).

The equations are not valid under ``ρt = 0.0005``: there the member has to stay
elastic here. With them go the shear strengths (Eq. 4.2.3.1 for columns, ACI
318-19 22.5 with the reduced stirrups of 3.4.2 for beams) and the effective
stiffness of Table 3.1.2.2.4, which gives the yield rotation.

Pure: dimensions and forces in any consistent units, with ``mpa`` (one MPa) in them.
"""

from __future__ import annotations

import math
from typing import Literal

from opensees_studio.core.design.aisc342 import HingeLimits

BeamCondition = Literal["flexure", "splice", "embedment"]

#: Table 2.2.1.2: from nominal (lower-bound) to expected strengths.
EXPECTED_CONCRETE = 1.50
EXPECTED_STEEL = 1.25
#: 4.2.2.2.3: the yield rotation inside the equations of Table 4.2.2.2.2a.
BEAM_THETA_Y = 0.008
#: Below this transverse reinforcement ratio the tables do not apply.
MIN_RHO_T = 0.0005
PSI_PER_MPA = 145.0377377


def _outside(theta_y: float) -> HingeLimits:
    return HingeLimits(theta_y, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, "ρt < 0.0005", elastic=True)


def beam_limits(
    *,
    theta_y: float,
    shear_span: float,
    rho_t: float,
    rho_l: float,
    fyt: float,
    fyl: float,
    fc: float,
    strength_ratio: float,
    s_d: float,
    ties_anchored: bool = True,
    condition: BeamCondition = "flexure",
) -> HingeLimits:
    """Table 4.2.2.2.2a.

    ``shear_span`` is ``MyE / (VMCyDE d)``, ``strength_ratio`` ``VBeamOE / VMCyDE``
    and ``s_d`` the stirrup spacing over d; ``theta_y`` is only carried to the answer.
    """
    if condition == "embedment":
        return HingeLimits(theta_y, 0.015, 0.03, 0.2, 0.005, 0.02, 0.03, "4.2.2.2.2a (embedment)")
    if rho_t < MIN_RHO_T:
        return _outside(theta_y)
    x = min(rho_t * fyt / fc, 0.15 if ties_anchored else 0.075)
    ksc = min(1.0, max(0.0, 2.0 * strength_ratio - 1.0))
    a = max(ksc * (0.0055 * shear_span + 0.40 * x) - BEAM_THETA_Y, 0.0)
    b1 = max(0.5 / (5.0 + 1.0 / (8.0 * x)) - BEAM_THETA_Y, a)
    if strength_ratio <= 1.0:
        b, c = b1, 0.0
    else:
        ksp = 1.0 if s_d <= 0.5 else max(0.0, 2.0 * (1.0 - s_d))
        b, c = max(a + 4.0 * BEAM_THETA_Y * ksp, b1), 0.2
    if condition == "splice":
        a = min(x * fc / (8.0 * rho_l * fyl), 0.025, a)
        b = min(0.06, b)
        c = min(0.15 + 36.0 * rho_t, 0.2, c)
        return HingeLimits(theta_y, a, b, c, 0.0, 0.5 * b, 0.7 * b, "4.2.2.2.2a (splices)")
    return HingeLimits(theta_y, a, b, c, min(0.15 * a, 0.005), 0.5 * b, 0.7 * b, "4.2.2.2.2a")


def _column_a(n: float, rho_t: float, shear_ratio: float, spiral: bool) -> float:
    if spiral:
        return max(0.06 - 0.06 * n + 1.3 * rho_t - 0.037 * shear_ratio, 0.0)
    return max(0.042 - 0.043 * n + 0.63 * rho_t - 0.023 * shear_ratio, 0.0)


def _column_b(n: float, rho_t: float, fc_fyt: float, a: float, spiral: bool) -> float:
    """``b``, falling in a straight line from its value at n = 0.5 to zero at n = 0.7."""
    m = min(n, 0.5)
    b = (0.65 if spiral else 0.5) / (5.0 + m / 0.8 / rho_t * fc_fyt) - 0.01
    if n > 0.5:
        b *= max(0.0, (0.7 - n) / 0.2)
    return max(a, b)


def column_limits(
    *,
    theta_y: float,
    axial_ratio: float,
    rho_t: float,
    rho_l: float,
    fyt: float,
    fyl: float,
    fc: float,
    shear_ratio: float,
    spiral: bool = False,
    ties_anchored: bool = True,
    spliced: bool = False,
) -> HingeLimits:
    """Table 4.2.2.2.2b, or 4.2.2.2.2c with ``spiral``.

    ``axial_ratio`` is ``NUD / (Ag f'cE)`` (compression positive; tension counts as
    zero) and ``shear_ratio`` ``VMCyDE / VColOE`` (not below 0.2). LS and CP take
    ``b`` at an axial ratio of at least 0.1.
    """
    if rho_t < MIN_RHO_T:
        return _outside(theta_y)
    n = max(axial_ratio, 0.0)
    rho = min(rho_t, 0.0175 if ties_anchored else 0.0075)
    ratio = max(shear_ratio, 0.2)
    table = "4.2.2.2.2c" if spiral else "4.2.2.2.2b"
    a = _column_a(n, rho, ratio, spiral)
    b = _column_b(n, rho, fc / fyt, a, spiral)
    c = max(0.24 - 0.4 * n, 0.0)
    if spliced:
        lapped = min(rho_t, 0.0075)
        a = min(lapped * fyt / (8.0 * rho_l * fyl), 0.025, a)
        b = min(max(0.012 - 0.085 * n + 12.0 * rho, a, 0.0), 0.06, b)
        c = min(0.15 + 36.0 * rho, 0.4, c)
        return HingeLimits(theta_y, a, b, c, 0.0, 0.5 * b, 0.7 * b, f"{table} (splices)")
    accepted = _column_b(max(n, 0.1), rho, fc / fyt, a, spiral)
    return HingeLimits(
        theta_y, a, b, c, min(0.15 * a, 0.005), 0.5 * accepted, 0.7 * accepted, table
    )


def column_shear_strength(
    *,
    av: float,
    fyt: float,
    d: float,
    s: float,
    m_vd: float,
    axial: float,
    ag: float,
    fc: float,
    lam: float,
    mpa: float,
) -> float:
    """``VCol0`` of Eq. 4.2.3.1 (``knl = 1``: displacement ductility up to 2).

    ``m_vd`` is ``MUD / (VUD d)``, taken between 2 and 4, and ``axial`` the gravity
    compression ``NUG`` (tension counts as zero).
    """
    psi = mpa / PSI_PER_MPA
    root = math.sqrt(fc / psi)
    alpha = min(1.0, max(0.0, (1.0 - s / d) / 0.25))
    steel = alpha * av * fyt * d / s
    ratio = min(4.0, max(2.0, m_vd))
    pressure = max(axial, 0.0) / ag / psi
    concrete = 6.0 * root / ratio * math.sqrt(1.0 + pressure / (6.0 * root)) * 0.8 * ag * psi
    return steel + lam * concrete


def beam_shear_strength(
    *,
    av: float,
    fyt: float,
    bw: float,
    d: float,
    s: float,
    rho_w: float,
    fc: float,
    lam: float,
    mpa: float,
    mm: float,
) -> float:
    """``VBeamO``: ACI 318-19 22.5 with φ = 1 and no axial force, stirrups reduced by 3.4.2.

    Under the minimum stirrups of 9.6.3.4, usual in an existing beam, Vc is
    equation (c) of Table 22.5.5.1, with the size effect and the tension steel.
    """
    root = math.sqrt(fc / mpa) * mpa
    vc = 0.17 * lam * root
    if av < max(0.062 * root, 0.35 * mpa) * bw * s / fyt:
        size = min(1.0, math.sqrt(2.0 / (1.0 + 0.004 * d / mm)))
        vc = min(vc, 0.66 * size * lam * max(rho_w, 0.0) ** (1.0 / 3.0) * root)
    effective = 1.0 if s <= d / 2.0 else max(0.0, 2.0 * (1.0 - s / d))
    vs = min(effective * av * fyt * d / s, 0.66 * root * bw * d)
    return vc * bw * d + vs


def stiffness_factor(role: str, gravity_ratio: float) -> float:
    """``EI / (EcE Ig)`` of Table 3.1.2.2.4: 0.2 for a beam; for a column 0.2 up to
    ``NUG = 0.1 Ag f'c``, 0.7 from 0.5 on, linear between."""
    if role == "beam":
        return 0.2
    return 0.2 + 0.5 * min(1.0, max(0.0, (gravity_ratio - 0.1) / 0.4))


__all__ = [
    "BEAM_THETA_Y",
    "EXPECTED_CONCRETE",
    "EXPECTED_STEEL",
    "MIN_RHO_T",
    "BeamCondition",
    "beam_limits",
    "beam_shear_strength",
    "column_limits",
    "column_shear_strength",
    "stiffness_factor",
]
