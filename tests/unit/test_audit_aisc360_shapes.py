"""AISC 360-16 strengths of channels, tees, angles and HSS against hand calculations.

Source: ANSI/AISC 360-16, *Specification for Structural Steel Buildings* (July 7,
2016). Every expected value below is written out from the clause it cites (the
equation number is the comment next to it), with the shape's tabulated AISC v16
properties typed in from the Manual tables; nothing here calls the application to
get an expected value. Where a geometric quantity is not tabulated (the shear centre
of a channel, the principal axes of an angle) it is derived from the plate
dimensions, fillets left out, as the module's docstring says it does.

Each case is run in three unit families (kip and inch; N and mm; kgf and cm) through
``shape_in_units`` and a ``Steel`` scaled with ``stress_scale``, the path the steel
frame check takes, and compared to 1e-6 relative: the nominal strength, the available
strength (LRFD and ASD), the governing equation label and the values of the
calculation steps the memory prints. Boundary cases sit 1e-6 on either side of a
classification or regime limit and go through six unit systems, so a limit that
flips on round-off in one of them shows up.

``test_aisc360_shapes.py`` holds the earlier, narrower tests of the same module.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import pytest

from opensees_studio.core.design.aisc360 import Demand, Steel, check_member
from opensees_studio.core.design.aisc360_shapes import (
    ANGLE_FLEXURE_NOTE,
    TEE_MINOR_NOTE,
    TORSION_NOTE,
)
from opensees_studio.core.units import UnitSystem, force_scale, length_scale, stress_scale
from opensees_studio.services.steel_design import shape_in_units

E = 29000.0  # ksi
G = 11200.0  # ksi
SOURCE = UnitSystem.US_IN_KIP
FT = 12.0
PHI = 0.90  # every limit state here: compression, flexure, shear (E1, F1, G1)
OMEGA = 1.67
REL = 1e-6

FAMILIES = (UnitSystem.US_IN_KIP, UnitSystem.SI_MM_N, UnitSystem.MKS_CM_KGF)
ALL_SYSTEMS = (
    UnitSystem.US_IN_KIP,
    UnitSystem.US_FT_KIP,
    UnitSystem.SI_MM_N,
    UnitSystem.SI_M_KN,
    UnitSystem.MKS_CM_KGF,
    UnitSystem.MKS_M_TONF,
)

# Dimensions as (force power, length power).
FORCE = (1, 0)
MOMENT = (1, 1)
STRESS = (1, -2)
AREA = (0, 2)
LENGTH = (0, 1)
RATIO = (0, 0)

# ──────────────────────────── tabulated properties (AISC v16, kip-in) ────────────────────────────
C10X15_3 = dict(
    A=4.48, d=10.0, bf=2.6, tw=0.24, tf=0.436, Ix=67.3, Zx=15.9, Sx=13.5, rx=3.88,
    Iy=2.27, Zy=2.34, Sy=1.15, ry=0.711, J=0.209, Cw=45.5,
)  # fmt: skip
WT9X17_5 = dict(
    A=5.15, d=8.85, bf=6.0, tw=0.3, tf=0.425, Ix=40.1, Zx=11.2, Sx=6.21, rx=2.79,
    Iy=7.67, Zy=4.02, Sy=2.56, ry=1.22, J=0.252, Cw=0.598,
)  # fmt: skip
WT8X13 = dict(
    A=3.84, d=7.85, bf=5.5, tw=0.25, tf=0.345, Ix=23.5, Zx=7.36, Sx=4.09, rx=2.47,
    Iy=4.79, Zy=2.73, Sy=1.74, ry=1.12, J=0.13, Cw=0.243,
)  # fmt: skip
WT7X66 = dict(
    A=19.4, d=7.33, bf=14.7, tw=0.645, tf=1.03, Ix=57.8, Zx=18.6, Sx=9.57, rx=1.73,
    Iy=274.0, Zy=56.5, Sy=37.2, ry=3.76, J=6.13, Cw=26.6,
)  # fmt: skip
L3X3X1_4 = dict(A=1.44, b=3.0, t=0.25, Ix=1.23, Sx=0.569, J=0.0313, Cw=0.0206)
L4X4X1_2 = dict(A=3.75, b=4.0, t=0.5, Ix=5.52, Sx=1.96, J=0.322, Cw=0.366)
L6X6X5_16 = dict(A=3.67, b=6.0, t=0.313, Ix=13.0, Sx=2.95, J=0.129, Cw=0.338)
L6X6X3_8 = dict(A=4.38, b=6.0, t=0.375, Ix=15.4, Sx=3.51, J=0.218, Cw=0.575)
L8X8X1_2 = dict(A=7.84, b=8.0, t=0.5, Ix=48.8, Sx=8.36, J=0.683, Cw=3.23)
HSS12X6X1_2 = dict(
    A=15.3, H=12.0, B=6.0, tnom=0.5, Ix=271.0, Zx=57.4, Sx=45.2, Iy=91.1, Zy=35.2,
    Sy=30.4, rx=4.21, ry=2.44, J=227.0,
)  # fmt: skip
HSS8X8X1_4 = dict(
    A=7.1, H=8.0, B=8.0, tnom=0.25, Ix=70.7, Zx=20.5, Sx=17.7, Iy=70.7, Zy=20.5,
    Sy=17.7, rx=3.15, ry=3.15, J=111.0,
)  # fmt: skip
HSS10X10X1_4 = dict(
    A=8.96, H=10.0, B=10.0, tnom=0.25, Ix=141.0, Zx=32.7, Sx=28.3, Iy=141.0, Zy=32.7,
    Sy=28.3, rx=3.97, ry=3.97, J=220.0,
)  # fmt: skip
HSS12X4X3_16 = dict(
    A=5.37, H=12.0, B=4.0, tnom=0.1875, Ix=91.8, Zx=19.6, Sx=15.3, Iy=16.4, Zy=9.0,
    Sy=8.2, rx=4.13, ry=1.75, J=46.1,
)  # fmt: skip
PIPE10STD = dict(A=11.5, D=10.75, tnom=0.365, Z=36.9, S=28.1, r=3.68)
HSS20X0_250 = dict(A=14.4, D=20.0, tnom=0.25, Z=90.9, S=70.5, r=6.99)


# ──────────────────────────── clause helpers ────────────────────────────
def fcr_e3(fy: float, fe: float) -> float:
    """E3-2 (Fy/Fe <= 2.25) or E3-3."""
    return 0.658 ** (fy / fe) * fy if fy / fe <= 2.25 else 0.877 * fe


def euler(lc: float, r: float) -> float:
    """E3-4."""
    return math.pi**2 * E / (lc / r) ** 2


def e4_3(fe_axis: float, fez: float, h: float) -> float:
    """E4-3: singly symmetric, with the axis of symmetry's flexural stress."""
    s = fe_axis + fez
    return s / (2 * h) * (1 - math.sqrt(1 - 4 * fe_axis * fez * h / s**2))


def be_e7(b: float, lam: float, lam_r: float, c1: float, c2: float, fy: float, fcr: float) -> float:
    """E7-2 / E7-3 with Fel of E7-5."""
    if lam <= lam_r * math.sqrt(fy / fcr):
        return b  # E7-2
    fel = (c2 * lam_r / lam) ** 2 * fy  # E7-5
    return b * (1 - c1 * math.sqrt(fel / fcr)) * math.sqrt(fel / fcr)  # E7-3


