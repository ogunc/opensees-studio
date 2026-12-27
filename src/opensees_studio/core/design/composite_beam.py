"""Composite steel beams with a concrete slab: AISC 360-22 Chapter I (I1, I3, I4, I8).

A steel I-shape carries a concrete slab, solid or cast on a formed steel deck,
through steel headed stud anchors. Read from the Specification (August 1, 2022)
and its Commentary:

* **I1.3** material limits: ``3 ksi ≤ f'c ≤ 10 ksi`` (normal weight) or
  ``≤ 6 ksi`` (lightweight); ``Fy ≤ 75 ksi``.
* **I3.1a** effective width: each side of the beam the least of one-eighth of
  the span, one-half the distance to the adjacent beam, and the distance to
  the edge of the slab.
* **I3.1b** strength during construction: without shores the steel section
  alone carries the loads placed before the concrete hardens (Chapter F).
* **I3.2a** positive flexure, ``φb = 0.90`` / ``Ωb = 1.67``: the plastic stress
  distribution when ``h/tw ≤ 3.76 √(E/Fy)``, else the superposition of
  elastic stresses with the effect of shoring (first yield).
* **I3.2c** formed steel deck: rib height ``hr ≤ 3 in.``, average rib width
  ``wr ≥ 2 in.``, studs at least 1½ in. above the deck with ½ in. of cover,
  at least 2 in. of concrete above the deck. With the ribs perpendicular to
  the beam the concrete below the top of the deck is neglected; parallel to
  it, it may be counted.
* **I3.2d** horizontal shear ``V' = min(0.85 f'c Ac, Fy As, ΣQn)`` (I3-1a/b/c);
  the ductility of the shear connection is checked with the Commentary's
  conditions (span ≤ 30 ft, at least 50 % composite, or at least 16 kip/ft of
  connector strength along the shear span).
* **I4.3** shear: the steel section alone (Chapter G).
* **I8.1, I8.2** studs: ``dsa ≤ ¾ in.``, ``dsa ≤ 2.5 tf`` unless welded over
  the web, length at least four diameters; ``Qn = 0.5 Asa √(f'c Ec) ≤ Rg Rp
  Asa Fu`` (I8-1) with ``Rg``/``Rp`` of the User Note's table; ``Ec = wc^1.5
  √f'c`` (ksi, pcf). I8.2d: spacing at least 4 d (6 d along the beam when no
  deck rib is perpendicular to it), at most 8 times the slab thickness or
  36 in.
* **Commentary I3.2** (C-I3-1 to C-I3-4): the lower-bound moment of inertia
  ``ILB`` and the equivalent ``Iequiv = Is + √(ΣQn/Cf) (Itr - Is)`` with
  ``0.25 ≤ ΣQn/Cf ≤ 1`` (the 0.75 factor of earlier editions is gone in
  2022); the plastic stress distribution C-I3-6 to C-I3-10.

The plastic neutral axis and the elastic transformed section are found for
any slab (topping, plus the rib concrete when the ribs run along the beam);
the I-shape is its two flanges and a web whose thickness makes up the table's
area, so ``As`` is the tabulated one. Everything is in consistent units; the
code limits written in inches and ksi are scaled with ``inch`` and ``ksi``,
the length of one inch and the stress of one ksi in those units.

No Qt, no OpenSees.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Literal

from opensees_studio.core.design.aisc360 import (
    IShape,
    Method,
    Steel,
    Strength,
    _available,
    flexure_major,
    shear_major,
)
from opensees_studio.core.design.calc import CalcStep, LimitStateCheck
from opensees_studio.core.number_format import format_number

DeckOrientation = Literal["perpendicular", "parallel", "solid"]
"""How the deck ribs run with respect to the beam; ``solid`` is a slab without deck."""

#: Commentary I3.2: Iequiv and Seff are not used below a quarter composite.
MIN_COMPOSITE = 0.25
#: Commentary I3.2d.1: at or above this degree of composite action the studs are ductile enough.
DUCTILE_COMPOSITE = 0.50


def _fmt(value: float) -> str:
    return format_number(value)


# ──────────────────────────── inputs ────────────────────────────
@dataclass(frozen=True)
class Slab:
    """The concrete slab over the beam, in consistent units.

    ``tc`` is the concrete above the deck (the whole slab when ``orientation`` is
    ``solid``), ``hr`` the rib height, ``wr`` the average width of a concrete
    rib and ``pitch`` the rib spacing.
    """

    tc: float
    fc: float
    Ec: float
    orientation: DeckOrientation = "perpendicular"
    hr: float = 0.0
    wr: float = 0.0
    pitch: float = 0.0
    lightweight: bool = False

    @property
    def depth(self) -> float:
        """Total slab thickness above the top of the steel."""
        return self.tc + (0.0 if self.orientation == "solid" else self.hr)

    @property
    def rib_fraction(self) -> float:
        """Share of the slab's width the concrete ribs fill (parallel ribs only)."""
        if self.orientation != "parallel" or self.pitch <= 0.0:
            return 0.0
        return min(self.wr / self.pitch, 1.0)

    def layers(self, b: float) -> list[tuple[float, float, float]]:
        """``(width, top, bottom)`` of the concrete counted, measured down from the slab top."""
        out = [(b, 0.0, self.tc)]
        if self.rib_fraction > 0.0 and self.hr > 0.0:
            out.append((b * self.rib_fraction, self.tc, self.tc + self.hr))
        return out


