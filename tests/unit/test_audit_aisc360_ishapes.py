"""AISC 360-16 doubly symmetric I-shapes against independent calculations.

Every expected value below is a hand calculation written out from the clauses
of ANSI/AISC 360-16 (*Specification for Structural Steel Buildings*), in kip,
inch and ksi, from the AISC v16 shape table (data only) or from the plates of
a welded shape. ``h`` is taken as ``d - 2 tf`` in the hand calculations too,
the documented simplification of the module (the table carries no ``k``);
it is slightly conservative against the tabulated ``h/tw``.

One published value is used: AISC *Design Examples* v16.0, Example F.3A
(W21X48 with a noncompact flange, continuously braced, Fy = 50 ksi):
``phi_b Mn = 398 kip-ft`` (LRFD) and ``Mn / Omega_b = 265 kip-ft`` (ASD), compared to
the three figures the example gives.

Each case runs in a US, an SI and a metric technical unit system (and the
boundary cases in all six of their variants): the shape goes through
``services.steel_design.shape_in_units``, the path the frame check and its
dialog take, and the expected values are the US ones converted with the
exact definitions of the units (1 in = 25.4 mm, 1 lbf = 4.4482216152605 N,
1 kgf = 9.80665 N), not with the application's scales.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import pytest

from opensees_studio.core.aisc import get_shape
from opensees_studio.core.design.aisc360 import (
    Demand,
    Method,
    Steel,
    Strength,
    cb_from_moments,
    check_member,
    compression,
    flexure_major,
    flexure_minor,
    shear_major,
    shear_minor,
    tension,
)
from opensees_studio.core.design.built_up_model import BuiltUpShape
from opensees_studio.core.units import UnitSystem
from opensees_studio.services.steel_design import shape_in_units

REL = 1e-6
METHODS: tuple[Method, ...] = ("LRFD", "ASD")
E, G, FY, FU = 29000.0, 11200.0, 50.0, 65.0  # ksi
KIP_N = 4448.2216152605  # N per kip (1 lbf = 4.4482216152605 N exactly)
KGF_N = 9.80665  # N per kgf


@dataclass(frozen=True)
class Family:
    """A unit system as lengths per inch and forces per kip."""

    units: UnitSystem
    length: float
    force: float

    def scale(self, dim: str) -> float:
        lengths = {"1": 0, "F": 0, "L": 1, "A": 2, "S": -2, "M": 1}
        force = 1.0 if dim in ("F", "S", "M") else 0.0
        return float(self.force**force * self.length ** lengths[dim])


IN_MM = 25.4
FAMILIES = {
    "US in kip": Family(UnitSystem.US_IN_KIP, 1.0, 1.0),
    "SI mm N": Family(UnitSystem.SI_MM_N, IN_MM, KIP_N),
    "MKS cm kgf": Family(UnitSystem.MKS_CM_KGF, IN_MM / 10.0, KIP_N / KGF_N),
}
ALL_FAMILIES = {
    **FAMILIES,
    "US ft kip": Family(UnitSystem.US_FT_KIP, 1.0 / 12.0, 1.0),
    "SI m kN": Family(UnitSystem.SI_M_KN, IN_MM / 1000.0, KIP_N / 1000.0),
    "MKS m tonf": Family(UnitSystem.MKS_M_TONF, IN_MM / 1000.0, KIP_N / KGF_N / 1000.0),
}
three = pytest.mark.parametrize("family", list(FAMILIES.values()), ids=list(FAMILIES))
six = pytest.mark.parametrize("family", list(ALL_FAMILIES.values()), ids=list(ALL_FAMILIES))


def steel_in(family: Family, fy: float = FY) -> Steel:
    s = family.scale("S")
    return Steel(Fy=fy * s, E=E * s, G=G * s, Fu=FU * s, edition="AISC 360-16")


# ─────────────────────────── section properties (US) ───────────────────────────
@dataclass(frozen=True)
class P:
    """Properties of a doubly symmetric I-shape in inches."""

    A: float
    d: float
    bf: float
    tw: float
    tf: float
    Ix: float
    Iy: float
    Zx: float
    Zy: float
    Sx: float
    Sy: float
    rx: float
    ry: float
    J: float
    Cw: float
    built_up: bool = False
    a: float | None = None  # stiffener spacing

    @property
    def h(self) -> float:
        return self.d - 2.0 * self.tf

    @property
    def ho(self) -> float:
        return self.d - self.tf


def rolled(name: str) -> P:
    s = get_shape(name)
    values = (
        s.area,
        s.d,
        s.bf,
        s.tw,
        s.tf,
        s.ix,
        s.iy,
        s.zx,
        s.zy,
        s.sx,
        s.sy,
        s.rx,
        s.ry,
        s.j,
        s.cw,
    )
    v = [float(x) for x in values if x is not None]
    assert len(v) == 15
    return P(*v[:15])  # type: ignore[arg-type]


def plates(d: float, bf: float, tf: float, tw: float, a: float | None = None) -> P:
    """Welded I-shape from its plates, by hand (thin-walled J, Cw = Iy ho^2 / 4)."""
    h, ho = d - 2 * tf, d - tf
    area = 2 * bf * tf + h * tw
    ix = (bf * d**3 - (bf - tw) * h**3) / 12
    iy = (2 * tf * bf**3 + h * tw**3) / 12
    return P(
        A=area,
        d=d,
        bf=bf,
        tw=tw,
        tf=tf,
        Ix=ix,
        Iy=iy,
        Zx=bf * tf * ho + tw * h**2 / 4,
        Zy=tf * bf**2 / 2 + h * tw**2 / 4,
        Sx=2 * ix / d,
        Sy=2 * iy / bf,
        rx=math.sqrt(ix / area),
        ry=math.sqrt(iy / area),
        J=(2 * bf * tf**3 + ho * tw**3) / 3,
        Cw=iy * ho**2 / 4,
        built_up=True,
        a=a,
    )


def app_shape(name: str, p: P, family: Family) -> Any:
    """The application's shape in ``family``, through ``shape_in_units``."""
    if not p.built_up:
        return shape_in_units(name, family.units)
    f = family.length
    plate = BuiltUpShape(
        name=name,
        d=p.d * f,
        bf=p.bf * f,
        tf=p.tf * f,
        tw=p.tw * f,
        stiffener_spacing=None if p.a is None else p.a * f,
    )
    return shape_in_units(name, family.units, {name.upper(): plate})