def cv2(ratio: float, kv: float, fy: float) -> float:
    """G2-9, G2-10, G2-11."""
    if ratio <= 1.10 * math.sqrt(kv * E / fy):
        return 1.0
    if ratio <= 1.37 * math.sqrt(kv * E / fy):
        return 1.10 * math.sqrt(kv * E / fy) / ratio
    return 1.51 * kv * E / (ratio**2 * fy)


def angle_axes(p: dict[str, float]) -> tuple[float, float, float]:
    """Centroid from the heel, minor and major principal moments (plates, no fillets)."""
    b, t = p["b"], p["t"]
    a1, a2 = b * t, (b - t) * t  # horizontal leg, vertical leg above it
    x_bar = (a1 * b / 2 + a2 * t / 2) / (a1 + a2)
    # Product of inertia of the two rectangles about the centroid.
    ixy = a1 * (b / 2 - x_bar) * (t / 2 - x_bar) + a2 * (t / 2 - x_bar) * (t + (b - t) / 2 - x_bar)
    return x_bar, p["Ix"] - abs(ixy), p["Ix"] + abs(ixy)


# ──────────────────────────── the expected result of one case ────────────────────────────
@dataclass
class Expected:
    nominal: float
    equation: str
    dims: tuple[int, int]
    steps: dict[str, tuple[float, tuple[int, int]]] = field(default_factory=dict)


@dataclass(frozen=True)
class Case:
    id: str
    shape: str
    action: str  # compression, flexure_major, flexure_minor, shear_major, shear_minor
    fy: float
    args: dict[str, float]  # lengths in inches, cb as is
    expected: Callable[[], Expected]


def _scale(dims: tuple[int, int], units: UnitSystem) -> float:
    return force_scale(SOURCE, units) ** dims[0] * length_scale(SOURCE, units) ** dims[1]


def _run(case: Case, units: UnitSystem, method: str = "LRFD") -> Any:
    shape = shape_in_units(case.shape, units)
    ss = stress_scale(SOURCE, units)
    steel = Steel(Fy=case.fy * ss, E=E * ss, G=G * ss)
    ls = length_scale(SOURCE, units)
    kwargs = {k: (v if k == "cb" else v * ls) for k, v in case.args.items()}
    return getattr(shape, case.action)(steel, method, **kwargs)


def _compare(case: Case, units: UnitSystem) -> float:
    """Assert one case in ``units``; the largest relative difference found."""
    want = case.expected()
    got = _run(case, units)
    worst = 0.0
    k = _scale(want.dims, units)
    assert got.equation == want.equation, (case.id, units)
    assert got.nominal == pytest.approx(want.nominal * k, rel=REL), (case.id, units)
    assert got.available == pytest.approx(PHI * want.nominal * k, rel=REL)
    asd = _run(case, units, "ASD")
    assert asd.available == pytest.approx(want.nominal * k / OMEGA, rel=REL)
    worst = max(worst, abs(got.nominal / (want.nominal * k) - 1))
    steps = {s.label: s.value for s in got.steps}
    for label, (value, dims) in want.steps.items():
        assert label in steps, (case.id, label, list(steps))
        assert steps[label] == pytest.approx(value * _scale(dims, units), rel=REL), (case.id, label)
        if value:
            worst = max(worst, abs(steps[label] / (value * _scale(dims, units)) - 1))
    return worst


# ──────────────────────────── channels: C10X15.3 ────────────────────────────
def _channel_lp_lr(fy: float) -> tuple[float, float, float, float]:
    p = C10X15_3
    ho = p["d"] - p["tf"]
    c = ho / 2 * math.sqrt(p["Iy"] / p["Cw"])  # F2-8b
    rts = math.sqrt(math.sqrt(p["Iy"] * p["Cw"]) / p["Sx"])  # F2-7
    jc = p["J"] * c / (p["Sx"] * ho)
    lp = 1.76 * p["ry"] * math.sqrt(E / fy)  # F2-5
    lr = 1.95 * rts * E / (0.7 * fy) * math.sqrt(jc + math.sqrt(jc**2 + 6.76 * (0.7 * fy / E) ** 2))
    return lp, lr, rts, jc  # lr: F2-6


def _channel_f2(lb: float, cb: float, fy: float = 50.0) -> Expected:
    p = C10X15_3
    mp = fy * p["Zx"]  # F2-1
    lp, lr, rts, jc = _channel_lp_lr(fy)
    if lb <= lp:
        return Expected(mp, "F2-1 yielding", MOMENT, {"F2-1 yielding": (mp, MOMENT)})
    if lb <= lr:
        mn = cb * (mp - (mp - 0.7 * fy * p["Sx"]) * (lb - lp) / (lr - lp))  # F2-2
        steps = {"Lp": (lp, LENGTH), "Lr": (lr, LENGTH), "F2-2 inelastic LTB": (mn, MOMENT)}
        if mn >= mp:
            return Expected(mp, "F2-1 yielding", MOMENT, {"F2-1 yielding": (mp, MOMENT)})
        return Expected(mn, "F2-2 inelastic LTB", MOMENT, steps)
    fcr = cb * math.pi**2 * E / (lb / rts) ** 2 * math.sqrt(1 + 0.078 * jc * (lb / rts) ** 2)
    mn = min(fcr * p["Sx"], mp)  # F2-3, F2-4
    steps = {"Lp": (lp, LENGTH), "Lr": (lr, LENGTH), "Fcr": (fcr, STRESS)}
    return Expected(mn, "F2-3 elastic LTB", MOMENT, steps)


def _channel_f6(fy: float) -> Expected:
    p = C10X15_3
    mp = min(fy * p["Zy"], 1.6 * fy * p["Sy"])  # F6-1
    lam = p["bf"] / p["tf"]  # B4.1b case 13, b the full flange width
    lp, lr = 0.38 * math.sqrt(E / fy), 1.0 * math.sqrt(E / fy)
    if lam <= lp:
        return Expected(mp, "F6-1 yielding", MOMENT, {"F6-1 yielding": (mp, MOMENT)})
    mn = mp - (mp - 0.7 * fy * p["Sy"]) * (lam - lp) / (lr - lp)  # F6-2
    assert lam <= lr
    return Expected(mn, "F6-2 flange local buckling", MOMENT, {"F6-2": (mn, MOMENT)})


def _channel_compression(lcx: float, lcy: float, fy: float = 50.0) -> Expected:
    p = C10X15_3
    fex, fey = euler(lcx, p["rx"]), euler(lcy, p["ry"])  # E4-5, E4-6
    # Shear centre: centroid from the back of the web, then eo past the web's mid-line.
    x_bar = p["bf"] - p["Iy"] / p["Sy"]
    b1, ho = p["bf"] - p["tw"] / 2, p["d"] - p["tf"]
    eo = 3 * p["tf"] * b1**2 / (6 * b1 * p["tf"] + ho * p["tw"])
    xo = x_bar - p["tw"] / 2 + eo
    ro2 = xo**2 + (p["Ix"] + p["Iy"]) / p["A"]  # E4-9
    h = 1 - xo**2 / ro2  # E4-8
    fez = (math.pi**2 * E * p["Cw"] / lcy**2 + G * p["J"]) / (p["A"] * ro2)  # E4-7, Lcz = Lcy
    ftb = e4_3(fex, fez, h)  # E4-3 with Fex (User Note: x is the axis of symmetry)
    fe, which = min((fex, "E3-4 about x"), (fey, "E3-4 about y"), (ftb, "E4-3 flexural-torsional"))
    fcr = fcr_e3(fy, fe)
    root = math.sqrt(E / fy)
    b_e = be_e7(p["bf"], p["bf"] / p["tf"], 0.56 * root, 0.22, 1.49, fy, fcr)  # Table E7.1 (c)
    hw = p["d"] - 2 * p["tf"]
    h_e = be_e7(hw, hw / p["tw"], 1.49 * root, 0.18, 1.31, fy, fcr)  # Table E7.1 (a)
    ae = p["A"] - 2 * (p["bf"] - b_e) * p["tf"] - (hw - h_e) * p["tw"]
    eq = f"E7-1 ({which}, effective area)" if ae < p["A"] else f"E3-1 ({which})"
    steps = {"Elastic buckling": (fe, STRESS), "Critical stress": (fcr, STRESS)}
    if ae < p["A"]:
        steps["Effective area"] = (ae, AREA)
    steps["Nominal strength"] = (fcr * ae, FORCE)
    return Expected(fcr * ae, eq, FORCE, steps)


