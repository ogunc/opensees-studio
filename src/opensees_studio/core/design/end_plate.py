"""AISC 358-22 Chapter 6: bolted extended end-plate moment connections (4E, 4ES, 8ES).

:func:`check_end_plate` follows the design procedure of Section 6.7 for one
beam end with the connection's geometry given (the program checks a chosen
plate, it does not size one):

Beam side (6.7.1)
    Mf from ``Mpr = Cpr Ry Fy Zb`` (2.4-1), ``Sh`` (6.7-1, 6.7-2) and ``Vh``
    (Step 1 to 4, passed in); the bolt diameter of Eq. 6.7-3/6.7-4
    ``db,req = √(2 Mf / (π φn Fnt Σh))``; the plate thickness of Eq. 6.7-5
    ``tp,req = √(1.11 Mf / (φd Fyp Yp))`` with Yp of Tables 6.2 to 6.4; the
    flange force ``Ffu = Mf / (d - tbf)`` (6.7-6); for 4E the shear yielding
    (6.7-7) and rupture (6.7-8) of the extension; for 4ES/8ES the stiffener
    thickness (6.7-9) and slenderness (6.7-10); the compression bolts in shear
    (6.7-11) and the bearing and tearout of plate and column flange (6.7-12).

Column side (6.7.2)
    The column flange in flexure (6.7-13, Tables 6.5 and 6.6, stiffened when
    continuity plates are given), web local yielding (6.7-16/17) and crippling
    (6.7-18 to 21), and the continuity plate force ``Fsu`` (6.7-22).

Table 6.1 gives the tested range of every dimension; a dimension outside it is
a failed prequalification limit. Panel zone (2.7) and column-beam moment ratio
(2.8) are the SMF joint checks of the steel frame check.

Pure: lengths, forces and stresses in any consistent units; ``inch`` is one
inch in them (Table 6.1, the 1/8 in. of Eq. 6.7-8, the 1 in. of 6.6.3).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Literal

from opensees_studio.core.number_format import format_number

Kind = Literal["4E", "4ES", "8ES"]

PHI_D = 1.00
"""AISC 358-22 2.4.1 (a): ductile limit states."""
PHI_N = 0.90
"""AISC 358-22 2.4.1 (b): nonductile limit states."""
PHI_CRIPPLING = 0.75
"""AISC 358-22 Eq. 6.7-18."""

#: Table 6.1 in inches: parameter -> {kind: (maximum, minimum)}.
TABLE_6_1: dict[str, dict[str, tuple[float, float]]] = {
    "tbf": {"4E": (0.75, 0.375), "4ES": (0.75, 0.375), "8ES": (1.0, 9 / 16)},
    "bbf": {"4E": (9.25, 6.0), "4ES": (9.0, 6.0), "8ES": (12.25, 7.5)},
    "d": {"4E": (24.0, 13.75), "4ES": (24.0, 13.75), "8ES": (36.0, 18.0)},
    "tp": {"4E": (2.25, 0.5), "4ES": (1.5, 0.5), "8ES": (2.5, 0.75)},
    "bp": {"4E": (10.75, 7.0), "4ES": (10.75, 7.0), "8ES": (15.0, 9.0)},
    "g": {"4E": (6.0, 4.0), "4ES": (6.0, 3.25), "8ES": (6.0, 5.0)},
    "pf": {"4E": (4.5, 1.5), "4ES": (5.5, 1.75), "8ES": (2.0, 1.625)},
    "pb": {"8ES": (3.75, 3.5)},
}


@dataclass(frozen=True)
class Member:
    """An I-shape and its steel: what the end-plate checks read of beam or column."""

    d: float
    bf: float
    tf: float
    tw: float
    fy: float
    fu: float
    zx: float = 0.0
    k: float = 0.0
    """Distance from the outer face of the flange to the web toe of the fillet (kdes)."""


@dataclass(frozen=True)
class EndPlate:
    """The geometry and materials of one extended end plate (Figures 6.2 to 6.4)."""

    kind: Kind
    bp: float
    tp: float
    g: float
    pfi: float
    pfo: float
    de: float
    fyp: float
    fup: float
    db: float
    fnt: float
    fnv: float
    pb: float = 0.0
    ts: float = 0.0
    """End-plate stiffener thickness (4ES, 8ES)."""
    fys: float = 0.0
    """Stiffener yield stress; 0 takes the plate's."""
    tcp: float = 0.0
    """Column continuity plate thickness; 0 = unstiffened column flange."""
    weld: float = 0.0
    """Leg of the double fillet of the flange-to-plate joint (``w`` of lb)."""