@dataclass(frozen=True)
class Studs:
    """Steel headed stud anchors: diameter, tensile strength, installed height."""

    diameter: float
    Fu: float
    height: float
    per_rib: int = 1
    """Studs side by side in one rib (or one row across the flange)."""
    strong: bool = True
    """Perpendicular deck: ``e_mid-ht ≥ 2 in.`` (strong position); Rp 0.75 instead of 0.6."""

    @property
    def area(self) -> float:
        return math.pi * self.diameter**2 / 4.0


def concrete_modulus(wc_pcf: float, fc_ksi: float) -> float:
    """I8-1 note: ``Ec = wc^1.5 √f'c`` in ksi, ``wc`` in lb/ft³ and ``f'c`` in ksi."""
    return float(wc_pcf**1.5 * math.sqrt(fc_ksi))


def effective_width(
    span: float,
    sides: tuple[float | None, float | None],
    edges: tuple[float | None, float | None] = (None, None),
) -> tuple[float, tuple[CalcStep, ...]]:
    """I3.1a: the sum over both sides of min(span/8, half the spacing, edge distance).

    ``sides`` holds the distance to the adjacent beam on each side (None: there is
    none); ``edges`` the distance to the slab edge (None: no edge). A side with
    neither contributes nothing.
    """
    total = 0.0
    steps: list[CalcStep] = []
    for name, spacing, edge in zip(("left", "right"), sides, edges, strict=True):
        options = [span / 8.0]
        if spacing is not None:
            options.append(spacing / 2.0)
        if edge is not None:
            options.append(edge)
        width = 0.0 if spacing is None and edge is None else max(min(options), 0.0)
        total += width
        text = [f"L/8 = {_fmt(span / 8.0)}"]
        if spacing is not None:
            text.append(f"s/2 = {_fmt(spacing / 2.0)}")
        if edge is not None:
            text.append(f"edge = {_fmt(edge)}")
        steps.append(CalcStep(f"b {name}", "min(L/8, s/2, edge)", ", ".join(text), width))
    steps.append(CalcStep("Effective width", "b = b left + b right", "", total))
    return total, tuple(steps)


def concrete_area(slab: Slab, b: float) -> float:
    """``Ac`` within the effective width (I3.2c.2 and I3.2c.3)."""
    return sum(width * (bottom - top) for width, top, bottom in slab.layers(b))


