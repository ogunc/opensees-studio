"""AWWA D100-21, welded carbon steel tanks for water storage: loads and allowable stresses.

Read from the text of ANSI/AWWA D100-21 (the clause, equation and table
numbers are the standard's). Everything is SI: metres, newtons and pascals;
the standard's US equations are converted where it gives no metric one
(Sec. 3.14 and 13.9 give the metric forms used here).

Wind (Sec. 3.1.6):

* :func:`exposure_coefficient` - ``Kz`` of Table 2 (exposure C or D; C is the
  least that applies), linear between the listed heights as ASCE 7 Table
  26.10-1 allows (footnote of Table 2);
* :func:`velocity_pressure` - Eq 3-4, ``qz = λw 0.613 Kz Kzt Kd V²`` with
  ``λw = 0.6`` (strength to service level) and ``Kd = 1.0``;
* :func:`design_wind_pressure` - Eq 3-5, ``pw = qz G Cf ≥ 1,436 Cf`` (30 psf),
  ``G = 0.85`` for a rigid structure (Sec. 3.1.6.4);
* :func:`force_coefficient` - ``Cf`` of Table 3.

Allowable stresses (ASD, Sec. 3.2 to 3.4):

* :func:`material_class` - Table 4, class 1 for 30 to 34 ksi, class 2 above;
* :func:`allowable_tension`, :func:`allowable_shear` - Tables 5 and 8;
* :func:`structural_fl` - ``FL`` of Sec. 3.4.2, 15 or 18 ksi;
* :func:`slenderness_factor` and :func:`axial_allowable` - ``Kj`` of Eqs 3-10
  to 3-13 and ``Fa = FL Kj`` (Eq 3-7);
* :func:`shell_fl` - ``FL`` of a cylinder by Method 1 (Eqs 3-14 to 3-16,
  Table 10);
* :data:`WIND_SEISMIC_INCREASE` - the one-third increase of Sec. 3.3.3;
* :func:`seismic_anchor_allowable` - Sec. 3.3.3.2.

Plates (Sec. 3.7 and 3.10): :func:`shell_thickness` (Eq 3-37) and
:func:`minimum_shell_thickness` (Table 12).

Earthquake (Sec. 13):

* :func:`seismic_design_required` - Sec. 13.1.1 / 3.1.7.1;
* :func:`seismic_importance` - Table 21;
* :func:`site_coefficients` - Tables 22 and 23, interpolated;
* :func:`design_accelerations` - Eqs 13-1 to 13-4 with ``U = 2/3``;
* :func:`impulsive_spectrum` - Eqs 13-5 to 13-7;
* :func:`impulsive_acceleration` - Eq 13-12, ``Ai = λE Sai IE / Ri ≥ 0.36 S1
  IE / Ri`` with ``λE = 0.7``, the period not over 4 s;
* :func:`vertical_acceleration` - Sec. 13.3.3.6, ``0.48 SDS`` or ``0.19 SDS``;
* :func:`guided_cantilever_factor` - ``XK`` of Eq 13-15.

Anchors: :func:`wind_uplift` and :func:`seismic_uplift` (Eqs 3-39 and 3-40).

⚠ Eq 3-16 is printed ``Co = 1022 / (195 + R/t) ≥ 0.125``. With 1022, the
elastic stress of Eq 3-15 is ten times that of Eq 3-14 where they meet and
higher than the classical buckling stress of a perfect cylinder
(``Co`` above 0.605). With 102.2 the two equations meet at every ``(R/t)c``
of Table 10 within 0.15 %: :data:`SHELL_CO_NUMERATOR` is 102.2, and the
choice is pinned by ``tests/unit/test_awwa_d100.py``.

Pure: no Qt, no OpenSees.
"""

from __future__ import annotations

import bisect
import math
from collections.abc import Sequence

#: One foot and one psi, in metres and pascals.
FOOT = 0.3048
PSI = 6894.757293168361
KSI = 1000.0 * PSI
PSF = PSI / 144.0

#: E of Sec. 3.4.1.1, 29,000,000 psi (200,000 MPa).
E_STEEL = 200.0e9

#: Unit weights of Sec. 3.1.1: steel 7,850 kg/m³ and water 1,000 kg/m³, times g.
GRAVITY = 9.80665
STEEL_DENSITY = 7850.0
WATER_DENSITY = 1000.0

#: λw of Eq 3-4 and λE of Eq 13-12: strength-level to service-level factors.
LAMBDA_WIND = 0.6
LAMBDA_SEISMIC = 0.7

