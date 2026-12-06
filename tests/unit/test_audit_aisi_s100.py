"""AISI S100-16 (Direct Strength Method) against calculations made by hand from its clauses.

No published worked example is used here (the DSM Design Guide channel of
``test_aisi_s100.py`` is not repeated). Every expected value is written out
below from the clause it cites, with the gross properties of the sections from
a thin-walled centreline calculation of my own (sharp corners, ``r = 0``: the
AISI linear method with the closed forms of the AISI Cold-Formed Steel Design
Manual, Part I, for a lipped and a plain channel, and the sectorial coordinate
of the zee integrated piece by piece). The elastic local and distortional loads
are inputs of the strength curves, given, not taken from the finite strips.

Every check runs in three unit families: US (kip, in, ksi), SI (N, mm, MPa)
and metric technical (kgf, cm, kgf/cm2), the inputs converted with the factors
the design service uses (``core.units``). A regime boundary is crossed by a
relative 1e-6 on each side, and the limits of B4.1 and I6.2.1 are also put
exactly on the boundary in every family.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import pytest

from opensees_studio.core.design import aisi_s100
from opensees_studio.core.design.aisc360 import Demand, Steel
from opensees_studio.core.design.aisi_s100 import (
    Buckling,
    ColdFormedMember,
    check_member,
    compression,
    dsm_limits,
    flexure_local_only,
    flexure_major,
    flexure_minor,
    flexure_uplift,
    global_column_stress,
    shear_major,
    shear_minor,
    tension,
    uplift_r_factor,
)
from opensees_studio.core.sections.cold_formed import ColdFormedShape, properties
from opensees_studio.core.units import UnitSystem, force_scale, length_scale, stress_scale

REL = 1e-9
DELTA = 1e-6
US = UnitSystem.US_IN_KIP
FAMILIES = (UnitSystem.US_IN_KIP, UnitSystem.SI_MM_N, UnitSystem.MKS_CM_KGF)
FAMILY_IDS = ("kip-in", "N-mm", "kgf-cm")
E_KSI, G_KSI, NU = 29500.0, 11300.0, 0.3
HUGE = 1e9  # a buckling load (kip or kip-in) far above yield: the curve does not reduce


@dataclass(frozen=True)
class Scale:
    """US (kip, in, ksi) to the family's units."""

    length: float
    force: float
    stress: float

    @property
    def moment(self) -> float:
        return self.force * self.length


def _scale(units: UnitSystem) -> Scale:
    return Scale(length_scale(US, units), force_scale(US, units), stress_scale(US, units))


# ───────────────────────────── the sections, by hand ─────────────────────────────
@dataclass(frozen=True)
class Section:
    """Gross properties by the linear method (centreline, sharp corners)."""

    A: float
    Ix: float
    Iy: float
    I2: float
    J: float
    Cw: float
    x0: float
    j: float
    ro: float
    cx: float
    cy_tips: float
    cy_web: float


def _channel(d: float, bf: float, t: float, lip: float) -> Section:
    """Lipped (``lip > 0``) or plain channel, x from the centroid towards the flange tips."""
    lipped = lip > 0.0
    a = d - t  # web, centreline
    b = bf - t if lipped else bf - t / 2.0  # flange, centreline
    c = lip - t / 2.0 if lipped else 0.0  # lip, centreline
    area = t * (a + 2 * b + 2 * c)
    xbar = t * (b**2 + 2 * b * c) / area  # centroid from the web's centreline
    ix = (
        t * a**3 / 12
        + 2 * b * t * (a / 2) ** 2
        + 2 * (t * c**3 / 12 + c * t * (a / 2 - c / 2) ** 2)
    )
    iy = (
        a * t * xbar**2
        + 2 * (t * b**3 / 12 + b * t * (b / 2 - xbar) ** 2)
        + 2 * c * t * (b - xbar) ** 2
    )
    m = b * t / (12 * ix) * (6 * c * a**2 + 3 * b * a**2 - 8 * c**3)  # shear centre from the web
    x0 = -(xbar + m)
    torsion = t**3 * (a + 2 * b + 2 * c) / 3
    warping = (
        t * a**2 * b**2 / 12
        * (2 * a**3 * b + 3 * a**2 * b**2 + 48 * c**4 + 112 * b * c**3 + 8 * a * c**3
           + 48 * a * b * c**2 + 12 * a**2 * c**2 + 12 * a**2 * b * c + 6 * a**3 * c)
        / (6 * a**2 * b + (a + 2 * c) ** 3 - 24 * a * c**2)
    )  # fmt: skip
    # F2.1.2: j = (∫x³ dA + ∫x y² dA) / (2 Iy) - x0, the web at x = -xbar.
    beta_w = -(t * xbar * a**3 / 12 + t * xbar**3 * a)
    beta_f = t / 2 * ((b - xbar) ** 4 - xbar**4) + t * a**2 / 4 * ((b - xbar) ** 2 - xbar**2)
    beta_l = 2 * c * t * (b - xbar) ** 3 + 2 / 3 * t * (b - xbar) * (
        (a / 2) ** 3 - (a / 2 - c) ** 3
    )
    j = (beta_w + beta_f + beta_l) / (2 * iy) - x0
    ro = math.sqrt(x0**2 + (ix + iy) / area)
    return Section(
        area, ix, iy, iy, torsion, warping, x0, j, ro,
        cx=d / 2, cy_tips=bf - t / 2 - xbar, cy_web=xbar + t / 2,
    )  # fmt: skip