def _channel_shear_major(fy: float) -> Expected:
    p = C10X15_3
    ratio = (p["d"] - 2 * p["tf"]) / p["tw"]
    limit = 1.10 * math.sqrt(5.34 * E / fy)  # G2.1(b), kv = 5.34
    cv1 = 1.0 if ratio <= limit else limit / ratio  # G2-3 / G2-4
    vn = 0.6 * fy * p["d"] * p["tw"] * cv1  # G2-1
    steps = {
        "Web area": (p["d"] * p["tw"], AREA),
        "Shear coefficient": (cv1, RATIO),
        "G2-1": (vn, FORCE),
    }
    return Expected(vn, f"G2-1 (Cv1 = {cv1:.3f})", FORCE, steps)


def _channel_shear_minor(fy: float) -> Expected:
    p = C10X15_3
    c = cv2(p["bf"] / p["tf"], 1.2, fy)  # G6: h/tw = bf/tf for channels
    vn = 0.6 * fy * 2 * p["bf"] * p["tf"] * c  # G6-1, two flanges
    steps = {"Flange area": (2 * p["bf"] * p["tf"], AREA), "G6-1": (vn, FORCE)}
    return Expected(vn, f"G6-1 (Cv2 = {c:.3f})", FORCE, steps)


_LP50, _LR50, _, _ = _channel_lp_lr(50.0)

CHANNEL_CASES = [
    Case("C F2-1", "C10X15.3", "flexure_major", 50, {"unbraced": 0.5 * _LP50, "cb": 1.0},
         lambda: _channel_f2(0.5 * _LP50, 1.0)),
    Case("C F2-2", "C10X15.3", "flexure_major", 50,
         {"unbraced": 0.5 * (_LP50 + _LR50), "cb": 1.0},
         lambda: _channel_f2(0.5 * (_LP50 + _LR50), 1.0)),
    Case("C F2-3", "C10X15.3", "flexure_major", 50, {"unbraced": 1.3 * _LR50, "cb": 1.25},
         lambda: _channel_f2(1.3 * _LR50, 1.25)),
    Case("C F6-1", "C10X15.3", "flexure_minor", 50, {"unbraced": 0.0},
         lambda: _channel_f6(50.0)),
    Case("C F6-2", "C10X15.3", "flexure_minor", 150, {"unbraced": 0.0},
         lambda: _channel_f6(150.0)),
    Case("C E4-3", "C10X15.3", "compression", 50, {"length_x": 10 * FT, "length_y": 2 * FT},
         lambda: _channel_compression(10 * FT, 2 * FT)),
    Case("C E3 y", "C10X15.3", "compression", 50, {"length_x": 12 * FT, "length_y": 12 * FT},
         lambda: _channel_compression(12 * FT, 12 * FT)),
    Case("C G2 Cv1=1", "C10X15.3", "shear_major", 50, {"length": 10 * FT},
         lambda: _channel_shear_major(50.0)),
    Case("C G2 Cv1<1", "C10X15.3", "shear_major", 150, {"length": 10 * FT},
         lambda: _channel_shear_major(150.0)),
    Case("C G6", "C10X15.3", "shear_minor", 50, {"length": 10 * FT},
         lambda: _channel_shear_minor(50.0)),
]  # fmt: skip


# ──────────────────────────── tees ────────────────────────────
def _tee_f9(p: dict[str, float], fy: float, lb: float) -> Expected:
    """F9, the lower of the stem in tension and the stem in compression (the check's rule)."""
    my = fy * p["Sx"]  # F9-3
    root = math.sqrt(E / fy)
    y_bar = p["d"] - p["Ix"] / p["Sx"]
    sxc = p["Ix"] / y_bar
    candidates = [(min(fy * p["Zx"], 1.6 * my), "F9-2 yielding")]
    mp = candidates[0][0]

    def mcr(sign: float) -> float:
        b = sign * 2.3 * (p["d"] / lb) * math.sqrt(p["Iy"] / p["J"])  # F9-11 / F9-12
        return 1.95 * E / lb * math.sqrt(p["Iy"] * p["J"]) * (b + math.sqrt(1 + b * b))  # F9-10

    if lb > 0:
        lp = 1.76 * p["ry"] * root  # F9-8
        lr = (
            1.95 * (E / fy) * math.sqrt(p["Iy"] * p["J"]) / p["Sx"]
            * math.sqrt(2.36 * (fy / E) * p["d"] * p["Sx"] / p["J"] + 1)
        )  # F9-9  # fmt: skip
        if lp < lb <= lr:
            candidates.append((mp - (mp - my) * (lb - lp) / (lr - lp), "F9-6 LTB, stem in tension"))
        elif lb > lr:
            candidates.append((mcr(1.0), "F9-7 LTB, stem in tension"))
    lam = p["bf"] / (2 * p["tf"])
    if 0.38 * root < lam <= root:
        mn = mp - (mp - 0.7 * fy * sxc) * (lam - 0.38 * root) / (0.62 * root)
        candidates.append((min(mn, 1.6 * my), "F9-14 flange local buckling"))  # F9-14
    elif lam > root:
        candidates.append((0.7 * E * sxc / lam**2, "F9-15 flange local buckling"))
    candidates.append((my, "F9-4 yielding, stem in compression"))  # F9-4
    if lb > 0:
        candidates.append((mcr(-1.0), "F9-13 LTB, stem in compression"))  # F9-13 (<= My)
    ratio = p["d"] / p["tw"]
    if ratio <= 0.84 * root:
        fcr = fy  # F9-17
    elif ratio <= 1.52 * root:
        fcr = (1.43 - 0.515 * ratio * math.sqrt(fy / E)) * fy  # F9-18
    else:
        fcr = 1.52 * E / ratio**2  # F9-19
    candidates.append((fcr * p["Sx"], "F9-16 stem local buckling"))  # F9-16
    mn, eq = min(candidates)
    return Expected(
        mn, eq, MOMENT, {"Yield moment": (my, MOMENT), "Nominal strength": (mn, MOMENT)}
    )