@dataclass(frozen=True)
class Check:
    """One limit state: demand against available strength (or required against provided)."""

    name: str
    clause: str
    demand: float
    capacity: float

    @property
    def ratio(self) -> float:
        if self.capacity <= 0.0:
            return math.inf if self.demand > 0.0 else 0.0
        return self.demand / self.capacity


@dataclass
class EndPlateResult:
    """Everything Section 6.7 computes for one connection."""

    sh: float
    mf: float
    ffu: float
    yp: float
    yc_unstiffened: float
    yc_stiffened: float | None
    checks: list[Check] = field(default_factory=list)
    limits: list[Check] = field(default_factory=list)
    """Table 6.1 and 6.3: value against its maximum (ratio ≤ 1 inside the range)."""
    fsu: float = 0.0
    """Eq. 6.7-22: the continuity plate force, 0 when none is needed."""
    continuity_plates_required: bool = False
    notes: list[str] = field(default_factory=list)

    @property
    def ratio(self) -> float:
        return max((c.ratio for c in [*self.checks, *self.limits]), default=0.0)


def bolt_heights(plate: EndPlate, beam: Member) -> list[float]:
    """``h1`` … ``h4``: compression flange centre to each tension bolt row, outermost first."""
    outer = beam.d - beam.tf / 2.0 + plate.pfo
    inner = beam.d - 1.5 * beam.tf - plate.pfi
    if plate.kind == "8ES":
        return [outer + plate.pb, outer, inner, inner - plate.pb]
    return [outer, inner]


def stiffener_height(plate: EndPlate) -> float:
    """``hst``: the plate beyond the outside face of the beam flange."""
    return plate.pfo + plate.de + (plate.pb if plate.kind == "8ES" else 0.0)


def hinge_offset(plate: EndPlate, beam: Member) -> float:
    """``Sh``: Eq. 6.7-1 (4E) or 6.7-2 (``Lst + tp`` with Lst of Eq. 6.6-1)."""
    if plate.kind == "4E":
        return min(beam.d / 2.0, 3.0 * beam.bf)
    return stiffener_height(plate) / math.tan(math.radians(30.0)) + plate.tp


def _s(width: float, g: float) -> float:
    return 0.5 * math.sqrt(width * g)


def plate_yield_parameter(plate: EndPlate, beam: Member) -> float:
    """``Yp`` of Table 6.2 (4E), 6.3 (4ES) or 6.4 (8ES); ``pfi`` capped at ``s``."""
    bp, g, pfo, de, pb = plate.bp, plate.g, plate.pfo, plate.de, plate.pb
    s = _s(bp, g)
    pfi = min(plate.pfi, s)
    h = bolt_heights(plate, beam)
    if plate.kind == "4E":
        h1, h2 = h
        return bp / 2.0 * (h2 * (1 / pfi + 1 / s) + h1 * (1 / pfo) - 0.5) + 2.0 / g * (
            h2 * (pfi + s)
        )
    if plate.kind == "4ES":
        h1, h2 = h
        if de <= s:
            return bp / 2.0 * (h2 * (1 / pfi + 1 / s) + h1 * (1 / pfo + 1 / (2 * de))) + 2.0 / g * (
                h2 * (pfi + s) + h1 * (de + pfo)
            )
        return bp / 2.0 * (h2 * (1 / pfi + 1 / s) + h1 * (1 / s + 1 / pfo)) + 2.0 / g * (
            h2 * (pfi + s) + h1 * (s + pfo)
        )
    h1, h2, h3, h4 = h
    if de <= s:
        return (
            bp / 2.0 * (h1 / (2 * de) + h2 / pfo + h3 / pfi + h4 / s)
            + 2.0
            / g
            * (
                h1 * (de + 3 * pb / 4)
                + h2 * (pfo + pb / 4)
                + h3 * (pfi + 3 * pb / 4)
                + h4 * (s + pb / 4)
            )
            + g
        )
    return (
        bp / 2.0 * (h1 / s + h2 / pfo + h3 / pfi + h4 / s)
        + 2.0
        / g
        * (
            h1 * (s + pb / 4)
            + h2 * (pfo + 3 * pb / 4)
            + h3 * (pfi + pb / 4)
            + h4 * (s + 3 * pb / 4)
        )
        + g
    )


