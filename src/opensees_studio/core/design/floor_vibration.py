"""Walking vibration of steel-framed floors: AISC Design Guide 11, 2nd edition, Chapter 4.

Read from the Design Guide (Sections 3.1 to 3.5, 4.1; Tables 3-1, 4-1, 4-2;
Examples 4.1 and 4.2):

* Eq. 4-1: ``ap/g = Po e^(-0.35 fn) / (β W)`` with ``Po`` = 65 lb, against the
  limits of Table 4-1 (0.5 %g offices, residences, churches, schools and quiet
  areas; 1.5 %g shopping malls).
* Eqs. 3-1, 3-3, 3-4: ``Δ = 5 w L⁴ / (384 Es I)``, ``f = 0.18 √(g/Δ)`` per mode,
  ``fn = 0.18 √(g / (Δj + Δg))`` combined. A girder that carries one beam at
  mid-span has its deflection times 4/π for its frequency (Section 3.1).
* Section 3.2: the transformed moment of inertia, fully composite and
  uncracked, with the concrete above the deck (and, where the ribs run along the
  member, the ribs at half the width) and the dynamic modulus 1.35 Ec, so
  ``n = Es / (1.35 Ec)`` (Eq. 4-3c); slab width the member spacing, not more
  than 0.4 times the span (an edge member: half the spacing, not more than 0.2
  times the span, plus the slab beyond it).
* Section 3.5, open-web joists: ``Ie = 1 / (γ/Ichords + 1/Icomp)`` (3-7),
  ``γ = 1/Cr - 1`` (3-8), ``Cr = 0.90 (1 - e^(-0.28 L/D))^2.8 ≤ 0.9`` for angle
  webs, 6 ≤ L/D (3-9a), ``Cr = 0.721 + 0.00725 L/D ≤ 0.9`` for round rod webs,
  10 ≤ L/D (3-9b); a rolled girder carrying joist seats
  ``Ig = Ix + (Icomp - Ix)/4`` (3-11).
* Eqs. 4-2 to 4-6: ``W = w B L``; ``Bj = Cj (Ds/Dj)^¼ Lj ≤ ⅔ floor width``,
  ``Cj`` 2.0, or 1.0 for beams along a free edge; ``Ds = de³/(12 n)`` per unit
  width with ``de`` the concrete above the deck plus half the deck, ``Dj = Ij/S``;
  ``Bg = Cg (Dj/Dg)^¼ Lg ≤ ⅔ floor length`` with ``Cg`` 1.8 (beams framed to the
  web) or 1.6 (joist seats), ``Dg = Ig/Lj``, an edge girder ``Bg = ⅔ Lj``;
  ``Wj`` ×1.5 for continuity (shear-connected rolled beams with an adjacent span
  over 0.7 L), ×1.3 for joists with bottom chord extensions, ``Wg`` ×1.5 only
  for a girder continuous over the column top; combined
  ``W = Δj/(Δj+Δ'g) Wj + Δ'g/(Δj+Δ'g) Wg`` with ``Δ'g = (Lg/Bj) Δg``,
  0.5 ≤ Lg/Bj ≤ 1, when ``Lg < Bj``.
* Section 4.1.1: a floor below 3 Hz should be avoided (Chapter 5); the method is
  for floors below 9 Hz.

Pure functions in consistent units: a force, a length, and ``g`` in those
lengths per second squared. ``Po`` is passed in the same force unit. No Qt, no
OpenSees.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Literal

from opensees_studio.core.design.calc import CalcStep
from opensees_studio.core.number_format import format_number

#: Eq. 4-1: the walking force amplitude, 65 lb, in kN.
PO_KN = 65.0 * 4.4482216152605e-3

#: Table 4-1 tolerance limits, fraction of g.
OFFICE_LIMIT = 0.005
MALL_LIMIT = 0.015

#: Table 3-1, recommended live loads for walking vibration, psf.
LIVE_LOAD_PSF = {
    "paper_office": 11.0,
    "electronic_office": 7.0,
    "residence": 6.0,
    "assembly": 0.0,
    "mall": 0.0,
}

#: Table 4-2 component damping ratios.
DAMPING = {
    "structure": 0.01,
    "ceiling": 0.01,
    "electronic_office": 0.005,
    "paper_office": 0.01,
    "assembly": 0.0,
    "partitions": 0.02,
}

#: Section 3.2: the dynamic modulus of the concrete is 1.35 times the static one.
DYNAMIC_EC = 1.35
LOW_FREQUENCY_HZ = 3.0
HIGH_FREQUENCY_HZ = 9.0

JoistWeb = Literal["angles", "round_rod"]


def _fmt(value: float) -> str:
    return format_number(value)


def dynamic_modular_ratio(es: float, ec: float) -> float:
    """Eq. 4-3c: ``n = Es / (1.35 Ec)``."""
    return es / (DYNAMIC_EC * ec)


def slab_width(span: float, spacing: float, *, edge: bool = False, overhang: float = 0.0) -> float:
    """Section 3.2: the effective slab width of the transformed moment of inertia."""
    if edge:
        return min(0.5 * spacing, 0.2 * span) + max(overhang, 0.0)
    return min(spacing, 0.4 * span)


@dataclass(frozen=True)
class FloorSlab:
    """Concrete on deck: ``tc`` above the deck, ``hr`` the deck, ``Ec`` static.

    ``weight`` is the slab and deck per unit area; ``ribs_along_beams`` says the
    deck ribs run along the beams (and so across the girders) or the opposite.
    """

    tc: float
    hr: float
    Ec: float
    weight: float
    ribs_along_beams: bool = False

    @property
    def de(self) -> float:
        """Section 4.1.2: concrete above the deck plus half the deck."""
        return self.tc + 0.5 * self.hr


@dataclass(frozen=True)
class Joist:
    """An open-web joist or joist girder: chord inertia, nominal depth, web kind."""

    i_chords: float
    depth: float
    web: JoistWeb = "angles"


def transformed_inertia(
    area: float,
    inertia: float,
    c_top: float,
    slab: FloorSlab,
    width: float,
    n: float,
    *,
    ribs: bool,
    seat: float = 0.0,
) -> tuple[float, float]:
    """The uncracked, fully composite transformed ``I`` and its centroid above the steel's.

    ``c_top`` is the steel centroid to the top of the steel (``d/2`` for a rolled
    shape, ``yc`` of a joist), ``seat`` a gap between the steel and the deck (a
    joist seat). With ``ribs`` the deck's concrete counts at half the width
    (a symmetrical profile, as Examples 4.1 and 4.2 take it).
    """
    layers = [(width / n, slab.tc, c_top + seat + slab.hr + 0.5 * slab.tc)]
    if ribs and slab.hr > 0.0:
        layers.append((0.5 * width / n, slab.hr, c_top + seat + 0.5 * slab.hr))
    total = area + sum(w * t for w, t, _ in layers)
    y = sum(w * t * c for w, t, c in layers) / total
    out = inertia + area * y**2
    for w, t, c in layers:
        out += w * t**3 / 12.0 + w * t * (c - y) ** 2
    return out, y


def joist_reduction(span: float, joist: Joist) -> float:
    """Eqs. 3-9a, 3-9b: ``Cr``, at most 0.9."""
    ratio = span / joist.depth
    if joist.web == "round_rod":
        return min(0.721 + 0.00725 * ratio, 0.9)
    return float(min(0.90 * (1.0 - math.exp(-0.28 * ratio)) ** 2.8, 0.9))


def joist_inertia(i_comp: float, span: float, joist: Joist) -> tuple[float, float]:
    """Eqs. 3-7, 3-8: the effective inertia of a joist with shear and eccentricity, and Cr."""
    cr = joist_reduction(span, joist)
    gamma = 1.0 / cr - 1.0
    return 1.0 / (gamma / joist.i_chords + 1.0 / i_comp), cr


def frequency(g: float, deflection: float) -> float:
    """Eq. 3-3: ``0.18 √(g/Δ)``."""
    return 0.18 * math.sqrt(g / deflection) if deflection > 0.0 else math.inf


@dataclass(frozen=True)
class FloorMember:
    """A beam (or joist) or a girder of the bay, in consistent units.

    ``spacing`` is the beam spacing ``S`` for the beams, and the span of the
    beams it carries ``Lj`` (their average) for the girder. ``weight`` is the
    member's own weight per length. ``factor`` is the continuity increase of the
    panel weight (1.0, 1.3 or 1.5).
    """

    span: float
    spacing: float
    area: float
    inertia: float
    depth: float
    weight: float
    c_top: float | None = None
    seat: float = 0.0
    joist: Joist | None = None
    edge: bool = False
    overhang: float = 0.0
    factor: float = 1.0

    @property
    def to_top(self) -> float:
        return self.c_top if self.c_top is not None else 0.5 * self.depth


@dataclass(frozen=True)
class FloorInput:
    """One bay: slab, beams, girders (None: beams on walls), occupancy."""

    slab: FloorSlab
    beam: FloorMember
    girder: FloorMember | None
    es: float
    live: float
    superimposed: float
    damping: float
    floor_width: float
    floor_length: float
    g: float
    po: float
    limit: float = OFFICE_LIMIT
    cj: float = 2.0
    cg: float = 1.8
    girder_on_seats: bool = False
    girder_edge: bool = False
    girder_midspan_load: bool = False


@dataclass
class ModeResult:
    """One panel mode: inertia, load, deflection, frequency, width, weight."""

    inertia: float
    load: float
    deflection: float
    frequency: float
    width: float
    weight: float
    steps: list[CalcStep] = field(default_factory=list)


@dataclass
class FloorVibrationResult:
    """The beam, girder and combined modes and the acceleration ratio against the limit."""

    beam: ModeResult
    girder: ModeResult | None
    fn: float
    weight: float
    acceleration: float
    """``ap/g``."""
    limit: float
    steps: list[CalcStep] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def ratio(self) -> float:
        return self.acceleration / self.limit if self.limit > 0.0 else math.inf

    @property
    def ok(self) -> bool:
        return self.ratio <= 1.0 + 1e-9 and self.fn >= LOW_FREQUENCY_HZ


def _member_inertia(
    member: FloorMember, inp: FloorInput, n: float, *, ribs: bool, on_seats: bool
) -> tuple[float, list[CalcStep]]:
    width = slab_width(member.span, member.spacing, edge=member.edge, overhang=member.overhang)
    i_comp, y = transformed_inertia(
        member.area,
        member.inertia if member.joist is None else member.joist.i_chords,
        member.to_top,
        inp.slab,
        width,
        n,
        ribs=ribs,
        seat=member.seat,
    )
    steps = [
        CalcStep("b", "min(S, 0.4 L) (3.2)", f"S = {_fmt(member.spacing)}", width),
        CalcStep("ȳ", "centroid above the steel's", "", y),
        CalcStep("Icomp", "transformed, 1.35 Ec (3.2)", f"n = {_fmt(n)}", i_comp),
    ]
    if member.joist is not None:
        inertia, cr = joist_inertia(i_comp, member.span, member.joist)
        steps += [
            CalcStep(
                "Cr",
                "3-9b" if member.joist.web == "round_rod" else "3-9a",
                f"L/D = {_fmt(member.span / member.joist.depth)}",
                cr,
            ),
            CalcStep("Ie", "1/(γ/Ichords + 1/Icomp) (3-7)", f"γ = {_fmt(1.0 / cr - 1.0)}", inertia),
        ]
        return inertia, steps
    if on_seats:
        inertia = member.inertia + (i_comp - member.inertia) / 4.0
        steps.append(CalcStep("Ig", "Ix + (Icomp - Ix)/4 (3-11)", "", inertia))
        return inertia, steps
    return i_comp, steps


def floor_vibration(inp: FloorInput) -> FloorVibrationResult:
    """DG11 Chapter 4 walking check of one bay (Examples 4.1 and 4.2)."""
    slab, beam, girder = inp.slab, inp.beam, inp.girder
    n = dynamic_modular_ratio(inp.es, slab.Ec)
    area_load = inp.live + slab.weight + inp.superimposed

    # Beam or joist panel mode.
    ij, steps = _member_inertia(beam, inp, n, ribs=slab.ribs_along_beams, on_seats=False)
    wj = beam.spacing * area_load + beam.weight
    dj = 5.0 * wj * beam.span**4 / (384.0 * inp.es * ij)
    fj = frequency(inp.g, dj)
    ds = slab.de**3 / (12.0 * n)
    dj_unit = ij / beam.spacing
    bj_free = inp.cj * (ds / dj_unit) ** 0.25 * beam.span
    bj = min(bj_free, 2.0 / 3.0 * inp.floor_width)
    weight_j = beam.factor * wj / beam.spacing * bj * beam.span
    steps += [
        CalcStep("wj", "S (live + slab + superimposed) + self weight", "", wj),
        CalcStep("Δj", "5 wj Lj⁴ / (384 Es Ij)", "", dj),
        CalcStep("fj", "0.18 √(g/Δj) (3-3)", "", fj),
        CalcStep("Ds", "de³ / (12 n) (4-3b)", f"de = {_fmt(slab.de)}", ds),
        CalcStep("Dj", "Ij / S (4-3a)", "", dj_unit),
        CalcStep("Bj", "Cj (Ds/Dj)^¼ Lj ≤ ⅔ floor width (4-3)", f"Cj = {_fmt(inp.cj)}", bj),
        CalcStep("Wj", "wj/S Bj Lj (4-2)", f"× {_fmt(beam.factor)}", weight_j),
    ]
    beam_mode = ModeResult(ij, wj, dj, fj, bj, weight_j, steps)
    notes: list[str] = []
    top: list[CalcStep] = []

    if girder is None:
        fn, weight = fj, weight_j
        girder_mode = None
    else:
        ig, gsteps = _member_inertia(
            girder, inp, n, ribs=not slab.ribs_along_beams, on_seats=inp.girder_on_seats
        )
        wg = girder.spacing * wj / beam.spacing + girder.weight
        dg = 5.0 * wg * girder.span**4 / (384.0 * inp.es * ig)
        dg_freq = dg * (4.0 / math.pi if inp.girder_midspan_load else 1.0)
        fg = frequency(inp.g, dg_freq)
        dg_unit = ig / girder.spacing
        if inp.girder_edge:
            bg = 2.0 / 3.0 * girder.spacing
            rule = "⅔ Lj (edge girder)"
        else:
            bg = min(
                inp.cg * (dj_unit / dg_unit) ** 0.25 * girder.span, 2.0 / 3.0 * inp.floor_length
            )
            rule = "Cg (Dj/Dg)^¼ Lg ≤ ⅔ floor length (4-4)"
        weight_g = girder.factor * wg / girder.spacing * bg * girder.span
        gsteps += [
            CalcStep("wg", "Lj wj/S + self weight", "", wg),
            CalcStep(
                "Δg", "5 wg Lg⁴ / (384 Es Ig)", "×4/π" if inp.girder_midspan_load else "", dg_freq
            ),
            CalcStep("fg", "0.18 √(g/Δg) (3-3)", "", fg),
            CalcStep("Dg", "Ig / Lj", "", dg_unit),
            CalcStep("Bg", rule, f"Cg = {_fmt(inp.cg)}", bg),
            CalcStep("Wg", "wg/Lj Bg Lg (4-2)", f"× {_fmt(girder.factor)}", weight_g),
        ]
        girder_mode = ModeResult(ig, wg, dg_freq, fg, bg, weight_g, gsteps)
        fn = frequency(inp.g, dj + dg_freq)
        reduced = dg_freq
        if girder.span < bj:
            reduced = dg_freq * min(max(girder.span / bj, 0.5), 1.0)
        weight = (dj * weight_j + reduced * weight_g) / (dj + reduced)
        top += [
            CalcStep("fn", "0.18 √(g/(Δj + Δg)) (3-4)", "", fn),
            CalcStep("Δ'g", "(Lg/Bj) Δg, 0.5 ≤ Lg/Bj ≤ 1 (4-6)", "", reduced),
            CalcStep("W", "(Δj Wj + Δ'g Wg) / (Δj + Δ'g) (4-5)", "", weight),
        ]
        if beam.span < 0.5 * girder.span:
            notes.append(
                "The beams span less than half the girder: check the beam panel mode "
                "and the combined mode separately (DG11 4.1.2)."
            )
    acceleration = inp.po * math.exp(-0.35 * fn) / (inp.damping * weight)
    top += [
        CalcStep("ap/g", "Po e^(-0.35 fn) / (β W) (4-1)", f"β = {inp.damping:.3f}", acceleration),
        CalcStep("ao/g", "Table 4-1", "", inp.limit),
    ]
    if fn < LOW_FREQUENCY_HZ:
        notes.append(
            f"fn = {_fmt(fn)} Hz is below 3 Hz: avoid it, or check rhythmic excitation "
            "(DG11 Chapter 5)."
        )
    if fn > HIGH_FREQUENCY_HZ:
        notes.append(f"fn = {_fmt(fn)} Hz is above 9 Hz: a high-frequency floor (DG11 Chapter 6).")
    return FloorVibrationResult(
        beam_mode, girder_mode, fn, weight, acceleration, inp.limit, top, notes
    )