def _tee_minor(p: dict[str, float], fy: float) -> Expected:
    mp = min(fy * p["Zy"], 1.6 * fy * p["Sy"])  # F6-1 (by analogy)
    lam = p["bf"] / (2 * p["tf"])
    root = math.sqrt(E / fy)
    mn, eq = mp, "F6-1 yielding"
    if 0.38 * root < lam <= root:
        mn = min(mp, mp - (mp - 0.7 * fy * p["Sy"]) * (lam - 0.38 * root) / (0.62 * root))
        eq = "F6-2 flange local buckling"
    return Expected(
        mn, eq, MOMENT, {"Plastic moment": (mp, MOMENT), "Nominal strength": (mn, MOMENT)}
    )


def _tee_shear(p: dict[str, float], fy: float) -> Expected:
    c = cv2(p["d"] / p["tw"], 1.2, fy)  # G3: h/tw = d/tw, kv = 1.2
    vn = 0.6 * fy * p["d"] * p["tw"] * c  # G3-1
    steps = {
        "Stem area": (p["d"] * p["tw"], AREA),
        "Shear coefficient": (c, RATIO),
        "G3-1": (vn, FORCE),
    }
    return Expected(vn, f"G3-1 (Cv2 = {c:.3f})", FORCE, steps)


def _tee_shear_minor(p: dict[str, float], fy: float) -> Expected:
    c = cv2(p["bf"] / (2 * p["tf"]), 1.2, fy)  # G6: h/tw = bf/2tf for tees
    vn = 0.6 * fy * p["bf"] * p["tf"] * c  # G6-1, the one flange
    return Expected(vn, f"G6-1 (Cv2 = {c:.3f})", FORCE, {"G6-1": (vn, FORCE)})


def _tee_compression(p: dict[str, float], fy: float, lcx: float, lcy: float) -> Expected:
    fex, fey = euler(lcx, p["rx"]), euler(lcy, p["ry"])
    y_bar = p["d"] - p["Ix"] / p["Sx"]
    yo = y_bar - p["tf"] / 2  # shear centre at the flange mid-thickness
    ro2 = yo**2 + (p["Ix"] + p["Iy"]) / p["A"]  # E4-9
    h = 1 - yo**2 / ro2  # E4-8
    fez = (math.pi**2 * E * p["Cw"] / lcy**2 + G * p["J"]) / (p["A"] * ro2)  # E4-7, Lcz = Lcy
    ftb = e4_3(fey, fez, h)  # E4-3
    fe, which = min((fex, "E3-4 about x"), (fey, "E3-4 about y"), (ftb, "E4-3 flexural-torsional"))
    fcr = fcr_e3(fy, fe)
    root = math.sqrt(E / fy)
    half = p["bf"] / 2
    b_e = be_e7(half, half / p["tf"], 0.56 * root, 0.22, 1.49, fy, fcr)  # case 1, E7.1 (c)
    d_e = be_e7(p["d"], p["d"] / p["tw"], 0.75 * root, 0.22, 1.49, fy, fcr)  # case 4, E7.1 (c)
    ae = p["A"] - 2 * (half - b_e) * p["tf"] - (p["d"] - d_e) * p["tw"]
    eq = f"E7-1 ({which}, effective area)" if ae < p["A"] else f"E3-1 ({which})"
    steps = {"Elastic buckling": (fe, STRESS), "Critical stress": (fcr, STRESS)}
    if ae < p["A"]:
        steps["Effective area"] = (ae, AREA)
    return Expected(fcr * ae, eq, FORCE, steps)


TEE_CASES = [
    Case("WT F9-16 (F9-17, = My)", "WT7X66", "flexure_major", 50, {"unbraced": 0.0},
         lambda: _tee_f9(WT7X66, 50.0, 0.0)),
    Case("WT F9-16 (F9-18)", "WT9X17.5", "flexure_major", 50, {"unbraced": 0.0},
         lambda: _tee_f9(WT9X17_5, 50.0, 0.0)),
    Case("WT F9-16 (F9-19)", "WT8X13", "flexure_major", 70, {"unbraced": 0.0},
         lambda: _tee_f9(WT8X13, 70.0, 0.0)),
    Case("WT F9-13", "WT9X17.5", "flexure_major", 50, {"unbraced": 16 * FT},
         lambda: _tee_f9(WT9X17_5, 50.0, 16 * FT)),
    Case("WT F6-1", "WT9X17.5", "flexure_minor", 50, {"unbraced": 0.0},
         lambda: _tee_minor(WT9X17_5, 50.0)),
    Case("WT F6-2", "WT9X17.5", "flexure_minor", 100, {"unbraced": 0.0},
         lambda: _tee_minor(WT9X17_5, 100.0)),
    Case("WT G3 G2-9", "WT8X13", "shear_major", 36, {"length": 10 * FT},
         lambda: _tee_shear(WT8X13, 36.0)),
    Case("WT G3 G2-10", "WT8X13", "shear_major", 50, {"length": 10 * FT},
         lambda: _tee_shear(WT8X13, 50.0)),
    Case("WT G3 G2-11", "WT8X13", "shear_major", 70, {"length": 10 * FT},
         lambda: _tee_shear(WT8X13, 70.0)),
    Case("WT G6", "WT8X13", "shear_minor", 50, {"length": 10 * FT},
         lambda: _tee_shear_minor(WT8X13, 50.0)),
    Case("WT E4-3", "WT8X13", "compression", 50, {"length_x": 10 * FT, "length_y": 10 * FT},
         lambda: _tee_compression(WT8X13, 50.0, 10 * FT, 10 * FT)),
    Case("WT E3 x", "WT9X17.5", "compression", 50, {"length_x": 30 * FT, "length_y": 2 * FT},
         lambda: _tee_compression(WT9X17_5, 50.0, 30 * FT, 2 * FT)),
]  # fmt: skip


# ──────────────────────────── equal-leg angles ────────────────────────────
def _angle_compression(p: dict[str, float], fy: float, lc: float) -> Expected:
    """E3 about z (E7 with that Fcr), and E4 only when b/t > 0.71 sqrt(E/Fy) (E5)."""
    x_bar, iz, iw = angle_axes(p)
    rz, rw = math.sqrt(iz / p["A"]), math.sqrt(iw / p["A"])
    fe = euler(lc, rz)
    fcr = fcr_e3(fy, fe)
    root = math.sqrt(E / fy)
    lam = p["b"] / p["t"]
    b_e = be_e7(p["b"], lam, 0.45 * root, 0.22, 1.49, fy, fcr)  # case 3, E7.1 (c)
    ae = p["A"] - 2 * (p["b"] - b_e) * p["t"]
    pn = fcr * ae
    eq = "E7-1 (E3-4 about z, effective area)" if ae < p["A"] else "E3-1 (E3-4 about z)"
    steps = {"Elastic buckling": (fe, STRESS), "Critical stress": (fcr, STRESS)}
    if lam > 0.71 * root:  # E4 applies (E5); on the gross area, Fcr per E4 (E7: E3 only)
        xo = math.sqrt(2) * (x_bar - p["t"] / 2)
        ro2 = xo**2 + (iw + iz) / p["A"]  # E4-9
        h = 1 - xo**2 / ro2  # E4-8
        fez = (math.pi**2 * E * p["Cw"] / lc**2 + G * p["J"]) / (p["A"] * ro2)  # E4-7
        ftb = e4_3(euler(lc, rw), fez, h)  # E4-3, the major principal axis is the symmetric one
        if fcr_e3(fy, ftb) * p["A"] < pn:
            fcr = fcr_e3(fy, ftb)
            pn, eq = fcr * p["A"], "E3-1 (E4-3 flexural-torsional)"
            steps = {"Elastic buckling": (ftb, STRESS), "Critical stress": (fcr, STRESS)}
    steps["Nominal strength"] = (pn, FORCE)
    return Expected(pn, eq, FORCE, steps)