#: Kd of Eq 3-4.
DIRECTIONALITY = 1.0

#: G of Sec. 3.1.6.4 for a rigid structure (first frequency at least 1 Hz).
GUST_RIGID = 0.85

#: The least wind pressure of Eq 3-5 per unit of Cf: 30 psf, 1,436 N/m².
MIN_WIND_PRESSURE = 1436.0

#: The one-third increase of Sec. 3.3.3 for wind or earthquake.
WIND_SEISMIC_INCREASE = 4.0 / 3.0

#: The greatest KL/r of Sec. 3.4.2.2: members carrying the contents, and wind
#: or earthquake members.
MAX_SLENDERNESS_GRAVITY = 120.0
MAX_SLENDERNESS_LATERAL = 175.0

#: Least thicknesses of Sec. 3.10: in contact with water, not in contact,
#: tubular columns and struts; the least brace rod diameter (3/4 in.).
MIN_WET_THICKNESS = 6.35e-3
MIN_DRY_THICKNESS = 4.76e-3
MIN_TUBE_THICKNESS = 6.35e-3
MIN_ROD_DIAMETER = 19.0e-3

#: The numerator of Eq 3-16 as used here (see the module notes).
SHELL_CO_NUMERATOR = 102.2

#: U of Eqs 13-3 and 13-4.
DESIGN_SCALE = 2.0 / 3.0

#: The greatest period of Sec. 13.2.8.1.
MAX_PERIOD = 4.0

EXPOSURES = ("C", "D")

_KZ_HEIGHTS_FT = (15, 20, 25, 30, 40, 50, 60, 70, 80, 90, 100, 120, 140, 160, 180, 200, 250, 300)
_KZ = {
    "C": (
        0.85, 0.90, 0.94, 0.98, 1.04, 1.09, 1.13, 1.17, 1.21,
        1.24, 1.26, 1.31, 1.36, 1.39, 1.43, 1.46, 1.53, 1.59,
    ),
    "D": (
        1.03, 1.08, 1.12, 1.16, 1.22, 1.27, 1.31, 1.34, 1.38,
        1.40, 1.43, 1.48, 1.52, 1.55, 1.58, 1.61, 1.68, 1.73,
    ),
}  # fmt: skip


class AwwaError(ValueError):
    """An input outside what AWWA D100-21 covers."""


def _interpolate(x: float, xs: Sequence[float], ys: Sequence[float]) -> float:
    """``ys`` at ``x``, linear between the points and constant past the ends."""
    if x <= xs[0]:
        return ys[0]
    if x >= xs[-1]:
        return ys[-1]
    i = bisect.bisect_right(xs, x)
    x0, x1 = xs[i - 1], xs[i]
    return ys[i - 1] + (ys[i] - ys[i - 1]) * (x - x0) / (x1 - x0)


# --------------------------------------------------------------------- wind
def exposure_coefficient(z: float, exposure: str = "C") -> float:
    """``Kz`` of Table 2 at ``z`` metres above the ground.

    Constant up to 15 ft (4.6 m), linear between the heights of the table, and
    not defined above 300 ft (91.4 m), where the table stops.
    """
    if exposure not in _KZ:
        raise AwwaError(f"exposure {exposure!r} is not one of {EXPOSURES}")
    z_ft = max(z, 0.0) / FOOT
    if z_ft > _KZ_HEIGHTS_FT[-1] + 1e-9:
        raise AwwaError("Table 2 stops at 300 ft (91.4 m)")
    return _interpolate(z_ft, _KZ_HEIGHTS_FT, _KZ[exposure])


def velocity_pressure(speed: float, z: float, exposure: str = "C", kzt: float = 1.0) -> float:
    """``qz`` of Eq 3-4 in Pa, for a basic wind speed ``speed`` in m/s."""
    return LAMBDA_WIND * 0.613 * exposure_coefficient(z, exposure) * kzt * DIRECTIONALITY * speed**2


def design_wind_pressure(qz: float, cf: float, gust: float = GUST_RIGID) -> float:
    """``pw`` of Eq 3-5 in Pa: ``qz G Cf``, not less than 1,436 Cf."""
    return max(qz * gust * cf, MIN_WIND_PRESSURE * cf)


#: Surfaces of Table 3.
SURFACES = ("smooth", "rough", "very rough", "double-curved", "flat", "structural")