def stud_factors(slab: Slab, studs: Studs) -> tuple[float, float, str]:
    """``(Rg, Rp, condition)`` of I8.2a (the User Note's table)."""
    if slab.orientation == "solid":
        return 1.0, 0.75, "no decking, studs welded to the steel shape"
    if slab.orientation == "parallel":
        ratio = slab.wr / slab.hr if slab.hr > 0.0 else math.inf
        if ratio >= 1.5 or studs.per_rib > 1:
            return 1.0, 0.75, f"deck parallel, wr/hr = {_fmt(ratio)}"
        return 0.85, 0.75, f"deck parallel, wr/hr = {_fmt(ratio)} < 1.5, one stud"
    rg = {1: 1.0, 2: 0.85}.get(studs.per_rib, 0.7)
    rp = 0.75 if studs.strong else 0.6
    position = "strong (e_mid-ht ≥ 2 in.)" if studs.strong else "weak (e_mid-ht < 2 in.)"
    return rg, rp, f"deck perpendicular, {studs.per_rib} stud(s) per rib, {position}"


def stud_strength(slab: Slab, studs: Studs) -> tuple[float, tuple[CalcStep, ...]]:
    """I8-1: ``Qn = 0.5 Asa √(f'c Ec) ≤ Rg Rp Asa Fu`` of one stud."""
    rg, rp, condition = stud_factors(slab, studs)
    asa = studs.area
    concrete = 0.5 * asa * math.sqrt(slab.fc * slab.Ec)
    steel = rg * rp * asa * studs.Fu
    qn = min(concrete, steel)
    return qn, (
        CalcStep("Asa", "π dsa² / 4", _fmt(studs.diameter), asa),
        CalcStep("Rg, Rp", "I8.2a", f"{condition}: Rg = {rg:g}, Rp = {rp:g}", None),
        CalcStep(
            "Concrete",
            "0.5 Asa √(f'c Ec)",
            f"f'c = {_fmt(slab.fc)}, Ec = {_fmt(slab.Ec)}",
            concrete,
        ),
        CalcStep("Steel", "Rg Rp Asa Fu", f"Fu = {_fmt(studs.Fu)}", steel),
        CalcStep("Qn", "I8-1", "", qn),
    )


# ──────────────────────────── the steel section ────────────────────────────
def steel_parts(shape: IShape) -> list[tuple[float, float, float]]:
    """``(width, top, bottom)`` of the flanges and web, down from the top of steel.

    The web thickness is the one that gives the table's area ``A`` (fillets
    included), so ``As Fy`` is that of the Manual.
    """
    web_height = shape.d - 2.0 * shape.tf
    tw = (shape.A - 2.0 * shape.bf * shape.tf) / web_height if web_height > 0.0 else shape.tw
    tw = max(tw, 0.0)
    return [
        (shape.bf, 0.0, shape.tf),
        (tw, shape.tf, shape.d - shape.tf),
        (shape.bf, shape.d - shape.tf, shape.d),
    ]


def _area_above(parts: list[tuple[float, float, float]], depth: float) -> tuple[float, float]:
    """``(area, first moment about the top)`` of the parts above ``depth`` (down from the top)."""
    area = moment = 0.0
    for width, top, bottom in parts:
        cut = min(bottom, depth)
        if cut > top:
            a = width * (cut - top)
            area += a
            moment += a * (top + cut) / 2.0
    return area, moment


def _depth_for_area(parts: list[tuple[float, float, float]], target: float) -> float:
    """The depth down from the top of ``parts`` above which the area is ``target``."""
    remaining = target
    for width, top, bottom in parts:
        a = width * (bottom - top)
        if remaining <= a or width <= 0.0:
            return top + (remaining / width if width > 0.0 else 0.0)
        remaining -= a
    return parts[-1][2]


@dataclass(frozen=True)
class PlasticResult:
    """C-I3-6 to C-I3-10: the plastic stress distribution for positive moment."""

    Mn: float
    C: float
    """Compression force in the concrete."""
    a: float
    """Depth of the concrete stress block from the top of the slab."""
    d1: float
    """From the concrete's compression force to the top of the steel."""
    steel_compression: float
    pna: float
    """Plastic neutral axis: down from the top of the steel (negative: in the slab)."""
    location: str
    steps: tuple[CalcStep, ...] = ()