def _angle_flexure(p: dict[str, float], fy: float, lb: float, cb: float = 1.0) -> Expected:
    """F10 about a geometric axis, no lateral-torsional restraint, toe in compression."""
    b, t = p["b"], p["t"]
    my = 0.8 * fy * p["Sx"]  # F10.2(b)(ii): 0.80 of the geometric yield moment
    candidates = [(1.5 * my, "F10-1 yielding")]  # F10-1
    if lb > 0:
        mcr = 0.58 * E * b**4 * t * cb / lb**2 * (math.sqrt(1 + 0.88 * (lb * t / b**2) ** 2) - 1)
        if my / mcr <= 1:  # F10-5a above, F10-2 here
            candidates.append(
                (min((1.92 - 1.17 * math.sqrt(my / mcr)) * my, 1.5 * my), "F10-2 LTB")
            )
        else:
            candidates.append(((0.92 - 0.17 * mcr / my) * mcr, "F10-3 LTB"))
    lam, root = b / t, math.sqrt(E / fy)
    sc = 0.8 * p["Sx"]  # F10.3: Sc = 0.80 of the geometric modulus
    if 0.54 * root < lam <= 0.91 * root:
        candidates.append((fy * sc * (2.43 - 1.72 * lam / root), "F10-6 leg local buckling"))
    elif lam > 0.91 * root:
        candidates.append((0.71 * E / lam**2 * sc, "F10-7 leg local buckling"))  # F10-7, F10-8
    mn, eq = min(candidates)
    return Expected(
        mn, eq, MOMENT, {"Yield moment": (my, MOMENT), "Nominal strength": (mn, MOMENT)}
    )


def _angle_shear(p: dict[str, float], fy: float) -> Expected:
    c = cv2(p["b"] / p["t"], 1.2, fy)  # G3: h/tw = b/t, kv = 1.2
    vn = 0.6 * fy * p["b"] * p["t"] * c  # G3-1
    steps = {
        "Leg area": (p["b"] * p["t"], AREA),
        "Shear coefficient": (c, RATIO),
        "G3-1": (vn, FORCE),
    }
    return Expected(vn, f"G3-1 (Cv2 = {c:.3f})", FORCE, steps)


ANGLE_CASES = [
    Case("L E3 z", "L4X4X1/2", "compression", 36, {"length_x": 6 * FT, "length_y": 6 * FT},
         lambda: _angle_compression(L4X4X1_2, 36.0, 6 * FT)),
    Case("L E7 slender, E3 Fcr", "L8X8X1/2", "compression", 50,
         {"length_x": 6 * FT, "length_y": 6 * FT},
         lambda: _angle_compression(L8X8X1_2, 50.0, 6 * FT)),
    Case("L E4-3 (b/t > 0.71 sqrt(E/Fy))", "L6X6X5/16", "compression", 50,
         {"length_x": 3 * FT, "length_y": 3 * FT},
         lambda: _angle_compression(L6X6X5_16, 50.0, 3 * FT)),
    Case("L F10-1", "L4X4X1/2", "flexure_major", 36, {"unbraced": 0.0},
         lambda: _angle_flexure(L4X4X1_2, 36.0, 0.0)),
    Case("L F10-2", "L4X4X1/2", "flexure_major", 36, {"unbraced": 20 * FT, "cb": 1.0},
         lambda: _angle_flexure(L4X4X1_2, 36.0, 20 * FT)),
    Case("L F10-3", "L3X3X1/4", "flexure_minor", 36, {"unbraced": 60 * FT, "cb": 1.0},
         lambda: _angle_flexure(L3X3X1_4, 36.0, 60 * FT)),
    Case("L F10-6", "L6X6X3/8", "flexure_major", 50, {"unbraced": 0.0},
         lambda: _angle_flexure(L6X6X3_8, 50.0, 0.0)),
    Case("L F10-7", "L6X6X5/16", "flexure_major", 70, {"unbraced": 0.0},
         lambda: _angle_flexure(L6X6X5_16, 70.0, 0.0)),
    Case("L G3", "L4X4X1/2", "shear_major", 36, {"length": 10 * FT},
         lambda: _angle_shear(L4X4X1_2, 36.0)),
]  # fmt: skip


# ──────────────────────────── rectangular HSS ────────────────────────────
def _hss_flexure(
    p: dict[str, float], fy: float, lb: float, cb: float = 1.0, *, minor: bool = False
) -> Expected:
    """F7 about the major axis (or the minor one), t = 0.93 tnom (B4.2), flats = side - 3t."""
    t = 0.93 * p["tnom"]
    depth, width = (p["B"], p["H"]) if minor else (p["H"], p["B"])
    z, s, inertia = (p["Zy"], p["Sy"], p["Iy"]) if minor else (p["Zx"], p["Sx"], p["Ix"])
    b, h = width - 3 * t, depth - 3 * t  # compression flange and web flats (B4.1b(d))
    root = math.sqrt(E / fy)
    mp = fy * z  # F7-1
    candidates = [(mp, "F7-1 yielding")]
    lam_f, lam_w = b / t, h / t
    if 1.12 * root < lam_f <= 1.40 * root:
        mn = mp - (mp - fy * s) * (3.57 * lam_f / root - 4.0)  # F7-2
        candidates.append((min(mn, mp), "F7-2 flange local buckling"))
    elif lam_f > 1.40 * root:
        be = min(b, 1.92 * t * root * (1 - 0.38 / lam_f * root))  # F7-4
        lost = (b - be) * t
        arm = (depth - t) / 2  # from the centroid to the mid-thickness of the flange
        shift = lost * arm / (p["A"] - lost)  # the neutral axis moves away from that flange
        i_e = inertia - (b - be) * t**3 / 12 - lost * arm**2 - (p["A"] - lost) * shift**2
        se = i_e / (depth / 2 + shift)  # to the compression fibre
        candidates.append((fy * se, "F7-3 flange local buckling"))  # F7-3
    if 2.42 * root < lam_w <= 5.70 * root:
        mn = mp - (mp - fy * s) * (0.305 * lam_w / root - 0.738)  # F7-6
        candidates.append((min(mn, mp), "F7-6 web local buckling"))
    if lb > 0 and not minor and p["H"] > p["B"]:
        ja = math.sqrt(p["J"] * p["A"])
        lp = 0.13 * E * p["ry"] * ja / mp  # F7-12
        lr = 2 * E * p["ry"] * ja / (0.7 * fy * s)  # F7-13
        if lp < lb <= lr:
            mn = cb * (mp - (mp - 0.7 * fy * s) * (lb - lp) / (lr - lp))  # F7-10
            candidates.append((min(mn, mp), "F7-10 LTB"))
        elif lb > lr:
            candidates.append((min(2 * E * cb * ja / (lb / p["ry"]), mp), "F7-11 LTB"))  # F7-11
    mn, eq = min(candidates)
    steps = {
        "Plastic moment": (mp, MOMENT),
        "Flange slenderness": (lam_f, RATIO),
        "Web slenderness": (lam_w, RATIO),
        "Nominal strength": (mn, MOMENT),
    }
    return Expected(mn, eq, MOMENT, steps)


