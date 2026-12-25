"""AISC 360-22 and 360-16 available strengths of steel members.

The equations of *Specification for Structural Steel Buildings* (ANSI/AISC
360) a frame check needs. ``Steel.edition`` says which edition: the default is
360-22, and 360-16 keeps what a project checked with it had. This module holds the doubly symmetric I-shapes
(W, M, S and HP families), the common pieces (factors, buckling stress,
effective width, interaction) and :func:`check_member`, which works on any
shape following :class:`SteelShape`; channels, tees, angles and HSS are in
:mod:`core.design.aisc360_shapes`. For the I-shapes:

* **D2** tension, yielding of the gross section and, when the caller supplies
  a net area and shear-lag factor, rupture of the effective net section;
* **E3 / E4 / E7** compression: flexural buckling about both axes, torsional
  buckling (E4, doubly symmetric; about an offset bracing point, E4-10 of
  360-22), with the effective area of slender elements (E7);
* **F2 / F3** major-axis flexure of a compact web: yielding,
  lateral-torsional buckling with ``Cb``, and flange local buckling;
* **F4 / F5** major-axis flexure of a noncompact or slender web: the four
  limit states of F4 or F5, including the web plastification and bending
  strength reduction factors;
* **F6** minor-axis flexure;
* **G2.1 / G6** shear along the web and the flanges;
* **H1-1** interaction of axial force and biaxial flexure.

Every function works in one consistent unit system (the project's): the
shape's properties are scaled once by the caller. ``h``, the clear web height,
is taken as ``d - 2 tf`` (the table carries no ``k``), slightly conservative.

LRFD uses the resistance factors φ, ASD the safety factors Ω (``φ Rn`` and
``Rn / Ω``). No Qt, no OpenSees.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

from opensees_studio.core.design import aisc360_torsion
from opensees_studio.core.design.calc import CalcStep, LimitStateCheck
from opensees_studio.core.design.stability import b1, pe1, tau_b
from opensees_studio.core.number_format import format_number

Method = Literal["LRFD", "ASD"]

EDITION_16 = "AISC 360-16"
EDITION_22 = "AISC 360-22"
Edition = Literal["AISC 360-16", "AISC 360-22"]


def aisc_edition(code: str) -> Edition:
    """The AISC 360 edition of a design code setting; 360-22 for any other code."""
    return "AISC 360-16" if code == EDITION_16 else "AISC 360-22"


#: Families checked with the doubly symmetric I-shape provisions.
I_SHAPE_FAMILIES = frozenset({"W", "M", "S", "HP"})

#: What the shear check of every shape family leaves out: a line model's demand
#: carries no torque, so the ratios never include torsion (360-22 checks an HSS's
#: torsion, H3).
TORSION_NOTE = "Torsion (H3) is not checked."

#: Resistance factor φ and safety factor Ω per limit state (the same in 360-16 and 360-22).
FACTORS: dict[str, tuple[float, float]] = {
    "tension": (0.90, 1.67),
    "tension_rupture": (0.75, 2.00),
    "compression": (0.90, 1.67),
    "flexure": (0.90, 1.67),
    "shear": (0.90, 1.67),
    "shear_rolled": (1.00, 1.50),  # G2.1(a): rolled I-shapes with a stocky web
}


@dataclass(frozen=True)
class IShape:
    """Section properties of a doubly symmetric I-shape, in consistent units."""

    name: str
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

    @property
    def h(self) -> float:
        """Clear web height, taken as ``d - 2 tf``."""
        return self.d - 2.0 * self.tf

    @property
    def ho(self) -> float:
        """Distance between the flange centroids."""
        return self.d - self.tf

    @property
    def rts(self) -> float:
        """Effective radius of gyration for lateral-torsional buckling (F2-7)."""
        return math.sqrt(math.sqrt(self.Iy * self.Cw) / self.Sx)

    @property
    def flange_ratio(self) -> float:
        return self.bf / (2.0 * self.tf)

    @property
    def web_ratio(self) -> float:
        return self.h / self.tw

    @property
    def c(self) -> float:
        """The ``c`` of F2-8a: 1 for a doubly symmetric I-shape."""
        return 1.0

    # The SteelShape protocol: the limit states of this family.
    def tension(self, steel: Steel, method: Method) -> Strength:
        return tension(self, steel, method)

    def compression(
        self,
        steel: Steel,
        method: Method,
        *,
        length_x: float,
        length_y: float,
        k_x: float = 1.0,
        k_y: float = 1.0,
        torsion: TorsionalBracing | None = None,
    ) -> Strength:
        return compression(
            self,
            steel,
            method,
            length_x=length_x,
            length_y=length_y,
            k_x=k_x,
            k_y=k_y,
            torsion=torsion,
        )

    def flexure_major(
        self, steel: Steel, method: Method, *, unbraced: float, cb: float = 1.0
    ) -> Strength:
        return flexure_major(self, steel, method, unbraced=unbraced, cb=cb)

    def flexure_minor(
        self, steel: Steel, method: Method, *, unbraced: float, cb: float = 1.0
    ) -> Strength:
        return flexure_minor(self, steel, method)

    def shear_major(self, steel: Steel, method: Method, *, length: float) -> Strength:
        strength = shear_major(self, steel, method)
        return Strength(
            strength.nominal,
            strength.available,
            strength.equation,
            (*strength.notes, TORSION_NOTE),
            strength.steps,
        )

    def shear_minor(self, steel: Steel, method: Method, *, length: float) -> Strength:
        return shear_minor(self, steel, method)


@dataclass(frozen=True)
class BuiltUpIShape(IShape):
    """A doubly symmetric I-shape welded from plates (a built-up column or plate girder).

    It is checked like a rolled I-shape with what AISC 360 sets apart for built-up
    sections: the flange slenderness limits take ``kc = 4 / sqrt(h/tw)`` (Table
    B4.1a case 2, B4.1b case 11), and web shear has no rolled-shape exception
    and takes transverse stiffeners at ``stiffener_spacing`` (G2.1).
    """

    stiffener_spacing: float | None = None
    """Clear distance a between transverse web stiffeners; None = unstiffened."""

    @property
    def kc(self) -> float:
        """Table B4.1 note: ``kc = 4 / sqrt(h/tw)``, between 0.35 and 0.76."""
        return min(max(4.0 / math.sqrt(self.h / self.tw), 0.35), 0.76)


@dataclass(frozen=True)
class Steel:
    """Material of the check (yield and ultimate stress, Young's and shear moduli) and
    the edition of AISC 360 its strengths follow."""

    Fy: float
    E: float
    G: float
    Fu: float | None = None
    edition: Edition = "AISC 360-22"


@dataclass(frozen=True)
class TorsionalBracing:
    """How an I-shaped column is held against twist, when not by its minor-axis braces."""

    length: float
    """Lcz: effective length between the points braced against twist."""
    offset: float = 0.0
    """ya: distance from the shear centre to the minor-axis lateral braces, along the web
    (E4(d) of 360-22; not read under 360-16)."""


@dataclass(frozen=True)
class Strength:
    """One available strength: the nominal value, the factor and the governing equation."""

    nominal: float
    available: float
    equation: str
    notes: tuple[str, ...] = ()
    steps: tuple[CalcStep, ...] = ()


def _step(label: str, formula: str, substitution: str, value: float) -> CalcStep:
    return CalcStep(label, formula, substitution, value)


def _available(nominal: float, kind: str, method: Method) -> float:
    phi, omega = FACTORS[kind]
    return phi * nominal if method == "LRFD" else nominal / omega


# ──────────────────────────── classification ────────────────────────────
@dataclass(frozen=True)
class Slenderness:
    """Width-to-thickness ratios against the limits of Table B4.1."""

    flange: float
    web: float
    flange_compression_limit: float
    web_compression_limit: float
    flange_compact: float
    flange_noncompact: float
    web_compact: float
    web_noncompact: float

    @property
    def slender_in_compression(self) -> bool:
        return self.flange > self.flange_compression_limit or self.web > self.web_compression_limit

    @property
    def flange_class(self) -> str:
        if self.flange <= self.flange_compact:
            return "compact"
        return "noncompact" if self.flange <= self.flange_noncompact else "slender"

    @property
    def web_class(self) -> str:
        if self.web <= self.web_compact:
            return "compact"
        return "noncompact" if self.web <= self.web_noncompact else "slender"


def slenderness(shape: IShape, steel: Steel) -> Slenderness:
    """Table B4.1a (compression, cases 1 and 5) and B4.1b (major-axis flexure, cases 10 and 15).

    A built-up shape's flanges take cases 2 and 11 instead: ``0.64 sqrt(kc E/Fy)``
    in compression and ``0.95 sqrt(kc E/FL)`` in major-axis flexure, with
    ``FL = 0.7 Fy`` for a doubly symmetric section. Minor-axis flexure (F6) has
    its own limits, case 13 (:func:`flexure_minor`).
    """
    root = math.sqrt(steel.E / steel.Fy)
    flange_compression = 0.56 * root
    flange_noncompact = 1.0 * root
    if isinstance(shape, BuiltUpIShape):
        kc = shape.kc
        flange_compression = 0.64 * math.sqrt(kc * steel.E / steel.Fy)
        flange_noncompact = 0.95 * math.sqrt(kc * steel.E / (0.7 * steel.Fy))
    return Slenderness(
        flange=shape.flange_ratio,
        web=shape.web_ratio,
        flange_compression_limit=flange_compression,
        web_compression_limit=1.49 * root,
        flange_compact=0.38 * root,
        flange_noncompact=flange_noncompact,
        web_compact=3.76 * root,
        web_noncompact=5.70 * root,
    )


# ──────────────────────────── tension and compression ────────────────────────────
def tension(
    shape: IShape,
    steel: Steel,
    method: Method,
    *,
    net_area: float | None = None,
    shear_lag: float = 1.0,
) -> Strength:
    """D2: yielding in the gross section, and rupture when a net area is given.

    D2-1 is ``Pn = Fy Ag``. D2-2 is ``Pn = Fu Ae`` with ``Ae = U An``; the
    caller supplies the net area and the shear-lag factor, because neither is
    known to a line model. Without them the result is D2-1 only and says so.
    """
    candidates: list[tuple[float, str]] = [(steel.Fy * shape.A, "D2-1 yielding")]
    steps: dict[str, tuple[CalcStep, ...]] = {
        "D2-1 yielding": (
            _step(
                "D2-1 yielding",
                "Pn = Fy Ag",
                f"{format_number(steel.Fy)} x {format_number(shape.A)}",
                steel.Fy * shape.A,
            ),
        )
    }
    notes: list[str] = []
    if net_area is None:
        notes.append("Tensile rupture (D2-2) needs the net area and is not checked.")
    elif steel.Fu is None:
        notes.append("Tensile rupture (D2-2) needs Fu and is not checked.")
    else:
        if net_area <= 0.0:
            raise ValueError("net_area must be positive")
        if not 0.0 < shear_lag <= 1.0:
            raise ValueError("shear_lag must be in (0, 1]")
        effective = shear_lag * net_area
        candidates.append((steel.Fu * effective, "D2-2 rupture"))
        steps["D2-2 rupture"] = (
            _step(
                "Effective net area",
                "Ae = U An",
                f"{format_number(shear_lag)} x {format_number(net_area)}",
                effective,
            ),
            _step(
                "D2-2 rupture",
                "Pn = Fu Ae",
                f"{format_number(steel.Fu)} x {format_number(effective)}",
                steel.Fu * effective,
            ),
        )
        notes.append(f"D2-2 with Ae = U An = {format_number(effective)}.")
    nominal, equation = min(candidates)
    return Strength(
        nominal,
        _available(
            nominal, "tension" if equation == "D2-1 yielding" else "tension_rupture", method
        ),
        equation,
        tuple(notes),
        steps[equation],
    )


def _critical_stress(fy: float, fe: float) -> float:
    """E3-2 / E3-3: inelastic or elastic buckling stress."""
    if fy / fe <= 2.25:
        return float(math.pow(0.658, fy / fe)) * fy
    return 0.877 * fe


def _effective_width(
    width: float, ratio: float, limit: float, c1: float, c2: float, fy: float, fcr: float
) -> float:
    """E7-2 / E7-3: effective width of a slender element at the stress ``fcr``."""
    if ratio <= limit * math.sqrt(fy / fcr):
        return width
    fel = (c2 * limit / ratio) ** 2 * fy
    factor = math.sqrt(fel / fcr)
    return min(width, width * (1.0 - c1 * factor) * factor)


def compression(
    shape: IShape,
    steel: Steel,
    method: Method,
    *,
    length_x: float,
    length_y: float,
    length_z: float | None = None,
    k_x: float = 1.0,
    k_y: float = 1.0,
    k_z: float = 1.0,
    torsion: TorsionalBracing | None = None,
) -> Strength:
    """E3 flexural and E4 torsional buckling, with the E7 effective area if slender.

    ``length_x`` / ``length_y`` are the unbraced lengths for buckling about the
    major and minor axes, ``length_z`` the torsional one (the minor-axis length
    when not given). ``torsion`` gives the torsional length instead; with an offset,
    the column twists about its lateral braces (E4-10) in place of its shear centre
    (E4-2).
    """
    e, fy = steel.E, steel.Fy
    lcx, lcy = k_x * length_x, k_y * length_y
    lcz = k_z * (length_y if length_z is None else length_z) if torsion is None else torsion.length
    offset = torsion.offset if torsion is not None and steel.edition == EDITION_22 else 0.0
    candidates: list[tuple[float, str]] = []
    for lc, r, label in ((lcx, shape.rx, "x"), (lcy, shape.ry, "y")):
        if lc > 0:
            candidates.append((math.pi**2 * e / (lc / r) ** 2, f"E3-4 about {label}"))
    if lcz > 0 and offset != 0.0:
        ro2 = (shape.Ix + shape.Iy) / shape.A + offset**2  # E4-11
        warping = math.pi**2 * e * shape.Iy / lcz**2 * (shape.ho**2 / 4.0 + offset**2)
        candidates.append(
            ((warping + steel.G * shape.J) / (shape.A * ro2), "E4-10 torsional, offset bracing")
        )
    elif lcz > 0:
        fe_z = (math.pi**2 * e * shape.Cw / lcz**2 + steel.G * shape.J) / (shape.Ix + shape.Iy)
        candidates.append((fe_z, "E4-2 torsional"))
    if not candidates:
        fe, which = math.inf, "no buckling length"
    else:
        fe, which = min(candidates)
    fcr = fy if math.isinf(fe) else _critical_stress(fy, fe)
    notes: list[str] = []
    area = shape.A
    classes = slenderness(shape, steel)
    equation = f"E3-1 ({which})"
    if classes.slender_in_compression:
        # E7: flange (unstiffened, c1 = 0.22, c2 = 1.49) and web (stiffened, c1 = 0.18,
        # c2 = 1.31) lose their ineffective widths at the buckling stress.
        half_flange = shape.bf / 2.0
        be_flange = _effective_width(
            half_flange,
            classes.flange,
            classes.flange_compression_limit,
            0.22,
            1.49,
            fy,
            fcr,
        )
        he = _effective_width(
            shape.h, classes.web, classes.web_compression_limit, 0.18, 1.31, fy, fcr
        )
        area = shape.A - 4.0 * (half_flange - be_flange) * shape.tf - (shape.h - he) * shape.tw
        if area < shape.A:
            equation = f"E7-1 ({which}, effective area)"
            notes.append(f"Slender element(s): effective area {area / shape.A:.3f} Ag.")
        else:
            notes.append("Slender element(s), fully effective at the buckling stress (E7).")
    nominal = fcr * area
    steps = [
        _step(
            "Elastic buckling",
            "Fe = pi^2 E / (KL/r)^2",
            f"{which}: {format_number(fe)}",
            fe,
        ),
        _step(
            "Critical stress",
            "Fcr = 0.658^(Fy/Fe) Fy" if fy / fe <= 2.25 else "Fcr = 0.877 Fe",
            f"{format_number(fcr)}",
            fcr,
        ),
    ]
    if area != shape.A:
        steps.insert(1, _step("Effective area", "Ae from E7", f"{format_number(area)}", area))
    steps.append(
        _step(
            "Nominal strength",
            "Pn = Fcr Ae",
            f"{format_number(fcr)} x {format_number(area)}",
            nominal,
        )
    )
    return Strength(
        nominal,
        _available(nominal, "compression", method),
        equation,
        tuple(notes),
        tuple(steps),
    )


# ──────────────────────────── flexure ────────────────────────────
def lp_lr(shape: IShape, steel: Steel) -> tuple[float, float]:
    """F2-5 and F2-6: the limiting unbraced lengths of lateral-torsional buckling."""
    e, fy = steel.E, steel.Fy
    lp = 1.76 * shape.ry * math.sqrt(e / fy)
    jc = shape.J * shape.c / (shape.Sx * shape.ho)
    lr = (
        1.95
        * shape.rts
        * e
        / (0.7 * fy)
        * math.sqrt(jc + math.sqrt(jc**2 + 6.76 * (0.7 * fy / e) ** 2))
    )
    return lp, lr


def _flexure_major_f4(
    shape: IShape,
    steel: Steel,
    method: Method,
    *,
    unbraced: float,
    cb: float,
    classes: Slenderness,
) -> Strength:
    """F4: a doubly symmetric I-shape with a noncompact web.

    The shape is doubly symmetric, so the compression and tension flanges have
    the same section modulus and ``F_L = 0.7 Fy``. The four limit states of F4
    are compression-flange yielding, lateral-torsional buckling, compression
    flange local buckling and tension-flange yielding.
    """
    e, fy = steel.E, steel.Fy
    sx = shape.Sx
    h = shape.h
    aw = h * shape.tw / (shape.bf * shape.tf)
    rt = shape.bf / math.sqrt(12.0 * (1.0 + aw / 6.0))
    my = fy * sx
    mp = min(fy * shape.Zx, 1.6 * my)
    fl = 0.7 * fy
    jc = shape.J / (sx * shape.ho)
    lp = 1.1 * rt * math.sqrt(e / fy)
    lr = 1.95 * rt * e / fl * math.sqrt(jc + math.sqrt(jc**2 + 6.76 * (fl / e) ** 2))
    ratio = unbraced / rt
    fcr = (
        cb * math.pi**2 * e / ratio**2 * math.sqrt(1.0 + 0.078 * jc * ratio**2)
        if ratio > 0.0
        else 0.0
    )
    mp_my = mp / my
    if classes.web <= classes.web_compact:
        rpc = mp_my
    else:
        rpc = min(
            mp_my
            - (mp_my - 1.0)
            * (classes.web - classes.web_compact)
            / (classes.web_noncompact - classes.web_compact),
            mp_my,
        )
    candidates: list[tuple[float, str]] = [
        (rpc * my, "F4-1 compression flange yielding"),
    ]
    if unbraced <= lp:
        candidates.append((mp, "F4-2 lateral-torsional buckling (Lb <= Lp)"))
    elif unbraced <= lr:
        candidates.append(
            (
                min(
                    cb * (rpc * my - (rpc * my - fl * sx) * (unbraced - lp) / (lr - lp)),
                    mp,
                ),
                "F4-2 inelastic lateral-torsional buckling",
            )
        )
    else:
        candidates.append((min(fcr * sx, mp), "F4-3 elastic lateral-torsional buckling"))
    kc = min(max(4.0 / math.sqrt(h / shape.tw), 0.35), 0.76)
    if classes.flange_class == "compact":
        cflb = mp
    elif classes.flange_class == "noncompact":
        cflb = rpc * my - (rpc * my - fl * sx) * (
            (classes.flange - classes.flange_compact)
            / (classes.flange_noncompact - classes.flange_compact)
        )
    else:
        cflb = 0.9 * e * kc * sx / classes.flange**2
    candidates.append((min(cflb, mp), "F4-13/14 compression flange local buckling"))
    candidates.append((mp, "F4-15 tension flange yielding"))
    nominal, equation = min(candidates)
    steps = (
        _step("Yield moment", "My = Fy Sx", f"{format_number(fy)} x {format_number(sx)}", my),
        _step("Web plastification", "Rpc from F4-9", f"{format_number(rpc)}", rpc),
        _step("Plastic moment", "Mp = min(Fy Zx, 1.6 My)", f"{format_number(mp)}", mp),
        _step("Lp", "Lp = 1.1 rt sqrt(E/Fy)", f"{format_number(lp)}", lp),
        _step("Lr", "Lr from F4-8", f"{format_number(lr)}", lr),
        _step("Nominal strength", equation, f"{format_number(nominal)}", nominal),
    )
    return Strength(
        nominal,
        _available(nominal, "flexure", method),
        equation,
        ("F4: noncompact web.",),
        steps,
    )


def _flexure_major_f5(
    shape: IShape,
    steel: Steel,
    method: Method,
    *,
    unbraced: float,
    cb: float,
    classes: Slenderness,
) -> Strength:
    """F5: a doubly symmetric I-shape with a slender web.

    ``Rpg`` reduces the bending strength for the slender web; the four limit
    states are compression-flange yielding, lateral-torsional buckling,
    compression-flange local buckling and tension-flange yielding.
    """
    e, fy = steel.E, steel.Fy
    sx = shape.Sx
    h = shape.h
    # F4-12 aw: rt (F4-11) takes it as it is, Rpg (F5-6) no more than 10.
    aw_rt = h * shape.tw / (shape.bf * shape.tf)
    aw = min(aw_rt, 10.0)
    rt = shape.bf / math.sqrt(12.0 * (1.0 + aw_rt / 6.0))
    rpg = max(
        0.0,
        min(
            1.0,
            1.0 - aw / (1200.0 + 300.0 * aw) * (h / shape.tw - 5.7 * math.sqrt(e / fy)),
        ),
    )
    mp = rpg * fy * sx
    lp = 1.1 * rt * math.sqrt(e / fy)
    lr = math.pi * rt * math.sqrt(e / (0.7 * fy))
    if unbraced <= lp:
        fcr_ltb = fy
    elif unbraced <= lr:
        fcr_ltb = cb * (fy - 0.3 * fy * (unbraced - lp) / (lr - lp))
    else:
        fcr_ltb = cb * math.pi**2 * e / (unbraced / rt) ** 2
    fcr_ltb = min(fcr_ltb, fy)
    kc = min(max(4.0 / math.sqrt(h / shape.tw), 0.35), 0.76)
    if classes.flange_class == "compact":
        fcr_cflb = fy
    elif classes.flange_class == "noncompact":
        fcr_cflb = fy - 0.3 * fy * (
            (classes.flange - classes.flange_compact)
            / (classes.flange_noncompact - classes.flange_compact)
        )
    else:
        fcr_cflb = 0.9 * e * kc / (shape.bf / (2.0 * shape.tf)) ** 2
    candidates: list[tuple[float, str]] = [
        (mp, "F5-1 compression flange yielding"),
        (rpg * fcr_ltb * sx, "F5-2 lateral-torsional buckling"),
        (rpg * fcr_cflb * sx, "F5-7 compression flange local buckling"),
        (fy * sx, "F5-10 tension flange yielding"),
    ]
    nominal, equation = min(candidates)
    steps = (
        _step("Web bending factor", "Rpg from F5-6", f"{format_number(rpg)}", rpg),
        _step("Plastic moment", "Mp = Rpg Fy Sx", f"{format_number(mp)}", mp),
        _step("Lp", "Lp = 1.1 rt sqrt(E/Fy)", f"{format_number(lp)}", lp),
        _step("Lr", "Lr = pi rt sqrt(E/(0.7 Fy))", f"{format_number(lr)}", lr),
        _step("Nominal strength", equation, f"{format_number(nominal)}", nominal),
    )
    return Strength(
        nominal,
        _available(nominal, "flexure", method),
        equation,
        ("F5: slender web.",),
        steps,
    )


def flexure_major(
    shape: IShape, steel: Steel, method: Method, *, unbraced: float, cb: float = 1.0
) -> Strength:
    """F2/F3, F4 or F5, by the web classification of the shape."""
    e, fy = steel.E, steel.Fy
    classes = slenderness(shape, steel)
    if classes.web_class == "noncompact":
        return _flexure_major_f4(shape, steel, method, unbraced=unbraced, cb=cb, classes=classes)
    if classes.web_class == "slender":
        return _flexure_major_f5(shape, steel, method, unbraced=unbraced, cb=cb, classes=classes)
    mp = fy * shape.Zx
    steps: dict[str, tuple[CalcStep, ...]] = {
        "F2-1 yielding": (
            _step(
                "F2-1 yielding",
                "Mp = Fy Zx",
                f"{format_number(fy)} x {format_number(shape.Zx)}",
                mp,
            ),
        )
    }
    notes: list[str] = []
    candidates: list[tuple[float, str]] = [(mp, "F2-1 yielding")]
    lp, lr = lp_lr(shape, steel)
    if unbraced > lp:
        if unbraced <= lr:
            mn = cb * (mp - (mp - 0.7 * fy * shape.Sx) * (unbraced - lp) / (lr - lp))
            candidates.append((min(mn, mp), "F2-2 inelastic LTB"))
            steps["F2-2 inelastic LTB"] = (
                _step("Lp", "Lp = 1.76 ry sqrt(E/Fy)", f"{format_number(lp)}", lp),
                _step("Lr", "Lr from F2-6", f"{format_number(lr)}", lr),
                _step(
                    "F2-2 inelastic LTB",
                    "Mn = Cb [Mp - (Mp - 0.7 Fy Sx)(Lb - Lp)/(Lr - Lp)]",
                    f"Cb={format_number(cb)}, Lb={format_number(unbraced)}",
                    mn,
                ),
            )
        else:
            jc = shape.J * shape.c / (shape.Sx * shape.ho)
            ratio = unbraced / shape.rts
            fcr = cb * math.pi**2 * e / ratio**2 * math.sqrt(1.0 + 0.078 * jc * ratio**2)
            candidates.append((min(fcr * shape.Sx, mp), "F2-3 elastic LTB"))
            steps["F2-3 elastic LTB"] = (
                _step("Lp", "Lp = 1.76 ry sqrt(E/Fy)", f"{format_number(lp)}", lp),
                _step("Lr", "Lr from F2-6", f"{format_number(lr)}", lr),
                _step("Fcr", "Fcr from F2-4", f"{format_number(fcr)}", fcr),
                _step(
                    "F2-3 elastic LTB",
                    "Mn = Fcr Sx <= Mp",
                    f"{format_number(fcr)} x {format_number(shape.Sx)}",
                    fcr * shape.Sx,
                ),
            )
    if classes.flange_class == "noncompact":
        mn = mp - (mp - 0.7 * fy * shape.Sx) * (
            (classes.flange - classes.flange_compact)
            / (classes.flange_noncompact - classes.flange_compact)
        )
        candidates.append((mn, "F3-1 flange local buckling"))
        steps["F3-1 flange local buckling"] = (
            _step("F3-1", "Mn by flange slenderness interpolation", f"{format_number(mn)}", mn),
        )
    elif classes.flange_class == "slender":
        kc = min(max(4.0 / math.sqrt(classes.web), 0.35), 0.76)
        mn = 0.9 * e * kc * shape.Sx / classes.flange**2
        candidates.append((mn, "F3-2 flange local buckling"))
        steps["F3-2 flange local buckling"] = (
            _step("F3-2", "Mn = 0.9 E kc Sx / (b/t)^2", f"{format_number(mn)}", mn),
        )
    nominal, equation = min(candidates)
    return Strength(
        nominal,
        _available(nominal, "flexure", method),
        equation,
        tuple(notes),
        steps[equation],
    )


def minor_flange_factor(steel: Steel) -> float:
    """The coefficient of F6-4, ``Fcr = 0.70 E / (b/tf)^2``: 0.69 in 360-16."""
    return 0.69 if steel.edition == EDITION_16 else 0.70


def flexure_minor(shape: IShape, steel: Steel, method: Method) -> Strength:
    """F6: yielding and flange local buckling about the minor axis.

    The flange limits are those of Table B4.1b case 13, ``0.38 sqrt(E/Fy)`` and
    ``1.0 sqrt(E/Fy)`` for every I-shape: the ``kc`` limit of case 11 is for
    major-axis bending of a built-up shape, not this one.
    """
    e, fy = steel.E, steel.Fy
    mp = min(fy * shape.Zy, 1.6 * fy * shape.Sy)
    steps: dict[str, tuple[CalcStep, ...]] = {
        "F6-1 yielding": (
            _step("F6-1 yielding", "Mn = min(Fy Zy, 1.6 Fy Sy)", f"{format_number(mp)}", mp),
        )
    }
    root = math.sqrt(e / fy)
    flange, flange_compact, flange_noncompact = shape.flange_ratio, 0.38 * root, 1.0 * root
    candidates: list[tuple[float, str]] = [(mp, "F6-1 yielding")]
    if flange_compact < flange <= flange_noncompact:
        mn = mp - (mp - 0.7 * fy * shape.Sy) * (
            (flange - flange_compact) / (flange_noncompact - flange_compact)
        )
        candidates.append((mn, "F6-2 flange local buckling"))
        steps["F6-2 flange local buckling"] = (
            _step("F6-2", "Mn by flange slenderness interpolation", f"{format_number(mn)}", mn),
        )
    elif flange > flange_noncompact:
        factor = minor_flange_factor(steel)
        fcr = factor * e / flange**2
        candidates.append((fcr * shape.Sy, "F6-3 flange local buckling"))
        steps["F6-3 flange local buckling"] = (
            _step(
                "F6-3",
                f"Mn = {factor:.2f} E Sy / (b/t)^2",
                f"{format_number(fcr * shape.Sy)}",
                fcr * shape.Sy,
            ),
        )
    nominal, equation = min(candidates)
    return Strength(
        nominal,
        _available(nominal, "flexure", method),
        equation,
        (),
        steps[equation],
    )


# ──────────────────────────── shear ────────────────────────────
def shear_major(shape: IShape, steel: Steel, method: Method) -> Strength:
    """G2.1: shear along the web, ``Vn = 0.6 Fy Aw Cv1`` with ``Aw = d tw``.

    A rolled shape with ``h/tw <= 2.24 sqrt(E/Fy)`` takes ``Cv1 = 1`` and
    ``phi = 1.0`` (G2.1(a)). Otherwise, and always for a built-up shape,
    ``Cv1`` comes from ``kv``: 5.34 without stiffeners or with ``a/h > 3``,
    ``5 + 5 / (a/h)^2`` with transverse stiffeners at ``a`` (G2-5). Tension
    field action (G2.2) is not counted, which is conservative.
    """
    e, fy = steel.E, steel.Fy
    ratio = shape.web_ratio
    aw = shape.d * shape.tw
    built_up = isinstance(shape, BuiltUpIShape)
    if not built_up and ratio <= 2.24 * math.sqrt(e / fy):
        nominal = 0.6 * fy * aw
        return Strength(
            nominal,
            _available(nominal, "shear_rolled", method),
            "G2-1 (Cv1 = 1)",
            (),
            (
                _step(
                    "Web area",
                    "Aw = d tw",
                    f"{format_number(shape.d)} x {format_number(shape.tw)}",
                    aw,
                ),
                _step("G2-1", "Vn = 0.6 Fy Aw Cv1 (Cv1 = 1)", f"{format_number(nominal)}", nominal),
            ),
        )
    kv = 5.34  # webs without transverse stiffeners
    notes: list[str] = []
    spacing = shape.stiffener_spacing if built_up else None  # type: ignore[attr-defined]
    if spacing is not None and spacing / shape.h <= 3.0:
        kv = 5.0 + 5.0 / (spacing / shape.h) ** 2
        # F13.2: the web's proportion limit with stiffeners.
        cap = 12.0 * math.sqrt(e / fy) if spacing / shape.h <= 1.5 else 0.40 * e / fy
        if ratio > cap:
            notes.append(
                f"h/tw = {format_number(ratio)} exceeds the F13.2 limit {format_number(cap)}."
            )
    elif built_up and ratio > 260.0:
        notes.append("h/tw > 260: G2.1 requires transverse stiffeners.")
    limit = 1.10 * math.sqrt(kv * e / fy)
    cv1 = 1.0 if ratio <= limit else limit / ratio
    nominal = 0.6 * fy * aw * cv1
    return Strength(
        nominal,
        _available(nominal, "shear", method),
        f"G2-1 (Cv1 = {cv1:.3f}, kv = {format_number(kv)})",
        tuple(notes),
        (
            _step(
                "Web area", "Aw = d tw", f"{format_number(shape.d)} x {format_number(shape.tw)}", aw
            ),
            _step("Slenderness", "h/tw", f"{format_number(ratio)}", ratio),
            _step("Web plate buckling coefficient", "kv from G2-5", f"{format_number(kv)}", kv),
            _step("Shear coefficient", "Cv1 from G2-3/G2-4", f"{format_number(cv1)}", cv1),
            _step("G2-1", "Vn = 0.6 Fy Aw Cv1", f"{format_number(nominal)}", nominal),
        ),
    )


def shear_minor(shape: IShape, steel: Steel, method: Method) -> Strength:
    """G6: shear along the flanges, ``Vn = 0.6 Fy bf tf Cv2`` for each of the two flanges.

    ``Cv2`` is G2.2 (G2-9 to G2-11) with ``kv = 1.2`` and ``h/tw = bf/2tf``.
    """
    e, fy = steel.E, steel.Fy
    ratio = shape.flange_ratio
    kv = 1.2
    limit = 1.10 * math.sqrt(kv * e / fy)
    if ratio <= limit:
        cv2 = 1.0
    elif ratio <= 1.37 * math.sqrt(kv * e / fy):
        cv2 = limit / ratio
    else:
        cv2 = 1.51 * kv * e / (ratio**2 * fy)
    nominal = 0.6 * fy * (2.0 * shape.bf * shape.tf) * cv2
    return Strength(
        nominal,
        _available(nominal, "shear", method),
        f"G6-1 (Cv2 = {cv2:.3f})",
        (),
        (
            _step(
                "Flange area",
                "Aw = 2 bf tf",
                f"{format_number(2.0 * shape.bf * shape.tf)}",
                2.0 * shape.bf * shape.tf,
            ),
            _step("Slenderness", "bf/2tf", f"{format_number(ratio)}", ratio),
            _step("Shear coefficient", "Cv2 from G2-9 to G2-11", f"{format_number(cv2)}", cv2),
            _step("G6-1", "Vn = 0.6 Fy Aw Cv2", f"{format_number(nominal)}", nominal),
        ),
    )


# ──────────────────────────── interaction ────────────────────────────
def interaction(
    pr: float,
    pc: float,
    mrx: float,
    mcx: float,
    mry: float,
    mcy: float,
    *,
    stress_sum: bool = False,
) -> tuple[float, str]:
    """H1-1a / H1-1b: the combined ratio of axial force and biaxial flexure.

    With ``stress_sum`` it is H2-1 instead, the plain sum of the three ratios
    (an unsymmetric shape, its moments about the principal axes).
    """
    p = _share(pr, pc)
    m = _share(mrx, mcx) + _share(mry, mcy)
    if stress_sum:
        return p + m, "H2-1"
    if p >= 0.2:
        return p + 8.0 / 9.0 * m, "H1-1a"
    return p / 2.0 + m, "H1-1b"


def _share(demand: float, capacity: float) -> float:
    """``|demand| / capacity``: 0 without demand, infinite for a demand nothing resists."""
    if demand == 0.0:
        return 0.0
    return abs(demand) / capacity if capacity > 0.0 else math.inf


def cb_from_moments(m_max: float, m_a: float, m_b: float, m_c: float) -> float:
    """F1-1: ``Cb = 12.5 Mmax / (2.5 Mmax + 3 MA + 4 MB + 3 MC)`` (absolute values)."""
    m_max, m_a, m_b, m_c = (abs(v) for v in (m_max, m_a, m_b, m_c))
    denominator = 2.5 * m_max + 3.0 * m_a + 4.0 * m_b + 3.0 * m_c
    if m_max <= 0.0 or denominator <= 0.0:
        return 1.0
    return 12.5 * m_max / denominator


# ──────────────────────────── a member check ────────────────────────────
class SteelShape(Protocol):
    """A shape the check covers: its properties and the limit states of its family.

    ``flexure_major`` is bending about the axis of the larger moment of inertia
    (``Ix``), ``shear_major`` the shear that goes with it; the ``minor`` pair is
    the other axis. Lengths are the member's unbraced lengths.
    """

    @property
    def name(self) -> str:
        """The AISC name of the shape."""

    @property
    def A(self) -> float:
        """Gross area."""

    @property
    def Ix(self) -> float:
        """Moment of inertia about the major axis."""

    @property
    def Iy(self) -> float:
        """Moment of inertia about the minor axis."""

    def tension(self, steel: Steel, method: Method) -> Strength:
        """Available tensile strength (D2)."""

    def compression(
        self,
        steel: Steel,
        method: Method,
        *,
        length_x: float,
        length_y: float,
        k_x: float = 1.0,
        k_y: float = 1.0,
    ) -> Strength:
        """Available compressive strength (E3 to E7) for the unbraced lengths and K."""

    def flexure_major(
        self, steel: Steel, method: Method, *, unbraced: float, cb: float = 1.0
    ) -> Strength:
        """Available flexural strength about the major axis (chapter F)."""

    def flexure_minor(
        self, steel: Steel, method: Method, *, unbraced: float, cb: float = 1.0
    ) -> Strength:
        """Available flexural strength about the minor axis (chapter F)."""

    def shear_major(self, steel: Steel, method: Method, *, length: float) -> Strength:
        """Available shear strength along the major-axis shear direction (chapter G)."""

    def shear_minor(self, steel: Steel, method: Method, *, length: float) -> Strength:
        """Available shear strength along the minor-axis shear direction (chapter G)."""


@dataclass(frozen=True)
class Demand:
    """Required strengths of one load set: axial (tension +), moments and shears."""

    axial: float
    moment_major: float
    moment_minor: float
    shear_major: float
    shear_minor: float
    cb: float = 1.0
    torsion: float = 0.0
    """Required torsional strength ``Tr``; read only by the AISC 360-22 HSS check (H3)."""


@dataclass
class MemberCheck:
    """Every ratio of one member under one load set, and the governing one."""

    ratios: dict[str, float] = field(default_factory=dict)
    equations: dict[str, str] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)
    checks: list[LimitStateCheck] = field(default_factory=list)

    @property
    def governing(self) -> tuple[str, float]:
        if not self.ratios:
            return ("", 0.0)
        key = max(self.ratios, key=lambda k: self.ratios[k])
        return key, self.ratios[key]


StrengthMemo = dict[Any, Any]
"""Strengths of one member kept between checks that differ only in the demand.

The strengths of a member do not depend on the forces, only on the sign of the
axial force and on ``Cb``; a design check evaluates the same member at many
stations under many load sets, so :func:`check_member` takes one of these per
member and computes each strength once.
"""


_INPUTS = "inputs"


def bind_memo(memo: StrengthMemo | None, inputs: tuple[Any, ...]) -> StrengthMemo | None:
    """``memo`` for a check of these inputs, emptied first when they are not the last ones.

    Everything but the demand goes in ``inputs``, so a memo handed to another
    member, or to the same one with other lengths, forgets what it kept.
    """
    if memo is not None and memo.get(_INPUTS) != inputs:
        memo.clear()
        memo[_INPUTS] = inputs
    return memo


def memoized[T](memo: StrengthMemo | None, key: Any, compute: Callable[[], T]) -> T:
    """``compute()``, kept in ``memo`` under ``key`` (no memo: computed every time)."""
    if memo is None:
        return compute()
    try:
        return memo[key]  # type: ignore[no-any-return]
    except KeyError:
        value = memo[key] = compute()
        return value


def _record(
    check: MemberCheck,
    name: str,
    strength: Strength,
    demand: float,
    memo: StrengthMemo | None = None,
) -> None:
    """Keep one limit state with its nominal and available strengths."""
    capacity = strength.available
    ratio = abs(demand) / capacity if capacity > 0.0 else math.inf
    # Keyed by identity, and the strength is kept with its steps so the id stays its own.
    _, steps = memoized(memo, ("steps", id(strength)), lambda: (strength, _record_steps(strength)))
    check.checks.append(
        LimitStateCheck(
            name, strength.equation, abs(demand), capacity, ratio, steps, strength.notes
        )
    )


def _record_steps(strength: Strength) -> tuple[CalcStep, ...]:
    capacity = strength.available
    steps = list(strength.steps)
    if not steps:
        steps.append(
            CalcStep(
                "Nominal strength",
                strength.equation,
                f"{format_number(strength.nominal)}",
                strength.nominal,
            )
        )
    steps.append(
        CalcStep(
            "Available strength",
            "phi Rn (LRFD) / Rn / Omega (ASD)",
            f"{format_number(capacity)}",
            capacity,
        )
    )
    return tuple(steps)


def _tension(
    shape: SteelShape,
    steel: Steel,
    method: Method,
    *,
    net_area: float | None,
    shear_lag: float,
) -> Strength:
    """Tensile yielding of the gross section, or rupture of ``U An`` (D2) when it governs."""
    axial = shape.tension(steel, method)
    if net_area is not None:
        base_notes = tuple(note for note in axial.notes if "Tensile rupture" not in note)
        if steel.Fu is None:
            axial = Strength(
                axial.nominal,
                axial.available,
                axial.equation,
                (*base_notes, "Tensile rupture (D2-2) needs Fu and is not checked."),
            )
        else:
            if net_area <= 0.0:
                raise ValueError("net_area must be positive")
            if not 0.0 < shear_lag <= 1.0:
                raise ValueError("shear_lag must be in (0, 1]")
            effective = shear_lag * net_area
            rupture = Strength(
                steel.Fu * effective,
                _available(steel.Fu * effective, "tension_rupture", method),
                "D2-2 rupture",
                (f"D2-2 with Ae = U An = {format_number(effective)}.",),
            )
            if rupture.available < axial.available:
                axial = rupture
            else:
                axial = Strength(
                    axial.nominal,
                    axial.available,
                    axial.equation,
                    (
                        *base_notes,
                        f"D2-2 with Ae = U An = {format_number(effective)} does not govern.",
                    ),
                )
    return axial


def squash_load(
    shape: SteelShape, steel: Steel, method: Method, memo: StrengthMemo | None = None
) -> float:
    """``Pns`` of C2.3, the compressive strength of the cross section.

    ``Fy Ag`` for a nonslender-element section and ``Fy Ae`` for a slender one,
    with ``Ae`` from E7 at ``Fcr = Fy``: the nominal strength of the shape at
    zero length. ``tau_b`` takes it, so the stiffness of a slender column is
    reduced as the Specification asks. ``memo`` must already be bound to the
    member (:func:`member_strengths` binds it).
    """
    return memoized(
        memo,
        "pns",
        lambda: shape.compression(steel, method, length_x=0.0, length_y=0.0).nominal,
    )


def member_strengths(
    shape: SteelShape,
    steel: Steel,
    method: Method,
    *,
    tension: bool,
    cb: float,
    length_x: float,
    length_y: float,
    length_ltb: float,
    k_x: float = 1.0,
    k_y: float = 1.0,
    net_area: float | None = None,
    shear_lag: float = 1.0,
    torsion: TorsionalBracing | None = None,
    memo: StrengthMemo | None = None,
) -> tuple[Strength, Strength, Strength, Strength, Strength]:
    """Axial (tension or compression), major and minor flexure, major and minor shear.

    What :func:`check_member` divides the demands by; ``memo`` as there.
    """
    memo = bind_memo(
        memo,
        (
            shape,
            steel,
            method,
            length_x,
            length_y,
            length_ltb,
            k_x,
            k_y,
            net_area,
            shear_lag,
            torsion,
        ),
    )
    # Only an I-shape reads it; the other families keep their own torsional length.
    twist: dict[str, Any] = {}
    if torsion is not None and isinstance(shape, IShape):
        twist["torsion"] = torsion
    if tension:
        axial = memoized(
            memo,
            "tension",
            lambda: _tension(shape, steel, method, net_area=net_area, shear_lag=shear_lag),
        )
    else:
        axial = memoized(
            memo,
            "compression",
            lambda: shape.compression(
                steel, method, length_x=length_x, length_y=length_y, k_x=k_x, k_y=k_y, **twist
            ),
        )
    major = memoized(
        memo,
        ("major", cb),
        lambda: shape.flexure_major(steel, method, unbraced=length_ltb, cb=cb),
    )
    minor = memoized(
        memo,
        "minor",
        # Cb is that of the major axis moment: in an angle, whose minor axis bending buckles
        # laterally too (F10), it would be the shape of another diagram. F1 permits 1.0.
        lambda: shape.flexure_minor(steel, method, unbraced=length_ltb, cb=1.0),
    )
    length = max(length_x, length_y)
    v_major = memoized(memo, "v_major", lambda: shape.shear_major(steel, method, length=length))
    v_minor = memoized(memo, "v_minor", lambda: shape.shear_minor(steel, method, length=length))
    return axial, major, minor, v_major, v_minor


def check_member(
    shape: SteelShape,
    steel: Steel,
    method: Method,
    demand: Demand,
    *,
    length_x: float,
    length_y: float,
    length_ltb: float,
    k_x: float = 1.0,
    k_y: float = 1.0,
    net_area: float | None = None,
    shear_lag: float = 1.0,
    torsion: TorsionalBracing | None = None,
    p_delta: bool = False,
    memo: StrengthMemo | None = None,
    records: bool = True,
) -> MemberCheck:
    """Ratios of axial, flexure, shear and H1 interaction for one demand.

    With ``steel.edition`` AISC 360-22, a round or rectangular HSS also gets the
    torsion of H3.1 and, when ``Tr > 0.2 Tc``, the H3-6 interaction
    (:mod:`core.design.aisc360_torsion`). ``torsion`` is how an I-shape is held
    against twist (:class:`TorsionalBracing`).

    With ``p_delta``, a member in compression gets its moments amplified by
    ``B1`` of Appendix 8 (A-8-3): the analysis is
    assumed to capture P-Delta but not the member's own curvature (P-delta).
    ``Pe1`` uses ``EI* = 0.8 tau_b EI`` (C2.3, ``tau_b`` on ``Pns``, the
    :func:`squash_load`), so the amplifier follows the direct analysis method;
    it is conservative for the effective length method.

    ``memo`` keeps the strengths between calls that differ only in ``demand``
    (:data:`StrengthMemo`); a call with any other argument changed empties it
    first (:func:`bind_memo`), so one dict per member is what makes it pay.
    Without ``records`` only the ratios and their equations are filled in, not
    the limit-state records and notes: a caller that compares many demands asks
    for the records of the governing one only.
    """
    check = MemberCheck()
    mrx = demand.moment_major
    mry = demand.moment_minor
    axial, major, minor, v_major, v_minor = member_strengths(
        shape,
        steel,
        method,
        tension=demand.axial >= 0.0,
        cb=demand.cb,
        length_x=length_x,
        length_y=length_y,
        length_ltb=length_ltb,
        k_x=k_x,
        k_y=k_y,
        net_area=net_area,
        shear_lag=shear_lag,
        torsion=torsion,
        memo=memo,
    )
    if p_delta and demand.axial < 0.0:
        alpha = 1.0 if method == "LRFD" else 1.6
        pns = squash_load(shape, steel, method, memo)
        rigidity = 0.8 * tau_b(-demand.axial, pns, alpha=alpha) * steel.E
        b_major = b1(-demand.axial, pe1(rigidity, shape.Ix, length_x, k=k_x), alpha=alpha)
        b_minor = b1(-demand.axial, pe1(rigidity, shape.Iy, length_y, k=k_y), alpha=alpha)
        mrx *= b_major
        mry *= b_minor
        if records:
            check.notes.append(
                f"P-delta (C2.1b): B1 = {b_major:.3f} major, {b_minor:.3f} minor, Pe1 on 0.8 tau_b EI."
            )
    principal = getattr(shape, "principal_moments", None)
    if principal is not None:
        # An unsymmetric shape bends about its principal axes (F10) and H2 sums the ratios.
        mrx, mry = principal(mrx, mry)
    label = "Tension" if demand.axial >= 0.0 else "Compression"
    check.ratios[label] = _share(demand.axial, axial.available)
    check.equations[label] = axial.equation
    check.ratios["Major flexure"] = _share(mrx, major.available)
    check.equations["Major flexure"] = major.equation
    check.ratios["Minor flexure"] = _share(mry, minor.available)
    check.equations["Minor flexure"] = minor.equation
    check.ratios["Major shear"] = _share(demand.shear_major, v_major.available)
    check.equations["Major shear"] = v_major.equation
    check.ratios["Minor shear"] = _share(demand.shear_minor, v_minor.available)
    check.equations["Minor shear"] = v_minor.equation
    ratio, equation = interaction(
        demand.axial,
        axial.available,
        mrx,
        major.available,
        mry,
        minor.available,
        stress_sum=principal is not None,
    )
    check.ratios["P-M interaction"] = ratio
    check.equations["P-M interaction"] = equation
    if steel.edition == EDITION_22 and aisc360_torsion.is_hss(shape):
        _torsion(check, shape, steel, method, demand, length_x, memo, records)
        _h3_interaction(check, demand, mrx, mry, (axial, major, minor, v_major, v_minor), records)
    if not records:
        return check
    p = _share(demand.axial, axial.available)
    m = _share(mrx, major.available) + _share(mry, minor.available)
    check.checks.append(
        LimitStateCheck(
            "P-M interaction",
            equation,
            ratio,
            1.0,
            ratio,
            (
                _step("Axial ratio", "p = Pr / Pc", f"{format_number(p)}", p),
                _step(
                    "Moment ratio",
                    "m = Mrw/Mcw + Mrz/Mcz" if principal is not None else "m = Mrx/Mcx + Mry/Mcy",
                    f"{format_number(m)}",
                    m,
                ),
                _step("Interaction", equation, f"{format_number(ratio)}", ratio),
            ),
        )
    )
    for strength, name, value in (
        (axial, label, demand.axial),
        (major, "Major flexure", mrx),
        (minor, "Minor flexure", mry),
        (v_major, "Major shear", demand.shear_major),
        (v_minor, "Minor shear", demand.shear_minor),
    ):
        _record(check, name, strength, value, memo)
    for strength in (axial, major, minor, v_major, v_minor):
        check.notes.extend(strength.notes)
    return check


def _torsion(
    check: MemberCheck,
    shape: SteelShape,
    steel: Steel,
    method: Method,
    demand: Demand,
    length: float,
    memo: StrengthMemo | None,
    records: bool,
) -> None:
    """H3.1: the torsional strength of an HSS and the ratio ``Tr / Tc``."""

    def compute() -> Strength:
        nominal, available, equation, fcr = aisc360_torsion.torsional_strength(
            shape, steel.Fy, steel.E, length, method
        )
        steps = (
            _step("Critical stress", "Fcr (H3.1)", format_number(fcr), fcr),
            _step(
                "Torsional constant",
                "C (User Note H3.1)",
                format_number(aisc360_torsion.torsional_constant(shape)),
                aisc360_torsion.torsional_constant(shape),
            ),
            _step("Nominal strength", "Tn = Fcr C", format_number(nominal), nominal),
        )
        return Strength(nominal, available, equation, steps=steps)

    strength = memoized(memo, ("torsion", length), compute)
    check.ratios["Torsion"] = _share(demand.torsion, strength.available)
    check.equations["Torsion"] = strength.equation
    if records:
        _record(check, "Torsion", strength, demand.torsion, memo)


def _h3_interaction(
    check: MemberCheck,
    demand: Demand,
    mrx: float,
    mry: float,
    strengths: tuple[Strength, Strength, Strength, Strength, Strength],
    records: bool,
) -> None:
    """H3.2: H3-6 when ``Tr`` exceeds 20 % of ``Tc``; below it H1 stands alone."""
    t = check.ratios["Torsion"]
    if t <= 0.2:
        return
    axial, major, minor, v_major, v_minor = strengths
    ratio, equation = aisc360_torsion.combined_ratio(
        _share(demand.axial, axial.available),
        _share(mrx, major.available),
        _share(mry, minor.available),
        _share(demand.shear_major, v_major.available),
        _share(demand.shear_minor, v_minor.available),
        t,
    )
    check.ratios["P-M-V-T interaction"] = ratio
    check.equations["P-M-V-T interaction"] = equation
    if records:
        check.checks.append(
            LimitStateCheck(
                "P-M-V-T interaction",
                equation,
                ratio,
                1.0,
                ratio,
                (
                    _step(
                        "Interaction",
                        "Pr/Pc + Mrx/Mcx + Mry/Mcy + (Vr/Vc + Tr/Tc)^2",
                        format_number(ratio),
                        ratio,
                    ),
                ),
            )
        )