def kc_of(p: P) -> float:
    """Table B4.1 note [a]: kc = 4 / sqrt(h/tw), 0.35 <= kc <= 0.76."""
    return min(max(4 / math.sqrt(p.h / p.tw), 0.35), 0.76)


def flange_limits_major(p: P, fy: float) -> tuple[float, float]:
    """Table B4.1b case 10 (rolled) or 11 (built-up, FL = 0.7 Fy): lambda_p, lambda_r."""
    root = math.sqrt(E / fy)
    if p.built_up:
        return 0.38 * root, 0.95 * math.sqrt(kc_of(p) * E / (0.7 * fy))
    return 0.38 * root, 1.0 * root


# ─────────────────────────── hand calculations (US) ───────────────────────────
@dataclass
class Hand:
    nominal: float
    equation: str
    steps: list[tuple[str, float, str]]  # label, value, dimension


def hand_compression(p: P, fy: float, lcx: float, lcy: float, lcz: float) -> Hand:
    root = math.sqrt(E / fy)
    fes = [
        (math.pi**2 * E / (lcx / p.rx) ** 2, "E3-4 about x"),  # E3-4
        (math.pi**2 * E / (lcy / p.ry) ** 2, "E3-4 about y"),
        ((math.pi**2 * E * p.Cw / lcz**2 + G * p.J) / (p.Ix + p.Iy), "E4-2 torsional"),  # E4-2
    ]
    fe, which = min(fes)
    fcr = 0.658 ** (fy / fe) * fy if fy / fe <= 2.25 else 0.877 * fe  # E3-2 / E3-3
    # Table B4.1a case 1 (rolled) or 2 (built-up), case 5 for the web.
    lam_f, lam_w = p.bf / (2 * p.tf), p.h / p.tw
    lr_f = 0.64 * math.sqrt(kc_of(p) * E / fy) if p.built_up else 0.56 * root
    lr_w = 1.49 * root

    def width(b: float, lam: float, lr: float, c1: float, c2: float) -> float:
        if lam <= lr * math.sqrt(fy / fcr):  # E7-2
            return b
        fel = (c2 * lr / lam) ** 2 * fy  # E7-5
        return b * (1 - c1 * math.sqrt(fel / fcr)) * math.sqrt(fel / fcr)  # E7-3

    be = width(p.bf / 2, lam_f, lr_f, 0.22, 1.49)  # Table E7.1 (c)
    he = width(p.h, lam_w, lr_w, 0.18, 1.31)  # Table E7.1 (a)
    ae = p.A - 4 * (p.bf / 2 - be) * p.tf - (p.h - he) * p.tw
    steps = [("Elastic buckling", fe, "S")]
    if ae < p.A:
        steps.append(("Effective area", ae, "A"))
        equation = f"E7-1 ({which}, effective area)"
    else:
        equation = f"E3-1 ({which})"
    steps += [("Critical stress", fcr, "S"), ("Nominal strength", fcr * ae, "F")]
    return Hand(fcr * ae, equation, steps)


def hand_f2(p: P, fy: float, lb: float, cb: float) -> Hand:
    """F2 and F3 (compact web)."""
    mp = fy * p.Zx  # F2-1
    lp = 1.76 * p.ry * math.sqrt(E / fy)  # F2-5
    rts = math.sqrt(math.sqrt(p.Iy * p.Cw) / p.Sx)  # F2-7
    jc = p.J / (p.Sx * p.ho)  # c = 1
    lr = 1.95 * rts * E / (0.7 * fy) * math.sqrt(jc + math.sqrt(jc**2 + 6.76 * (0.7 * fy / E) ** 2))
    out = [Hand(mp, "F2-1 yielding", [("F2-1 yielding", mp, "M")])]
    if lp < lb <= lr:
        mn = cb * (mp - (mp - 0.7 * fy * p.Sx) * (lb - lp) / (lr - lp))  # F2-2
        out.append(
            Hand(
                min(mn, mp),
                "F2-2 inelastic LTB",
                [("Lp", lp, "L"), ("Lr", lr, "L"), ("F2-2 inelastic LTB", mn, "M")],
            )
        )
    elif lb > lr:
        x = lb / rts
        fcr = cb * math.pi**2 * E / x**2 * math.sqrt(1 + 0.078 * jc * x**2)  # F2-4
        out.append(
            Hand(
                min(fcr * p.Sx, mp),  # F2-3
                "F2-3 elastic LTB",
                [("Lp", lp, "L"), ("Lr", lr, "L"), ("Fcr", fcr, "S"), ("F2-3 elastic LTB", fcr * p.Sx, "M")],
            )
        )  # fmt: skip
    lam = p.bf / (2 * p.tf)
    lpf, lrf = flange_limits_major(p, fy)
    if lpf < lam <= lrf:
        mn = mp - (mp - 0.7 * fy * p.Sx) * (lam - lpf) / (lrf - lpf)  # F3-1
        out.append(Hand(mn, "F3-1 flange local buckling", [("F3-1", mn, "M")]))
    elif lam > lrf:
        mn = 0.9 * E * kc_of(p) * p.Sx / lam**2  # F3-2
        out.append(Hand(mn, "F3-2 flange local buckling", [("F3-2", mn, "M")]))
    return min(out, key=lambda h: (h.nominal, h.equation))