def _zee(d: float, bf: float, t: float, lip: float) -> Section:
    """Lipped zee with lips at 90 degrees; the shear centre is the centroid."""
    a, b, c = d - t, bf - t, lip - t / 2.0
    area = t * (a + 2 * b + 2 * c)
    ix = (
        t * a**3 / 12
        + 2 * b * t * (a / 2) ** 2
        + 2 * (t * c**3 / 12 + c * t * (a / 2 - c / 2) ** 2)
    )
    iy = 2 * t * b**3 / 3 + 2 * c * t * b**2
    ixy = 2 * t * (a / 2) * b**2 / 2 + 2 * c * t * b * (a / 2 - c / 2)
    i2 = (ix + iy) / 2 - math.hypot((ix - iy) / 2, ixy)
    # Sectorial coordinate about the centroid along lip, flange, web, flange, lip.
    w = b * c + b * a / 2
    pieces = [(c, 0.0, b * c), (b, b * c, w), (a, w, w), (b, w, b * c), (c, b * c, 0.0)]
    mean = sum(t * length * (wa + wb) / 2 for length, wa, wb in pieces) / area
    warping = sum(
        t * length / 3 * ((wa - mean) ** 2 + (wa - mean) * (wb - mean) + (wb - mean) ** 2)
        for length, wa, wb in pieces
    )
    torsion = t**3 * (a + 2 * b + 2 * c) / 3
    ro = math.sqrt((ix + iy) / area)
    edge = bf - t / 2
    return Section(area, ix, iy, i2, torsion, warping, 0.0, 0.0, ro, d / 2, edge, edge)


# US dimensions (in): d, bf, t, lip.
DIMENSIONS = {
    "CS": (8.0, 2.5, 0.06, 0.8),
    "CU": (6.0, 1.5, 0.097, 0.0),
    "ZS": (8.0, 2.5, 0.06, 0.8),
}


def _shape(profile: str, k: float) -> ColdFormedShape:
    d, bf, t, lip = (v * k for v in DIMENSIONS[profile])
    extra = {"lip": lip, "lip_angle": 90.0} if profile == "ZS" else {"lip": lip}
    return ColdFormedShape(profile=profile, d=d, bf=bf, t=t, r=0.0, **extra)


def _hand(profile: str, k: float) -> Section:
    d, bf, t, lip = (v * k for v in DIMENSIONS[profile])
    return _zee(d, bf, t, lip) if profile == "ZS" else _channel(d, bf, t, lip)


def _buckling(local: float, distortional: float | None) -> Buckling:
    return Buckling(local, 1.0, distortional, None if distortional is None else 1.0)


def _member(
    shape: ColdFormedShape,
    hand: Section,
    modulus: float,
    *,
    axial: tuple[float, float | None],
    major: tuple[float, float | None],
    tips: tuple[float, float | None] = (HUGE, None),
    web: tuple[float, float | None] = (HUGE, None),
) -> ColdFormedMember:
    """The design shape with given buckling loads (no finite strips) and the hand fibres."""
    return ColdFormedMember(
        name="audit",
        shape=shape,
        props=properties(shape),
        E=modulus,
        nu=NU,
        axial=_buckling(*axial),
        bending_x=_buckling(*major),
        bending_y_tips=_buckling(*tips),
        bending_y_web=_buckling(*web),
        cx=hand.cx,
        cy_tips=hand.cy_tips,
        cy_web=hand.cy_web,
    )


def _steel(s: Scale, fy: float, fu: float | None = None) -> Steel:
    return Steel(
        Fy=fy * s.stress,
        E=E_KSI * s.stress,
        G=G_KSI * s.stress,
        Fu=None if fu is None else fu * s.stress,
    )


def _steps(strength: object) -> dict[str, float]:
    return {step.label: step.value for step in strength.steps}  # type: ignore[attr-defined]


# ───────────────────────────── the clauses, by hand ─────────────────────────────
def _euler(e: float, length: float, r: float) -> float:
    return math.pi**2 * e / (length / r) ** 2  # E2.1-1, E2.2-2/-3


def _sigma_t(e: float, g: float, sec: Section, length: float) -> float:
    return (g * sec.J + math.pi**2 * e * sec.Cw / length**2) / (sec.A * sec.ro**2)  # E2.2-4


def _flexural_torsional(sigma_ex: float, sigma_t: float, sec: Section) -> float:
    beta = 1 - (sec.x0 / sec.ro) ** 2  # E2.2-5
    total = sigma_ex + sigma_t
    return (total - math.sqrt(total**2 - 4 * beta * sigma_ex * sigma_t)) / (2 * beta)  # E2.2-1


def _channel_fcre(sec: Section, e: float, g: float, lx: float, ly: float, lt: float) -> float:
    """E2.1 about y or E2.2 flexural-torsional, the lower."""
    sigma_ex = _euler(e, lx, math.sqrt(sec.Ix / sec.A))
    return min(
        _euler(e, ly, math.sqrt(sec.Iy / sec.A)),
        _flexural_torsional(sigma_ex, _sigma_t(e, g, sec, lt), sec),
    )


def _fn_column(fy: float, fcre: float) -> float:
    lam = math.sqrt(fy / fcre)  # E2-4
    return 0.658 ** (lam**2) * fy if lam <= 1.5 else 0.877 / lam**2 * fy  # E2-2, E2-3


def _local(pne: float, pcrl: float) -> float:
    lam = math.sqrt(pne / pcrl)  # E3.2.1-3 / F3.2.1-3
    if lam <= 0.776:
        return pne  # E3.2.1-1
    q = (pcrl / pne) ** 0.4
    return (1 - 0.15 * q) * q * pne  # E3.2.1-2