_CF_LD = (1.0, 7.0, 25.0)
_CF_CYLINDER = {
    "smooth": (0.5, 0.6, 0.7),
    "rough": (0.7, 0.8, 0.9),
    "very rough": (0.8, 1.0, 1.2),
}
_CF_CYLINDER_LOW = (0.7, 0.8, 1.2)


def force_coefficient(
    surface: str, *, length: float = 0.0, diameter: float = 0.0, qz: float = 0.0
) -> float:
    """``Cf`` of Table 3.

    A cylinder or a cone with an apex angle under 15° (``smooth``, ``rough``
    with ``d'/d = 0.02`` or ``very rough`` with ``d'/d = 0.08``) depends on
    ``l/d`` (linear between 1, 7 and 25) and on ``d √qz`` (d in ft, qz in psf):
    at or below 2.5 every roughness takes the second row. ``double-curved``
    (or a cone of 15° or more) is 0.5, ``flat`` 1.3 and ``structural`` 1.8.
    """
    if surface == "double-curved":
        return 0.5
    if surface == "flat":
        return 1.3
    if surface == "structural":
        return 1.8
    if surface not in _CF_CYLINDER:
        raise AwwaError(f"surface {surface!r} is not one of {SURFACES}")
    if length <= 0.0 or diameter <= 0.0:
        raise AwwaError("a cylinder needs its length and diameter")
    d_sqrt_q = (diameter / FOOT) * math.sqrt(max(qz, 0.0) / PSF)
    row = _CF_CYLINDER[surface] if d_sqrt_q > 2.5 else _CF_CYLINDER_LOW
    return _interpolate(length / diameter, _CF_LD, row)


# --------------------------------------------------------- allowable stress
CLASS_1_MAX_FY = 34.0 * KSI
MIN_FY = 30.0 * KSI


def material_class(fy: float) -> int:
    """Table 4: 1 for ``30 ksi ≤ Fy ≤ 34 ksi``, 2 above (``fy`` in Pa)."""
    if fy < MIN_FY - 1.0:
        raise AwwaError("Table 4 starts at Fy = 30 ksi (206.8 MPa)")
    return 1 if fy <= CLASS_1_MAX_FY + 1.0 else 2


#: Tension members of Table 5, by class.
TENSION_MEMBERS = ("shell", "structural", "rod", "bolt", "anchor_a36", "anchor_f1554_55")


def allowable_tension(fy: float, member: str = "structural") -> float:
    """The tension stress of Table 5 in Pa.

    ``shell`` plates and tension rings 15 ksi; ``structural`` members and
    ``rod`` (bracing rods with upset or enlarged ends, on the smaller of the
    root and the plain area) 15 ksi in class 1 and 18 in class 2; ``bolt``
    (non-upset threaded parts, on the root area) and ``anchor_a36``
    (A36 or F1554-36) 15 ksi; ``anchor_f1554_55`` 18.75 ksi.
    """
    if member in ("shell", "bolt", "anchor_a36"):
        return 15.0 * KSI
    if member == "anchor_f1554_55":
        return 18.75 * KSI
    if member in ("structural", "rod"):
        return (15.0 if material_class(fy) == 1 else 18.0) * KSI
    raise AwwaError(f"member {member!r} is not one of {TENSION_MEMBERS}")


def allowable_shear(fy: float) -> float:
    """Table 8: shell plates, connections, webs (gross section), 12 or 14.4 ksi."""
    return (12.0 if material_class(fy) == 1 else 14.4) * KSI


def structural_fl(fy: float) -> float:
    """``FL`` of Sec. 3.4.2 for built-up and structural columns: 15 or 18 ksi."""
    return (15.0 if material_class(fy) == 1 else 18.0) * KSI


def bending_allowable(fy: float, ld_bt: float = 0.0) -> float:
    """Table 7, compression on the extreme fibre of a rolled or built-up section.

    ``ld_bt`` is ``L D / (B T)`` (unbraced length times depth over flange
    width times flange thickness): up to 600 (class 1) or 500 (class 2) the
    stress is 15 or 18 ksi, beyond it ``9,000,000 / (LD/BT)`` psi.
    """
    first = material_class(fy) == 1
    limit, base = (600.0, 15.0) if first else (500.0, 18.0)
    if ld_bt <= limit:
        return base * KSI
    return 9.0e6 / ld_bt * PSI


def slenderness_factor(kl_r: float, fl: float) -> float:
    """``Kj`` of Eqs 3-10 to 3-13, with ``Cc' = √(π² E / FL)``."""
    cc = math.sqrt(math.pi**2 * E_STEEL / fl)
    if kl_r <= 25.0:
        return 1.0
    if kl_r <= cc:
        return 1.0 - 0.5 * (kl_r / cc) ** 2
    return 0.5 * (cc / kl_r) ** 2