def hand_f4(p: P, fy: float, lb: float, cb: float) -> Hand:
    """F4, doubly symmetric (Sxc = Sxt = Sx, hc = h, Iyc/Iy = 0.5 > 0.23)."""
    root = math.sqrt(E / fy)
    aw = p.h * p.tw / (p.bf * p.tf)  # F4-12
    rt = p.bf / math.sqrt(12 * (1 + aw / 6))  # F4-11
    myc = fy * p.Sx  # F4-4
    mp = min(fy * p.Zx, 1.6 * myc)
    lam_w, lpw, lrw = p.h / p.tw, 3.76 * root, 5.70 * root  # Table B4.1b case 15
    rpc = min(mp / myc - (mp / myc - 1) * (lam_w - lpw) / (lrw - lpw), mp / myc)  # F4-9b
    fl = 0.7 * fy  # F4-6a
    lp = 1.1 * rt * root  # F4-7
    j = p.J / (p.Sx * p.ho)
    lr = 1.95 * rt * E / fl * math.sqrt(j + math.sqrt(j**2 + 6.76 * (fl / E) ** 2))  # F4-8
    cands = [(rpc * myc, "F4-1 compression flange yielding")]
    if lp < lb <= lr:
        mn = cb * (rpc * myc - (rpc * myc - fl * p.Sx) * (lb - lp) / (lr - lp))  # F4-2
        cands.append((min(mn, rpc * myc), "F4-2 inelastic lateral-torsional buckling"))
    elif lb > lr:
        x = lb / rt
        fcr = cb * math.pi**2 * E / x**2 * math.sqrt(1 + 0.078 * j * x**2)  # F4-5
        cands.append((min(fcr * p.Sx, rpc * myc), "F4-3 elastic lateral-torsional buckling"))
    lam = p.bf / (2 * p.tf)
    lpf, lrf = flange_limits_major(p, fy)
    if lpf < lam <= lrf:  # F4-13
        cflb = rpc * myc - (rpc * myc - fl * p.Sx) * (lam - lpf) / (lrf - lpf)
        cands.append((cflb, "F4-13/14 compression flange local buckling"))
    elif lam > lrf:  # F4-14
        cands.append((0.9 * E * kc_of(p) * p.Sx / lam**2, "F4-13/14 compression flange local buckling"))  # fmt: skip
    mn, eq = min(cands)
    steps = [
        ("Yield moment", myc, "M"),
        ("Web plastification", rpc, "1"),
        ("Plastic moment", mp, "M"),
        ("Lp", lp, "L"),
        ("Lr", lr, "L"),
        ("Nominal strength", mn, "M"),
    ]
    return Hand(mn, eq, steps)


def hand_f5(p: P, fy: float, lb: float, cb: float) -> Hand:
    """F5, doubly symmetric: tension flange yielding (F5-10) does not govern."""
    root = math.sqrt(E / fy)
    aw = p.h * p.tw / (p.bf * p.tf)  # F4-12
    rt = p.bf / math.sqrt(12 * (1 + aw / 6))  # F4-11
    rpg = min(1.0, 1 - min(aw, 10) / (1200 + 300 * min(aw, 10)) * (p.h / p.tw - 5.7 * root))  # F5-6
    lp = 1.1 * rt * root  # F4-7
    lr = math.pi * rt * math.sqrt(E / (0.7 * fy))  # F5-5
    if lb <= lp:
        fcr = fy
    elif lb <= lr:
        fcr = min(cb * (fy - 0.3 * fy * (lb - lp) / (lr - lp)), fy)  # F5-3
    else:
        fcr = min(cb * math.pi**2 * E / (lb / rt) ** 2, fy)  # F5-4
    lam = p.bf / (2 * p.tf)
    lpf, lrf = flange_limits_major(p, fy)
    if lam <= lpf:
        fcr_f = fy
    elif lam <= lrf:
        fcr_f = fy - 0.3 * fy * (lam - lpf) / (lrf - lpf)  # F5-8
    else:
        fcr_f = 0.9 * E * kc_of(p) / lam**2  # F5-9
    cands = [
        (rpg * fy * p.Sx, "F5-1 compression flange yielding"),  # F5-1
        (rpg * fcr * p.Sx, "F5-2 lateral-torsional buckling"),  # F5-2
        (rpg * fcr_f * p.Sx, "F5-7 compression flange local buckling"),  # F5-7
        (fy * p.Sx, "F5-10 tension flange yielding"),
    ]
    mn, eq = min(cands)
    steps = [
        ("Web bending factor", rpg, "1"),
        ("Plastic moment", rpg * fy * p.Sx, "M"),
        ("Lp", lp, "L"),
        ("Lr", lr, "L"),
        ("Nominal strength", mn, "M"),
    ]
    return Hand(mn, eq, steps)