def _distortional_column(py: float, pcrd: float) -> float:
    lam = math.sqrt(py / pcrd)  # E4.1-3
    if lam <= 0.561:
        return py  # E4.1-1
    q = (pcrd / py) ** 0.6
    return (1 - 0.25 * q) * q * py  # E4.1-2


def _fn_beam(fy: float, fcre: float) -> float:
    if fcre >= 2.78 * fy:
        return fy  # F2.1-2
    if fcre > 0.56 * fy:
        return 10 / 9 * fy * (1 - 10 * fy / (36 * fcre))  # F2.1-3
    return fcre  # F2.1-4


def _distortional_beam(my: float, mcrd: float) -> float:
    lam = math.sqrt(my / mcrd)  # F4.1-4
    if lam <= 0.673:
        return my  # F4.1-1
    q = (mcrd / my) ** 0.5
    return (1 - 0.22 * q) * q * my  # F4.1-2


def _shear(h: float, t: float, fy: float, e: float) -> tuple[float, float, float, float]:
    aw = h * t
    vy = 0.6 * aw * fy  # G2.1-4
    vcr = math.pi**2 * e * 5.34 * aw / (12 * (1 - NU**2) * (h / t) ** 2)  # G2.3-1, kv = 5.34
    lam = math.sqrt(vy / vcr)  # G2.1-5
    if lam <= 0.815:
        vn = vy  # G2.1-1
    elif lam <= 1.227:
        vn = 0.815 * math.sqrt(vcr * vy)  # G2.1-2
    else:
        vn = vcr  # G2.1-3
    return vy, vcr, lam, vn


def _ltb_major(sec: Section, e: float, g: float, length: float, cb: float, zee: bool) -> float:
    sf = sec.Ix / sec.cx
    sigma_ey = _euler(e, length, math.sqrt(sec.Iy / sec.A))
    fcre = cb * sec.ro * sec.A * math.sqrt(sigma_ey * _sigma_t(e, g, sec, length)) / sf  # F2.1.1-1
    return fcre / 2 if zee else fcre  # F2.1.3: half for a point-symmetric zee


def _ltb_minor(sec: Section, e: float, g: float, length: float, cs: float) -> float:
    """F2.1.2-1, CTF = 1, Cs = +1 with the shear-centre (web) side in compression."""
    sf = sec.Iy / (sec.cy_web if cs > 0 else sec.cy_tips)
    sigma_ex = _euler(e, length, math.sqrt(sec.Ix / sec.A))
    sigma_t = _sigma_t(e, g, sec, length)
    root = math.sqrt(sec.j**2 + sec.ro**2 * sigma_t / sigma_ex)
    return cs * sec.A * sigma_ex * (sec.j + cs * root) / sf


# ───────────────────────────── gross properties ─────────────────────────────
@pytest.mark.parametrize("units", FAMILIES, ids=FAMILY_IDS)
@pytest.mark.parametrize("profile", ["CS", "CU", "ZS"])
def test_the_gross_properties_are_the_thin_walled_ones(profile: str, units: UnitSystem) -> None:
    k = _scale(units).length
    shape, hand = _shape(profile, k), _hand(profile, k)
    p = properties(shape)
    for name in ("A", "Ix", "Iy", "I2", "J", "Cw", "ro"):
        assert getattr(p, name) == pytest.approx(getattr(hand, name), rel=REL), name
    if profile == "ZS":
        assert abs(p.x0) < 1e-9 * k
    else:
        assert p.x0 == pytest.approx(hand.x0, rel=REL)
        assert p.jy == pytest.approx(hand.j, rel=REL)
    # The extreme fibres: a sharp corner reaches d/2 and the web's outer face.
    fibres = aisi_s100._extreme_fibres(shape, p)
    assert fibres == pytest.approx((hand.cx, hand.cy_tips, hand.cy_web), rel=REL)


# ───────────────────────────── E2 to E4 ─────────────────────────────
# (profile, Lx, Ly, Lt in inches, Pcrl, Pcrd in kips, expected mode)
COLUMNS = [
    ("CS", 150.0, 150.0, 150.0, 10.0, 18.0, "flexural about y"),
    ("CS", 120.0, 24.0, 120.0, 10.0, 18.0, "flexural-torsional"),
    ("CU", 100.0, 100.0, 100.0, 27.0, None, "flexural about y"),
    ("CU", 100.0, 30.0, 100.0, 27.0, None, "flexural-torsional"),
    ("ZS", 60.0, 60.0, 60.0, 10.0, 18.0, "flexural, minor principal axis"),
    ("ZS", 30.0, 30.0, 150.0, 10.0, 18.0, "torsional"),
]