def plastic_moment(shape: IShape, fy: float, slab: Slab, b: float, c: float) -> PlasticResult:
    """The nominal positive moment for a concrete compression ``C`` (C-I3-10, any slab)."""
    parts = steel_parts(shape)
    py = shape.A * fy
    layers = slab.layers(b)
    # The concrete block: 0.85 f'c over the slab from its top down to depth a.
    a = _depth_for_area(layers, c / (0.85 * slab.fc))
    area_c, moment_c = _area_above(layers, a)
    zc = moment_c / area_c if area_c > 0.0 else 0.0
    d1 = slab.depth - zc
    cs = max((py - c) / 2.0, 0.0)
    if cs > 0.0:
        x = _depth_for_area(parts, cs / fy)
        area_s, moment_s = _area_above(parts, x)
        y_cs = moment_s / area_s if area_s > 0.0 else 0.0
        location = "top flange" if x <= shape.tf else "web"
        pna = x
    else:
        y_cs = 0.0
        location = "slab"
        pna = -(slab.depth - a)
    tension = py - cs
    total_area, total_moment = _area_above(parts, shape.d)
    # Tension: the whole section minus the compressed part.
    y_t = (total_moment - cs / fy * y_cs) / (total_area - cs / fy) if tension > 0.0 else 0.0
    mn = c * d1 + tension * y_t - cs * y_cs
    steps = (
        CalcStep("C", "min(Fy As, 0.85 f'c Ac, ΣQn)", "", c),
        CalcStep("a", "depth of 0.85 f'c holding C", "", a),
        CalcStep("d1", "C to the top of steel", "", d1),
        CalcStep("Steel in compression", "(As Fy - C) / 2", f"PNA in the {location}", cs),
        CalcStep("PNA", "below the top of steel", "", pna),
        CalcStep("Mn", "C d1 + T yT - Cs yC (C-I3-10)", "", mn),
    )
    return PlasticResult(mn, c, a, d1, cs, pna, location, steps)


# ──────────────────────────── elastic properties ────────────────────────────
@dataclass(frozen=True)
class Transformed:
    """The uncracked transformed section (concrete in compression only), fully composite."""

    Itr: float
    ena: float
    """Elastic neutral axis down from the top of the steel (negative: in the slab)."""
    n: float

    def s_bottom(self, d: float) -> float:
        """Elastic section modulus to the bottom fibre of the steel."""
        return self.Itr / (d - self.ena)


def transformed_section(shape: IShape, slab: Slab, b: float, es: float) -> Transformed:
    """``Itr``: the steel and the concrete above the elastic neutral axis, ``n = Es/Ec``."""
    n = es / slab.Ec
    depth = slab.depth
    # Concrete layers with their position measured down from the top of steel (negative).
    concrete = [(w / n, top - depth, bottom - depth) for w, top, bottom in slab.layers(b)]
    ys = shape.d / 2.0

    def first_moment(y: float) -> float:
        total = shape.A * (ys - y)
        for width, top, bottom in concrete:
            cut = min(bottom, y)
            if cut > top:
                a = width * (cut - top)
                total -= a * (y - (top + cut) / 2.0)
        return total

    lo, hi = -depth, shape.d
    for _ in range(200):
        mid = 0.5 * (lo + hi)
        if first_moment(mid) > 0.0:
            lo = mid
        else:
            hi = mid
    y = 0.5 * (lo + hi)
    itr = shape.Ix + shape.A * (ys - y) ** 2
    for width, top, bottom in concrete:
        cut = min(bottom, y)
        if cut > top:
            h = cut - top
            itr += width * h**3 / 12.0 + width * h * (y - (top + cut) / 2.0) ** 2
    return Transformed(itr, y, n)


def lower_bound_inertia(
    shape: IShape, fy: float, slab: Slab, b: float, sum_qn: float
) -> tuple[float, tuple[CalcStep, ...]]:
    """C-I3-1 and C-I3-2: ``ILB`` with the stud force ``ΣQn`` (at most Cf)."""
    cf = min(shape.A * fy, 0.85 * slab.fc * concrete_area(slab, b))
    force = min(sum_qn, cf)
    plastic = plastic_moment(shape, fy, slab, b, force)
    d1, d3 = plastic.d1, shape.d / 2.0
    area = force / fy
    y_ena = (shape.A * d3 + area * (2.0 * d3 + d1)) / (shape.A + area)
    ilb = shape.Ix + shape.A * (y_ena - d3) ** 2 + area * (2.0 * d3 + d1 - y_ena) ** 2
    return ilb, (
        CalcStep("d1", "concrete force to the top of steel", "", d1),
        CalcStep("YENA", "C-I3-2", f"ΣQn = {_fmt(force)}", y_ena),
        CalcStep("ILB", "C-I3-1", "", ilb),
    )


