"""EN 1993-1-1:2022 (Eurocode 3) check of steel members: sections, buckling, interaction.

The steel frame check calls :func:`check_member` instead of
:func:`core.design.aisc360.check_member` when the design settings' code is
:data:`EDITION`. It covers the sections whose rules are complete in the
standard without EN 1993-1-5: doubly symmetric I and H shapes (rolled, or
welded when built up), rectangular hollow sections and circular hollow
sections. Clause, table and equation numbers are those of the 2022 edition
(second generation; 6.x of EN 1993-1-1:2005 became 8.x).

What it checks, with the partial factors of 8.1 (recommended 1.00, 1.00,
1.25; a National Annex may change them through the settings):

* classification, Tables 7.3 to 7.5 (7.5.2): the web of an I or a wall of a
  hollow section under its own axial force and moment, the flanges and walls
  in compression; a class 4 section is reported as not covered (its effective
  section needs EN 1993-1-5);
* tension (8.2.3), compression (8.2.4), bending (8.2.5), shear (8.2.6, with the
  shear buckling limit of 8.2.6(6) as a note), bending and shear (8.2.8, the
  reduced yield strength on the shear area), bending and axial force (8.2.9:
  ``MN,Rd`` and Eq. 8.56 for class 1 and 2, the linear sum of stresses for
  class 3);
* flexural buckling about both axes, and torsional buckling of I shapes
  (8.3.1, Eq. 8.73-8.74, Tables 8.2 and 8.3);
* lateral-torsional buckling of I shapes with fork supports (8.3.2.3, Tables
  8.4 to 8.6): ``Mcr`` of a doubly symmetric I with ``C1`` taken as the ``Cb``
  of the moment diagram, and ``fM = 1`` (uniform moment, the lowest);
* bending and compression (8.3.3, Eq. 8.88 and 8.89) with the interaction
  factors of Tables 8.7 and 8.8 and ``Cm = CmLT = 1`` (the uniform-moment
  value: the check does not know the moment diagram between braces).

Not covered: other shapes, class 4 sections, shear buckling, sections with
holes beyond the net area of tension, and second-order member effects other
than those of 8.3 (the analysis is taken as first or second order for the
frame as the user set it). The fillet radius of a rolled I is left out of the
shear area (conservative) and of the flat widths ``c`` (conservative).

Units are consistent: lengths, forces and stresses of the project. ``mpa``
(one MPa in the project's stresses) and ``mm`` (one millimetre in its lengths)
place the limits that the standard writes in N/mm2 and mm.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from opensees_studio.core.design.aisc360 import (
    BuiltUpIShape,
    Demand,
    IShape,
    MemberCheck,
    Steel,
)
from opensees_studio.core.design.aisc360_shapes import RectHSS, RoundHSS
from opensees_studio.core.design.calc import CalcStep, LimitStateCheck
from opensees_studio.core.number_format import format_number

EDITION = "EN 1993-1-1:2022"

#: Imperfection factor of each buckling curve (Table 8.2).
ALPHA = {"a0": 0.13, "a": 0.21, "b": 0.34, "c": 0.49, "d": 0.76}


@dataclass(frozen=True)
class PartialFactors:
    """``gamma_M0``, ``gamma_M1`` and ``gamma_M2`` of 8.1 (recommended values)."""

    m0: float = 1.00
    m1: float = 1.00
    m2: float = 1.25


RECOMMENDED = PartialFactors()


def supported(shape: Any) -> bool:
    """True for the shapes this module checks: I/H, rectangular and circular hollow."""
    return isinstance(shape, (IShape, RectHSS, RoundHSS))


def unsupported_note(shape: Any) -> str:
    return (
        f"Not checked by {EDITION}: only I and H shapes, rectangular and circular hollow "
        f"sections are covered ({type(shape).__name__})."
    )


# ──────────────────────────── classification (7.5) ────────────────────────────
def _internal_class(ratio: float, eps: float, alpha: float, psi: float) -> int:
    """Class of an internal part (Table 7.3) under bending and axial force.

    ``alpha`` is the plastic compressed fraction (1 = all in compression), ``psi``
    the elastic stress ratio (1 = uniform compression, -1 = pure bending).
    """
    if alpha <= 0.0:
        limits = (math.inf, math.inf)
    elif alpha > 0.5:
        limits = (126.0 * eps / (5.5 * alpha - 1.0), 188.0 * eps / (6.53 * alpha - 1.0))
    else:
        # alpha = 0.5 is pure bending: 72 and 83 eps.
        limits = (36.0 * eps / alpha, 41.5 * eps / alpha)
    if ratio <= limits[0]:
        return 1
    if ratio <= limits[1]:
        return 2
    if psi >= 1.0 - 1e-12:
        class3 = 38.0 * eps
    elif psi > -1.0:
        class3 = 38.0 * eps / (0.608 + 0.343 * psi + 0.049 * psi * psi)
    else:
        class3 = 60.5 * eps * (1.0 - psi)
    return 3 if ratio <= class3 else 4


def _outstand_class(ratio: float, eps: float) -> int:
    """Class of an outstand flange in compression (Table 7.4)."""
    for klass, limit in ((1, 9.0), (2, 10.0), (3, 14.0)):
        if ratio <= limit * eps:
            return klass
    return 4


def _stress_state(
    compression: float,
    moment: float,
    area: float,
    fy: float,
    web_area: float,
    web_depth: float,
    inertia: float,
) -> tuple[float, float]:
    """``alpha`` and ``psi`` of a web of depth ``web_depth`` under ``compression`` and ``moment``."""
    if web_area <= 0.0:
        return 1.0, 1.0
    alpha = (
        0.5 * (1.0 + compression / (web_area * fy)) if moment else (1.0 if compression > 0 else 0.5)
    )
    alpha = min(max(alpha, 0.0), 1.0)
    sigma_n = compression / area
    sigma_m = abs(moment) * 0.5 * web_depth / inertia if inertia > 0.0 else 0.0
    top = sigma_n + sigma_m
    if top <= 0.0:
        return alpha, 1.0
    return alpha, (sigma_n - sigma_m) / top if sigma_m or sigma_n else 1.0


@dataclass(frozen=True)
class Section:
    """What the checks need of one shape, read once."""

    kind: str
    """``I``, ``RHS`` or ``CHS``."""
    welded: bool
    hot_finished: bool
    A: float
    Iy: float
    Iz: float
    Wpl_y: float
    Wpl_z: float
    Wel_y: float
    Wel_z: float
    It: float
    Iw: float
    h: float
    b: float
    tf: float
    tw: float
    Av_z: float
    Av_y: float
    hw: float
    r: float = 0.0
    """Root radius of a rolled I (0 for a welded one and for hollow sections)."""


def fillet_radius(shape: IShape) -> float:
    """Root radius of a rolled I from its area: the four fillets are ``(4 - pi) r^2``.

    The AISC table carries no radius; the area beyond the three plates is the
    fillets', so this is the radius that gives the tabulated area.
    """
    plates = 2.0 * shape.bf * shape.tf + (shape.d - 2.0 * shape.tf) * shape.tw
    extra = shape.A - plates
    return math.sqrt(extra / (4.0 - math.pi)) if extra > 0.0 else 0.0


def section_of(shape: Any) -> Section:
    """The EC3 view of an AISC-table shape (y is the major axis, z the minor one)."""
    if isinstance(shape, IShape):
        hw = shape.d - 2.0 * shape.tf
        welded = isinstance(shape, BuiltUpIShape)
        r = 0.0 if welded else fillet_radius(shape)
        av_z = hw * shape.tw
        if not welded:
            av_z = max(shape.A - 2.0 * shape.bf * shape.tf + (shape.tw + 2.0 * r) * shape.tf, av_z)
        return Section(
            "I",
            welded,
            False,
            shape.A,
            shape.Ix,
            shape.Iy,
            shape.Zx,
            shape.Zy,
            shape.Sx,
            shape.Sy,
            shape.J,
            shape.Cw,
            shape.d,
            shape.bf,
            shape.tf,
            shape.tw,
            av_z,
            2.0 * shape.bf * shape.tf,
            hw,
            r,
        )
    if isinstance(shape, RectHSS):
        both = shape.H + shape.B
        return Section(
            "RHS",
            False,
            False,
            shape.A,
            shape.Ix,
            shape.Iy,
            shape.Zx,
            shape.Zy,
            shape.Sx,
            shape.Sy,
            shape.J,
            0.0,
            shape.H,
            shape.B,
            shape.t,
            shape.t,
            shape.A * shape.H / both,
            shape.A * shape.B / both,
            shape.H - 3.0 * shape.t,
        )
    if isinstance(shape, RoundHSS):
        shear = 2.0 * shape.A / math.pi
        pipe = shape.name.upper().startswith("PIPE")
        return Section(
            "CHS",
            False,
            pipe,
            shape.A,
            shape.Ix,
            shape.Ix,
            shape.Z,
            shape.Z,
            shape.S,
            shape.S,
            shape.J,
            0.0,
            shape.D,
            shape.D,
            shape.t,
            shape.t,
            shear,
            shear,
            shape.D,
        )
    raise ValueError(unsupported_note(shape))


def section_class(
    sec: Section, fy_mpa: float, fy: float, compression: float, m_y: float, m_z: float
) -> int:
    """Class of the whole section (the worst part) under this axial force and moments."""
    eps = math.sqrt(235.0 / fy_mpa)
    if sec.kind == "CHS":
        ratio = sec.h / sec.tw
        for klass, limit in ((1, 50.0), (2, 70.0)):
            if ratio <= limit * eps * eps:
                return klass
        third = 90.0 if compression > 0.0 and not (m_y or m_z) else 140.0
        return 3 if ratio <= third * eps * eps else 4
    if sec.kind == "I":
        c = sec.hw - 2.0 * sec.r
        alpha, psi = _stress_state(compression, m_y, sec.A, fy, c * sec.tw, c, sec.Iy)
        web = _internal_class((sec.hw - 2.0 * sec.r) / sec.tw, eps, alpha, psi)
        flange = _outstand_class(0.5 * (sec.b - sec.tw - 2.0 * sec.r) / sec.tf, eps)
        return max(web, flange)
    # RHS: the H walls are webs of the major-axis moment, the B walls of the minor one;
    # a wall compressed whole by the other moment takes the compression limits.
    depth_web = sec.h - 3.0 * sec.tw
    width_web = sec.b - 3.0 * sec.tw
    if m_z:
        h_state = (1.0, 1.0)
    else:
        h_state = _stress_state(
            compression, m_y, sec.A, fy, 2.0 * depth_web * sec.tw, depth_web, sec.Iy
        )
    if m_y:
        b_state = (1.0, 1.0)
    else:
        b_state = _stress_state(
            compression, m_z, sec.A, fy, 2.0 * width_web * sec.tw, width_web, sec.Iz
        )
    return max(
        _internal_class(depth_web / sec.tw, eps, *h_state),
        _internal_class(width_web / sec.tw, eps, *b_state),
    )


# ──────────────────────────── buckling (8.3) ────────────────────────────
def chi(slenderness: float, curve: str) -> float:
    """Reduction factor of Eq. 8.73 and 8.74 (1 at or below 0.2)."""
    if slenderness <= 0.2:
        return 1.0
    phi = 0.5 * (1.0 + ALPHA[curve] * (slenderness - 0.2) + slenderness * slenderness)
    return min(1.0, 1.0 / (phi + math.sqrt(max(phi * phi - slenderness * slenderness, 0.0))))


def buckling_curves(sec: Section, fy_mpa: float, mm: float) -> tuple[str, str]:
    """Curves about y and z (Table 8.3)."""
    high = fy_mpa >= 460.0 - 1e-9
    if sec.kind == "CHS":
        return (
            ("a0", "a0")
            if sec.hot_finished and high
            else (("a", "a") if sec.hot_finished else ("c", "c"))
        )
    if sec.kind == "RHS":
        return "c", "c"
    tf_mm = sec.tf / mm
    if sec.welded:
        return ("b", "c") if tf_mm <= 40.0 else ("c", "d")
    if sec.h / sec.b > 1.2:
        if tf_mm <= 40.0:
            return ("a0", "a") if high else ("a", "b")
        return ("a", "b") if high else ("b", "c")
    if tf_mm <= 100.0:
        return ("a", "b") if high else ("b", "c")
    return ("c", "c") if high else ("d", "d")


def alpha_lt(sec: Section, mm: float) -> float:
    """Imperfection factor of the doubly symmetric I of 8.3.2.3 (Table 8.5)."""
    tf_mm = sec.tf / mm
    if sec.welded:
        k, cap = (0.21, 0.64) if tf_mm <= 40.0 else (0.25, 0.76)
    elif sec.h / sec.b > 1.2:
        k, cap = (0.12, 0.34) if tf_mm <= 40.0 else (0.16, 0.49)
    else:
        k, cap = 0.16, 0.49
    return min(k * math.sqrt(sec.Wel_y / sec.Wel_z), cap)


def mcr(sec: Section, steel: Steel, length: float, c1: float) -> float:
    """Elastic critical moment of a doubly symmetric I with fork supports."""
    if length <= 0.0:
        return math.inf
    e_iz = steel.E * sec.Iz
    base = math.pi**2 * e_iz / length**2
    return (
        c1 * base * math.sqrt(sec.Iw / sec.Iz + length**2 * steel.G * sec.It / (math.pi**2 * e_iz))
    )


def chi_lt(lam_lt: float, lam_z: float, a_lt: float, f_m: float = 1.0) -> float:
    """``chi_LT`` of the doubly symmetric I of 8.3.2.3 (``f_M`` from Table 8.6)."""
    if lam_lt <= 0.4:
        return 1.0
    ratio = (lam_lt / lam_z) ** 2 if lam_z > 0.0 else 0.0
    phi = 0.5 * (1.0 + f_m * (ratio * a_lt * max(lam_z - 0.2, 0.0) + lam_lt * lam_lt))
    root = math.sqrt(max(phi * phi - f_m * lam_lt * lam_lt, 0.0))
    return min(1.0, f_m / (phi + root))


# ──────────────────────────── the member ────────────────────────────
def _add(
    check: MemberCheck,
    name: str,
    equation: str,
    demand: float,
    capacity: float,
    steps: tuple[CalcStep, ...] = (),
    *,
    records: bool,
    ratio: float | None = None,
) -> None:
    value = ratio if ratio is not None else (abs(demand) / capacity if capacity > 0.0 else math.inf)
    check.ratios[name] = value
    check.equations[name] = equation
    if records:
        check.checks.append(LimitStateCheck(name, equation, abs(demand), capacity, value, steps))


def _step(label: str, formula: str, value: float) -> CalcStep:
    return CalcStep(label, formula, format_number(value), value)


def check_member(
    shape: Any,
    steel: Steel,
    demand: Demand,
    *,
    length_x: float,
    length_y: float,
    length_ltb: float,
    k_x: float = 1.0,
    k_y: float = 1.0,
    net_area: float | None = None,
    mpa: float,
    mm: float,
    factors: PartialFactors = RECOMMENDED,
    records: bool = True,
) -> MemberCheck:
    """Every EN 1993-1-1:2022 ratio of one member under one demand (tension positive).

    ``length_x`` and ``k_x`` buckle about the major axis (y of the standard),
    ``length_y`` and ``k_y`` about the minor one (z); ``length_ltb`` is the
    distance between lateral-torsional restraints.
    """
    sec = section_of(shape)
    check = MemberCheck()
    fy = steel.Fy
    fy_mpa = fy / mpa
    n_ed = demand.axial
    compression = max(-n_ed, 0.0)
    m_y = abs(demand.moment_major)
    m_z = abs(demand.moment_minor)
    klass = section_class(sec, fy_mpa, fy, compression, m_y, m_z)
    if records:
        check.notes.append(f"Section class {klass} ({EDITION} 7.5.2).")
    if klass == 4:
        name = "Class 4 section (EN 1993-1-5 not covered)"
        check.ratios[name] = math.inf
        check.equations[name] = f"{EDITION} 7.5.2"
        if records:
            check.notes.append(
                "A class 4 section needs the effective section of EN 1993-1-5, which this "
                "check does not compute: choose a stockier section."
            )
        return check
    plastic = klass <= 2
    w_y = sec.Wpl_y if plastic else sec.Wel_y
    w_z = sec.Wpl_z if plastic else sec.Wel_z
    g0, g1, g2 = factors.m0, factors.m1, factors.m2
    n_pl = sec.A * fy / g0
    # Shear (8.2.6) and its effect on the moment resistance (8.2.8).
    v_pl_z = sec.Av_z * fy / math.sqrt(3.0) / g0
    v_pl_y = sec.Av_y * fy / math.sqrt(3.0) / g0
    _add(
        check,
        "Shear Vz (8.2.6)",
        "Eq. 8.23: Vpl,Rd = Av (fy/sqrt3)/gM0",
        demand.shear_major,
        v_pl_z,
        (_step("Av", "shear area", sec.Av_z),),
        records=records,
    )
    _add(
        check,
        "Shear Vy (8.2.6)",
        "Eq. 8.23: Vpl,Rd = Av (fy/sqrt3)/gM0",
        demand.shear_minor,
        v_pl_y,
        (_step("Av", "shear area", sec.Av_y),),
        records=records,
    )
    eps = math.sqrt(235.0 / fy_mpa)
    if records and sec.kind != "CHS" and sec.hw / sec.tw > 72.0 * eps:
        check.notes.append("hw/tw > 72 eps: the web's shear buckling (EN 1993-1-5) is not checked.")

    def reduced(moment_w: float, shear: float, v_pl: float, web: bool) -> float:
        if v_pl <= 0.0 or abs(shear) <= 0.5 * v_pl:
            return moment_w * fy / g0
        rho = (2.0 * abs(shear) / v_pl - 1.0) ** 2
        if web and sec.kind == "I":
            return max(moment_w - rho * (sec.hw * sec.tw) ** 2 / (4.0 * sec.tw), 0.0) * fy / g0
        return (1.0 - rho) * moment_w * fy / g0

    m_y_rd = reduced(w_y, demand.shear_major, v_pl_z, True)
    m_z_rd = reduced(w_z, demand.shear_minor, v_pl_y, False)
    _add(
        check,
        "Bending My (8.2.5)",
        "Eq. 8.14/8.15: Mc,Rd = W fy/gM0 (8.2.8 with shear)",
        m_y,
        m_y_rd,
        (_step("W", "Wpl,y" if plastic else "Wel,y", w_y),),
        records=records,
    )
    _add(
        check,
        "Bending Mz (8.2.5)",
        "Eq. 8.14/8.15: Mc,Rd = W fy/gM0 (8.2.8 with shear)",
        m_z,
        m_z_rd,
        (_step("W", "Wpl,z" if plastic else "Wel,z", w_z),),
        records=records,
    )
    # Axial force (8.2.3, 8.2.4).
    if n_ed > 0.0:
        n_t = n_pl
        steps = [_step("Npl,Rd", "A fy/gM0", n_pl)]
        if net_area is not None and steel.Fu:
            n_u = 0.9 * net_area * steel.Fu / g2
            steps.append(_step("Nu,Rd", "0.9 Anet fu/gM2", n_u))
            n_t = min(n_t, n_u)
        _add(check, "Tension (8.2.3)", "Eq. 8.5-8.7", n_ed, n_t, tuple(steps), records=records)
    elif compression > 0.0:
        _add(
            check,
            "Compression (8.2.4)",
            "Eq. 8.10: Nc,Rd = A fy/gM0",
            compression,
            n_pl,
            records=records,
        )
    # Bending and axial force on the section (8.2.9).
    n = abs(n_ed) / n_pl if n_pl > 0.0 else 0.0
    if plastic:
        mn_y, mn_z, a_y, a_z = _mn(sec, n, abs(n_ed), m_y_rd, m_z_rd, fy / g0)
        value = (
            (m_y / mn_y if mn_y > 0 else math.inf) ** a_y
            + (m_z / mn_z if mn_z > 0 else math.inf) ** a_z
            if (m_y or m_z)
            else n
        )
        _add(
            check,
            "Bending and axial force (8.2.9)",
            "Eq. 8.56",
            value,
            1.0,
            (
                _step("MN,y,Rd", "8.2.9.1", mn_y),
                _step("MN,z,Rd", "8.2.9.1", mn_z),
                _step("alpha", "8.2.9.1(6)", a_y),
                _step("beta", "8.2.9.1(6)", a_z),
            ),
            records=records,
            ratio=value,
        )
    else:
        value = n + m_y / (sec.Wel_y * fy / g0) + m_z / (sec.Wel_z * fy / g0)
        _add(
            check,
            "Bending and axial force (8.2.9.2)",
            "Eq. 8.57: sum of elastic stresses",
            value,
            1.0,
            records=records,
            ratio=value,
        )
    # Buckling resistance (8.3).
    curve_y, curve_z = buckling_curves(sec, fy_mpa, mm)
    n_rk = sec.A * fy
    lam_y = _slenderness(n_rk, steel.E * sec.Iy, k_x * length_x)
    lam_z = _slenderness(n_rk, steel.E * sec.Iz, k_y * length_y)
    chi_y = chi(lam_y, curve_y)
    chi_z = chi(lam_z, curve_z)
    if sec.kind == "I":
        i0_sq = (sec.Iy + sec.Iz) / sec.A
        lt = length_ltb if length_ltb > 0.0 else length_y
        n_cr_t = (steel.G * sec.It + math.pi**2 * steel.E * sec.Iw / lt**2) / i0_sq
        lam_t = math.sqrt(n_rk / n_cr_t) if n_cr_t > 0 else 0.0
        chi_t = chi(lam_t, curve_z)
    else:
        lam_t, chi_t = 0.0, 1.0
    # Lateral-torsional buckling of I shapes (8.3.2.3).
    chi_lt_value, lam_lt = 1.0, 0.0
    m_cr = math.inf
    if sec.kind == "I" and m_y:
        m_cr = mcr(sec, steel, length_ltb, max(demand.cb, 1.0))
        lam_lt = math.sqrt(w_y * fy / m_cr) if math.isfinite(m_cr) and m_cr > 0 else 0.0
        lam_z_lt = _slenderness(n_rk, steel.E * sec.Iz, length_ltb)
        if lam_lt > 0.4 and m_y > 0.16 * m_cr:
            chi_lt_value = chi_lt(lam_lt, lam_z_lt, alpha_lt(sec, mm))
        m_b = chi_lt_value * w_y * fy / g1
        _add(
            check,
            "Lateral-torsional buckling (8.3.2)",
            "Eq. 8.80: Mb,Rd = chiLT W fy/gM1",
            m_y,
            m_b,
            (
                _step("Mcr", "C1 = Cb, fork supports", m_cr),
                _step("lambda_LT", "sqrt(W fy/Mcr)", lam_lt),
                _step("chi_LT", "8.3.2.3, fM = 1", chi_lt_value),
            ),
            records=records,
        )
    if compression > 0.0:
        for name, chi_value, lam, curve in (
            ("Flexural buckling y (8.3.1)", chi_y, lam_y, curve_y),
            ("Flexural buckling z (8.3.1)", chi_z, lam_z, curve_z),
        ):
            _add(
                check,
                name,
                "Eq. 8.71: Nb,Rd = chi A fy/gM1",
                compression,
                chi_value * n_rk / g1,
                (_step("lambda", "sqrt(A fy/Ncr)", lam), _step("chi", f"curve {curve}", chi_value)),
                records=records,
            )
        if sec.kind == "I" and chi_t < min(chi_y, chi_z):
            _add(
                check,
                "Torsional buckling (8.3.1.4)",
                "Eq. 8.71 with Ncr,T",
                compression,
                chi_t * n_rk / g1,
                (_step("lambda_T", "sqrt(A fy/Ncr,T)", lam_t),),
                records=records,
            )
        _interaction(
            check,
            sec,
            plastic,
            compression,
            m_y,
            m_z,
            n_rk,
            w_y * fy,
            w_z * fy,
            chi_y,
            chi_z,
            chi_lt_value,
            lam_y,
            lam_z,
            lam_lt,
            factors,
            records=records,
        )
    return check


def _slenderness(n_rk: float, ei: float, length: float) -> float:
    if length <= 0.0 or ei <= 0.0:
        return 0.0
    return math.sqrt(n_rk / (math.pi**2 * ei / length**2))


def _mn(
    sec: Section, n: float, n_ed: float, m_y: float, m_z: float, fyd: float
) -> tuple[float, float, float, float]:
    """``MN,y,Rd``, ``MN,z,Rd`` and the exponents of Eq. 8.56 (8.2.9.1)."""
    if sec.kind == "I":
        web = sec.hw * sec.tw * fyd
        a = min((sec.A - 2.0 * sec.b * sec.tf) / sec.A, 0.5)
        if n_ed <= 0.25 * sec.A * fyd and n_ed <= 0.5 * web:
            mn_y = m_y
        else:
            mn_y = min(m_y * (1.0 - n) / (1.0 - 0.5 * a), m_y)
        mn_z = m_z if n_ed <= web or n <= a else m_z * (1.0 - ((n - a) / (1.0 - a)) ** 2)
        return max(mn_y, 0.0), max(mn_z, 0.0), 2.0, max(5.0 * n, 1.0)
    if sec.kind == "RHS":
        a_w = min((sec.A - 2.0 * sec.b * sec.tf) / sec.A, 0.5)
        a_f = min((sec.A - 2.0 * sec.h * sec.tf) / sec.A, 0.5)
        mn_y = min(m_y * (1.0 - n) / (1.0 - 0.5 * a_w), m_y)
        mn_z = min(m_z * (1.0 - n) / (1.0 - 0.5 * a_f), m_z)
        exponent = 1.66 / (1.0 - 1.13 * n * n) if n <= 0.8 else 6.0
        exponent = min(exponent, 6.0)
        return max(mn_y, 0.0), max(mn_z, 0.0), exponent, exponent
    mn = m_y * max(1.0 - n**1.7, 0.0)
    return mn, mn, 2.0, 2.0


def _interaction(
    check: MemberCheck,
    sec: Section,
    plastic: bool,
    n_ed: float,
    m_y: float,
    m_z: float,
    n_rk: float,
    my_rk: float,
    mz_rk: float,
    chi_y: float,
    chi_z: float,
    chi_lt_value: float,
    lam_y: float,
    lam_z: float,
    lam_lt: float,
    factors: PartialFactors,
    *,
    records: bool,
) -> None:
    """Eq. 8.88 and 8.89 with the factors of Tables 8.7 and 8.8, ``Cm = CmLT = 1``."""
    g1 = factors.m1
    n_y = n_ed / (chi_y * n_rk / g1)
    n_z = n_ed / (chi_z * n_rk / g1)
    ly, lz = min(lam_y, 1.0), min(lam_z, 1.0)
    cm_y = cm_z = cm_lt = 1.0
    susceptible = sec.kind == "I" and lam_lt > 0.4 * math.sqrt(max(1.0 - lam_z**2 * chi_z, 0.0))
    if plastic:
        k_yy = cm_y * (1.0 + (ly - 0.2) * n_y)
        k_zz = cm_z * (1.0 + ((2.0 * lz - 0.6) if sec.kind == "I" else (lz - 0.2)) * n_z)
        k_yz = 0.6 * k_zz
        if susceptible:
            k_zy = 1.0 - 0.1 * lz * n_z / (cm_lt - 0.25)
            if lam_z < 0.4:
                k_zy = min(k_zy, 0.6 + lam_z)
        else:
            k_zy = 0.6 * k_yy
    else:
        k_yy = cm_y * (1.0 + 0.6 * ly * n_y)
        k_zz = cm_z * (1.0 + 0.6 * lz * n_z)
        k_yz = k_zz
        k_zy = 1.0 - 0.05 * lz * n_z / (cm_lt - 0.25) if susceptible else 0.8 * k_yy
    b_y = m_y / (chi_lt_value * my_rk / g1) if my_rk > 0 else 0.0
    b_z = m_z / (mz_rk / g1) if mz_rk > 0 else 0.0
    first = n_y + k_yy * b_y + k_yz * b_z
    second = n_z + k_zy * b_y + k_zz * b_z
    steps = (
        _step("kyy", "Table 8.7", k_yy),
        _step("kyz", "Table 8.7", k_yz),
        _step("kzy", "Table 8.7", k_zy),
        _step("kzz", "Table 8.7", k_zz),
    )
    _add(
        check,
        "Bending and compression (8.3.3, Eq. 8.88)",
        "Eq. 8.88",
        first,
        1.0,
        steps,
        records=records,
        ratio=first,
    )
    _add(
        check,
        "Bending and compression (8.3.3, Eq. 8.89)",
        "Eq. 8.89",
        second,
        1.0,
        steps,
        records=records,
        ratio=second,
    )