def axial_allowable(kl_r: float, fl: float) -> float:
    """``Fa = FL Kj`` of Eq 3-7, in Pa."""
    return fl * slenderness_factor(kl_r, fl)


_RT_FY = (30.0, 32.0, 34.0, 36.0, 38.0, 40.0)
_RT_C = (403.0, 377.0, 354.0, 334.0, 316.0, 299.0)

#: The greatest Fy of Method 1 (Sec. 3.4.3.1).
METHOD_1_MAX_FY = 36.0 * KSI


def critical_radius_ratio(fy: float) -> float:
    """``(R/t)c`` of Table 10, linear between the listed Fy (30 to 40 ksi)."""
    fy_ksi = fy / KSI
    if fy_ksi < _RT_FY[0] - 1e-9 or fy_ksi > _RT_FY[-1] + 1e-9:
        raise AwwaError("Table 10 covers Fy from 30 to 40 ksi")
    return _interpolate(fy_ksi, _RT_FY, _RT_C)


def shell_fl(r_over_t: float, fy: float) -> float:
    """``FL`` of a cylinder or cone by Method 1 (Eqs 3-14 to 3-16), in Pa.

    ``Fy`` is taken no higher than 36 ksi; ``R`` is the outside radius.
    """
    fy = min(fy, METHOD_1_MAX_FY)
    if r_over_t <= critical_radius_ratio(fy):
        return min(233.0 * fy / (2.0 * (166.0 + r_over_t)), fy / 2.0)
    co = max(SHELL_CO_NUMERATOR / (195.0 + r_over_t), 0.125)
    return co * E_STEEL / (2.0 * r_over_t)


def seismic_anchor_allowable(fy: float, fu: float) -> float:
    """Sec. 3.3.3.2: mild steel anchors under earthquake, ``min(0.8 Fy, 0.5 Fu)``."""
    return min(0.8 * fy, 0.5 * fu)


# --------------------------------------------------------------- plates
def shell_thickness(
    head: float,
    diameter: float,
    stress: float,
    efficiency: float = 0.85,
    specific_gravity: float = 1.0,
) -> float:
    """Eq 3-37 in metres: ``t = 4.9 hp D G / (s E)`` (t mm, hp and D m, s MPa)."""
    t_mm = 4.9 * head * diameter * specific_gravity / (stress / 1.0e6 * efficiency)
    return t_mm / 1000.0


def minimum_shell_thickness(diameter: float, height: float, ground_supported: bool) -> float:
    """Table 12: the least thickness of a cylindrical shell in contact with water."""
    d_ft = diameter / FOOT
    if d_ft > 200.0:
        return 9.52e-3
    if d_ft > 120.0:
        return 7.94e-3
    if not ground_supported or d_ft > 50.0:
        return 6.35e-3
    if d_ft > 20.0 and height / FOOT > 48.0:
        return 6.35e-3
    return 4.76e-3


# ------------------------------------------------------------- earthquake
_SITE_CLASSES = ("A", "B", "C", "D", "E")
_SS = (0.25, 0.5, 0.75, 1.0, 1.25)
_FA = {
    "A": (0.8, 0.8, 0.8, 0.8, 0.8),
    "B": (1.0, 1.0, 1.0, 1.0, 1.0),
    "C": (1.2, 1.2, 1.1, 1.0, 1.0),
    "D": (1.6, 1.4, 1.2, 1.1, 1.0),
    "E": (2.5, 1.7, 1.2, 0.9, 0.9),
}
_S1 = (0.1, 0.2, 0.3, 0.4, 0.5)
_FV = {
    "A": (0.8, 0.8, 0.8, 0.8, 0.8),
    "B": (1.0, 1.0, 1.0, 1.0, 1.0),
    "C": (1.7, 1.6, 1.5, 1.4, 1.3),
    "D": (2.4, 2.0, 1.8, 1.6, 1.5),
    "E": (3.5, 3.2, 2.8, 2.4, 2.4),
}

#: Ri of Table 24 (tension-only bracing for the cross-braced tank).
RI_CROSS_BRACED = 3.0
RI_PEDESTAL = 3.0
RI_ANCHORED = 3.0
RI_SELF_ANCHORED = 2.5
#: Rc of Table 24 (ground-supported flat-bottom tanks).
RC_GROUND = 1.5