def equivalent_inertia(is_: float, itr: float, ratio: float) -> float:
    """C-I3-3: ``Iequiv = Is + √(ΣQn/Cf) (Itr - Is)``, the ratio capped at 1."""
    return is_ + math.sqrt(min(max(ratio, 0.0), 1.0)) * (itr - is_)


# ──────────────────────────── the check ────────────────────────────
@dataclass(frozen=True)
class CompositeBeamInput:
    """One composite beam and its demands, in consistent units.

    ``mu`` is the largest positive (sagging) required moment of the load sets,
    ``mu_construction`` the one of the loads before the concrete hardens (on the
    steel alone unless ``shored``), ``vu`` the largest shear. ``live_deflection``
    is the deflection under the live load computed with the steel section's
    ``Ix`` (the analysis'), scaled here to the composite inertia;
    ``construction_deflection`` the one under the wet concrete and self weight.
    ``studs_per_half`` is the number of studs between the point of maximum
    moment and each support; None designs it.
    """

    name: str
    shape: IShape
    steel: Steel
    slab: Slab
    studs: Studs
    span: float
    b: float
    mu: float
    vu: float = 0.0
    mu_construction: float = 0.0
    construction_unbraced: float = 0.0
    cb: float = 1.0
    shored: bool = False
    method: Method = "LRFD"
    studs_per_half: int | None = None
    live_deflection: float | None = None
    live_limit: float = 360.0
    construction_deflection: float | None = None
    deflection_method: Literal["lower_bound", "equivalent"] = "lower_bound"
    inch: float = 1.0
    ksi: float = 1.0
    width_steps: tuple[CalcStep, ...] = ()
    over_web: bool = True
    """The studs stand over the web (one per row): the 2.5 tf limit does not apply."""


@dataclass
class CompositeBeamResult:
    """The outcome of one composite beam."""

    name: str
    checks: list[LimitStateCheck] = field(default_factory=list)
    details: list[tuple[str, bool, str]] = field(default_factory=list)
    """``(requirement, met, text)`` of the detailing provisions."""
    notes: list[str] = field(default_factory=list)
    studs_per_half: int = 0
    qn: float = 0.0
    composite: float = 0.0
    """ΣQn / Cf."""
    phi_mn: float = 0.0
    inertia: float = 0.0
    """The composite moment of inertia of the deflections (ILB or Iequiv)."""
    camber: float = 0.0
    b: float = 0.0

    @property
    def ratio(self) -> float:
        return max((c.ratio for c in self.checks), default=0.0)

    @property
    def governing(self) -> LimitStateCheck | None:
        return max(self.checks, key=lambda c: c.ratio, default=None)

    @property
    def ok(self) -> bool:
        return self.ratio <= 1.0 and all(met for _r, met, _t in self.details)


def _ratio(demand: float, capacity: float) -> float:
    if capacity <= 0.0:
        return math.inf if demand > 0.0 else 0.0
    return abs(demand) / capacity


def _required_force(inp: CompositeBeamInput, cf: float) -> float:
    """The least concrete force C whose φMn reaches ``mu`` (Cf when even that falls short)."""
    lo, hi = MIN_COMPOSITE * cf, cf
    target = inp.mu

    def capacity(c: float) -> float:
        return _available(
            plastic_moment(inp.shape, inp.steel.Fy, inp.slab, inp.b, c).Mn, "flexure", inp.method
        )

    if capacity(lo) >= target:
        return lo
    if capacity(hi) < target:
        return hi
    for _ in range(80):
        mid = 0.5 * (lo + hi)
        if capacity(mid) >= target:
            hi = mid
        else:
            lo = mid
    return hi