def continuity_pitches(plate: EndPlate, beam: Member) -> tuple[float, float]:
    """``(pso, psi)``: a continuity plate centred on the beam flange."""
    offset = (plate.tcp - beam.tf) / 2.0
    return plate.pfo - offset, plate.pfi - offset


def column_yield_parameter(
    plate: EndPlate, beam: Member, column: Member, *, stiffened: bool
) -> float:
    """``Yc`` of Table 6.5 (four bolts) or 6.6 (eight bolts), on the column flange."""
    bcf, g, pb = column.bf, plate.g, plate.pb
    s = _s(bcf, g)
    c = plate.pfo + beam.tf + plate.pfi
    h = bolt_heights(plate, beam)
    if plate.kind in ("4E", "4ES"):
        h1, h2 = h
        if not stiffened:
            return (
                bcf / 2.0 * (h2 / s + h1 / s)
                + 2.0 / g * (h2 * (s + 3 * c / 4) + h1 * (s + c / 4) + c * c / 2)
                + g / 2.0
            )
        pso, psi = continuity_pitches(plate, beam)
        psi = min(psi, s)
        pso = min(pso, s)
        return bcf / 2.0 * (h2 * (1 / s + 1 / psi) + h1 * (1 / s + 1 / pso)) + 2.0 / g * (
            h2 * (s + psi) + h1 * (s + pso)
        )
    h1, h2, h3, h4 = h
    if not stiffened:
        return (
            bcf / 2.0 * (h1 / s + h4 / s)
            + 2.0
            / g
            * (h1 * (pb + c / 2 + s) + h2 * (pb / 2 + c / 4) + h3 * (pb / 2 + c / 2) + h4 * s)
            + g / 2.0
        )
    pso, psi = continuity_pitches(plate, beam)
    psi = min(psi, s)
    pso = min(pso, s)
    return (
        bcf / 2.0 * (h1 / s + h2 / pso + h3 / psi + h4 / s)
        + 2.0
        / g
        * (
            h1 * (s + pb / 4)
            + h2 * (pso + 3 * pb / 4)
            + h3 * (psi + pb / 4)
            + h4 * (s + 3 * pb / 4)
            + pb * pb
        )
        + g
    )


def _hole(db: float, inch: float) -> float:
    """Standard hole, AISC 360 Table J3.3: db + 1/16 in. below 1 in., db + 1/8 in. from 1 in."""
    return db + (1 / 16 if db < inch - 1e-9 else 1 / 8) * inch


def _bearing(lc: float, t: float, fu: float, db: float) -> float:
    """Eq. 6.7-12: ``rn = 1.2 lc t Fu ≤ 2.4 db t Fu`` (lc never below zero)."""
    return min(1.2 * max(lc, 0.0) * t * fu, 2.4 * db * t * fu)


def web_crippling(beam: Member, column: Member, lb: float, *, near_end: bool, e: float) -> float:
    """``Rn`` of Eq. 6.7-19, 6.7-20 or 6.7-21."""
    tcw, tcf, dc = column.tw, column.tf, column.d
    slender = float((tcw / tcf) ** 1.5)
    root = math.sqrt(e * column.fy * tcf / tcw)
    if not near_end:
        return 0.80 * tcw**2 * (1 + 3 * (lb / dc) * slender) * root
    if lb / dc <= 0.2:
        return 0.40 * tcw**2 * (1 + 3 * (lb / dc) * slender) * root
    return 0.40 * tcw**2 * (1 + (4 * lb / dc - 0.2) * slender) * root