def _hss_compression(p: dict[str, float], fy: float, lc: float) -> Expected:
    t = 0.93 * p["tnom"]
    fe, which = min((euler(lc, p["rx"]), "E3-4 about x"), (euler(lc, p["ry"]), "E3-4 about y"))
    fcr = fcr_e3(fy, fe)
    lr = 1.40 * math.sqrt(E / fy)  # Table B4.1a case 6
    b, h = p["B"] - 3 * t, p["H"] - 3 * t
    b_e = be_e7(b, b / t, lr, 0.20, 1.38, fy, fcr)  # Table E7.1 (b)
    h_e = be_e7(h, h / t, lr, 0.20, 1.38, fy, fcr)
    ae = p["A"] - 2 * (b - b_e) * t - 2 * (h - h_e) * t
    eq = f"E7-1 ({which}, effective area)" if ae < p["A"] else f"E3-1 ({which})"
    steps = {"Elastic buckling": (fe, STRESS), "Critical stress": (fcr, STRESS)}
    if ae < p["A"]:
        steps["Effective area"] = (ae, AREA)
    steps["Nominal strength"] = (fcr * ae, FORCE)
    return Expected(fcr * ae, eq, FORCE, steps)


def _hss_shear(p: dict[str, float], fy: float, *, minor: bool = False) -> Expected:
    t = 0.93 * p["tnom"]
    h = (p["B"] if minor else p["H"]) - 3 * t  # G4: h = outside dimension - 3t
    c = cv2(h / t, 5.0, fy)  # kv = 5
    vn = 0.6 * fy * 2 * h * t * c  # G4-1, Aw = 2ht
    steps = {"Web area": (2 * h * t, AREA), "Shear coefficient": (c, RATIO), "G4-1": (vn, FORCE)}
    return Expected(vn, f"G4-1 (Cv2 = {c:.3f})", FORCE, steps)


def _hss_lp_lr(p: dict[str, float], fy: float) -> tuple[float, float]:
    ja = math.sqrt(p["J"] * p["A"])
    return 0.13 * E * p["ry"] * ja / (fy * p["Zx"]), 2 * E * p["ry"] * ja / (0.7 * fy * p["Sx"])


_HSS_LP, _HSS_LR = _hss_lp_lr(HSS12X4X3_16, 50.0)

RECT_HSS_CASES = [
    Case("HSS F7-1", "HSS12X6X1/2", "flexure_major", 50, {"unbraced": 0.0},
         lambda: _hss_flexure(HSS12X6X1_2, 50.0, 0.0)),
    Case("HSS F7-2", "HSS8X8X1/4", "flexure_major", 50, {"unbraced": 0.0},
         lambda: _hss_flexure(HSS8X8X1_4, 50.0, 0.0)),
    Case("HSS F7-3", "HSS10X10X1/4", "flexure_major", 50, {"unbraced": 0.0},
         lambda: _hss_flexure(HSS10X10X1_4, 50.0, 0.0)),
    Case("HSS F7-3 minor axis", "HSS12X4X3/16", "flexure_minor", 50, {"unbraced": 0.0},
         lambda: _hss_flexure(HSS12X4X3_16, 50.0, 0.0, minor=True)),
    Case("HSS F7-6", "HSS12X4X3/16", "flexure_major", 50, {"unbraced": 0.0},
         lambda: _hss_flexure(HSS12X4X3_16, 50.0, 0.0)),
    Case("HSS F7-10", "HSS12X4X3/16", "flexure_major", 50,
         {"unbraced": 0.5 * (_HSS_LP + _HSS_LR), "cb": 1.0},
         lambda: _hss_flexure(HSS12X4X3_16, 50.0, 0.5 * (_HSS_LP + _HSS_LR))),
    Case("HSS F7-11", "HSS12X4X3/16", "flexure_major", 50,
         {"unbraced": 1.2 * _HSS_LR, "cb": 1.1},
         lambda: _hss_flexure(HSS12X4X3_16, 50.0, 1.2 * _HSS_LR, 1.1)),
    Case("HSS E3", "HSS12X6X1/2", "compression", 50, {"length_x": 15 * FT, "length_y": 15 * FT},
         lambda: _hss_compression(HSS12X6X1_2, 50.0, 15 * FT)),
    Case("HSS E7 slender walls", "HSS12X4X3/16", "compression", 50,
         {"length_x": 8 * FT, "length_y": 8 * FT},
         lambda: _hss_compression(HSS12X4X3_16, 50.0, 8 * FT)),
    Case("HSS G4 G2-9", "HSS12X6X1/2", "shear_minor", 50, {"length": 10 * FT},
         lambda: _hss_shear(HSS12X6X1_2, 50.0, minor=True)),
    Case("HSS G4 G2-10", "HSS12X4X3/16", "shear_major", 50, {"length": 10 * FT},
         lambda: _hss_shear(HSS12X4X3_16, 50.0)),
    Case("HSS G4 G2-11", "HSS12X4X3/16", "shear_major", 70, {"length": 10 * FT},
         lambda: _hss_shear(HSS12X4X3_16, 70.0)),
]  # fmt: skip


# ──────────────────────────── round HSS and pipe ────────────────────────────
def _round_flexure(p: dict[str, float], fy: float) -> Expected:
    ratio = p["D"] / (0.93 * p["tnom"])
    if ratio <= 0.07 * E / fy:  # Table B4.1b case 20
        mn, eq = fy * p["Z"], "F8-1 yielding"  # F8-1
    elif ratio <= 0.31 * E / fy:
        mn, eq = min(fy * p["Z"], (0.021 * E / ratio + fy) * p["S"]), "F8-2 local buckling"
    else:
        mn, eq = min(fy * p["Z"], 0.33 * E / ratio * p["S"]), "F8-3 local buckling"  # F8-3, F8-4
    return Expected(
        mn, eq, MOMENT, {"Slenderness": (ratio, RATIO), "Nominal strength": (mn, MOMENT)}
    )


def _round_compression(p: dict[str, float], fy: float, lc: float) -> Expected:
    ratio = p["D"] / (0.93 * p["tnom"])
    fe = euler(lc, p["r"])
    fcr = fcr_e3(fy, fe)
    ae = p["A"]  # E7-6
    if ratio > 0.11 * E / fy:
        ae = min(p["A"], (0.038 * E / (fy * ratio) + 2 / 3) * p["A"])  # E7-7
    eq = "E7-1 (E3-4, effective area)" if ae < p["A"] else "E3-1 (E3-4)"
    steps = {"Elastic buckling": (fe, STRESS), "Critical stress": (fcr, STRESS)}
    return Expected(fcr * ae, eq, FORCE, steps)


def _round_shear(p: dict[str, float], fy: float, length: float) -> Expected:
    t = 0.93 * p["tnom"]
    ratio = p["D"] / t
    lv = length / 2  # the check's assumption: zero shear at mid-span
    fcr_a = 1.60 * E / (math.sqrt(lv / p["D"]) * ratio**1.25)  # G5-2a
    fcr_b = 0.78 * E / ratio**1.5  # G5-2b
    fcr = min(max(fcr_a, fcr_b), 0.6 * fy)
    vn = fcr * p["A"] / 2  # G5-1
    steps = {
        "Slenderness": (ratio, RATIO),
        "Shear length": (lv, LENGTH),
        "Critical stress": (fcr, STRESS),
        "G5-1": (vn, FORCE),
    }
    return Expected(vn, "G5-1", FORCE, steps)