@pytest.mark.parametrize("units", FAMILIES, ids=FAMILY_IDS)
@pytest.mark.parametrize("case", COLUMNS, ids=[f"{c[0]}-{c[6]}" for c in COLUMNS])
def test_compression_by_hand(case: tuple, units: UnitSystem) -> None:  # type: ignore[type-arg]
    profile, lx, ly, lt, pcrl, pcrd, mode = case
    s = _scale(units)
    shape, hand = _shape(profile, s.length), _hand(profile, s.length)
    lx, ly, lt = lx * s.length, ly * s.length, lt * s.length
    pcrl *= s.force
    pcrd = None if pcrd is None else pcrd * s.force
    steel = _steel(s, 55.0)
    e, g, fy = steel.E, steel.G, steel.Fy
    member = _member(shape, hand, e, axial=(pcrl, pcrd), major=(HUGE, None))
    # E2: the elastic global buckling stress of each mode.
    sigma_t = _sigma_t(e, g, hand, lt)
    if profile == "ZS":
        r2 = math.sqrt(hand.I2 / hand.A)
        modes = {"flexural, minor principal axis": _euler(e, max(lx, ly), r2), "torsional": sigma_t}
    else:
        sigma_ex = _euler(e, lx, math.sqrt(hand.Ix / hand.A))
        modes = {
            "flexural about y": _euler(e, ly, math.sqrt(hand.Iy / hand.A)),
            "flexural-torsional": _flexural_torsional(sigma_ex, sigma_t, hand),
        }
    assert min(modes, key=modes.__getitem__) == mode
    fcre = modes[mode]
    py = hand.A * fy
    pne = hand.A * _fn_column(fy, fcre)  # E2-1
    pnl = _local(pne, pcrl)
    nominal = min(pne, pnl)
    strength = compression(member, steel, "LRFD", length_x=lx, length_y=ly, length_t=lt)
    steps = _steps(strength)
    assert steps["Yield load"] == pytest.approx(py, rel=REL)
    assert steps[f"E2 global buckling stress ({mode})"] == pytest.approx(fcre, rel=REL)
    assert steps["E2 global buckling"] == pytest.approx(pne, rel=REL)
    assert steps["E3.2.1 local slenderness"] == pytest.approx(math.sqrt(pne / pcrl), rel=REL)
    assert steps["E3.2.1 local-global buckling"] == pytest.approx(pnl, rel=REL)
    if pcrd is not None:
        pnd = _distortional_column(py, pcrd)
        assert steps["E4.1 distortional slenderness"] == pytest.approx(
            math.sqrt(py / pcrd), rel=REL
        )
        assert steps["E4.1 distortional buckling"] == pytest.approx(pnd, rel=REL)
        nominal = min(nominal, pnd)
    else:
        assert "E4.1 distortional buckling" not in steps
    assert strength.nominal == pytest.approx(nominal, rel=REL)
    assert strength.available == pytest.approx(0.85 * nominal, rel=REL)  # E1, LRFD
    asd = compression(member, steel, "ASD", length_x=lx, length_y=ly, length_t=lt)
    assert asd.available == pytest.approx(nominal / 1.80, rel=REL)  # E1, ASD
    stress, label = global_column_stress(member, steel, length_x=lx, length_y=ly, length_t=lt)
    assert (stress, label) == (pytest.approx(fcre, rel=REL), mode)


def test_each_limit_state_of_compression_governs_somewhere() -> None:
    """Global (yielding and buckling), local-global and distortional, each by hand."""
    s = _scale(US)
    shape, hand = _shape("CS", 1.0), _hand("CS", 1.0)
    steel = _steel(s, 55.0)
    py = hand.A * 55.0
    cases = [
        ((HUGE, HUGE), 0.0, "AISI S100-16 E2 yielding", py),
        ((HUGE, HUGE), 100.0, "AISI S100-16 E2 global buckling", None),
        ((0.3 * py, HUGE), 0.0, "AISI S100-16 E3.2.1 local buckling", _local(py, 0.3 * py)),
        (
            (HUGE, 0.3 * py),
            0.0,
            "AISI S100-16 E4.1 distortional buckling",
            _distortional_column(py, 0.3 * py),
        ),
    ]
    for loads, length, equation, expected in cases:
        member = _member(shape, hand, steel.E, axial=loads, major=(HUGE, None))
        strength = compression(member, steel, "LRFD", length_x=length, length_y=length)
        assert strength.equation == equation
        if expected is None:
            fcre = _channel_fcre(hand, steel.E, steel.G, length, length, length)
            expected = hand.A * _fn_column(55.0, fcre)
        assert strength.nominal == pytest.approx(expected, rel=REL)


# ───────────────────────────── regime boundaries ─────────────────────────────
SIDES = [(-1.0, "below"), (1.0, "above")]


@pytest.mark.parametrize("units", FAMILIES, ids=FAMILY_IDS)
@pytest.mark.parametrize(("side", "name"), SIDES, ids=[n for _, n in SIDES])
def test_e2_either_side_of_lambda_c_1_5(side: float, name: str, units: UnitSystem) -> None:
    s = _scale(units)
    shape, hand = _shape("CS", s.length), _hand("CS", s.length)
    length = 60.0 * s.length
    fcre = _channel_fcre(hand, E_KSI * s.stress, G_KSI * s.stress, length, length, length)
    fy = fcre * (1.5 * (1 + side * DELTA)) ** 2  # λc = 1.5 (1 ± δ)
    steel = Steel(Fy=fy, E=E_KSI * s.stress, G=G_KSI * s.stress)
    member = _member(shape, hand, steel.E, axial=(HUGE * s.force, None), major=(HUGE, None))
    strength = compression(member, steel, "LRFD", length_x=length, length_y=length, length_t=length)
    lam2 = fy / fcre
    expected = (0.658**lam2 if side < 0 else 0.877 / lam2) * fy * hand.A
    assert _steps(strength)["E2 global buckling"] == pytest.approx(expected, rel=REL)