def check_end_plate(
    plate: EndPlate,
    beam: Member,
    column: Member,
    *,
    mpr: float,
    vh: float,
    vu: float,
    e: float,
    inch: float,
    column_top: bool = False,
    near_column_end: bool = False,
) -> EndPlateResult:
    """Section 6.7 for one beam end. ``mpr`` and ``vh`` are Eq. 2.4-1 and 2.4-3,
    ``vu`` the required shear of the connection (2.5), ``column_top`` sets
    ``Ct = 0.5`` and ``near_column_end`` the crippling of Eq. 6.7-20/21."""
    sh = hinge_offset(plate, beam)
    mf = mpr + vh * sh
    heights = bolt_heights(plate, beam)
    yp = plate_yield_parameter(plate, beam)
    ffu = mf / (beam.d - beam.tf)
    stiffened = plate.tcp > 0.0
    yc_u = column_yield_parameter(plate, beam, column, stiffened=False)
    yc_s = column_yield_parameter(plate, beam, column, stiffened=True) if stiffened else None
    out = EndPlateResult(sh=sh, mf=mf, ffu=ffu, yp=yp, yc_unstiffened=yc_u, yc_stiffened=yc_s)
    checks = out.checks
    equation = "6.7-4" if plate.kind == "8ES" else "6.7-3"
    db_req = math.sqrt(2.0 * mf / (math.pi * PHI_N * plate.fnt * sum(heights)))
    checks.append(
        Check("Bolt diameter db,req ≤ db", f"AISC 358-22 Eq. {equation}", db_req, plate.db)
    )
    tp_req = math.sqrt(1.11 * mf / (PHI_D * plate.fyp * yp))
    checks.append(Check("End plate tp,req ≤ tp", "AISC 358-22 Eq. 6.7-5", tp_req, plate.tp))
    bp_eff = min(plate.bp, beam.bf + inch)
    if plate.kind == "4E":
        checks.append(
            Check(
                "Extension shear yielding Ffu/2",
                "AISC 358-22 Eq. 6.7-7",
                ffu / 2.0,
                PHI_D * 0.6 * plate.fyp * bp_eff * plate.tp,
            )
        )
        an = plate.tp * (bp_eff - 2.0 * (plate.db + inch / 8.0))
        checks.append(
            Check(
                "Extension shear rupture Ffu/2",
                "AISC 358-22 Eq. 6.7-8",
                ffu / 2.0,
                PHI_N * 0.6 * plate.fup * an,
            )
        )
    else:
        fys = plate.fys or plate.fyp
        checks.append(
            Check(
                "Stiffener ts,req ≤ ts", "AISC 358-22 Eq. 6.7-9", beam.tw * beam.fy / fys, plate.ts
            )
        )
        hst = stiffener_height(plate)
        checks.append(
            Check(
                "Stiffener hst/ts",
                "AISC 358-22 Eq. 6.7-10",
                hst / plate.ts if plate.ts > 0 else math.inf,
                0.56 * math.sqrt(e / fys),
            )
        )
    nb = 8 if plate.kind == "8ES" else 4
    area = math.pi * plate.db**2 / 4.0
    checks.append(
        Check(
            "Compression bolts shear Vu",
            "AISC 358-22 Eq. 6.7-11",
            vu,
            PHI_N * nb * plate.fnv * area,
        )
    )
    hole = _hole(plate.db, inch)
    c = plate.pfo + beam.tf + plate.pfi
    rows_per_side = 2
    outer_plate = _bearing(plate.de - hole / 2.0, plate.tp, plate.fup, plate.db)
    if plate.kind == "8ES":
        between = _bearing(plate.pb - hole, plate.tp, plate.fup, plate.db)
        inner = _bearing(c - hole, plate.tp, plate.fup, plate.db)
        plate_rn = rows_per_side * (outer_plate + 2 * between + inner)
        flange_rn = rows_per_side * (
            3 * _bearing(plate.pb - hole, column.tf, column.fu, plate.db)
            + _bearing(c - hole, column.tf, column.fu, plate.db)
        )
    else:
        inner = _bearing(c - hole, plate.tp, plate.fup, plate.db)
        plate_rn = rows_per_side * (outer_plate + inner)
        flange_rn = rows_per_side * (
            _bearing(c - hole, column.tf, column.fu, plate.db)
            + 2.4 * plate.db * column.tf * column.fu
        )
    checks.append(
        Check("Bearing/tearout, end plate", "AISC 358-22 Eq. 6.7-12", vu, PHI_N * plate_rn)
    )
    checks.append(
        Check("Bearing/tearout, column flange", "AISC 358-22 Eq. 6.7-12", vu, PHI_N * flange_rn)
    )

    # Column side, 6.7.2.
    tcf_req = math.sqrt(1.11 * mf / (PHI_D * column.fy * yc_u))
    flange_force = PHI_D * column.fy * yc_u * column.tf**2 / (beam.d - beam.tf)
    ct = 0.5 if column_top else 1.0
    lb = beam.tf + 2.0 * plate.weld + 2.0 * plate.tp
    web_yield = PHI_D * (6.0 * ct * column.k + lb) * column.fy * column.tw
    crippling = PHI_CRIPPLING * web_crippling(beam, column, lb, near_end=near_column_end, e=e)
    unstiffened_ok = tcf_req <= column.tf and web_yield >= ffu and crippling >= ffu
    out.continuity_plates_required = not unstiffened_ok
    if yc_s is not None:
        tcf_req_s = math.sqrt(1.11 * mf / (PHI_D * column.fy * yc_s))
        checks.append(
            Check(
                "Column flange tcf,req (stiffened) ≤ tcf",
                "AISC 358-22 Eq. 6.7-13, Table 6.5/6.6",
                tcf_req_s,
                column.tf,
            )
        )
        out.notes.append(
            f"Unstiffened column flange: tcf,req = {format_number(tcf_req)}; continuity "
            f"plates of thickness {format_number(plate.tcp)} are provided."
        )
        if out.continuity_plates_required:
            out.fsu = ffu - min(flange_force, web_yield, crippling)
    else:
        checks.append(
            Check(
                "Column flange tcf,req ≤ tcf",
                "AISC 358-22 Eq. 6.7-13, Table 6.5/6.6",
                tcf_req,
                column.tf,
            )
        )
        checks.append(
            Check("Column web local yielding Ffu", "AISC 358-22 Eq. 6.7-16", ffu, web_yield)
        )
        checks.append(Check("Column web crippling Ffu", "AISC 358-22 Eq. 6.7-18", ffu, crippling))
        if out.continuity_plates_required:
            out.fsu = ffu - min(flange_force, web_yield, crippling)
            out.notes.append(
                "Continuity plates are required (6.7.2 Step 5): give their thickness "
                "to check the stiffened column flange."
            )
    out.limits = prequalification_limits(plate, beam, inch)
    return out