def hand_f6(p: P, fy: float) -> Hand:
    mp = min(fy * p.Zy, 1.6 * fy * p.Sy)  # F6-1
    root = math.sqrt(E / fy)
    lam, lpf, lrf = p.bf / (2 * p.tf), 0.38 * root, 1.0 * root  # Table B4.1b case 13
    if lam <= lpf:
        return Hand(mp, "F6-1 yielding", [("F6-1 yielding", mp, "M")])
    if lam <= lrf:
        mn = mp - (mp - 0.7 * fy * p.Sy) * (lam - lpf) / (lrf - lpf)  # F6-2
        return Hand(mn, "F6-2 flange local buckling", [("F6-2", mn, "M")])
    mn = 0.69 * E / lam**2 * p.Sy  # F6-3, F6-4
    return Hand(mn, "F6-3 flange local buckling", [("F6-3", mn, "M")])


def hand_shear_major(p: P, fy: float) -> tuple[Hand, str]:
    """G2.1; the second item is the factor kind: rolled (phi 1.0) or not (phi 0.9)."""
    aw = p.d * p.tw
    lam = p.h / p.tw
    root = math.sqrt(E / fy)
    if not p.built_up and lam <= 2.24 * root:  # G2.1(a)
        vn = 0.6 * fy * aw
        return Hand(vn, "G2-1 (Cv1 = 1)", [("Web area", aw, "A"), ("G2-1", vn, "F")]), "rolled"
    a_h = None if p.a is None else p.a / p.h
    kv = 5.34 if a_h is None or a_h > 3.0 else 5 + 5 / a_h**2  # G2-5
    limit = 1.10 * math.sqrt(kv * E / fy)
    cv1 = 1.0 if lam <= limit else limit / lam  # G2-3 / G2-4
    vn = 0.6 * fy * aw * cv1  # G2-1
    steps = [
        ("Web area", aw, "A"),
        ("Slenderness", lam, "1"),
        ("Web plate buckling coefficient", kv, "1"),
        ("Shear coefficient", cv1, "1"),
        ("G2-1", vn, "F"),
    ]
    return Hand(vn, f"G2-1 (Cv1 = {cv1:.3f}, kv = {kv:.3g})", steps), "shear"


def hand_g6(p: P, fy: float) -> Hand:
    lam, kv = p.bf / (2 * p.tf), 1.2
    lim = 1.10 * math.sqrt(kv * E / fy)
    if lam <= lim:  # G2-9a
        cv2 = 1.0
    elif lam <= 1.37 * math.sqrt(kv * E / fy):  # G2-9b
        cv2 = lim / lam
    else:  # G2-9c
        cv2 = 1.51 * kv * E / (lam**2 * fy)
    af = 2 * p.bf * p.tf
    vn = 0.6 * fy * af * cv2  # G6-1, both flanges
    steps = [("Flange area", af, "A"), ("Slenderness", lam, "1"), ("Shear coefficient", cv2, "1")]
    return Hand(vn, f"G6-1 (Cv2 = {cv2:.3f})", [*steps, ("G6-1", vn, "F")])


# ─────────────────────────── comparison ───────────────────────────
PHI = {"compression": 0.9, "flexure": 0.9, "shear": 0.9, "rolled": 1.0}
OMEGA = {"compression": 1.67, "flexure": 1.67, "shear": 1.67, "rolled": 1.50}


def compare(got: Strength, hand: Hand, family: Family, dim: str, kind: str, method: Method) -> None:
    scale = family.scale(dim)
    assert got.equation == hand.equation
    assert got.nominal == pytest.approx(hand.nominal * scale, rel=REL)
    factor = PHI[kind] if method == "LRFD" else 1.0 / OMEGA[kind]
    assert got.available == pytest.approx(factor * hand.nominal * scale, rel=REL)
    assert [s.label for s in got.steps] == [label for label, _, _ in hand.steps]
    for step, (label, value, d) in zip(got.steps, hand.steps, strict=True):
        assert step.value == pytest.approx(value * family.scale(d), rel=REL), label


# Built-up shapes (inches): each sits in one classification.
SLENDER_FLANGE = plates(d=24.0, bf=20.0, tf=0.375, tw=0.5)  # bf/2tf 26.7, h/tw 46.5
NONCOMPACT_WEB = plates(d=40.0, bf=12.0, tf=1.0, tw=0.375)  # h/tw 101.3
NONCOMPACT_WEB_FLANGE = plates(d=40.0, bf=18.0, tf=0.75, tw=0.375)  # bf/2tf 12, h/tw 102.7
SLENDER_WEB = plates(d=60.0, bf=16.0, tf=1.25, tw=0.375)  # h/tw 153.3, aw 4.3
SLENDER_WEB_STIFF = plates(d=60.0, bf=16.0, tf=1.25, tw=0.375, a=57.5)  # a/h = 1
SLENDER_WEB_WIDE = plates(d=60.0, bf=16.0, tf=1.25, tw=0.375, a=200.0)  # a/h > 3
HEAVY_WEB = plates(d=80.0, bf=6.0, tf=0.5, tw=0.5)  # aw = 13.2 > 10, h/tw 158
NONCOMPACT_FLANGE_BU = plates(d=20.0, bf=18.0, tf=0.5, tw=0.25)  # bf/2tf 18, h/tw 76
# bf/2tf 20: slender by case 11 (0.95 sqrt(kc E/FL) = 18.5), noncompact by case 13 (24.1).
BETWEEN_LIMITS = plates(d=20.0, bf=20.0, tf=0.5, tw=0.25)