@pytest.mark.parametrize("units", FAMILIES, ids=FAMILY_IDS)
@pytest.mark.parametrize(("side", "name"), SIDES, ids=[n for _, n in SIDES])
@pytest.mark.parametrize("which", ["E3.2.1", "E4.1"])
def test_axial_dsm_curves_either_side_of_their_limit(
    which: str, side: float, name: str, units: UnitSystem
) -> None:
    """λl = 0.776 (E3.2.1) and λd = 0.561 (E4.1), a fully braced column (Pne = Py)."""
    s = _scale(units)
    shape, hand = _shape("CS", s.length), _hand("CS", s.length)
    steel = _steel(s, 50.0)
    py = hand.A * steel.Fy
    limit = 0.776 if which == "E3.2.1" else 0.561
    critical = py / (limit * (1 + side * DELTA)) ** 2
    loads = (critical, HUGE * s.force) if which == "E3.2.1" else (HUGE * s.force, critical)
    member = _member(shape, hand, steel.E, axial=loads, major=(HUGE, None))
    strength = compression(member, steel, "LRFD", length_x=0.0, length_y=0.0)
    steps = _steps(strength)
    if which == "E3.2.1":
        q = (critical / py) ** 0.4
        expected = py if side < 0 else (1 - 0.15 * q) * q * py
        assert steps["E3.2.1 local slenderness"] == pytest.approx(
            limit * (1 + side * DELTA), rel=REL
        )
        assert steps["E3.2.1 local-global buckling"] == pytest.approx(expected, rel=REL)
    else:
        q = (critical / py) ** 0.6
        expected = py if side < 0 else (1 - 0.25 * q) * q * py
        assert steps["E4.1 distortional slenderness"] == pytest.approx(
            limit * (1 + side * DELTA), rel=REL
        )
        assert steps["E4.1 distortional buckling"] == pytest.approx(expected, rel=REL)
    assert strength.nominal == pytest.approx(min(py, expected), rel=REL)


@pytest.mark.parametrize("units", FAMILIES, ids=FAMILY_IDS)
@pytest.mark.parametrize(("side", "name"), SIDES, ids=[n for _, n in SIDES])
@pytest.mark.parametrize("limit", [2.78, 0.56])
def test_f2_either_side_of_its_fcre_limits(
    limit: float, side: float, name: str, units: UnitSystem
) -> None:
    """Fcre = 2.78 Fy and 0.56 Fy (F2.1), the channel bent about x over Lb with Cb = 1.14."""
    s = _scale(units)
    shape, hand = _shape("CS", s.length), _hand("CS", s.length)
    length, cb = 50.0 * s.length, 1.14
    fcre = _ltb_major(hand, E_KSI * s.stress, G_KSI * s.stress, length, cb, zee=False)
    fy = fcre / (limit * (1 + side * DELTA))  # Fcre = limit (1 ± δ) Fy
    steel = Steel(Fy=fy, E=E_KSI * s.stress, G=G_KSI * s.stress)
    member = _member(shape, hand, steel.E, axial=(HUGE, None), major=(HUGE * s.moment, None))
    strength = flexure_major(member, steel, "LRFD", unbraced=length, cb=cb)
    if limit == 2.78:
        fn = 10 / 9 * fy * (1 - 10 * fy / (36 * fcre)) if side < 0 else fy
    else:
        fn = fcre if side < 0 else 10 / 9 * fy * (1 - 10 * fy / (36 * fcre))
    sf = hand.Ix / hand.cx
    steps = _steps(strength)
    assert steps["F2.1 lateral-torsional buckling stress"] == pytest.approx(fcre, rel=REL)
    assert steps["F2.1 lateral-torsional buckling"] == pytest.approx(min(fn * sf, fy * sf), rel=REL)
    assert strength.nominal == pytest.approx(min(fn, fy) * sf, rel=REL)


@pytest.mark.parametrize("units", FAMILIES, ids=FAMILY_IDS)
@pytest.mark.parametrize(("side", "name"), SIDES, ids=[n for _, n in SIDES])
@pytest.mark.parametrize("which", ["F3.2.1", "F4.1"])
def test_flexural_dsm_curves_either_side_of_their_limit(
    which: str, side: float, name: str, units: UnitSystem
) -> None:
    """λl = 0.776 (F3.2.1) and λd = 0.673 (F4.1), a fully braced beam (Mne = My)."""
    s = _scale(units)
    shape, hand = _shape("ZS", s.length), _hand("ZS", s.length)
    steel = _steel(s, 50.0)
    my = steel.Fy * hand.Ix / hand.cx
    limit = 0.776 if which == "F3.2.1" else 0.673
    critical = my / (limit * (1 + side * DELTA)) ** 2
    loads = (critical, HUGE * s.moment) if which == "F3.2.1" else (HUGE * s.moment, critical)
    member = _member(shape, hand, steel.E, axial=(HUGE, None), major=loads)
    strength = flexure_major(member, steel, "LRFD", unbraced=0.0)
    steps = _steps(strength)
    assert steps["Yield moment"] == pytest.approx(my, rel=REL)
    if which == "F3.2.1":
        q = (critical / my) ** 0.4
        expected = my if side < 0 else (1 - 0.15 * q) * q * my  # F3.2.1-1, -2
        assert steps["F3.2.1 local slenderness"] == pytest.approx(
            limit * (1 + side * DELTA), rel=REL
        )
        assert steps["F3.2.1 local-global buckling"] == pytest.approx(expected, rel=REL)
    else:
        q = (critical / my) ** 0.5
        expected = my if side < 0 else (1 - 0.22 * q) * q * my
        assert steps["F4.1 distortional slenderness"] == pytest.approx(
            limit * (1 + side * DELTA), rel=REL
        )
        assert steps["F4.1 distortional buckling"] == pytest.approx(expected, rel=REL)
    nominal = min(my, expected)  # Mn = min(Mne, Mnl, Mnd), Mne = My
    assert strength.nominal == pytest.approx(nominal, rel=REL)
    assert strength.available == pytest.approx(0.90 * nominal, rel=REL)  # F1


