"""Design → Girder Bridge: AASHTO LRFD 9th ed. 6.10 at the stations of a girder line.

The demands of one girder at one station come in already distributed (the
live load times its distribution factor, IM on the vehicles) and in kip and
inch; :mod:`services.girder_bridge_check` reads them out of the line-girder
model. Here they are factored and compared with the resistances of
:mod:`core.design.aashto_girder`:

* **Strength I** (Table 3.4.1-1): ``γp DC + γp DW + 1.75 (LL + IM)``, ``γp``
  1.25 / 0.90 for DC and 1.50 / 0.65 for DW (Table 3.4.1-2), each where it is
  worst for the positive and for the negative moment and shear.
* **Positive flexure** (composite, 6.10.6.2.2, 6.10.7): ``Mu ≤ φf Mn`` of a
  compact section (``fl = 0``: straight girders, no lateral flange bending),
  ductility ``Dp ≤ 0.42 Dt``; a noncompact one in stresses ``fbu ≤ φf Fnc``
  and ``φf Fnt``. ``My`` of D6.2.2 with the factored DC1 on the steel, DC2 and
  DW on the long-term (``3n``) section and the rest on the short-term one.
  ``Mp`` of D6.1 leaves the bars out (as the Steel Bridge Design Handbook
  examples do).
* **Negative flexure** (6.10.6.2.3): Appendix A6 when A6.1 allows it
  (``Mu ≤ φf Mnc`` and ``φf Mnt``), otherwise 6.10.8 in stresses; the section
  is the steel and the bars (D6.2.3, D6.3.1), the bottom flange braced at the
  cross-frames with ``Cb`` from the Strength I moments at the brace points and
  the middle of the unbraced length.
* **Shear** (6.10.9): an unstiffened web, ``Vu ≤ φv C Vp``.
* **Service II** (6.10.4.2.2): ``1.0 DC + 1.0 DW + 1.30 (LL + IM)``, flange
  stresses ``ff ≤ 0.95 Rh Fyf``; where the moment is negative the deck takes
  part only while its tensile stress (short-term ``n``) is below ``2 fr``,
  ``fr = 0.24 √f'c`` (6.10.4.2.1, 5.4.2.6), otherwise the steel and the bars
  carry DC2, DW and the live load; the compression flange of a section in
  negative flexure also within ``Fcrw`` of the web (6.10.1.9.1).

Not checked: constructibility (6.10.3, the deck casting), fatigue (6.6.1),
the shear connectors, stiffeners, live-load deflection. Homogeneous girders
only. No Qt, no OpenSees.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from opensees_studio.core.design import aashto_girder as ag

#: Table 3.4.1-1 and Table 3.4.1-2.
STRENGTH_LL = 1.75
SERVICE_II_LL = 1.30
DC_FACTORS = (1.25, 0.90)
DW_FACTORS = (1.50, 0.65)
#: 6.10.4.2.2: permanent deformations.
SERVICE_LIMIT = 0.95
#: A moment below this (kip-in.) is no flexure of that sign: what is left of a zero.
ZERO_MOMENT = 1e-6


def factored(value: float, factors: tuple[float, float], larger: bool) -> float:
    """``γp`` times a permanent effect, the factor that makes the result larger or smaller."""
    high, low = factors
    if larger:
        return value * (high if value > 0.0 else low)
    return value * (low if value > 0.0 else high)


@dataclass(frozen=True)
class Effects:
    """Unfactored effects of one station: DC1, DC2, DW and the live load range.

    Moments in kip-in. (sagging positive), shears in kip; ``ll_max`` /
    ``ll_min`` are LL + IM of one girder (distribution factor included).
    """

    dc1: float
    dc2: float
    dw: float
    ll_max: float
    ll_min: float

    def strength(self, larger: bool) -> tuple[float, float, float]:
        """Strength I ``(DC1, DC2 + DW, LL + IM)`` factored for the largest (or least) total."""
        dc1 = factored(self.dc1, DC_FACTORS, larger)
        dc2 = factored(self.dc2, DC_FACTORS, larger) + factored(self.dw, DW_FACTORS, larger)
        ll = STRENGTH_LL * (self.ll_max if larger else self.ll_min)
        return dc1, dc2, ll

    def strength_total(self, larger: bool) -> float:
        return sum(self.strength(larger))

    def service(self, larger: bool) -> tuple[float, float, float]:
        """Service II ``(DC1, DC2 + DW, 1.3 (LL + IM))``."""
        return (
            self.dc1,
            self.dc2 + self.dw,
            SERVICE_II_LL * (self.ll_max if larger else self.ll_min),
        )


@dataclass(frozen=True)
class GirderType:
    """One girder of the cross-section as the check sees it (kip, in., ksi)."""

    name: str
    """``interior`` or ``exterior``."""
    girder: ag.IGirder
    steel: ag.ElasticProps
    """The steel section (a catalogue shape's own area and inertia)."""
    deck: ag.Deck
    """Effective width (4.6.2.6.1), structural thickness, the bars over that width."""
    modular_ratio: float
    rebar_fy: float
    unbraced_length: float
    continuous: bool = True
    e: float = ag.E_STEEL


@dataclass(frozen=True)
class Sections:
    """The elastic sections and plastic moments of a :class:`GirderType`."""

    noncomposite: ag.SectionModuli
    long_term: ag.SectionModuli
    short_term: ag.SectionModuli
    with_rebar: ag.SectionModuli
    plastic_positive: ag.PlasticMoment
    plastic_negative: ag.PlasticMoment
    dc_negative: float
    """D6.3.1: depth of the web in compression of the steel and the bars."""
    deck_top_short: float
    """Section modulus of the short-term section to the top of the deck, in steel units."""


def sections(t: GirderType) -> Sections:
    g, steel, deck, n = t.girder, t.steel, t.deck, t.modular_ratio
    depth = g.depth
    short = ag.section_moduli(steel, depth, deck, n=n)
    with_rebar = ag.section_moduli(steel, depth, deck, rebar=True)
    top = depth + deck.gap + deck.thickness
    return Sections(
        noncomposite=ag.section_moduli(steel, depth),
        long_term=ag.section_moduli(steel, depth, deck, n=3.0 * n),
        short_term=short,
        with_rebar=with_rebar,
        plastic_positive=ag.plastic_moment(g, deck, include_rebar=False),
        plastic_negative=ag.plastic_moment(g, deck, positive=False),
        dc_negative=min(max(with_rebar.props.centroid - g.web_bottom, 0.0), g.web_depth),
        deck_top_short=short.props.inertia / (top - short.props.centroid),
    )


@dataclass(frozen=True)
class StationCheck:
    """One girder at one station: demands, resistances and ratios (kip, kip-in., ksi)."""

    mu_max: float
    mu_min: float
    vu: float
    positive_resistance: float | None
    """``φf Mn`` of a compact section in positive flexure, ``None`` otherwise."""
    negative_resistance: float | None
    """``φf min(Mnc, Mnt)`` of Appendix A6, ``None`` when 6.10.8 (stresses) applies."""
    shear_resistance: float
    flexure_positive: float
    flexure_negative: float
    shear: float
    service: float
    cb: float
    method_negative: str
    """``A6``, ``6.10.8`` or empty when the station has no negative moment."""
    notes: tuple[str, ...] = field(default=())

    @property
    def ratio(self) -> float:
        return max(self.flexure_positive, self.flexure_negative, self.shear, self.service)

    @property
    def governing(self) -> str:
        pairs = {
            "positive flexure": self.flexure_positive,
            "negative flexure": self.flexure_negative,
            "shear": self.shear,
            "Service II": self.service,
        }
        return max(pairs, key=lambda k: pairs[k])


def _positive(
    t: GirderType, s: Sections, m: Effects, notes: list[str]
) -> tuple[float, float | None]:
    dc1, dc2, ll = m.strength(True)
    mu = dc1 + dc2 + ll
    if mu <= ZERO_MOMENT:
        return 0.0, None
    g = t.girder
    my = ag.positive_yield_moments(g, dc1, dc2, s.noncomposite, s.long_term, s.short_term).my
    flex = ag.positive_flexure(g, s.plastic_positive, my, e=t.e, continuous=t.continuous)
    ratio = 0.0
    resistance: float | None = None
    if flex.mn is not None:
        resistance = ag.PHI_F * flex.mn
        ratio = mu / resistance
    else:
        top = dc1 / s.noncomposite.s_top + dc2 / s.long_term.s_top + ll / s.short_term.s_top
        bottom = (
            dc1 / s.noncomposite.s_bottom + dc2 / s.long_term.s_bottom + ll / s.short_term.s_bottom
        )
        ratio = max(top / (ag.PHI_F * flex.fnc), bottom / (ag.PHI_F * flex.fnt))
    if not flex.ductile:
        ratio = max(ratio, flex.dp_ratio / 0.42)
        notes.append("Dp > 0.42 Dt (6.10.7.3)")
    notes.extend(flex.notes)
    return ratio, resistance


def _negative(
    t: GirderType, s: Sections, m: Effects, cb: float, notes: list[str]
) -> tuple[float, float | None, str]:
    dc1, dc2, ll = m.strength(False)
    mu = -(dc1 + dc2 + ll)
    if mu <= ZERO_MOMENT:
        return 0.0, None, ""
    g = t.girder
    md1, md2 = -dc1, -dc2
    yields = ag.negative_yield_moments(g, md1, md2, s.noncomposite, s.with_rebar, t.rebar_fy)
    dc = s.dc_negative
    problems = ag.a6_problems(g, dc, "bottom", t.e)
    if not problems:
        a6 = ag.appendix_a6(
            g,
            mp=s.plastic_negative.mp,
            myc=yields.myc,
            myt=yields.myt,
            dc=dc,
            dcp=s.plastic_negative.dcp,
            lb=t.unbraced_length,
            cb=cb,
            compression="bottom",
            e=t.e,
        )
        resistance = ag.PHI_F * min(a6.mnc, a6.mnt)
        return mu / resistance, resistance, "A6"
    notes.extend(problems)
    f = ag.flange_stresses(g, dc=dc, lb=t.unbraced_length, cb=cb, compression="bottom", e=t.e)
    composite = mu - md1
    bottom = md1 / s.noncomposite.s_bottom + composite / s.with_rebar.s_bottom
    top = md1 / s.noncomposite.s_top + composite / s.with_rebar.s_top
    ratio = max(bottom / (ag.PHI_F * f.fnc), top / (ag.PHI_F * f.fnt))
    return ratio, None, "6.10.8"


def bend_buckling(t: GirderType, dc: float) -> float:
    """``Fcrw`` of Eq. 6.10.1.9.1-1 (no longitudinal stiffeners), at most ``min(Fyc, Fyw/0.7)``."""
    g = t.girder
    k = 9.0 / (dc / g.web_depth) ** 2 if dc > 0.0 else 7.2
    fcrw = 0.9 * t.e * k / (g.web_depth / g.web_thickness) ** 2
    return min(fcrw, g.fy_bottom, g.fy_web / 0.7)


def deck_cracked(t: GirderType, s: Sections, composite_moment: float) -> bool:
    """6.10.4.2.1: the deck's tensile stress under ``composite_moment`` (kip-in., on the
    short-term section, ``n``) is above ``2 fr``, ``fr = 0.24 √f'c`` (5.4.2.6)."""
    if composite_moment >= 0.0:
        return False
    stress = -composite_moment / s.deck_top_short / t.modular_ratio
    return stress > 2.0 * 0.24 * math.sqrt(t.deck.fc)


def service_stresses(t: GirderType, s: Sections, m: Effects, larger: bool) -> tuple[float, float]:
    """Service II stresses of the top and bottom flange (ksi, tension positive) for the
    largest (``larger``) or least moment; the deck cracked as 6.10.4.2.1 says."""
    dc1, dc2, ll = m.service(larger)
    if deck_cracked(t, s, dc2 + ll):
        lt = st = s.with_rebar
    else:
        lt, st = s.long_term, s.short_term
    top = -(dc1 / s.noncomposite.s_top + dc2 / lt.s_top + ll / st.s_top)
    bottom = dc1 / s.noncomposite.s_bottom + dc2 / lt.s_bottom + ll / st.s_bottom
    return top, bottom


def service_ratio(t: GirderType, s: Sections, m: Effects, notes: list[str]) -> float:
    """The worst flange stress of Service II over ``0.95 Rh Fyf`` (and ``fc / Fcrw``)."""
    g = t.girder
    worst = 0.0
    for larger in (True, False):
        top, bottom = service_stresses(t, s, m, larger)
        worst = max(
            worst,
            abs(top) / (SERVICE_LIMIT * g.fy_top),
            abs(bottom) / (SERVICE_LIMIT * g.fy_bottom),
        )
        if bottom < 0.0:
            # The bottom flange in compression: a section in negative flexure.
            fcrw = bend_buckling(t, s.dc_negative)
            if -bottom > fcrw:
                notes.append("Service II: fc > Fcrw (6.10.4.2.2-4)")
            worst = max(worst, -bottom / fcrw)
    return worst


def check_station(
    t: GirderType,
    s: Sections,
    moment: Effects,
    shear: Effects,
    *,
    cb: float = 1.0,
) -> StationCheck:
    """Strength I flexure and shear and Service II flange stresses at one station."""
    notes: list[str] = []
    positive, positive_resistance = _positive(t, s, moment, notes)
    negative, negative_resistance, method = _negative(t, s, moment, cb, notes)
    shear_r = ag.shear_resistance(t.girder, e=t.e)
    phi_vn = ag.PHI_V * shear_r.vn
    vu = max(abs(shear.strength_total(True)), abs(shear.strength_total(False)))
    service = service_ratio(t, s, moment, notes)
    return StationCheck(
        mu_max=moment.strength_total(True),
        mu_min=moment.strength_total(False),
        vu=vu,
        positive_resistance=positive_resistance,
        negative_resistance=negative_resistance,
        shear_resistance=phi_vn,
        flexure_positive=positive,
        flexure_negative=negative,
        shear=vu / phi_vn,
        service=service,
        cb=cb,
        method_negative=method,
        notes=tuple(dict.fromkeys(notes)),
    )


def girder_cb(m2: float, mmid: float, m0: float) -> float:
    """``Cb`` of A6.3.3-7 from the Strength I moments compressing the bottom flange
    (hogging taken positive) at the end with the larger one, the middle and the other end."""
    if m2 <= 0.0:
        return 1.0
    return ag.moment_gradient(m2, mmid, m0)


__all__ = [
    "DC_FACTORS",
    "DW_FACTORS",
    "SERVICE_II_LL",
    "STRENGTH_LL",
    "Effects",
    "GirderType",
    "Sections",
    "StationCheck",
    "bend_buckling",
    "check_station",
    "deck_cracked",
    "factored",
    "girder_cb",
    "sections",
    "service_ratio",
    "service_stresses",
]