def prequalification_limits(plate: EndPlate, beam: Member, inch: float) -> list[Check]:
    """Table 6.1: each dimension against its tested range (a ratio above 1 is outside)."""
    values = {
        "tbf": beam.tf,
        "bbf": beam.bf,
        "d": beam.d,
        "tp": plate.tp,
        "bp": plate.bp,
        "g": plate.g,
        "pf": max(plate.pfi, plate.pfo),
        "pb": plate.pb,
    }
    out: list[Check] = []
    for name, ranges in TABLE_6_1.items():
        if plate.kind not in ranges:
            continue
        high, low = (bound * inch for bound in ranges[plate.kind])
        value = values[name]
        if name == "pf":
            value_low = min(plate.pfi, plate.pfo)
            out.append(_range_check("pfi, pfo", value, value_low, low, high))
            continue
        out.append(_range_check(name, value, value, low, high))
    if plate.g > beam.bf:
        out.append(Check("Gage g ≤ bbf", "AISC 358-22 6.6.1", plate.g, beam.bf))
    out.append(Check("End plate width bbf ≤ bp", "AISC 358-22 6.6.3", beam.bf, plate.bp))
    return out


def _range_check(name: str, high_value: float, low_value: float, low: float, high: float) -> Check:
    """The worse of ``value ≤ high`` and ``low ≤ value`` as one ratio."""
    upper = high_value / high if high > 0 else 0.0
    lower = low / low_value if low_value > 0 else math.inf
    if upper >= lower:
        return Check(f"{name} ≤ maximum", "AISC 358-22 Table 6.1", high_value, high)
    return Check(f"minimum ≤ {name}", "AISC 358-22 Table 6.1", low, low_value)


def probable_moment(
    ry: float, fy: float, fu: float, zb: float, *, cpr: float | None = None
) -> float:
    """Eq. 2.4-1 with Eq. 2.4-2 (``(Fy + Fu) / 2Fy ≤ 1.2``) unless ``cpr`` is given."""
    factor = cpr if cpr is not None else min((fy + fu) / (2.0 * fy), 1.2)
    return factor * ry * fy * zb


__all__ = [
    "PHI_D",
    "PHI_N",
    "TABLE_6_1",
    "Check",
    "EndPlate",
    "EndPlateResult",
    "Member",
    "bolt_heights",
    "check_end_plate",
    "column_yield_parameter",
    "hinge_offset",
    "plate_yield_parameter",
    "prequalification_limits",
    "probable_moment",
    "stiffener_height",
    "web_crippling",
]