@pytest.mark.parametrize("units", FAMILIES, ids=FAMILY_IDS)
@pytest.mark.parametrize(("side", "name"), SIDES, ids=[n for _, n in SIDES])
@pytest.mark.parametrize("limit", [0.815, 1.227])
def test_g2_either_side_of_its_slenderness_limits(
    limit: float, side: float, name: str, units: UnitSystem
) -> None:
    s = _scale(units)
    shape, hand = _shape("CS", s.length), _hand("CS", s.length)
    t = shape.t
    h = shape.d - 2 * t  # flat web, r = 0
    e = E_KSI * s.stress
    fcr = math.pi**2 * e * 5.34 / (12 * (1 - NU**2) * (h / t) ** 2)
    fy = (limit * (1 + side * DELTA)) ** 2 * fcr / 0.6  # λv = limit (1 ± δ)
    steel = Steel(Fy=fy, E=e, G=G_KSI * s.stress)
    member = _member(shape, hand, e, axial=(HUGE, None), major=(HUGE, None))
    strength = shear_major(member, steel, "LRFD")
    vy, vcr = 0.6 * h * t * fy, h * t * fcr
    if limit == 0.815:
        vn = vy if side < 0 else 0.815 * math.sqrt(vcr * vy)
    else:
        vn = 0.815 * math.sqrt(vcr * vy) if side < 0 else vcr
    steps = _steps(strength)
    assert steps["Shear yield"] == pytest.approx(vy, rel=REL)
    assert steps["G2.3 shear buckling"] == pytest.approx(vcr, rel=REL)
    assert steps["G2.1 slenderness"] == pytest.approx(limit * (1 + side * DELTA), rel=REL)
    assert strength.nominal == pytest.approx(vn, rel=REL)
    assert strength.available == pytest.approx(0.95 * vn, rel=REL)  # G1, LRFD
    asd = shear_major(member, steel, "ASD")
    assert asd.available == pytest.approx(vn / 1.60, rel=REL)  # G1, ASD


@pytest.mark.parametrize("units", FAMILIES, ids=FAMILY_IDS)
def test_shear_in_each_regime_and_across_the_flanges(units: UnitSystem) -> None:
    s = _scale(units)
    shape, hand = _shape("CS", s.length), _hand("CS", s.length)
    member = _member(shape, hand, E_KSI * s.stress, axial=(HUGE, None), major=(HUGE, None))
    t = shape.t
    # h/t = 131.3, Fcr = 8.21 ksi: lambda_v = 0.815 at Fy = 9.1 ksi, 1.227 at 20.6 ksi.
    for fy_ksi, regime in ((5.0, "yield"), (15.0, "inelastic"), (50.0, "elastic")):
        steel = _steel(s, fy_ksi)
        vy, vcr, _lam, vn = _shear(shape.d - 2 * t, t, steel.Fy, steel.E)
        expected = {"yield": vy, "inelastic": 0.815 * math.sqrt(vcr * vy), "elastic": vcr}[regime]
        assert vn == pytest.approx(expected, rel=REL)
        assert shear_major(member, steel, "LRFD").nominal == pytest.approx(vn, rel=REL)
    # Minor shear: both flange flats as webs (flat = bf - 2 t with lips, r = 0).
    steel = _steel(s, 50.0)
    flat = shape.bf - 2 * t
    vy, vcr, _lam, vn = _shear(flat, t, steel.Fy, steel.E)
    assert shear_minor(member, steel, "LRFD").nominal == pytest.approx(2 * vn, rel=REL)


# ───────────────────────────── F2 global buckling ─────────────────────────────
@pytest.mark.parametrize("units", FAMILIES, ids=FAMILY_IDS)
@pytest.mark.parametrize("profile", ["CS", "CU", "ZS"])
def test_lateral_torsional_buckling_about_x(profile: str, units: UnitSystem) -> None:
    """F2.1.1 (channel) and F2.1.3 (zee, half), Cb = 1.25, then F3.2.1 and F4.1."""
    s = _scale(units)
    shape, hand = _shape(profile, s.length), _hand(profile, s.length)
    steel = _steel(s, 50.0)
    length, cb = 72.0 * s.length, 1.25
    sf = hand.Ix / hand.cx
    my = steel.Fy * sf
    mcrl, mcrd = 0.9 * my, (None if profile == "CU" else 0.8 * my)
    member = _member(shape, hand, steel.E, axial=(HUGE, None), major=(mcrl, mcrd))
    fcre = _ltb_major(hand, steel.E, steel.G, length, cb, zee=profile == "ZS")
    mne = min(_fn_beam(steel.Fy, fcre) * sf, my)  # F2.1-1
    nominal = min(mne, _local(mne, mcrl))
    if mcrd is not None:
        nominal = min(nominal, _distortional_beam(my, mcrd))
    strength = flexure_major(member, steel, "LRFD", unbraced=length, cb=cb)
    steps = _steps(strength)
    assert steps["Yield moment"] == pytest.approx(my, rel=REL)
    assert steps["F2.1 lateral-torsional buckling stress"] == pytest.approx(fcre, rel=REL)
    assert steps["F2.1 lateral-torsional buckling"] == pytest.approx(mne, rel=REL)
    assert steps["F3.2.1 local slenderness"] == pytest.approx(math.sqrt(mne / mcrl), rel=REL)
    assert strength.nominal == pytest.approx(nominal, rel=REL)
    assert flexure_major(member, steel, "ASD", unbraced=length, cb=cb).available == pytest.approx(
        nominal / 1.67, rel=REL
    )