# ─────────────────────────── D2 tension ───────────────────────────
@three
@pytest.mark.parametrize("method", ["LRFD", "ASD"])
def test_d2_yielding_and_rupture(family: Family, method: Method) -> None:
    p = rolled("W14X99")
    shape = app_shape("W14X99", p, family)
    steel = steel_in(family)
    got = tension(shape, steel, method)
    yield_n = FY * p.A  # D2-1
    assert got.equation == "D2-1 yielding"
    assert got.nominal == pytest.approx(yield_n * family.force, rel=REL)
    assert got.available == pytest.approx(
        (0.9 * yield_n if method == "LRFD" else yield_n / 1.67) * family.force, rel=REL
    )
    # D2-2 with An = 22 in2 and U = 0.85: Ae = 18.7 in2, Pn = 65 x 18.7 = 1215.5 kip.
    an = 22.0 * family.scale("A")
    got = tension(shape, steel, method, net_area=an, shear_lag=0.85)
    rupture = FU * 0.85 * 22.0  # D2-2
    assert got.equation == "D2-2 rupture"
    assert got.nominal == pytest.approx(rupture * family.force, rel=REL)
    assert got.available == pytest.approx(
        (0.75 * rupture if method == "LRFD" else rupture / 2.0) * family.force, rel=REL
    )
    assert got.steps[0].value == pytest.approx(18.7 * family.scale("A"), rel=REL)


# ─────────────────────────── E3, E4, E7 compression ───────────────────────────
COMPRESSION_CASES = {
    # name: (shape, P, Lx, Ly in inches, k_y)
    "x governs (W14X99 40 ft / 10 ft)": ("W14X99", None, 480.0, 120.0),
    "y inelastic (W14X99 20 ft)": ("W14X99", None, 240.0, 240.0),
    "y elastic (W14X99 40 ft)": ("W14X99", None, 480.0, 480.0),
    "slender web W16X26 short": ("W16X26", None, 24.0, 24.0),
    "slender web W16X26 10 ft": ("W16X26", None, 120.0, 120.0),
    "slender built-up flange": ("BU-SF", SLENDER_FLANGE, 144.0, 144.0),
    "slender built-up web": ("BU-SW", SLENDER_WEB, 240.0, 120.0),
}


@three
@pytest.mark.parametrize("case", list(COMPRESSION_CASES))
def test_compression(family: Family, case: str) -> None:
    name, built, lx, ly = COMPRESSION_CASES[case]
    p = built or rolled(name)
    shape = app_shape(name, p, family)
    hand = hand_compression(p, FY, lx, ly, ly)
    for method in METHODS:
        got = compression(
            shape,
            steel_in(family),
            method,
            length_x=lx * family.length,
            length_y=ly * family.length,
        )
        compare(got, hand, family, "F", "compression", method)


def test_compression_cases_cover_every_regime() -> None:
    eqs = {
        case: hand_compression(built or rolled(name), FY, lx, ly, ly).equation
        for case, (name, built, lx, ly) in COMPRESSION_CASES.items()
    }
    assert eqs["x governs (W14X99 40 ft / 10 ft)"] == "E3-1 (E3-4 about x)"
    assert eqs["y elastic (W14X99 40 ft)"] == "E3-1 (E3-4 about y)"
    assert all(eqs[c].startswith("E7-1") for c in eqs if "slender" in c)
    # Inelastic on one side of Fy/Fe = 2.25 (E3-2), elastic on the other (E3-3).
    w = rolled("W14X99")
    assert FY / hand_compression(w, FY, 240, 240, 240).steps[0][1] < 2.25
    assert FY / hand_compression(w, FY, 480, 480, 480).steps[0][1] > 2.25


@three
def test_e4_torsional_buckling_governs_with_a_short_weak_axis_length(family: Family) -> None:
    """E4-2: k_y = 0.5 halves Lcy while the torsional length stays Lz = Ly (Kz = 1)."""
    p = rolled("W14X99")
    shape = app_shape("W14X99", p, family)
    length = 240.0
    hand = hand_compression(p, FY, length, 0.5 * length, length)
    assert hand.equation == "E3-1 (E4-2 torsional)"
    got = compression(
        shape,
        steel_in(family),
        "LRFD",
        length_x=length * family.length,
        length_y=length * family.length,
        k_x=0.5,
        k_y=0.5,
    )
    compare(got, hand, family, "F", "compression", "LRFD")


# ─────────────────────────── F2 / F3 major flexure ───────────────────────────
def _lp_lr(p: P, fy: float = FY) -> tuple[float, float]:
    lp = 1.76 * p.ry * math.sqrt(E / fy)
    rts = math.sqrt(math.sqrt(p.Iy * p.Cw) / p.Sx)
    jc = p.J / (p.Sx * p.ho)
    lr = 1.95 * rts * E / (0.7 * fy) * math.sqrt(jc + math.sqrt(jc**2 + 6.76 * (0.7 * fy / E) ** 2))
    return lp, lr