def seismic_design_required(ss: float, s1: float) -> bool:
    """Sec. 3.1.7.1: no earthquake design when ``S1 ≤ 0.04`` and ``Ss ≤ 0.15``."""
    return not (s1 <= 0.04 and ss <= 0.15)


def seismic_importance(risk_category: int) -> float:
    """``IE`` of Table 21; risk category I is not allowed (Sec. 3.1.1)."""
    table = {2: 1.0, 3: 1.25, 4: 1.5}
    if risk_category not in table:
        raise AwwaError("AWWA D100 uses risk category II, III or IV")
    return table[risk_category]


def site_coefficients(site_class: str, ss: float, s1: float) -> tuple[float, float]:
    """``Fa`` and ``Fv`` of Tables 22 and 23, linear in ``Ss`` and ``S1``.

    Class F needs the site-specific procedure (Sec. 13.2.7) and is refused.
    """
    if site_class not in _SITE_CLASSES:
        raise AwwaError(f"site class {site_class!r}: use A to E (F needs a site study)")
    return _interpolate(ss, _SS, _FA[site_class]), _interpolate(s1, _S1, _FV[site_class])


def design_accelerations(site_class: str, ss: float, s1: float) -> tuple[float, float]:
    """``SDS`` and ``SD1`` of Eqs 13-1 to 13-4: ``U Fa Ss`` and ``U Fv S1``."""
    fa, fv = site_coefficients(site_class, ss, s1)
    return DESIGN_SCALE * fa * ss, DESIGN_SCALE * fv * s1


def impulsive_spectrum(period: float, sds: float, sd1: float, tl: float) -> float:
    """``Sai`` of Eqs 13-5 to 13-7 (5 % damped) at ``period`` seconds."""
    ts = sd1 / sds if sds > 0.0 else 0.0
    if period <= ts:
        return sds
    if period <= tl:
        return min(sd1 / period, sds)
    return tl * sd1 / period**2


def impulsive_acceleration(
    period: float, sds: float, sd1: float, s1: float, tl: float, importance: float, ri: float
) -> float:
    """``Ai`` of Eq 13-12 (in g): ``λE Sai IE / Ri``, at least ``0.36 S1 IE / Ri``.

    The period is taken no longer than 4 s (Sec. 13.2.8.1).
    """
    sai = impulsive_spectrum(min(period, MAX_PERIOD), sds, sd1, tl)
    return max(LAMBDA_SEISMIC * sai * importance / ri, 0.36 * s1 * importance / ri)


def vertical_acceleration(sds: float, buckling: bool) -> float:
    """``Av`` of Sec. 13.3.3.6 (in g): 0.48 SDS where buckling limits, else 0.19 SDS.

    It is combined with the horizontal effect times 0.40 (direct sum) or by SRSS.
    """
    return (0.48 if buckling else 0.19) * sds


_XK_N = (4, 5, 6, 7, 8, 9, 10, 12, 14, 16, 18)
_XK = (0.379, 0.429, 0.451, 0.421, 0.436, 0.421, 0.429, 0.425, 0.422, 0.421, 0.420)
XK_INFINITE = 0.416


def guided_cantilever_factor(columns: int) -> float:
    """``XK`` of Eq 13-15 by the number of columns (exact entries only, ∞ past 18).

    ``XGC = XK XC``: the guided-cantilever deflection of a cross-braced tower
    from the free-cantilever one.
    """
    if columns in _XK_N:
        return _XK[_XK_N.index(columns)]
    if columns > _XK_N[-1]:
        return XK_INFINITE
    raise AwwaError(f"Eq 13-15 lists no XK for {columns} columns")


# ------------------------------------------------------------- anchorage
def wind_uplift(moment: float, dead: float, anchors: int, circle: float) -> float:
    """``PW`` of Eq 3-39 in N: ``4 MW / (N Dac) - WDL / N`` (negative: no uplift).

    ``moment`` in N·m, ``dead`` (the corroded dead weight) in N, ``circle``
    the anchor circle diameter in m.
    """
    return 4.0 * moment / (anchors * circle) - dead / anchors


def seismic_uplift(
    moment: float, dead: float, water: float, anchors: int, circle: float, av: float
) -> float:
    """``PS`` of Eq 3-40 in N: ``4 MS / (N Dac) - (1 - 0.4 Av)(WDL + WWL) / N``."""
    return 4.0 * moment / (anchors * circle) - (1.0 - 0.4 * av) * (dead + water) / anchors