@pytest.mark.parametrize("units", FAMILIES, ids=FAMILY_IDS)
@pytest.mark.parametrize("profile", ["CS", "CU"])
def test_lateral_torsional_buckling_about_y_takes_the_weaker_sense(
    profile: str, units: UnitSystem
) -> None:
    """F2.1.2 with Cs = -1 (tips in compression) and +1 (web in compression)."""
    s = _scale(units)
    shape, hand = _shape(profile, s.length), _hand(profile, s.length)
    steel = _steel(s, 50.0)
    length = 60.0 * s.length
    my = steel.Fy * hand.Iy / max(hand.cy_tips, hand.cy_web)  # first yield at the tips
    mcrl = 1.2 * my
    member = _member(
        shape,
        hand,
        steel.E,
        axial=(HUGE, None),
        major=(HUGE, None),
        tips=(mcrl, None),
        web=(mcrl, None),
    )
    nominals = {}
    for cs, fibre in ((-1.0, hand.cy_tips), (1.0, hand.cy_web)):
        fcre = _ltb_minor(hand, steel.E, steel.G, length, cs)
        mne = min(_fn_beam(steel.Fy, fcre) * hand.Iy / fibre, my)
        nominals[cs] = (min(mne, _local(mne, mcrl)), fcre)
    governing = min(nominals, key=lambda c: nominals[c][0])
    strength = flexure_minor(member, steel, "LRFD", unbraced=length)
    assert strength.nominal == pytest.approx(nominals[governing][0], rel=REL)
    assert _steps(strength)["F2.1.2 lateral-torsional buckling stress"] == pytest.approx(
        nominals[governing][1], rel=REL
    )


# ───────────────────────────── D, H1, H2 ─────────────────────────────
@pytest.mark.parametrize("units", FAMILIES, ids=FAMILY_IDS)
def test_tension_yielding_and_rupture(units: UnitSystem) -> None:
    s = _scale(units)
    shape, hand = _shape("CS", s.length), _hand("CS", s.length)
    steel = _steel(s, 50.0, fu=65.0)
    member = _member(shape, hand, steel.E, axial=(HUGE, None), major=(HUGE, None))
    plain = tension(member, steel, "LRFD")
    assert plain.nominal == pytest.approx(hand.A * steel.Fy, rel=REL)  # D2-1
    assert plain.available == pytest.approx(0.90 * hand.A * steel.Fy, rel=REL)
    net = 0.7 * hand.A
    ruptured = tension(member, steel, "ASD", net_area=net)
    assert ruptured.equation == "AISI S100-16 D3 rupture"
    assert ruptured.nominal == pytest.approx(net * steel.Fu, rel=REL)  # D3-1
    assert ruptured.available == pytest.approx(net * steel.Fu / 2.00, rel=REL)


@pytest.mark.parametrize("units", FAMILIES, ids=FAMILY_IDS)
def test_the_interactions_by_hand(units: UnitSystem) -> None:
    """H1.2 in compression, H1.1 in tension and H2, the channel with given buckling loads."""
    s = _scale(units)
    shape, hand = _shape("CS", s.length), _hand("CS", s.length)
    steel = _steel(s, 50.0)
    e, g, fy = steel.E, steel.G, steel.Fy
    lx, ly = 120.0 * s.length, 60.0 * s.length
    sx = hand.Ix / hand.cx
    sy = hand.Iy / max(hand.cy_tips, hand.cy_web)
    py, mxy, myy = hand.A * fy, sx * fy, sy * fy
    pcrl, pcrd, mcrl, mcrd = 0.4 * py, 0.6 * py, 0.9 * mxy, 0.85 * mxy
    member = _member(
        shape,
        hand,
        e,
        axial=(pcrl, pcrd),
        major=(mcrl, mcrd),
        tips=(2 * myy, None),
        web=(2 * myy, None),
    )
    # Pa: E2 to E4 with Lt = Ly.
    fcre = _channel_fcre(hand, e, g, lx, ly, ly)
    pne = hand.A * _fn_column(fy, fcre)
    pa = 0.85 * min(pne, _local(pne, pcrl), _distortional_column(py, pcrd))
    # Max: F2.1.1 over Lb = Ly with Cb = 1.
    mne = min(_fn_beam(fy, _ltb_major(hand, e, g, ly, 1.0, zee=False)) * sx, mxy)
    max_ = 0.90 * min(mne, _local(mne, mcrl), _distortional_beam(mxy, mcrd))
    # May: the weaker sense of F2.1.2.
    may = 0.90 * min(
        min(_fn_beam(fy, _ltb_minor(hand, e, g, ly, cs)) * hand.Iy / fibre, myy)
        for cs, fibre in ((-1.0, hand.cy_tips), (1.0, hand.cy_web))
    )
    va = 0.95 * _shear(shape.d - 2 * shape.t, shape.t, fy, e)[3]
    mao = 0.90 * _local(mxy, mcrl)  # H2: F3.2 with Mne = My
    p, mx, my, v = 4.0 * s.force, 30.0 * s.moment, 3.0 * s.moment, 1.5 * s.force
    # As the design service calls it: one ksi and one inch in the project's units.
    lengths = {"length_x": lx, "length_y": ly, "length_ltb": ly, "ksi": s.stress, "inch": s.length}
    check = check_member(member, steel, "LRFD", Demand(-p, mx, my, v, 0.0), **lengths)
    assert check.ratios["Compression"] == pytest.approx(p / pa, rel=REL)
    assert check.ratios["Major flexure"] == pytest.approx(mx / max_, rel=REL)
    assert check.ratios["Minor flexure"] == pytest.approx(my / may, rel=REL)
    h12 = p / pa + mx / max_ + my / may  # H1.2-1
    assert check.ratios["P-M interaction"] == pytest.approx(h12, rel=REL)
    h2 = math.sqrt((mx / mao) ** 2 + (v / va) ** 2)  # H2-1
    assert check.ratios["Flexure and shear"] == pytest.approx(h2, rel=REL)
    rows = {c.name: _steps(c) for c in check.checks}
    assert rows["P-M interaction"]["Axial ratio"] == pytest.approx(p / pa, rel=REL)
    assert rows["Flexure and shear"]["Globally braced flexural strength"] == pytest.approx(
        mao, rel=REL
    )
    assert flexure_local_only(member, steel, "LRFD") == pytest.approx(mao, rel=REL)
    # H1.1: tension with bending, on the tension flange and on the compression flange.
    t_req = 6.0 * s.force
    check = check_member(member, steel, "LRFD", Demand(t_req, mx, my, v, 0.0), **lengths)
    ta = 0.90 * py
    on_tension = mx / (0.90 * mxy) + my / (0.90 * myy) + t_req / ta  # H1.1-1
    on_compression = mx / max_ + my / may - t_req / ta  # H1.1-2
    assert check.ratios["P-M interaction"] == pytest.approx(
        max(on_tension, on_compression), rel=REL
    )
    rows = {c.name: _steps(c) for c in check.checks}
    assert rows["P-M interaction"]["Tension flange"] == pytest.approx(on_tension, rel=REL)
    assert rows["P-M interaction"]["Compression flange"] == pytest.approx(on_compression, rel=REL)