W24X55 = rolled("W24X55")
LP, LR = _lp_lr(W24X55)
F2_CASES = {
    "plastic, Lb = 0.99 Lp": (0.99 * LP, 1.0, "F2-1 yielding"),
    "inelastic, Lb = 1.01 Lp": (1.01 * LP, 1.0, "F2-2 inelastic LTB"),
    "inelastic, Lb = 0.99 Lr, Cb 1.14": (0.99 * LR, 1.14, "F2-2 inelastic LTB"),
    "elastic, Lb = 1.01 Lr": (1.01 * LR, 1.0, "F2-3 elastic LTB"),
    "elastic, Lb = 2 Lr, Cb 1.3": (2.0 * LR, 1.3, "F2-3 elastic LTB"),
    "Cb caps at Mp": (1.01 * LP, 2.0, "F2-1 yielding"),
}


@six
@pytest.mark.parametrize("case", list(F2_CASES))
def test_f2_each_side_of_lp_and_lr(family: Family, case: str) -> None:
    lb, cb, equation = F2_CASES[case]
    hand = hand_f2(W24X55, FY, lb, cb)
    assert hand.equation == equation
    shape = app_shape("W24X55", W24X55, family)
    for method in METHODS:
        got = flexure_major(shape, steel_in(family), method, unbraced=lb * family.length, cb=cb)
        compare(got, hand, family, "M", "flexure", method)


F3_CASES = {
    "W21X48 noncompact flange (F3-1)": ("W21X48", None, "F3-1 flange local buckling"),
    "built-up slender flange (F3-2)": ("BU-SF", SLENDER_FLANGE, "F3-2 flange local buckling"),
    "built-up noncompact flange (F3-1)": ("BU-NF", NONCOMPACT_FLANGE_BU, "F3-1 flange local buckling"),
}  # fmt: skip


@three
@pytest.mark.parametrize("case", list(F3_CASES))
def test_f3_flange_local_buckling(family: Family, case: str) -> None:
    name, built, equation = F3_CASES[case]
    p = built or rolled(name)
    hand = hand_f2(p, FY, 0.0, 1.0)
    assert hand.equation == equation
    shape = app_shape(name, p, family)
    for method in METHODS:
        got = flexure_major(shape, steel_in(family), method, unbraced=0.0)
        compare(got, hand, family, "M", "flexure", method)


def test_f3a_published_example_w21x48() -> None:
    """AISC Design Examples v16.0, F.3A: phi_b Mn = 398 kip-ft, Mn/Omega_b = 265 kip-ft."""
    shape = app_shape("W21X48", rolled("W21X48"), FAMILIES["US in kip"])
    lrfd = flexure_major(shape, steel_in(FAMILIES["US in kip"]), "LRFD", unbraced=0.0)
    asd = flexure_major(shape, steel_in(FAMILIES["US in kip"]), "ASD", unbraced=0.0)
    assert round(lrfd.available / 12.0) == 398
    assert round(asd.available / 12.0) == 265


# ─────────────────────────── F4 / F5 ───────────────────────────
def _f4_lengths(p: P) -> tuple[float, float]:
    aw = p.h * p.tw / (p.bf * p.tf)
    rt = p.bf / math.sqrt(12 * (1 + aw / 6))
    j = p.J / (p.Sx * p.ho)
    fl = 0.7 * FY
    lp = 1.1 * rt * math.sqrt(E / FY)
    lr = 1.95 * rt * E / fl * math.sqrt(j + math.sqrt(j**2 + 6.76 * (fl / E) ** 2))
    return lp, lr


F4_LP, F4_LR = _f4_lengths(NONCOMPACT_WEB)
F4_CASES = {
    "CFY, Lb = 0.99 Lp": (NONCOMPACT_WEB, 0.99 * F4_LP, 1.0, "F4-1 compression flange yielding"),
    "inelastic LTB, Lb = 1.01 Lp": (NONCOMPACT_WEB, 1.01 * F4_LP, 1.0, "F4-2 inelastic lateral-torsional buckling"),
    "inelastic LTB, Lb = 0.99 Lr": (NONCOMPACT_WEB, 0.99 * F4_LR, 1.0, "F4-2 inelastic lateral-torsional buckling"),
    "elastic LTB, Lb = 1.01 Lr": (NONCOMPACT_WEB, 1.01 * F4_LR, 1.0, "F4-3 elastic lateral-torsional buckling"),
    "noncompact flange": (NONCOMPACT_WEB_FLANGE, 0.0, 1.0, "F4-13/14 compression flange local buckling"),
}  # fmt: skip


@six
@pytest.mark.parametrize("case", list(F4_CASES))
def test_f4_noncompact_web(family: Family, case: str) -> None:
    p, lb, cb, equation = F4_CASES[case]
    hand = hand_f4(p, FY, lb, cb)
    assert hand.equation == equation
    shape = app_shape("BU-F4", p, family)
    for method in METHODS:
        got = flexure_major(shape, steel_in(family), method, unbraced=lb * family.length, cb=cb)
        compare(got, hand, family, "M", "flexure", method)


def _f5_lengths(p: P) -> tuple[float, float]:
    aw = p.h * p.tw / (p.bf * p.tf)
    rt = p.bf / math.sqrt(12 * (1 + aw / 6))
    return 1.1 * rt * math.sqrt(E / FY), math.pi * rt * math.sqrt(E / (0.7 * FY))


