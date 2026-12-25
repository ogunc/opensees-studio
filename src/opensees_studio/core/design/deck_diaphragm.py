"""Steel deck diaphragms: shear strength and stiffness by AISI S310-13 and the SDI DDM4.

Pure formulas in the units of the SDI Diaphragm Design Manual, 4th edition:
kips and inches for the fasteners and the sheet, feet for the panel length
``L`` and the span ``Lv``; the diaphragm strengths come out in kips per foot
of diaphragm (kip/ft), the stiffness ``G'`` in kips per inch. A caller with
other units converts at the door.

The strength is the least of the connection strengths of an edge panel, an
interior panel and a corner fastener (S310 Eq. D1-1 to D1-3, DDM4 Eq. 2.5-1 to
2.5-3) and the plate buckling strength (DDM4 Eq. 2.3-2); the stiffness is
DDM4 Eq. 3.3-1 to 3.3-3. The fastener strengths are those of AISI S100-16
(arc spot welds J2.2, screws J4.3) as the manual applies them in its worked
examples. A fastener pattern (``36/7``: seven fasteners across a 36 in sheet)
is given by the terms of DDM4 Table 9-6.

No Qt, no OpenSees.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

#: Steel modulus the manual uses, ksi.
E_DECK = 29_500.0

#: DDM4 Table 2.4 (AISI S310-13), (Ω, φ) per load and fastener type.
FACTORS: dict[tuple[str, str], tuple[float, float]] = {
    ("seismic", "weld"): (3.00, 0.55),
    ("seismic", "screw"): (2.50, 0.65),
    ("wind", "weld"): (2.35, 0.70),
    ("wind", "screw"): (2.35, 0.70),
    ("other", "weld"): (2.65, 0.60),
    ("other", "screw"): (2.50, 0.65),
}
#: Plate (panel) buckling, DDM4 2.3.
BUCKLING_FACTORS = (2.00, 0.80)

#: DDM4 Eq. 3.3-3: the warping factor ρ by the number of spans of a sheet.
RHO_BY_SPANS = {1: 1.00, 2: 1.00, 3: 0.90, 4: 0.80, 5: 0.71, 6: 0.64}

#: Flexibility coefficients of DDM4 (in/kip times 1000 √t): S = c / (1000 √t).
FLEXIBILITY = {
    "weld": 1.15,
    "sidelap_screw": 3.0,
    "sidelap_weld": 1.25,
    "screw": 1.30,
    "powder": 1.25,
    "button_punch": 30.0,
}

#: Screw diameters, in.
SCREW_DIAMETER = {"#10": 0.190, "#12": 0.216, "#14": 0.240}


@dataclass(frozen=True)
class Pattern:
    """A fastener pattern across one sheet at a support (DDM4 Table 9-6).

    ``alpha`` is Σ|x|/w over the fasteners of the sheet, ``sum_x2`` Σ(x/w)², ``n_per_ft``
    the fasteners per foot of width at the end (those at the sheet edges count a
    half) and ``a`` the fasteners at the edge of the sheet (1, or 2 when doubled).
    """

    name: str
    alpha: float
    sum_x2: float
    n_per_ft: float
    a: int = 1


PATTERNS: dict[str, Pattern] = {
    p.name: p
    for p in (
        Pattern("36/9", 3.000, 1.278, 2.333, 2),
        Pattern("36/7", 2.000, 0.778, 2.000, 1),
        Pattern("36/5", 1.667, 0.722, 1.333, 1),
        Pattern("36/4", 1.333, 0.556, 1.000, 1),
        Pattern("30/6", 1.800, 0.700, 2.000, 1),
        Pattern("30/4", 1.600, 0.680, 1.200, 1),
    )
}


def arc_spot_weld(d: float, t: float, fu: float, fxx: float = 60.0, e: float = E_DECK) -> float:
    """Nominal shear of an arc spot (puddle) weld through one sheet, kips (S100 J2.2.2.1).

    ``d`` the visible diameter, ``t`` the sheet thickness (in), ``fu`` the sheet's and
    ``fxx`` the electrode's tensile strength (ksi). The lesser of the weld metal and
    the sheet around it.
    """
    de = min(0.7 * d - 1.5 * t, 0.55 * d)
    da = d - t
    weld = math.pi * de**2 / 4.0 * 0.75 * fxx
    ratio = da / t
    root = math.sqrt(e / fu)
    if ratio <= 0.815 * root:
        sheet = 2.20 * t * da * fu
    elif ratio < 1.397 * root:
        sheet = 0.280 * (1.0 + 5.59 * root / ratio) * t * da * fu
    else:
        sheet = 1.40 * t * da * fu
    return min(weld, sheet)


def sidelap_weld(d: float, t: float, fu: float) -> float:
    """Nominal shear of an arc spot weld at a sidelap, kips (DDM4 Eq. 6.3.1-1)."""
    return 0.75 * 2.2 * t * fu * (d - t)


def screw_bearing(d: float, t1: float, fu1: float, t2: float, fu2: float) -> float:
    """Nominal shear of a screw by tilting and bearing, kips (S100 J4.3.1).

    ``t1``/``fu1`` the sheet under the head, ``t2``/``fu2`` the member it is driven
    into. Between t2/t1 = 1.0 and 2.5 the strength is interpolated linearly.
    """
    bearing = min(2.7 * t1 * d * fu1, 2.7 * t2 * d * fu2)
    thin = min(4.2 * math.sqrt(t2**3 * d) * fu2, bearing)
    ratio = t2 / t1
    if ratio <= 1.0:
        return thin
    if ratio >= 2.5:
        return bearing
    return thin + (bearing - thin) * (ratio - 1.0) / 1.5


def flexibility(kind: str, t: float) -> float:
    """Fastener flexibility, in/kip (DDM4 3.3): ``c / (1000 √t)``."""
    return FLEXIBILITY[kind] / (1000.0 * math.sqrt(t))


def warping_reduction(h: float, lv: float, t: float) -> float:
    """λ of S310 D1-1 (DDM4 Eq. 2.5-2): ``1 - h Lv / (240 √t)``, at least 0.7 (h, t in; Lv ft)."""
    return max(1.0 - h * lv / (240.0 * math.sqrt(t)), 0.7)


@dataclass(frozen=True)
class Connections:
    """The connection strengths of one diaphragm, kip/ft (DDM4 2.5)."""

    edge: float
    interior: float
    corner: float
    b: float
    lam: float

    @property
    def nominal(self) -> float:
        return min(self.edge, self.interior, self.corner)

    @property
    def governing(self) -> str:
        values = {"edge": self.edge, "interior": self.interior, "corner": self.corner}
        return min(values, key=values.__getitem__)


def connection_strength(
    *,
    length: float,
    lv: float,
    h: float,
    t: float,
    end: Pattern,
    interior: Pattern,
    n_interior: int,
    n_sidelap: float,
    n_edge: float,
    pnf: float,
    pns: float,
    pnfs: float,
) -> Connections:
    """Sne, Sni and Snc of a panel of ``length`` ft (S310 D1-1 to D1-3).

    ``end`` the pattern at the two end supports of the sheet, ``interior`` at the
    ``n_interior`` supports between; ``n_sidelap`` the sidelap connectors and
    ``n_edge`` the edge connectors (to the perimeter member) over the length, both
    away from the supports; ``pnf``, ``pns`` and ``pnfs`` their nominal strengths,
    kips.
    """
    alpha_s = pns / pnf
    b = n_sidelap * alpha_s + 2.0 * n_interior * interior.sum_x2 + 4.0 * end.sum_x2
    lam = warping_reduction(h, lv, t)
    edge = ((2.0 * end.alpha + n_interior * interior.alpha) * pnf + n_edge * pnfs) / length
    inner = (2.0 * end.a * (lam - 1.0) + b) * pnf / length
    n = end.n_per_ft
    corner = pnf * math.sqrt(n**2 * b**2 / (length**2 * n**2 + b**2))
    return Connections(edge=edge, interior=inner, corner=corner, b=b, lam=lam)


def buckling_strength(lv: float, inertia: float, t: float, d: float, s: float) -> float:
    """Plate buckling of the deck, kip/ft (DDM4 Eq. 2.3-2).

    ``lv`` span, ft; ``inertia`` of the deck, in⁴ per foot of width; ``t``, the
    depth ``d`` and the developed width ``s`` of one flute pitch, in.
    """
    return float(7890.0 / lv**2 * (inertia**3 * t**3 * d / s) ** 0.25)


def available(nominal: float, omega: float, phi: float, method: str = "LRFD") -> float:
    """φ Sn (LRFD) or Sn / Ω (ASD)."""
    return phi * nominal if method == "LRFD" else nominal / omega


def stiffness(
    *,
    t: float,
    d: float,
    s: float,
    pitch_width: float,
    length: float,
    end: Pattern,
    interior: Pattern,
    n_interior: int,
    n_sidelap: float,
    sf: float,
    ss: float,
    warping: float,
    spans: int,
    e: float = E_DECK,
) -> tuple[float, float, float]:
    """``(G', C, Dn)`` of a bare deck diaphragm (DDM4 Eq. 3.3-1 to 3.3-3), G' in kip/in.

    ``pitch_width`` the sheet width ``w`` (in), ``length`` the panel (ft), ``sf`` and
    ``ss`` the support and sidelap flexibilities (in/kip), ``warping`` the constant
    ``D`` of DDM4 Table 3.3-2 (in), ``d`` and ``s`` the flute pitch and developed width.
    """
    length_in = 12.0 * length
    rho = RHO_BY_SPANS.get(spans, RHO_BY_SPANS[6])
    c = (
        (e * t / pitch_width)
        * sf
        * 2.0
        * length_in
        / (2.0 * end.alpha + n_interior * interior.alpha + 2.0 * n_sidelap * sf / ss)
    )
    dn = warping / length_in
    g = e * t / (2.6 * s / d + rho * dn + c)
    return g, c, dn


@dataclass(frozen=True)
class DeckProfile:
    """A deck profile (DDM4 Table 3.3-2 and the SDI load tables), inches.

    ``depth`` the rib height ``h``, ``pitch`` the flute pitch ``d``, ``developed`` the
    developed width ``s`` of one pitch, ``width`` the sheet width ``w``; per gauge the
    design thickness ``t``, the inertia ``I`` (in⁴/ft) and the warping constants ``D``
    (in) with a fastener in every valley, every other and every third.
    """

    name: str
    depth: float
    pitch: float
    developed: float
    width: float
    thickness: dict[str, float]
    inertia: dict[str, float]
    warping: dict[str, tuple[float, float, float]]


#: Wide rib roof deck, 1.5 in deep, 36 in sheets.
WR = DeckProfile(
    name="WR",
    depth=1.5,
    pitch=6.0,
    developed=8.19,
    width=36.0,
    thickness={"22": 0.0295, "20": 0.0358, "18": 0.0474, "16": 0.0598},
    inertia={"22": 0.173, "20": 0.210, "18": 0.279, "16": 0.353},
    warping={
        "22": (1237.0, 10329.0, 21247.0),
        "20": (925.0, 7726.0, 15893.0),
        "18": (607.0, 5071.0, 10432.0),
        "16": (429.0, 3579.0, 7362.0),
    },
)
PROFILES: dict[str, DeckProfile] = {WR.name: WR}

#: Which column of ``DeckProfile.warping`` a 36 in pattern takes: a fastener in every
#: valley (6 valleys, 7 or 9 fasteners), every other (4 or 5) or every third.
VALLEYS = {"36/9": 0, "36/7": 0, "36/5": 1, "36/4": 1, "36/3": 2}


def fpx(
    forces: list[float], weights: list[float], sds: float, ie: float
) -> list[tuple[float, float, float, float]]:
    """ASCE 7-16 Eq. 12.10-1 to 12.10-3 per level, lowest first.

    ``forces`` the storey forces Fi of the vertical distribution, ``weights`` the
    weights wi (= wpx, the weight tributary to the diaphragm). Returns per level
    ``(Fpx, Eq. 12.10-1 value, lower 0.2 SDS Ie wpx, upper 0.4 SDS Ie wpx)``.
    """
    out: list[tuple[float, float, float, float]] = []
    for x in range(len(forces)):
        f_above = sum(forces[x:])
        w_above = sum(weights[x:])
        wpx = weights[x]
        value = f_above / w_above * wpx if w_above > 0.0 else 0.0
        low, high = 0.2 * sds * ie * wpx, 0.4 * sds * ie * wpx
        out.append((min(max(value, low), high), value, low, high))
    return out


def collector_force(
    fx: float, fpx_formula: float, fpx_min: float, fpx_max: float, omega0: float
) -> float:
    """The level force collectors are designed for, ASCE 7-16 12.10.2.1 (ρ = 1).

    The largest of ``Ω0 Fx`` (the ELF storey force), ``Ω0 Fpx`` (Eq. 12.10-1, before
    its limits) and ``Fpx,min`` (Eq. 12.10-2), but not more than ``Fpx,max``
    (Eq. 12.10-3).
    """
    return min(max(omega0 * fx, omega0 * fpx_formula, fpx_min), fpx_max)


__all__ = [
    "BUCKLING_FACTORS",
    "E_DECK",
    "FACTORS",
    "FLEXIBILITY",
    "PATTERNS",
    "PROFILES",
    "RHO_BY_SPANS",
    "SCREW_DIAMETER",
    "VALLEYS",
    "WR",
    "Connections",
    "DeckProfile",
    "Pattern",
    "arc_spot_weld",
    "available",
    "buckling_strength",
    "collector_force",
    "connection_strength",
    "flexibility",
    "fpx",
    "screw_bearing",
    "sidelap_weld",
    "stiffness",
    "warping_reduction",
]