# ───────────────────────────── I6.2.1 and B4.1 on their boundaries ─────────────────────────────
MORE_FAMILIES = (*FAMILIES, UnitSystem.SI_M_KN, UnitSystem.MKS_M_TONF, UnitSystem.US_FT_KIP)
MORE_IDS = (*FAMILY_IDS, "kN-m", "tonf-m", "kip-ft")


def _purlin(depth: float, k: float) -> ColdFormedMember:
    """A lipped channel within I6.2.1 (a) to (f) whatever its depth (6.5 to 12 in)."""
    t, r = depth / 110.0, 0.1
    bf = max(2.2, depth / 3.4)
    shape = ColdFormedShape(
        profile="CS", d=depth * k, bf=bf * k, t=t * k, r=r * k, lip=0.25 * bf * k
    )
    return ColdFormedMember(
        "audit",
        shape,
        properties(shape),
        E_KSI,
        NU,
        _buckling(HUGE, None),
        _buckling(HUGE, None),
        _buckling(HUGE, None),
        _buckling(HUGE, None),
        depth * k / 2,
        1.0,
        1.0,
    )


@pytest.mark.parametrize("units", MORE_FAMILIES, ids=MORE_IDS)
def test_the_r_factor_on_each_depth_limit(units: UnitSystem) -> None:
    """Table I6.2.1-1, simple span: d <= 6.5 in 0.70, <= 8.5 in 0.65, <= 12 in C 0.40."""
    k = _scale(units).length
    for depth, on, beyond in ((6.5, 0.70, 0.65), (8.5, 0.65, 0.40), (12.0, 0.40, None)):
        assert uplift_r_factor(_purlin(depth, k), inch=k)[0] == on, depth
        assert uplift_r_factor(_purlin(depth * (1 + DELTA), k), inch=k)[0] == beyond, depth
    assert uplift_r_factor(_purlin(10.0, k), inch=k, continuous=True)[0] == 0.60


@pytest.mark.parametrize("units", FAMILIES, ids=FAMILY_IDS)
def test_r_times_the_locally_buckled_moment(units: UnitSystem) -> None:
    """I6.2.1: Mn = R Mnlo, Mnlo from F3.2.1 with Mne = My."""
    s = _scale(units)
    shape, hand = _shape("CS", s.length), _hand("CS", s.length)
    steel = _steel(s, 50.0)
    my = steel.Fy * hand.Ix / hand.cx
    member = _member(shape, hand, steel.E, axial=(HUGE, None), major=(0.7 * my, 0.5 * my))
    strength = flexure_uplift(member, steel, "LRFD", r=0.65)
    mno = _local(my, 0.7 * my)
    assert _steps(strength)["Globally braced strength"] == pytest.approx(mno, rel=REL)
    assert strength.nominal == pytest.approx(0.65 * mno, rel=REL)
    assert strength.available == pytest.approx(0.90 * 0.65 * mno, rel=REL)


@pytest.mark.parametrize("units", MORE_FAMILIES, ids=MORE_IDS)
def test_the_limits_of_b4_1_on_their_boundary(units: UnitSystem) -> None:
    """Table B4.1-1 (DSM): Fy = 95 ksi and web h/t = 300 are within; a hair over is not."""
    s = _scale(units)
    ksi = s.stress
    shape, hand = _shape("CS", s.length), _hand("CS", s.length)
    member = _member(shape, hand, E_KSI * ksi, axial=(HUGE, None), major=(HUGE, None))
    assert dsm_limits(member, _steel(s, 95.0), ksi=ksi) == ()
    assert dsm_limits(member, _steel(s, 95.0 * (1 + DELTA)), ksi=ksi) == ("Fy = 95 ksi > 95 ksi",)
    for ratio, outside in ((300.0, False), (300.0 * (1 + DELTA), True)):
        t, r = 0.03, 0.06
        deep = ColdFormedShape(
            profile="CS",
            d=(ratio * t + 2 * (r + t)) * s.length,
            bf=2.5 * s.length,
            t=t * s.length,
            r=r * s.length,
            lip=0.8 * s.length,
        )
        thin = _member(deep, hand, E_KSI * ksi, axial=(HUGE, None), major=(HUGE, None))
        assert bool(dsm_limits(thin, _steel(s, 50.0), ksi=ksi)) is outside, ratio