F5_LP, F5_LR = _f5_lengths(SLENDER_WEB)
HW_LP, HW_LR = _f5_lengths(HEAVY_WEB)
F5_CASES = {
    "CFY, Lb = 0.99 Lp": (SLENDER_WEB, 0.99 * F5_LP, 1.0, "F5-1 compression flange yielding"),
    "inelastic LTB, Lb = 1.01 Lp": (SLENDER_WEB, 1.01 * F5_LP, 1.0, "F5-2 lateral-torsional buckling"),
    "inelastic LTB, Lb = 0.99 Lr": (SLENDER_WEB, 0.99 * F5_LR, 1.1, "F5-2 lateral-torsional buckling"),
    "elastic LTB, Lb = 1.01 Lr": (SLENDER_WEB, 1.01 * F5_LR, 1.0, "F5-2 lateral-torsional buckling"),
    "aw > 10, elastic LTB": (HEAVY_WEB, 1.5 * HW_LR, 1.0, "F5-2 lateral-torsional buckling"),
    "aw > 10, inelastic LTB": (HEAVY_WEB, 0.5 * (HW_LP + HW_LR), 1.0, "F5-2 lateral-torsional buckling"),
    "slender flange": (plates(d=60.0, bf=24.0, tf=0.375, tw=0.375), 0.0, 1.0, "F5-7 compression flange local buckling"),
}  # fmt: skip


@six
@pytest.mark.parametrize("case", list(F5_CASES))
def test_f5_slender_web(family: Family, case: str) -> None:
    p, lb, cb, equation = F5_CASES[case]
    hand = hand_f5(p, FY, lb, cb)
    assert hand.equation == equation
    shape = app_shape("BU-F5", p, family)
    for method in METHODS:
        got = flexure_major(shape, steel_in(family), method, unbraced=lb * family.length, cb=cb)
        compare(got, hand, family, "M", "flexure", method)


# ─────────────────────────── F6 minor flexure ───────────────────────────
F6_CASES = {
    "rolled compact (W24X55)": ("W24X55", None, "F6-1 yielding"),
    "rolled noncompact (W14X99)": ("W14X99", None, "F6-2 flange local buckling"),
    "built-up noncompact, case 13 not case 11": ("BU-BL", BETWEEN_LIMITS, "F6-2 flange local buckling"),
    "built-up slender": ("BU-SF", SLENDER_FLANGE, "F6-3 flange local buckling"),
}  # fmt: skip


@six
@pytest.mark.parametrize("case", list(F6_CASES))
def test_f6_minor_axis(family: Family, case: str) -> None:
    name, built, equation = F6_CASES[case]
    p = built or rolled(name)
    hand = hand_f6(p, FY)
    assert hand.equation == equation
    shape = app_shape(name, p, family)
    for method in METHODS:
        got = flexure_minor(shape, steel_in(family), method)
        compare(got, hand, family, "M", "flexure", method)


def test_built_up_flange_between_the_two_limits_is_noncompact_about_the_minor_axis() -> None:
    """bf/2tf = 20 is above case 11 (major axis, kc) but below case 13 (minor axis)."""
    p = BETWEEN_LIMITS
    lam = p.bf / (2 * p.tf)
    assert lam > flange_limits_major(p, FY)[1]  # slender about the major axis
    assert lam <= math.sqrt(E / FY)  # noncompact about the minor axis


# ─────────────────────────── G2.1 / G6 shear ───────────────────────────
G2_CASES = {
    "rolled, phi = 1.0 (W18X50)": ("W18X50", None, "rolled"),
    "rolled, h/tw just above 2.24 sqrt(E/Fy) (W24X55)": ("W24X55", None, "shear"),
    "rolled, h/tw > 2.24 sqrt(E/Fy) (W16X26)": ("W16X26", None, "shear"),
    "built-up unstiffened, Cv1 < 1": ("BU-SW", SLENDER_WEB, "shear"),
    "built-up stiffened a/h = 1": ("BU-ST", SLENDER_WEB_STIFF, "shear"),
    "built-up stiffened a/h > 3": ("BU-SW3", SLENDER_WEB_WIDE, "shear"),
    "built-up stocky web, Cv1 = 1": ("BU-SF", SLENDER_FLANGE, "shear"),
}


@three
@pytest.mark.parametrize("case", list(G2_CASES))
def test_g2_web_shear(family: Family, case: str) -> None:
    name, built, kind = G2_CASES[case]
    p = built or rolled(name)
    hand, hand_kind = hand_shear_major(p, FY)
    assert hand_kind == kind
    shape = app_shape(name, p, family)
    for method in METHODS:
        got = shear_major(shape, steel_in(family), method)
        compare(got, hand, family, "F", kind, method)


def test_g2_cases_cover_cv1_below_one() -> None:
    assert hand_shear_major(SLENDER_WEB, FY)[0].steps[3][1] < 1.0
    assert hand_shear_major(SLENDER_WEB_STIFF, FY)[0].steps[2][1] == pytest.approx(10.0)
    assert 0.0 < hand_shear_major(SLENDER_WEB_STIFF, FY)[0].steps[3][1] < 1.0
    assert hand_shear_major(SLENDER_WEB_WIDE, FY)[0].steps[2][1] == 5.34