def _ribs_per_half(inp: CompositeBeamInput) -> int | None:
    """Ribs between a support and mid-span for a perpendicular deck (None otherwise)."""
    if inp.slab.orientation != "perpendicular" or inp.slab.pitch <= 0.0:
        return None
    return max(math.floor(inp.span / 2.0 / inp.slab.pitch), 0)


def _details(inp: CompositeBeamInput, studs_half: int) -> list[tuple[str, bool, str]]:
    inch, ksi = inp.inch, inp.ksi
    slab, studs, shape = inp.slab, inp.studs, inp.shape
    out: list[tuple[str, bool, str]] = []
    fc_max = 6.0 if slab.lightweight else 10.0
    out.append(
        (
            "I1.3(a) concrete strength",
            3.0 * ksi * 0.999 <= slab.fc <= fc_max * ksi * 1.001,
            f"f'c = {_fmt(slab.fc / ksi)} ksi, limits 3 to {fc_max:g} ksi",
        )
    )
    out.append(
        (
            "I1.3(b) steel yield stress",
            inp.steel.Fy <= 75.0 * ksi * 1.001,
            f"Fy = {_fmt(inp.steel.Fy / ksi)} ksi ≤ 75 ksi",
        )
    )
    if slab.orientation != "solid":
        out.append(
            (
                "I3.2c(a) rib height",
                slab.hr <= 3.0 * inch * 1.001,
                f"hr = {_fmt(slab.hr / inch)} in. ≤ 3 in.",
            )
        )
        out.append(
            (
                "I3.2c(a) rib width",
                slab.wr >= 2.0 * inch * 0.999,
                f"wr = {_fmt(slab.wr / inch)} in. ≥ 2 in.",
            )
        )
        out.append(
            (
                "I3.2c(c) slab above the deck",
                slab.tc >= 2.0 * inch * 0.999,
                f"tc = {_fmt(slab.tc / inch)} in. ≥ 2 in.",
            )
        )
        above = studs.height - slab.hr
        out.append(
            (
                "I3.2c(b) stud above the deck",
                above >= 1.5 * inch * 0.999,
                f"{_fmt(above / inch)} in. ≥ 1.5 in.",
            )
        )
    cover = slab.depth - studs.height
    out.append(
        (
            "I3.2c(b) cover over the stud",
            cover >= 0.5 * inch * 0.999,
            f"{_fmt(cover / inch)} in. ≥ 0.5 in.",
        )
    )
    out.append(
        (
            "I8.1 stud diameter",
            studs.diameter <= 0.75 * inch * 1.001,
            f"dsa = {_fmt(studs.diameter / inch)} in. ≤ 3/4 in.",
        )
    )
    if not inp.over_web:
        out.append(
            (
                "I8.1 stud on the flange",
                studs.diameter <= 2.5 * shape.tf * 1.001,
                f"dsa ≤ 2.5 tf = {_fmt(2.5 * shape.tf / inch)} in.",
            )
        )
    out.append(
        (
            "I8.2 stud length",
            studs.height >= 4.0 * studs.diameter * 0.999,
            f"{_fmt(studs.height / inch)} in. ≥ 4 dsa",
        )
    )
    if studs_half > 0:
        rows = math.ceil(studs_half / max(studs.per_rib, 1))
        spacing = inp.span / 2.0 / rows
        s_max = min(8.0 * slab.depth, 36.0 * inch)
        out.append(
            (
                "I8.2d(e) maximum spacing",
                spacing <= s_max * 1.001,
                f"average {_fmt(spacing / inch)} in. ≤ {_fmt(s_max / inch)} in.",
            )
        )
        if slab.orientation != "perpendicular":
            s_min = 6.0 * studs.diameter
            out.append(
                (
                    "I8.2d(d) minimum spacing",
                    spacing >= s_min * 0.999,
                    f"{_fmt(spacing / inch)} in. ≥ 6 dsa = {_fmt(s_min / inch)} in.",
                )
            )
    return out