ROUND_CASES = [
    Case("Pipe F8-1", "Pipe10STD", "flexure_major", 50, {"unbraced": 0.0},
         lambda: _round_flexure(PIPE10STD, 50.0)),
    Case("HSS_R F8-2", "HSS20.000X0.250", "flexure_major", 50, {"unbraced": 0.0},
         lambda: _round_flexure(HSS20X0_250, 50.0)),
    Case("HSS_R F8-3", "HSS20.000X0.250", "flexure_minor", 110, {"unbraced": 0.0},
         lambda: _round_flexure(HSS20X0_250, 110.0)),
    Case("Pipe E7-6", "Pipe10STD", "compression", 50, {"length_x": 20 * FT, "length_y": 20 * FT},
         lambda: _round_compression(PIPE10STD, 50.0, 20 * FT)),
    Case("HSS_R E7-7", "HSS20.000X0.250", "compression", 50,
         {"length_x": 20 * FT, "length_y": 20 * FT},
         lambda: _round_compression(HSS20X0_250, 50.0, 20 * FT)),
    Case("HSS_R G5 0.6 Fy", "HSS20.000X0.250", "shear_major", 50, {"length": 10 * FT},
         lambda: _round_shear(HSS20X0_250, 50.0, 10 * FT)),
    Case("HSS_R G5-2a", "HSS20.000X0.250", "shear_major", 50, {"length": 1480.0},
         lambda: _round_shear(HSS20X0_250, 50.0, 1480.0)),
    Case("HSS_R G5-2b", "HSS20.000X0.250", "shear_minor", 50, {"length": 2000.0},
         lambda: _round_shear(HSS20X0_250, 50.0, 2000.0)),
]  # fmt: skip

CASES = CHANNEL_CASES + TEE_CASES + ANGLE_CASES + RECT_HSS_CASES + ROUND_CASES


@pytest.mark.parametrize("units", FAMILIES, ids=lambda u: u.name)
@pytest.mark.parametrize("case", CASES, ids=lambda c: c.id)
def test_strength_matches_the_clauses(case: Case, units: UnitSystem) -> None:
    assert _compare(case, units) < REL


def test_each_limit_state_governs_at_least_once() -> None:
    """The cases above reach every equation the module can report as governing."""
    governing = {case.expected().equation.split(" (")[0].split(" ")[0] for case in CASES}
    governing |= {case.expected().equation for case in CASES}
    for label in (
        "F2-1", "F2-2", "F2-3", "F6-1", "F6-2", "F9-13", "F9-16", "F10-1", "F10-2", "F10-3",
        "F10-6", "F10-7", "F7-1", "F7-2", "F7-3", "F7-6", "F7-10", "F7-11", "F8-1", "F8-2",
        "F8-3", "G2-1", "G3-1", "G4-1", "G5-1", "G6-1", "E3-1", "E7-1",
        "E7-1 (E4-3 flexural-torsional, effective area)", "E3-1 (E4-3 flexural-torsional)",
        "E3-1 (E3-4 about y)", "E3-1 (E3-4 about x)", "E3-1 (E3-4 about z)",
        "E7-1 (E3-4 about z, effective area)", "E7-1 (E3-4, effective area)", "E3-1 (E3-4)",
    ):  # fmt: skip
        assert label in governing, label


# ──────────────────────────── regime boundaries, both sides, every unit system ────────────────────────────
def _fy_at(limit_coefficient: float, ratio: float) -> float:
    """The Fy at which ``ratio = coefficient sqrt(E/Fy)``."""
    return E * (limit_coefficient / ratio) ** 2


_C_WEB = (C10X15_3["d"] - 2 * C10X15_3["tf"]) / C10X15_3["tw"]
_L516 = L6X6X5_16["b"] / L6X6X5_16["t"]
_T8 = 0.93 * 0.25
_HSS8_FLAT = (8.0 - 3 * _T8) / _T8
_PIPE_DT = PIPE10STD["D"] / (0.93 * PIPE10STD["tnom"])
_HSS20_DT = HSS20X0_250["D"] / (0.93 * HSS20X0_250["tnom"])
_LR_BOUND = _channel_lp_lr(50.0)[1]


def _boundary_cases(side: float) -> list[Case]:
    """Cases 1e-6 on one side (``side`` = -1 below, +1 above) of a limit."""
    f = 1.0 + side * 1e-6
    fy_cv1 = 5.34 * E * (1.10 / _C_WEB) ** 2 * f  # G2.1(b): h/tw = 1.10 sqrt(kv E/Fy)
    fy_e4 = _fy_at(0.71, _L516) * f  # E5: b/t = 0.71 sqrt(E/Fy)
    fy_f10 = _fy_at(0.91, _L516) * f  # F10.3: b/t = 0.91 sqrt(E/Fy)
    fy_f7 = _fy_at(1.12, _HSS8_FLAT) * f  # F7.2: b/t = 1.12 sqrt(E/Fy)
    fy_f8 = 0.07 * E / _PIPE_DT * f  # F8.2: D/t = 0.07 E/Fy
    fy_e7 = 0.11 * E / _HSS20_DT * f  # E7.2: D/t = 0.11 E/Fy
    fy_hss_lam_r = _fy_at(1.40, _HSS8_FLAT) * f  # F7.2: b/t = 1.40 sqrt(E/Fy)
    return [
        Case("G2.1(b) Cv1", "C10X15.3", "shear_major", fy_cv1, {"length": 10 * FT},
             lambda: _channel_shear_major(fy_cv1)),
        Case("F2 Lr", "C10X15.3", "flexure_major", 50, {"unbraced": _LR_BOUND * f, "cb": 1.0},
             lambda: _channel_f2(_LR_BOUND * f, 1.0)),
        Case("E5 0.71", "L6X6X5/16", "compression", fy_e4, {"length_x": 2 * FT, "length_y": 2 * FT},
             lambda: _angle_compression(L6X6X5_16, fy_e4, 2 * FT)),
        Case("F10 0.91", "L6X6X5/16", "flexure_major", fy_f10, {"unbraced": 0.0},
             lambda: _angle_flexure(L6X6X5_16, fy_f10, 0.0)),
        Case("F7 1.12", "HSS8X8X1/4", "flexure_major", fy_f7, {"unbraced": 0.0},
             lambda: _hss_flexure(HSS8X8X1_4, fy_f7, 0.0)),
        Case("F7 1.40", "HSS8X8X1/4", "flexure_major", fy_hss_lam_r, {"unbraced": 0.0},
             lambda: _hss_flexure(HSS8X8X1_4, fy_hss_lam_r, 0.0)),
        Case("F8 0.07", "Pipe10STD", "flexure_major", fy_f8, {"unbraced": 0.0},
             lambda: _round_flexure(PIPE10STD, fy_f8)),
        Case("E7 0.11", "HSS20.000X0.250", "compression", fy_e7,
             {"length_x": 10 * FT, "length_y": 10 * FT},
             lambda: _round_compression(HSS20X0_250, fy_e7, 10 * FT)),
    ]  # fmt: skip