G6_CASES = {
    "rolled, Cv2 = 1": ("W24X55", None),
    "Cv2 by G2-9b": ("BU-G9B", plates(d=24.0, bf=24.0, tf=0.375, tw=0.5)),  # bf/2tf 32
    "Cv2 by G2-9c": ("BU-G9C", plates(d=24.0, bf=28.0, tf=0.375, tw=0.5)),  # bf/2tf 37.3
}


@three
@pytest.mark.parametrize("case", list(G6_CASES))
def test_g6_flange_shear(family: Family, case: str) -> None:
    name, built = G6_CASES[case]
    p = built or rolled(name)
    hand = hand_g6(p, FY)
    shape = app_shape(name, p, family)
    for method in METHODS:
        got = shear_minor(shape, steel_in(family), method)
        compare(got, hand, family, "F", "shear", method)


# ─────────────────────────── F1-1, H1-1 and C2.1b in check_member ───────────────────────────
def test_cb_f1_1() -> None:
    # F1-1: Cb = 12.5 Mmax / (2.5 Mmax + 3 MA + 4 MB + 3 MC)
    assert cb_from_moments(100.0, 25.0, 50.0, 75.0) == pytest.approx(
        12.5 * 100 / (250 + 75 + 200 + 225), rel=REL
    )
    # Equal and opposite end moments (double curvature): |M| = 1, 0.5, 0, 0.5.
    assert cb_from_moments(-1.0, 0.5, 0.0, -0.5) == pytest.approx(12.5 / 5.5, rel=REL)


@six
@pytest.mark.parametrize("ratio", [0.19, 0.21])
def test_h1_1_each_side_of_point_two(family: Family, ratio: float) -> None:
    """H1-1a above Pr/Pc = 0.2, H1-1b below, through check_member, W14X99 at 14 ft."""
    p = rolled("W14X99")
    shape = app_shape("W14X99", p, family)
    length = 168.0
    pc = 0.9 * hand_compression(p, FY, length, length, length).nominal
    mcx = 0.9 * hand_f2(p, FY, length, 1.0).nominal
    mcy = 0.9 * hand_f6(p, FY).nominal
    pr, mrx, mry, vr = ratio * pc, 0.3 * mcx, 0.2 * mcy, 30.0
    expected = (
        pr / pc + 8.0 / 9.0 * (mrx / mcx + mry / mcy)  # H1-1a
        if ratio >= 0.2
        else pr / (2 * pc) + mrx / mcx + mry / mcy  # H1-1b
    )
    vc = 1.0 * hand_shear_major(p, FY)[0].nominal
    f, m = family.force, family.scale("M")
    check = check_member(
        shape,
        steel_in(family),
        "LRFD",
        Demand(-pr * f, mrx * m, mry * m, vr * f, 0.0),
        length_x=length * family.length,
        length_y=length * family.length,
        length_ltb=length * family.length,
    )
    assert check.equations["P-M interaction"] == ("H1-1a" if ratio >= 0.2 else "H1-1b")
    assert check.ratios["P-M interaction"] == pytest.approx(expected, rel=REL)
    assert check.ratios["Compression"] == pytest.approx(ratio, rel=REL)
    assert check.ratios["Major shear"] == pytest.approx(vr / vc, rel=REL)
    record = next(c for c in check.checks if c.name == "P-M interaction")
    assert [s.value for s in record.steps] == pytest.approx(
        [ratio, mrx / mcx + mry / mcy, expected], rel=REL
    )
    flexure = next(c for c in check.checks if c.name == "Major flexure")
    assert flexure.capacity == pytest.approx(mcx * m, rel=REL)
    assert flexure.steps[-1].label == "Available strength"
    assert flexure.steps[-1].value == pytest.approx(mcx * m, rel=REL)


@three
def test_p_delta_b1_on_a_slender_section_uses_pns(family: Family) -> None:
    """C2.1b, A-8-3 with Pe1 on 0.8 tau_b EI (C2.3), tau_b from Pns = Fy Ae of a slender W16X26."""
    p = rolled("W16X26")
    shape = app_shape("W16X26", p, family)
    pns = hand_compression(p, FY, 1e-9, 1e-9, 1e-9).nominal  # Fcr = Fy, Ae from E7
    assert pns < FY * p.A
    pr = 0.6 * pns  # alpha Pr / Pns = 0.6 > 0.5 in LRFD
    tau = 4 * 0.6 * (1 - 0.6)  # C2-2b
    length = 60.0
    b1x = 1 / (1 - pr / (math.pi**2 * 0.8 * tau * E * p.Ix / length**2))  # A-8-3, A-8-5
    b1y = 1 / (1 - pr / (math.pi**2 * 0.8 * tau * E * p.Iy / length**2))
    mrx, mry = 400.0, 30.0
    f, m, lu = family.force, family.scale("M"), family.length
    demand = Demand(-pr * f, mrx * m, mry * m, 0.0, 0.0)
    plain, amplified = (
        check_member(
            shape,
            steel_in(family),
            "LRFD",
            demand,
            length_x=length * lu,
            length_y=length * lu,
            length_ltb=length * lu,
            p_delta=p_delta,
        )
        for p_delta in (False, True)
    )
    assert amplified.ratios["Major flexure"] == pytest.approx(
        plain.ratios["Major flexure"] * b1x, rel=REL
    )
    assert amplified.ratios["Minor flexure"] == pytest.approx(
        plain.ratios["Minor flexure"] * b1y, rel=REL
    )
    assert any(f"B1 = {b1x:.3f} major, {b1y:.3f} minor" in n for n in amplified.notes)
