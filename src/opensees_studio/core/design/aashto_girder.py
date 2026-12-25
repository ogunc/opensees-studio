"""AASHTO LRFD Bridge Design Specifications, 9th ed. (2020): steel I-girders (6.10).

Kip, inch and ksi throughout, as in the specification. A girder is three plates
(``IGirder``) with an optional concrete deck (``Deck``) and its longitudinal
reinforcement; heights are measured up from the bottom of the steel.

* Plastic moment, Appendix D6.1: the moment of the plastic forces about the
  plastic neutral axis, found by equilibrium (``Fy`` in the steel and the bars,
  ``0.85 f'c`` in the concrete in compression, concrete in tension neglected).
  Tables D6.1-1 and D6.1-2 are the closed forms of the same sum, so the
  position of the axis is not limited to their cases. ``Dp``, ``Dt`` and
  ``Dcp`` (D6.3.2) come with it.
* Elastic sections: the steel, the short-term (``n``) and long-term (``3n``)
  composite sections and the steel plus the bars (negative flexure, D6.2.3).
* Yield moment, D6.2.2: ``Fyf = MD1/SNC + MD2/SLT + MAD/SST``,
  ``My = MD1 + MD2 + MAD``, the factored permanent moments on their sections.
* Composite sections in positive flexure: compactness 6.10.6.2.2
  (``Fyf ≤ 70``, ``D/tw ≤ 150``, ``2 Dcp/tw ≤ 3.76 √(E/Fyc)``),
  ``Mn = Mp`` while ``Dp ≤ 0.1 Dt``, else ``Mp (1.07 - 0.7 Dp/Dt)``
  (6.10.7.1.2-1/-2), at most ``1.3 Rh My`` in a continuous span (-3),
  ductility ``Dp ≤ 0.42 Dt`` (6.10.7.3); noncompact ``Fnc = Rb Rh Fyc``,
  ``Fnt = Rh Fyt`` (6.10.7.2.2).
* Negative flexure and noncomposite sections: Appendix A6 (web plastification
  factors ``Rpc``, ``Rpt``, flange local buckling A6.3.2, lateral-torsional
  buckling A6.3.3, ``Mnt = Rpt Myt`` A6.4) where A6.1 allows it, otherwise
  6.10.8 in stresses (``Fnc`` with ``Rb`` of 6.10.1.10.2, ``Fnt = Rh Fyt``).
* ``Cb``, Eq. A6.3.3-7 / 6.10.8.2.3-7, with ``M1 = max(M0, 2 Mmid - M2)``:
  the line through ``M2`` and ``Mmid`` or ``M0`` that gives the smaller ``Cb``.
* Shear, 6.10.9: unstiffened ``Vn = C Vp`` with ``k = 5``; stiffened interior
  panels (spacing ≤ 3D) Eq. 6.10.9.3.2-2 or -8; stiffened end panels
  (spacing ≤ 1.5D) ``C Vp``. ``Vp = 0.58 Fyw D tw``.

Homogeneous girders only: ``Rh = 1`` needs a web at least as strong as both
flanges (6.10.1.10.1), and a hybrid girder raises ``AashtoError``. No
longitudinal web stiffeners. ``φf = φv = 1.0`` (6.5.4.2). No Qt, no OpenSees.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from opensees_studio.core.design.aashto6 import AashtoError

PHI_F = 1.0
PHI_V = 1.0
E_STEEL = 29000.0
#: 6.10.6.2.2 and A6.1: largest flange yield stress of a compact section (ksi).
COMPACT_FY_LIMIT = 70.0
#: A6.3.2: flange local buckling coefficient of rolled shapes.
KC_ROLLED = 0.76


@dataclass(frozen=True)
class IGirder:
    """A welded or rolled I-section as three plates (in., ksi)."""

    top_width: float
    top_thickness: float
    web_depth: float
    web_thickness: float
    bottom_width: float
    bottom_thickness: float
    fy_top: float = 50.0
    fy_web: float = 50.0
    fy_bottom: float = 50.0
    rolled: bool = False

    @property
    def depth(self) -> float:
        return self.bottom_thickness + self.web_depth + self.top_thickness

    @property
    def web_bottom(self) -> float:
        return self.bottom_thickness

    @property
    def web_top(self) -> float:
        return self.bottom_thickness + self.web_depth

    def plates(self) -> list[tuple[float, float, float, float]]:
        """``(z0, z1, width, Fy)`` from the bottom flange up."""
        return [
            (0.0, self.web_bottom, self.bottom_width, self.fy_bottom),
            (self.web_bottom, self.web_top, self.web_thickness, self.fy_web),
            (self.web_top, self.depth, self.top_width, self.fy_top),
        ]


@dataclass(frozen=True)
class RebarLayer:
    """Longitudinal bars within the effective width: area, depth of their
    centroid below the top of the deck, yield stress."""

    area: float
    depth: float
    fy: float = 60.0


@dataclass(frozen=True)
class Deck:
    """The structural deck: effective width (4.6.2.6), thickness without the
    integral wearing surface, ``f'c``, the gap from the top of the steel to the
    bottom of the deck (haunch less the top flange) and the bars."""

    width: float
    thickness: float
    fc: float = 4.0
    gap: float = 0.0
    rebar: tuple[RebarLayer, ...] = ()


@dataclass(frozen=True)
class PlasticMoment:
    mp: float
    pna: float
    """Height of the plastic neutral axis above the bottom of the steel."""
    dp: float
    """Distance from the top of the section (deck or steel) to the axis."""
    dt: float
    """Total depth of the section."""
    dcp: float
    """Depth of the web in compression at the plastic moment (D6.3.2)."""


def _top(girder: IGirder, deck: Deck | None) -> float:
    if deck is None:
        return girder.depth
    return girder.depth + deck.gap + deck.thickness


def plastic_moment(
    girder: IGirder,
    deck: Deck | None = None,
    *,
    positive: bool = True,
    include_rebar: bool = True,
) -> PlasticMoment:
    """``Mp`` of Appendix D6.1 (kip-in.).

    ``positive`` puts the top in compression. ``include_rebar=False`` neglects
    the bars, which D6.1 allows in positive flexure.
    """
    _homogeneous(girder)
    steel = [(z0, z1, w * fy) for z0, z1, w, fy in girder.plates()]
    concrete: list[tuple[float, float, float]] = []
    bars: list[tuple[float, float]] = []
    top = _top(girder, deck)
    if deck is not None:
        bottom = girder.depth + deck.gap
        concrete.append((bottom, top, 0.85 * deck.fc * deck.width))
        if include_rebar:
            bars = [(top - bar.depth, bar.area * bar.fy) for bar in deck.rebar]

    def split(z0: float, z1: float, zp: float) -> tuple[float, float]:
        """Lengths of ``[z0, z1]`` above and below ``zp``."""
        above = max(0.0, z1 - max(z0, zp))
        below = max(0.0, min(z1, zp) - z0)
        return above, below

    def net(zp: float) -> float:
        """Compression minus tension with the axis at ``zp``."""
        upper = lower = 0.0
        for z0, z1, rate in steel:
            a, b = split(z0, z1, zp)
            upper += a * rate
            lower += b * rate
        for z0, z1, rate in concrete:
            a, b = split(z0, z1, zp)
            if positive:
                upper += a * rate
            else:
                lower += b * rate
        for z, force in bars:
            if z > zp:
                upper += force
            elif z < zp:
                lower += force
        return upper - lower if positive else lower - upper

    lo, hi = 0.0, top
    # net() falls as the axis rises in positive flexure and grows in negative.
    for _ in range(200):
        mid = 0.5 * (lo + hi)
        value = net(mid)
        if (value > 0.0) == positive:
            lo = mid
        else:
            hi = mid
        if hi - lo <= 1e-12 * top:
            break
    zp = 0.5 * (lo + hi)

    def first_moments(z0: float, z1: float) -> tuple[float, float]:
        """``∫|z - zp| dz`` over the parts of ``[z0, z1]`` above and below ``zp``."""
        above = ((z1 - zp) ** 2 - (max(z0, zp) - zp) ** 2) / 2.0 if z1 > zp else 0.0
        below = ((zp - z0) ** 2 - (zp - min(z1, zp)) ** 2) / 2.0 if z0 < zp else 0.0
        return above, below

    mp = 0.0
    for z0, z1, rate in steel:
        a, b = first_moments(z0, z1)
        mp += rate * (a + b)
    for z0, z1, rate in concrete:
        a, b = first_moments(z0, z1)
        mp += rate * (a if positive else b)
    for z, force in bars:
        mp += force * abs(z - zp)
    if positive:
        dcp = min(max(girder.web_top - zp, 0.0), girder.web_depth)
    else:
        dcp = min(max(zp - girder.web_bottom, 0.0), girder.web_depth)
    return PlasticMoment(mp=mp, pna=zp, dp=top - zp, dt=top, dcp=dcp)


@dataclass(frozen=True)
class ElasticProps:
    area: float
    inertia: float
    centroid: float
    """Height above the bottom of the steel."""


@dataclass(frozen=True)
class SectionModuli:
    """A (transformed) section and its moduli to the steel faces and the bars."""

    props: ElasticProps
    s_bottom: float
    s_top: float
    s_rebar: float | None = None


def steel_props(girder: IGirder) -> ElasticProps:
    area = sum((z1 - z0) * w for z0, z1, w, _ in girder.plates())
    moment = sum((z1 - z0) * w * (z0 + z1) / 2.0 for z0, z1, w, _ in girder.plates())
    centroid = moment / area
    inertia = sum(
        w * (z1 - z0) ** 3 / 12.0 + (z1 - z0) * w * ((z0 + z1) / 2.0 - centroid) ** 2
        for z0, z1, w, _ in girder.plates()
    )
    return ElasticProps(area=area, inertia=inertia, centroid=centroid)


def section_moduli(
    steel: ElasticProps,
    steel_depth: float,
    deck: Deck | None = None,
    *,
    n: float | None = None,
    rebar: bool = False,
) -> SectionModuli:
    """Moduli of the steel alone, of the composite section with the deck
    transformed by ``n`` (the long-term section takes ``3n``), and/or with the
    bars (``rebar=True``; ``n=None`` leaves the concrete out, D6.2.3).

    ``steel`` may be a catalogue shape's own area and inertia.
    """
    parts = [(steel.area, steel.centroid, steel.inertia)]
    bar_heights: list[float] = []
    if deck is not None:
        bottom = steel_depth + deck.gap
        top = bottom + deck.thickness
        if n is not None:
            width = deck.width / n
            parts.append(
                (
                    width * deck.thickness,
                    bottom + deck.thickness / 2.0,
                    width * deck.thickness**3 / 12.0,
                )
            )
        if rebar:
            for bar in deck.rebar:
                bar_heights.append(top - bar.depth)
                parts.append((bar.area, top - bar.depth, 0.0))
    area = sum(a for a, _, _ in parts)
    centroid = sum(a * z for a, z, _ in parts) / area
    inertia = sum(i + a * (z - centroid) ** 2 for a, z, i in parts)
    props = ElasticProps(area=area, inertia=inertia, centroid=centroid)
    s_rebar = None
    if bar_heights:
        s_rebar = inertia / (max(bar_heights) - centroid)
    return SectionModuli(
        props=props,
        s_bottom=inertia / centroid,
        s_top=inertia / (steel_depth - centroid),
        s_rebar=s_rebar,
    )


def yield_moment(fy: float, md1: float, md2: float, s_nc: float, s_lt: float, s_st: float) -> float:
    """D6.2.2: ``My = MD1 + MD2 + MAD`` with ``MAD = SST (Fy - MD1/SNC - MD2/SLT)``.

    ``md1`` and ``md2`` are the factored permanent moments (same sign as the
    flexure checked, as magnitudes) on the steel and the long-term section.
    """
    mad = s_st * (fy - md1 / s_nc - md2 / s_lt)
    return md1 + md2 + mad


@dataclass(frozen=True)
class YieldMoments:
    myc: float
    myt: float

    @property
    def my(self) -> float:
        return min(self.myc, self.myt)


def positive_yield_moments(
    girder: IGirder,
    md1: float,
    md2: float,
    noncomposite: SectionModuli,
    long_term: SectionModuli,
    short_term: SectionModuli,
) -> YieldMoments:
    """D6.2.2 for the top (compression) and bottom (tension) flange."""
    myc = yield_moment(
        girder.fy_top, md1, md2, noncomposite.s_top, long_term.s_top, short_term.s_top
    )
    myt = yield_moment(
        girder.fy_bottom, md1, md2, noncomposite.s_bottom, long_term.s_bottom, short_term.s_bottom
    )
    return YieldMoments(myc=myc, myt=myt)


def negative_yield_moments(
    girder: IGirder,
    md1: float,
    md2: float,
    noncomposite: SectionModuli,
    with_rebar: SectionModuli,
    rebar_fy: float | None = None,
) -> YieldMoments:
    """D6.2.3: bottom flange in compression; ``Myt`` the smaller of the top
    flange and the bars (``MD1 = 0`` and ``Fy`` of the bars for those)."""
    myc = yield_moment(
        girder.fy_bottom,
        md1,
        md2,
        noncomposite.s_bottom,
        with_rebar.s_bottom,
        with_rebar.s_bottom,
    )
    myt = yield_moment(
        girder.fy_top, md1, md2, noncomposite.s_top, with_rebar.s_top, with_rebar.s_top
    )
    if with_rebar.s_rebar is not None and rebar_fy is not None:
        bars = yield_moment(
            rebar_fy, 0.0, md2, noncomposite.s_top, with_rebar.s_rebar, with_rebar.s_rebar
        )
        myt = min(myt, bars)
    return YieldMoments(myc=myc, myt=myt)


def _homogeneous(girder: IGirder) -> None:
    if girder.fy_web < min(girder.fy_top, girder.fy_bottom):
        raise AashtoError("hybrid girders (web weaker than a flange) are not covered (Rh)")


def proportion_problems(girder: IGirder) -> list[str]:
    """6.10.2.1.1 and 6.10.2.2: what the girder breaks, empty when it is fine."""
    problems = []
    d, tw = girder.web_depth, girder.web_thickness
    if d / tw > 150.0:
        problems.append(f"D/tw = {d / tw:.1f} > 150 (6.10.2.1.1-1)")
    for name, b, t in (
        ("top", girder.top_width, girder.top_thickness),
        ("bottom", girder.bottom_width, girder.bottom_thickness),
    ):
        if b / (2.0 * t) > 12.0:
            problems.append(f"{name} flange bf/2tf = {b / (2 * t):.2f} > 12 (6.10.2.2-1)")
        if b < d / 6.0:
            problems.append(f"{name} flange bf < D/6 (6.10.2.2-2)")
        if t < 1.1 * tw:
            problems.append(f"{name} flange tf < 1.1 tw (6.10.2.2-3)")
    ratio = (girder.top_thickness * girder.top_width**3) / (
        girder.bottom_thickness * girder.bottom_width**3
    )
    if not 0.1 <= ratio <= 10.0:
        problems.append(f"Iy top/bottom = {ratio:.2f} outside 0.1 to 10 (6.10.2.2-4)")
    return problems


@dataclass(frozen=True)
class PositiveFlexure:
    compact: bool
    mn: float | None
    """Nominal moment of a compact section (kip-in.), ``None`` if noncompact."""
    fnc: float
    """Compression flange stress of a noncompact section (6.10.7.2.2)."""
    fnt: float
    ductile: bool
    """6.10.7.3: ``Dp ≤ 0.42 Dt``."""
    dp_ratio: float
    notes: tuple[str, ...] = ()


def positive_flexure(
    girder: IGirder,
    plastic: PlasticMoment,
    my: float,
    *,
    e: float = E_STEEL,
    continuous: bool = True,
) -> PositiveFlexure:
    """Composite section in positive flexure (6.10.6.2.2, 6.10.7).

    ``continuous`` applies Eq. 6.10.7.1.2-3 (``Mn ≤ 1.3 Rh My``); leave it on
    unless the span and its pier sections satisfy Article B6.2.
    """
    _homogeneous(girder)
    fyc = girder.fy_top
    notes = []
    compact = (
        max(girder.fy_top, girder.fy_bottom) <= COMPACT_FY_LIMIT
        and girder.web_depth / girder.web_thickness <= 150.0
        and 2.0 * plastic.dcp / girder.web_thickness <= 3.76 * math.sqrt(e / fyc)
    )
    ratio = plastic.dp / plastic.dt
    mn: float | None = None
    if compact:
        mn = plastic.mp if ratio <= 0.1 else plastic.mp * (1.07 - 0.7 * ratio)
        if continuous and mn > 1.3 * my:
            mn = 1.3 * my
            notes.append("Mn = 1.3 Rh My (6.10.7.1.2-3)")
    else:
        notes.append("noncompact: check fbu ≤ φf Fnc and the deck at 0.6 f'c (6.10.7.2.1)")
    # The web of a composite section in positive flexure that meets
    # 6.10.2.1.1 has Rb = 1 (6.10.1.10.2).
    return PositiveFlexure(
        compact=compact,
        mn=mn,
        fnc=fyc,
        fnt=girder.fy_bottom,
        ductile=plastic.dp <= 0.42 * plastic.dt,
        dp_ratio=ratio,
        notes=tuple(notes),
    )


def moment_gradient(m2: float, mmid: float, m0: float, *, cantilever: bool = False) -> float:
    """``Cb`` of Eqs. A6.3.3-6/-7 (6.10.8.2.3-6/-7, there with stresses).

    Moments positive where they compress the flange checked; ``m2`` the larger
    end, ``m0`` the other end, ``mmid`` the middle of the unbraced length.
    """
    if cantilever or m2 == 0.0 or mmid / m2 > 1.0:
        return 1.0
    m1 = max(m0, 2.0 * mmid - m2)
    r = m1 / m2
    return min(1.75 - 1.05 * r + 0.3 * r * r, 2.3)


def _flanges(girder: IGirder, compression: str) -> tuple[float, float, float, float, float, float]:
    """``bfc, tfc, Fyc, bft, tft, Fyt`` with ``compression`` 'top' or 'bottom'."""
    top = (girder.top_width, girder.top_thickness, girder.fy_top)
    bottom = (girder.bottom_width, girder.bottom_thickness, girder.fy_bottom)
    if compression == "top":
        return (*top, *bottom)
    if compression == "bottom":
        return (*bottom, *top)
    raise AashtoError(f"compression flange must be 'top' or 'bottom', not {compression!r}")


def limiting_web_slenderness(girder: IGirder, dc: float, compression: str, e: float) -> float:
    """``λrw`` of Eq. A6.2.1-3 (6.10.1.10.2-5) with ``awc`` of A6.2.1-4."""
    bfc, tfc, fyc, *_ = _flanges(girder, compression)
    root = math.sqrt(e / fyc)
    awc = 2.0 * dc * girder.web_thickness / (bfc * tfc)
    return min(max((3.1 + 5.0 / awc) * root, 4.6 * root), 5.7 * root)


def torsion_constant(girder: IGirder) -> float:
    """``J`` of Eq. A6.3.3-9."""
    j = girder.web_depth * girder.web_thickness**3 / 3.0
    for b, t in (
        (girder.top_width, girder.top_thickness),
        (girder.bottom_width, girder.bottom_thickness),
    ):
        j += b * t**3 / 3.0 * (1.0 - 0.63 * t / b)
    return j


def effective_radius(girder: IGirder, dc: float, compression: str) -> float:
    """``rt`` of Eq. A6.3.3-10 (6.10.8.2.3-9)."""
    bfc, tfc, *_ = _flanges(girder, compression)
    return bfc / math.sqrt(12.0 * (1.0 + dc * girder.web_thickness / (3.0 * bfc * tfc)))


def a6_problems(girder: IGirder, dc: float, compression: str, e: float = E_STEEL) -> list[str]:
    """A6.1: why Appendix A6 cannot be used (empty when it can)."""
    problems = []
    bfc, tfc, _, bft, tft, _ = _flanges(girder, compression)
    if max(girder.fy_top, girder.fy_web, girder.fy_bottom) > COMPACT_FY_LIMIT:
        problems.append("Fy > 70 ksi")
    lam_rw = limiting_web_slenderness(girder, dc, compression, e)
    if 2.0 * dc / girder.web_thickness > lam_rw:
        problems.append(f"slender web: 2Dc/tw > λrw = {lam_rw:.1f} (A6.1-1)")
    if (tfc * bfc**3) / (tft * bft**3) < 0.3:
        problems.append("Iyc/Iyt < 0.3 (A6.1-2)")
    return problems


@dataclass(frozen=True)
class FlangeFlexure:
    """Moments of Appendix A6 (kip-in.)."""

    rpc: float
    rpt: float
    web: str
    """'compact' or 'noncompact'."""
    flb: float
    ltb: float
    mnt: float
    lp: float
    lr: float
    fyr: float

    @property
    def mnc(self) -> float:
        return min(self.flb, self.ltb)


def appendix_a6(
    girder: IGirder,
    *,
    mp: float,
    myc: float,
    myt: float,
    dc: float,
    dcp: float,
    lb: float,
    cb: float = 1.0,
    compression: str = "bottom",
    e: float = E_STEEL,
) -> FlangeFlexure:
    """Flexural resistance of Appendix A6 (call ``a6_problems`` first)."""
    _homogeneous(girder)
    bfc, tfc, fyc, _, _, fyt = _flanges(girder, compression)
    tw = girder.web_thickness
    root = math.sqrt(e / fyc)
    my = min(myc, myt)
    lam_rw = limiting_web_slenderness(girder, dc, compression, e)
    lam_pw_dcp = root / (0.54 * mp / my - 0.09) ** 2
    if dcp > 0.0:
        lam_pw_dcp = min(lam_pw_dcp, lam_rw * dcp / dc)
    if 2.0 * dcp / tw <= lam_pw_dcp:
        web = "compact"
        rpc, rpt = mp / myc, mp / myt
    else:
        web = "noncompact"
        lam_w = 2.0 * dc / tw
        lam_pw_dc = min(lam_pw_dcp * dc / dcp, lam_rw)
        factor = (lam_w - lam_pw_dc) / (lam_rw - lam_pw_dc) if lam_rw > lam_pw_dc else 0.0

        def plastification(m_y: float) -> float:
            return min((1.0 - (1.0 - m_y / mp) * factor) * mp / m_y, mp / m_y)

        rpc, rpt = plastification(myc), plastification(myt)

    sxc, sxt = myc / fyc, myt / fyt
    fyr = max(min(0.7 * fyc, fyt * sxt / sxc, girder.fy_web), 0.5 * fyc)
    cap = rpc * myc
    yield_ratio = fyr * sxc / cap

    lam_f = bfc / (2.0 * tfc)
    lam_pf = 0.38 * root
    if lam_f <= lam_pf:
        flb = cap
    else:
        if girder.rolled:
            kc = KC_ROLLED
        else:
            kc = min(max(4.0 / math.sqrt(girder.web_depth / tw), 0.35), 0.76)
        lam_rf = 0.95 * math.sqrt(e * kc / fyr)
        flb = (1.0 - (1.0 - yield_ratio) * (lam_f - lam_pf) / (lam_rf - lam_pf)) * cap

    rt = effective_radius(girder, dc, compression)
    j = torsion_constant(girder)
    h = girder.web_depth + (girder.top_thickness + girder.bottom_thickness) / 2.0
    lp = rt * root
    term = fyr * sxc * h / (e * j)
    lr = (
        1.95
        * rt
        * e
        / fyr
        * math.sqrt(j / (sxc * h))
        * math.sqrt(1.0 + math.sqrt(1.0 + 6.76 * term * term))
    )
    if lb <= lp:
        ltb = cap
    elif lb <= lr:
        ltb = min(cb * (1.0 - (1.0 - yield_ratio) * (lb - lp) / (lr - lp)) * cap, cap)
    else:
        slender = lb / rt
        fcr = cb * math.pi**2 * e / slender**2 * math.sqrt(1.0 + 0.078 * j / (sxc * h) * slender**2)
        ltb = min(fcr * sxc, cap)
    return FlangeFlexure(
        rpc=rpc, rpt=rpt, web=web, flb=flb, ltb=ltb, mnt=rpt * myt, lp=lp, lr=lr, fyr=fyr
    )


@dataclass(frozen=True)
class FlangeStresses:
    """Resistances of 6.10.8 in stresses (ksi)."""

    rb: float
    flb: float
    ltb: float
    fnt: float
    lp: float
    lr: float

    @property
    def fnc(self) -> float:
        return min(self.flb, self.ltb)


def web_load_shedding(girder: IGirder, dc: float, compression: str, e: float = E_STEEL) -> float:
    """``Rb`` of Eq. 6.10.1.10.2-3 (no longitudinal stiffeners)."""
    bfc, tfc, *_ = _flanges(girder, compression)
    lam_rw = limiting_web_slenderness(girder, dc, compression, e)
    ratio = 2.0 * dc / girder.web_thickness
    if ratio <= lam_rw:
        return 1.0
    awc = 2.0 * dc * girder.web_thickness / (bfc * tfc)
    return min(1.0 - awc / (1200.0 + 300.0 * awc) * (ratio - lam_rw), 1.0)


def flange_stresses(
    girder: IGirder,
    *,
    dc: float,
    lb: float,
    cb: float = 1.0,
    compression: str = "bottom",
    e: float = E_STEEL,
) -> FlangeStresses:
    """6.10.8.2 and 6.10.8.3: ``Fnc`` (local and lateral-torsional buckling)
    and ``Fnt`` of a discretely braced compression flange."""
    _homogeneous(girder)
    bfc, tfc, fyc, _, _, fyt = _flanges(girder, compression)
    rb = web_load_shedding(girder, dc, compression, e)
    fyr = max(min(0.7 * fyc, girder.fy_web), 0.5 * fyc)
    cap = rb * fyc
    lam_f = bfc / (2.0 * tfc)
    lam_pf = 0.38 * math.sqrt(e / fyc)
    lam_rf = 0.56 * math.sqrt(e / fyr)
    if lam_f <= lam_pf:
        flb = cap
    else:
        flb = (1.0 - (1.0 - fyr / fyc) * (lam_f - lam_pf) / (lam_rf - lam_pf)) * cap
    rt = effective_radius(girder, dc, compression)
    lp = rt * math.sqrt(e / fyc)
    lr = math.pi * rt * math.sqrt(e / fyr)
    if lb <= lp:
        ltb = cap
    elif lb <= lr:
        ltb = min(cb * (1.0 - (1.0 - fyr / fyc) * (lb - lp) / (lr - lp)) * cap, cap)
    else:
        ltb = min(cb * rb * math.pi**2 * e / (lb / rt) ** 2, cap)
    return FlangeStresses(rb=rb, flb=flb, ltb=ltb, fnt=fyt, lp=lp, lr=lr)


@dataclass(frozen=True)
class ShearResistance:
    vn: float
    vp: float
    c: float
    k: float
    stiffened: bool
    notes: tuple[str, ...] = field(default=())


def shear_buckling_ratio(d_over_tw: float, k: float, fyw: float, e: float = E_STEEL) -> float:
    """``C`` of Eqs. 6.10.9.3.2-4 to -6."""
    root = math.sqrt(e * k / fyw)
    if d_over_tw <= 1.12 * root:
        return 1.0
    if d_over_tw <= 1.40 * root:
        return 1.12 / d_over_tw * root
    return 1.57 / d_over_tw**2 * (e * k / fyw)


def shear_resistance(
    girder: IGirder,
    *,
    stiffener_spacing: float | None = None,
    end_panel: bool = False,
    e: float = E_STEEL,
) -> ShearResistance:
    """``Vn`` of 6.10.9 (kip) for a web panel without longitudinal stiffeners."""
    d, tw, fyw = girder.web_depth, girder.web_thickness, girder.fy_web
    vp = 0.58 * fyw * d * tw
    limit = 1.5 * d if end_panel else 3.0 * d
    spacing = stiffener_spacing
    if spacing is None or spacing > limit:
        c = shear_buckling_ratio(d / tw, 5.0, fyw, e)
        notes = () if spacing is None else (f"stiffener spacing > {'1.5D' if end_panel else '3D'}",)
        return ShearResistance(vn=c * vp, vp=vp, c=c, k=5.0, stiffened=False, notes=notes)
    ratio = spacing / d
    k = 5.0 + 5.0 / ratio**2
    c = shear_buckling_ratio(d / tw, k, fyw, e)
    if end_panel:
        return ShearResistance(vn=c * vp, vp=vp, c=c, k=k, stiffened=True)
    flanges = (
        girder.top_width * girder.top_thickness + girder.bottom_width * girder.bottom_thickness
    )
    if 2.0 * d * tw / flanges <= 2.5:
        vn = vp * (c + 0.87 * (1.0 - c) / math.sqrt(1.0 + ratio**2))
    else:
        vn = vp * (c + 0.87 * (1.0 - c) / (math.sqrt(1.0 + ratio**2) + ratio))
    return ShearResistance(vn=vn, vp=vp, c=c, k=k, stiffened=True)