#: The governing equation on each side of each limit, (below, above).
BOUNDARY_EQUATIONS = {
    "G2.1(b) Cv1": ("G2-1 (Cv1 = 1.000)", "G2-1 (Cv1 = 1.000)"),
    "F2 Lr": ("F2-2 inelastic LTB", "F2-3 elastic LTB"),
    # A higher Fy lowers 0.71 sqrt(E/Fy) below b/t: E4 then applies (E5) and governs.
    "E5 0.71": ("E7-1 (E3-4 about z, effective area)", "E3-1 (E4-3 flexural-torsional)"),
    "F10 0.91": ("F10-6 leg local buckling", "F10-7 leg local buckling"),
    # F7-2 starts at Mp (3.57 x 1.12 - 4.0 = -0.0016, capped at Mp): yielding on both sides.
    "F7 1.12": ("F7-1 yielding", "F7-1 yielding"),
    "F7 1.40": ("F7-2 flange local buckling", "F7-3 flange local buckling"),
    "F8 0.07": ("F8-1 yielding", "F8-2 local buckling"),
    "E7 0.11": ("E3-1 (E3-4)", "E3-1 (E3-4)"),
}


@pytest.mark.parametrize("units", ALL_SYSTEMS, ids=lambda u: u.name)
@pytest.mark.parametrize("side", (-1.0, 1.0), ids=("below", "above"))
def test_limits_classify_alike_in_every_unit_system(side: float, units: UnitSystem) -> None:
    for case in _boundary_cases(side):
        want = BOUNDARY_EQUATIONS[case.id][0 if side < 0 else 1]
        # The written-out calculation lands on the same side as the table says...
        assert case.expected().equation == want, case.id
        # ...and so does the application, with the same numbers, in every system.
        assert _compare(case, units) < REL


# ──────────────────────────── member ratios and what the check says it leaves out ────────────────────────────
def _ratio_case(name: str) -> dict[str, Any]:
    """Lengths, demands (kip, kip-in) and the expected strengths of one member check."""
    lc, lb = 8 * FT, 8 * FT
    fy = {"L4X4X1/2": 36.0}.get(name, 50.0)
    if name == "C10X15.3":
        pc = _channel_compression(lc, lc, fy).nominal
        mcx = _channel_f2(lb, 1.0, fy).nominal
        mcy = _channel_f6(fy).nominal
        vx, vy = _channel_shear_major(fy).nominal, _channel_shear_minor(fy).nominal
    elif name == "WT8X13":
        pc = _tee_compression(WT8X13, fy, lc, lc).nominal
        mcx = _tee_f9(WT8X13, fy, lb).nominal
        mcy = _tee_minor(WT8X13, fy).nominal
        vx, vy = _tee_shear(WT8X13, fy).nominal, _tee_shear_minor(WT8X13, fy).nominal
    elif name == "L4X4X1/2":
        pc = _angle_compression(L4X4X1_2, fy, lc).nominal
        mcx = mcy = _angle_flexure(L4X4X1_2, fy, lb).nominal
        vx = vy = _angle_shear(L4X4X1_2, fy).nominal
    elif name == "HSS12X4X3/16":
        pc = _hss_compression(HSS12X4X3_16, fy, lc).nominal
        mcx = _hss_flexure(HSS12X4X3_16, fy, lb).nominal
        mcy = _hss_flexure(HSS12X4X3_16, fy, lb, minor=True).nominal
        vx = _hss_shear(HSS12X4X3_16, fy).nominal
        vy = _hss_shear(HSS12X4X3_16, fy, minor=True).nominal
    else:
        pc = _round_compression(HSS20X0_250, fy, lc).nominal
        mcx = mcy = _round_flexure(HSS20X0_250, fy).nominal
        vx = vy = _round_shear(HSS20X0_250, fy, lc).nominal
    return {"fy": fy, "lc": lc, "lb": lb, "pc": pc, "mcx": mcx, "mcy": mcy, "vx": vx, "vy": vy}


@pytest.mark.parametrize("units", FAMILIES, ids=lambda u: u.name)
@pytest.mark.parametrize(
    "name", ["C10X15.3", "WT8X13", "L4X4X1/2", "HSS12X4X3/16", "HSS20.000X0.250"]
)
def test_member_ratios_and_h1_interaction(name: str, units: UnitSystem) -> None:
    """``check_member``: each ratio is demand / (phi Rn) and H1-1a or H1-1b combines them."""
    x = _ratio_case(name)
    # Demands as fractions of the available strengths, so both H1 branches get exercised.
    p_frac = 0.35 if name != "HSS20.000X0.250" else 0.1
    pu, mux, muy = p_frac * PHI * x["pc"], 0.3 * PHI * x["mcx"], 0.2 * PHI * x["mcy"]
    vux, vuy = 0.5 * PHI * x["vx"], 0.25 * PHI * x["vy"]
    fs, ls = force_scale(SOURCE, units), length_scale(SOURCE, units)
    ss = stress_scale(SOURCE, units)
    check = check_member(
        shape_in_units(name, units),
        Steel(Fy=x["fy"] * ss, E=E * ss, G=G * ss),
        "LRFD",
        Demand(
            axial=-pu * fs,
            moment_major=mux * fs * ls,
            moment_minor=muy * fs * ls,
            shear_major=vux * fs,
            shear_minor=vuy * fs,
        ),
        length_x=x["lc"] * ls,
        length_y=x["lc"] * ls,
        length_ltb=x["lb"] * ls,
    )
    p = pu / (PHI * x["pc"])
    m = mux / (PHI * x["mcx"]) + muy / (PHI * x["mcy"])
    h1 = p + 8 / 9 * m if p >= 0.2 else p / 2 + m  # H1-1a / H1-1b
    assert check.ratios["Compression"] == pytest.approx(p, rel=REL)
    assert check.ratios["Major flexure"] == pytest.approx(0.3, rel=REL)
    assert check.ratios["Minor flexure"] == pytest.approx(0.2, rel=REL)
    assert check.ratios["Major shear"] == pytest.approx(0.5, rel=REL)
    assert check.ratios["Minor shear"] == pytest.approx(0.25, rel=REL)
    assert check.ratios["P-M interaction"] == pytest.approx(h1, rel=REL)
    assert check.equations["P-M interaction"] == ("H1-1a" if p >= 0.2 else "H1-1b")
    # What the check does not evaluate is said with the ratio.
    assert TORSION_NOTE in check.notes
    if name == "L4X4X1/2":
        assert ANGLE_FLEXURE_NOTE in check.notes
        assert "principal-axis bending" in ANGLE_FLEXURE_NOTE and "H2" in ANGLE_FLEXURE_NOTE
    if name == "WT8X13":
        assert TEE_MINOR_NOTE in check.notes


def test_unequal_leg_angles_are_not_checked_and_say_why() -> None:
    """An unequal-leg angle is refused with the reason, never given a ratio."""
    for units in FAMILIES:
        with pytest.raises(ValueError, match=r"unequal legs: its flexure about the principal axes"):
            shape_in_units("L6X4X1/2", units)


def test_only_the_slender_hss_web_note_is_left_for_f7_7() -> None:
    """No HSS of the table reaches h/t > 5.70 sqrt(E/Fy) at Fy = 50 ksi (F7.3 User Note)."""
    hss = shape_in_units("HSS12X4X3/16", UnitSystem.US_IN_KIP)
    strength = hss.flexure_major(Steel(Fy=50.0, E=E, G=G), "LRFD", unbraced=0.0)
    assert not any("F7-7" in note for note in strength.notes)
    steep = hss.flexure_major(Steel(Fy=250.0, E=E, G=G), "LRFD", unbraced=0.0)  # artificial Fy
    h_over_t = (12.0 - 3 * 0.93 * 0.1875) / (0.93 * 0.1875)
    assert h_over_t > 5.70 * math.sqrt(E / 250.0)
    assert any("F7-7 and F7-8 not covered" in note for note in steep.notes)