def check_composite_beam(inp: CompositeBeamInput) -> CompositeBeamResult:
    """Every Chapter I check of one simply supported composite beam."""
    shape, steel, slab, studs = inp.shape, inp.steel, inp.slab, inp.studs
    fy, es = steel.Fy, steel.E
    result = CompositeBeamResult(inp.name, b=inp.b)
    ac = concrete_area(slab, inp.b)
    cf = min(shape.A * fy, 0.85 * slab.fc * ac)
    qn, qn_steps = stud_strength(slab, studs)
    result.qn = qn
    ribs = _ribs_per_half(inp)
    if inp.studs_per_half is not None:
        n = inp.studs_per_half
    else:
        required = _required_force(inp, cf)
        n = max(math.ceil(required / qn - 1e-9), 1) if qn > 0.0 else 0
        feet = 12.0 * inp.inch
        if qn > 0.0 and inp.span > 30.0 * feet * 1.0001:
            # Meet one of the Commentary's ductility conditions: 50 % composite or
            # 16 kip/ft of stud strength along the shear span.
            kip_per_ft = inp.ksi * inp.inch**2 / feet
            half = min(
                math.ceil(DUCTILE_COMPOSITE * cf / qn - 1e-9),
                math.ceil(16.0 * kip_per_ft * inp.span / 2.0 / qn - 1e-9),
            )
            n = max(n, half)
        if ribs is not None and studs.per_rib > 0:
            # Fill whole ribs: the studs of a rib share it.
            n = math.ceil(n / studs.per_rib) * studs.per_rib
    result.studs_per_half = n
    sum_qn = n * qn
    c = min(cf, sum_qn)
    result.composite = c / cf if cf > 0.0 else 0.0
    if ribs is not None and n > ribs * studs.per_rib:
        result.notes.append(
            f"{n} studs per half span do not fit in {ribs} ribs at {studs.per_rib} per rib."
        )
        result.details.append(
            ("I8.2c studs fit in the ribs", False, f"{n} > {ribs} × {studs.per_rib}")
        )
    if result.composite < MIN_COMPOSITE - 1e-9:
        result.notes.append(
            f"Composite action {result.composite:.0%} is below 25 %: the Commentary's "
            "Iequiv does not apply."
        )

    # Construction stage (I3.1b): the steel section alone.
    if not inp.shored and inp.mu_construction > 0.0:
        construction = flexure_major(
            shape, steel, inp.method, unbraced=inp.construction_unbraced, cb=inp.cb
        )
        result.checks.append(
            LimitStateCheck(
                "Construction flexure (steel alone)",
                f"I3.1b, {construction.equation}",
                inp.mu_construction,
                construction.available,
                _ratio(inp.mu_construction, construction.available),
                construction.steps,
            )
        )

    # Positive flexure (I3.2a).
    web_limit = 3.76 * math.sqrt(es / fy)
    if shape.web_ratio <= web_limit:
        plastic = plastic_moment(shape, fy, slab, inp.b, c)
        nominal = plastic.Mn
        available = _available(nominal, "flexure", inp.method)
        steps = (
            CalcStep("Cf", "min(Fy As, 0.85 f'c Ac)", f"Ac = {_fmt(ac)}", cf),
            CalcStep("ΣQn", "n Qn", f"n = {n}, Qn = {_fmt(qn)}", sum_qn),
            *plastic.steps,
        )
        equation = f"I3.2a(a) plastic, PNA in the {plastic.location}"
    else:
        trans = transformed_section(shape, slab, inp.b, es)
        s_tr = trans.s_bottom(shape.d)
        s_eff = shape.Sx + math.sqrt(min(result.composite, 1.0)) * (s_tr - shape.Sx)
        pre = 0.0 if inp.shored else inp.mu_construction
        # First yield of the bottom flange: Mpre / Ss + (M - Mpre) / Seff = Fy.
        nominal = pre + (fy - pre / shape.Sx) * s_eff if pre / shape.Sx < fy else pre
        available = _available(nominal, "flexure", inp.method)
        steps = (
            CalcStep("Str", "Itr / (d - ENA)", "", s_tr),
            CalcStep("Seff", "Ss + √(ΣQn/Cf)(Str - Ss) (C-I3-4)", "", s_eff),
            CalcStep("Mn", "first yield, loads before hardening on the steel", "", nominal),
        )
        equation = "I3.2a(b) elastic (h/tw > 3.76 √(E/Fy))"
    result.phi_mn = available
    result.checks.append(
        LimitStateCheck(
            "Positive flexure (composite)",
            equation,
            inp.mu,
            available,
            _ratio(inp.mu, available),
            steps,
        )
    )

    # Shear (I4.3): the steel alone.
    shear: Strength = shear_major(shape, steel, inp.method)
    if inp.vu > 0.0:
        result.checks.append(
            LimitStateCheck(
                "Shear (steel alone)",
                f"I4.3, {shear.equation}",
                inp.vu,
                shear.available,
                _ratio(inp.vu, shear.available),
                shear.steps,
            )
        )

    # Studs: the force the moment needs against what they give.
    if inp.studs_per_half is not None and inp.mu > 0.0:
        needed = _required_force(inp, cf)
        result.checks.append(
            LimitStateCheck(
                "Steel anchors (ΣQn)",
                "I3.2d, I8.2c",
                needed,
                sum_qn,
                _ratio(needed, sum_qn),
                qn_steps,
            )
        )

    # Ductility of the shear connection (Commentary I3.2d.1).
    feet = 12.0 * inp.inch
    kip_per_ft = 1.0 * inp.ksi * inp.inch**2 / feet
    per_length = 2.0 * sum_qn / inp.span if inp.span > 0.0 else 0.0
    if not (
        inp.span <= 30.0 * feet * 1.0001
        or result.composite >= DUCTILE_COMPOSITE - 1e-9
        or per_length >= 16.0 * kip_per_ft * 0.9999
    ):
        result.notes.append(
            "The studs may lack slip capacity (Commentary I3.2d.1): span over 30 ft, less "
            "than 50 % composite and under 16 kip/ft of stud strength. Evaluate the slip or "
            "add studs."
        )

    # Deflections.
    trans = transformed_section(shape, slab, inp.b, es)
    if inp.deflection_method == "equivalent":
        inertia = equivalent_inertia(shape.Ix, trans.Itr, result.composite)
        inertia_steps: tuple[CalcStep, ...] = (
            CalcStep("Itr", "transformed, uncracked", f"n = {_fmt(trans.n)}", trans.Itr),
            CalcStep("Iequiv", "C-I3-3", f"ΣQn/Cf = {result.composite:.3f}", inertia),
        )
    else:
        inertia, inertia_steps = lower_bound_inertia(shape, fy, slab, inp.b, sum_qn)
    result.inertia = inertia
    if inp.live_deflection is not None and inertia > 0.0:
        delta = abs(inp.live_deflection) * shape.Ix / inertia
        allowable = inp.span / inp.live_limit
        result.checks.append(
            LimitStateCheck(
                "Live load deflection",
                f"L/{inp.live_limit:g}",
                delta,
                allowable,
                _ratio(delta, allowable),
                (
                    *inertia_steps,
                    CalcStep(
                        "Δ", "Δ(Is) Is / I", f"Δ(Is) = {_fmt(abs(inp.live_deflection))}", delta
                    ),
                ),
            )
        )
    if inp.construction_deflection is not None and not inp.shored:
        # Design Guide 3, as in the Manual's Example I.1: 80 % of the simple-span
        # deflection, rounded down to ¼ in.
        quarter = 0.25 * inp.inch
        camber = math.floor(0.8 * abs(inp.construction_deflection) / quarter) * quarter
        result.camber = max(camber, 0.0)

    result.details.extend(_details(inp, n))
    return result


__all__ = [
    "CompositeBeamInput",
    "CompositeBeamResult",
    "DeckOrientation",
    "PlasticResult",
    "Slab",
    "Studs",
    "Transformed",
    "check_composite_beam",
    "concrete_area",
    "concrete_modulus",
    "effective_width",
    "equivalent_inertia",
    "lower_bound_inertia",
    "plastic_moment",
    "steel_parts",
    "stud_factors",
    "stud_strength",
    "transformed_section",
]
