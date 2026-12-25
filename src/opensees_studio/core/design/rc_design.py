"""ACI 318-19 reinforcement design of beams (rectangle, T, L) and rectangular columns.

What Design → Concrete Reinforcement computes from the demands of a member
(:mod:`services.concrete_reinforcement` gathers them). Every function works in
the project's units, with ``mpa`` (one MPa) and ``mm`` (one millimetre) in them.

Beams (bending about local z, the depth along local y as the Concrete Section
Wizard builds it), per face and per zone (end i, middle, end j):

- required steel of a singly reinforced section, ``As = 0.85 f'c b / fy (d -
  √(d² - 2 Mu / (φ 0.85 f'c b)))`` with φ = 0.9 (22.2, 21.2.2), no less than
  the minimum of 9.6.1.2 or 4/3 of the required (9.6.1.3), and at least two
  bars along each face;
- one bar size per face, in one layer with the clear spacing of 25.2.1
  (``max(25 mm, db)``); the least steel wins, then the fewest bars;
- a T or an L is as wide as its flange where the flange is compressed; its bars
  and stirrups stay in the web;
- torsion over the threshold (:mod:`core.design.aci318_torsion`): bars on the
  side faces no farther apart than 300 mm (9.7.5.1), the rest of ``Al`` shared by
  the top and bottom faces on top of their flexural steel, and ``At/s`` on each
  leg of the closed stirrups;
- stirrups for ``Vu`` (22.5: ``Vc = 0.17 λ √f'c bw d``, φ = 0.75), the
  spacing limits of 9.7.6.2.2 and the minimum of 9.6.3.4, in 25 mm steps; the
  end zones are 2 h long.

Columns: the wizard's layout (``n_top`` bars on each ±y face, ``n_side``
between them on each ±z face) with the clear spacing of 25.2.3 (``max(40 mm,
1.5 db)``) and 1 % ≤ ρ ≤ ``rho_max`` (10.6.1.1); the candidates go by steel
area and the first that carries every demand (axial force with biaxial
bending, as Design → Concrete Frame Check checks it) wins. Ties: as for beams
with the axial force in ``Vc`` (22.5.6.1) and the spacing limit of 25.7.2.1.

The special-frame rules of Chapter 18 come from :mod:`core.design.aci318_ch18`.
Circular columns are :mod:`core.design.rc_round`.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np

from opensees_studio.core.design.aci318 import (
    CurvePoint,
    RcSection,
    beam_checks,
    check_station,
    design_moment_capacity,
    interaction_curve,
    tension_half,
    torsion_longitudinal_ratio,
)
from opensees_studio.core.design.aci318_ch18 import (
    beam_capacity_shear,
    beam_hoop_spacing,
    column_capacity_shear,
    confinement,
    hx_limit,
    largest_moment_over,
    moment_strengths,
    smallest_moment_over,
)
from opensees_studio.core.design.aci318_torsion import (
    TorsionSteel,
    design_torsion,
    section_ratio,
    torsion_steel,
)
from opensees_studio.core.design.rc_shapes import RcGeometry, RectGeometry


@dataclass(frozen=True)
class Bar:
    name: str
    diameter: float
    area: float


@dataclass
class FaceDesign:
    bar: Bar | None
    counts: tuple[int, int, int]
    required: tuple[float, float, float]
    notes: list[str] = field(default_factory=list)


@dataclass
class StirrupDesign:
    bar: Bar
    legs: int
    spacing: float | None
    """None: the section is too small for the shear (22.5.1.2)."""


def required_steel(mu: float, b: float, d: float, fc: float, fy: float, mpa: float) -> float | None:
    """Tension steel for ``mu`` (positive) in a singly reinforced rectangle; None if it cannot."""
    if mu <= 0.0:
        return 0.0
    k = 0.85 * fc * b
    disc = d * d - 2.0 * mu / (0.9 * k)
    if disc < 0.0:
        return None
    a = d - math.sqrt(disc)
    # The block depth of a tension-controlled section (εt ≥ 0.005: c ≤ 3/8 d).
    beta1 = min(0.85, max(0.65, 0.85 - 0.05 * (fc / mpa - 28.0) / 7.0))
    if a > beta1 * 0.375 * d:
        return None
    return k * a / fy


def minimum_steel(b: float, d: float, fc: float, fy: float, mpa: float) -> float:
    """9.6.1.2: ``max(0.25 √f'c, 1.4) bw d / fy`` (MPa)."""
    fc_mpa, fy_mpa = fc / mpa, fy / mpa
    return max(0.25 * math.sqrt(fc_mpa) / fy_mpa, 1.4 / fy_mpa) * b * d


def bars_fitting(width: float, bar: Bar, mm: float, column: bool = False) -> int:
    """Most bars of ``bar`` in one layer across ``width`` (outside to outside of the bars)."""
    gap = max(40.0 * mm, 1.5 * bar.diameter) if column else max(25.0 * mm, bar.diameter)
    return max(0, math.floor((width + gap) / (bar.diameter + gap) + 1e-9))


def layer_gap(bar: Bar, mm: float) -> float:
    """Clear distance between the bars of a layer (25.2.1) and between two layers (25.2.2)."""
    return max(25.0 * mm, bar.diameter)


def choose_face(
    required: Sequence[float],
    width: float,
    bars: Sequence[Bar],
    mm: float,
    *,
    layers: int = 1,
    least: int = 2,
) -> FaceDesign:
    """One bar size for the three zones of a face: the least steel, then the fewest bars.

    A count over what one layer takes goes into a second layer when ``layers`` is 2;
    every zone gets at least ``least`` bars.
    """
    best: tuple[float, int, Bar, tuple[int, int, int]] | None = None
    for bar in bars:
        counts = tuple(max(least, math.ceil(a / bar.area - 1e-9)) for a in required)
        per_layer = bars_fitting(width, bar, mm)
        if per_layer < 2 or max(counts) > layers * per_layer:
            continue
        key = (sum(counts) * bar.area, sum(counts))
        if best is None or key < best[:2]:
            best = (key[0], key[1], bar, counts)  # type: ignore[assignment]
    req = (required[0], required[1], required[2])
    if best is None:
        return FaceDesign(None, (0, 0, 0), req, [f"the bars do not fit in {layers} layer(s)"])
    return FaceDesign(best[2], best[3], req)


def stirrup_spacing(
    vu: float,
    b: float,
    d: float,
    fc: float,
    fyt: float,
    mpa: float,
    mm: float,
    bar: Bar,
    legs: int,
    *,
    lam: float = 1.0,
    nu_over_ag: float = 0.0,
    s_cap: float | None = None,
    no_vc: bool = False,
    torsion: TorsionSteel | None = None,
) -> float | None:
    """Stirrup spacing for ``vu`` (22.5, 9.7.6.2.2, 9.6.3.4), in 25 mm steps; None: too small.

    ``no_vc``: the concrete takes no shear (the end zones of a special frame, 18.6.5.2).
    ``torsion``: each leg also carries ``At/s``, under the limits of 22.7.7.1 and 9.7.6.3.3.
    """
    sqrt_fc = math.sqrt(fc / mpa) * mpa
    vc = max(0.0, (0.17 * lam * sqrt_fc + nu_over_ag / 6.0) * b * d)
    vc = 0.0 if no_vc else min(vc, 0.42 * lam * sqrt_fc * b * d)
    vs = max(0.0, abs(vu) / 0.75 - vc)
    if vs > 0.66 * sqrt_fc * b * d:
        return None
    av = legs * bar.area
    limits = [av * fyt * d / vs] if vs > 0.0 else []
    if torsion is not None and torsion.tu > 0.0:
        if section_ratio(vu, vc, b, d, torsion, fc, mpa) > 1.0:
            return None
        limits = [bar.area / (vs / (fyt * d) / legs + torsion.at_s), torsion.spacing_limit]
    if vs > 0.33 * sqrt_fc * b * d:
        limits += [d / 4.0, 300.0 * mm]
    else:
        limits += [d / 2.0, 600.0 * mm]
    limits.append(av * fyt / (max(0.062 * sqrt_fc, 0.35 * mpa) * b))
    if s_cap is not None:
        limits.append(s_cap)
    step = 25.0 * mm
    return max(step, math.floor(min(limits) / step + 1e-9) * step)


def design_stirrups(
    vu: float,
    b: float,
    d: float,
    fc: float,
    fyt: float,
    mpa: float,
    mm: float,
    stirrups: Sequence[Bar],
    *,
    lam: float = 1.0,
    nu_over_ag: float = 0.0,
    s_cap: float | None = None,
    s_min: float | None = None,
    no_vc: bool = False,
    torsion: TorsionSteel | None = None,
) -> StirrupDesign:
    """The first stirrup size (two legs, then four) whose spacing is at least ``s_min``."""
    s_min = 75.0 * mm if s_min is None else s_min
    for legs in (2, 4):
        for bar in stirrups:
            s = stirrup_spacing(
                vu,
                b,
                d,
                fc,
                fyt,
                mpa,
                mm,
                bar,
                legs,
                lam=lam,
                nu_over_ag=nu_over_ag,
                s_cap=s_cap,
                no_vc=no_vc,
                torsion=torsion,
            )
            if s is not None and s >= s_min:
                return StirrupDesign(bar, legs, s)
    return StirrupDesign(stirrups[-1], 4, None)


@dataclass
class BeamDemand:
    """Factored demands of a beam per zone (end i, middle, end j); moments as magnitudes."""

    m_pos: tuple[float, float, float]
    """Moments with compression on the +y face (tension on -y)."""
    m_neg: tuple[float, float, float]
    """Moments with compression on the -y face (tension on +y)."""
    v: tuple[float, float, float]
    t: tuple[float, float, float] = (0.0, 0.0, 0.0)


@dataclass(frozen=True)
class SpecialFrame:
    """What a beam of a special moment frame needs to know of its place in the frame."""

    top_is_plus_y: bool
    clear_span: float
    gravity_shear: float
    """Vg at the faces from the gravity loads (18.6.5.1)."""


@dataclass
class BeamDesign:
    plus_y: FaceDesign
    """Bars on the +y face (tension from ``m_neg``)."""
    minus_y: FaceDesign
    stirrups_end: StirrupDesign
    stirrups_middle: StirrupDesign
    end_length: float
    notes: list[str] = field(default_factory=list)
    capacity_shear: float | None = None
    """Ve of 18.6.5.1 (special frames only)."""
    side: tuple[Bar, int] | None = None
    """Torsion bars on each side face, between the top and the bottom ones."""
    torsion: tuple[TorsionSteel, TorsionSteel, TorsionSteel] | None = None
    """What the torsion of each zone asks for, when one is over the threshold."""

    @property
    def ok(self) -> bool:
        return (
            self.plus_y.bar is not None
            and self.minus_y.bar is not None
            and self.stirrups_end.spacing is not None
            and self.stirrups_middle.spacing is not None
        )


def design_beam(
    section: RcSection,
    geometry: RectGeometry,
    demand: BeamDemand,
    *,
    fyt: float,
    mm: float,
    bars: Sequence[Bar],
    stirrups: Sequence[Bar],
    lam: float = 1.0,
    special: SpecialFrame | None = None,
    compatibility: bool = False,
) -> BeamDesign:
    """Bars of both faces in three zones, and the stirrups of the ends and the middle.

    The first choice is the singly reinforced one of each face; then every zone is
    checked with both faces in place (strain compatibility, as the frame check does)
    and the tension face gains a bar until φMn reaches Mu, εt ≥ 0.004 (9.3.3.1) and
    the longitudinal steel of the torsion fits besides the bending's (9.5.4.3).
    ``compatibility``: the torsion may drop to φTcr (22.7.3.2).
    """
    fc, fy, mpa = section.fc, section.fy, section.mpa
    width = geometry.b - 2.0 * geometry.cover
    largest = max(bars, key=lambda b: b.diameter)
    notes: list[str] = []
    steel = _beam_torsion(section, geometry, demand, fyt, mm, stirrups, lam, compatibility)
    side = side_bars(geometry, steel, bars, largest, mm) if steel is not None else None
    side_area = 2.0 * side[1] * side[0].area if side is not None else 0.0
    # Al beyond the side bars, half on each face.
    extra = tuple(max(0.0, z.al - side_area) / 2.0 for z in steel) if steel else (0.0, 0.0, 0.0)
    spread = math.ceil((width - largest.diameter) / (300.0 * mm) - 1e-9) + 1 if steel else 2

    def face(moments: tuple[float, float, float], compressed: float) -> FaceDesign:
        one = face_with(moments, 1, compressed)
        return one if one.bar is not None else face_with(moments, 2, compressed)

    def face_with(
        moments: tuple[float, float, float], layers: int, compressed: float
    ) -> FaceDesign:
        # d with the largest bar, so the bar chosen never has less lever arm than assumed;
        # with two layers, d to the centroid of two equal layers of it.
        d = geometry.h - geometry.cover - largest.diameter / 2.0
        if layers == 2:
            d -= (largest.diameter + layer_gap(largest, mm)) / 2.0
        # A T is as wide as its flange where the flange is compressed; the check below
        # adds what is missing when the stress block reaches the web.
        b = geometry.compression_width(compressed)
        block = section.beta1 * 0.375 * d
        flange = min(block, geometry.hf) if b > geometry.b else 0.0
        tension_limit = 0.85 * fc * (geometry.b * block + (b - geometry.b) * flange) / fy
        needed = []
        for mu, added in zip(moments, extra, strict=True):
            as_req = required_steel(mu, b, d, fc, fy, mpa)
            # Past the tension-controlled limit: start there, the check below adds the rest.
            as_req = tension_limit if as_req is None else as_req
            if as_req > 0.0:
                as_req = max(as_req, min(minimum_steel(geometry.b, d, fc, fy, mpa), 4 / 3 * as_req))
            needed.append(as_req + added)
        return choose_face(needed, width, bars, mm, layers=layers, least=max(2, spread))

    plus_y = face(demand.m_neg, -1.0)
    minus_y = face(demand.m_pos, 1.0)
    if plus_y.bar is not None and minus_y.bar is not None:
        _strengthen(section, geometry, demand, plus_y, minus_y, mm, notes, side, steel)
    else:
        notes.append("the bars do not fit in two layers: the section is too narrow")
    d = geometry.h - geometry.cover - largest.diameter / 2.0
    end_v = max(abs(demand.v[0]), abs(demand.v[2]))
    middle_v = abs(demand.v[1])
    ve: float | None = None
    end_cap: float | None = None
    no_vc = False
    end_t = max((steel[0], steel[2]), key=lambda z: z.tu) if steel else None
    middle_t = steel[1] if steel else None
    if special is not None and plus_y.bar is not None and minus_y.bar is not None:
        _special_moments(section, geometry, plus_y, minus_y, special, mm, side)
        ve, sway = _capacity_shear(section, geometry, plus_y, minus_y, special, mm, side)
        end_v, middle_v = max(end_v, ve), max(middle_v, ve)
        no_vc = sway >= ve / 2.0
        smallest = min(plus_y.bar.diameter, minus_y.bar.diameter)
        end_cap = beam_hoop_spacing(d, smallest, mm)
    ends = design_stirrups(
        end_v,
        geometry.b,
        d,
        fc,
        fyt,
        mpa,
        mm,
        stirrups,
        lam=lam,
        s_cap=end_cap,
        no_vc=no_vc,
        torsion=end_t,
    )
    if ends.spacing is None and special is not None:
        # The hoops of a special frame's ends may go down to 50 mm before giving up.
        ends = design_stirrups(
            end_v,
            geometry.b,
            d,
            fc,
            fyt,
            mpa,
            mm,
            stirrups,
            lam=lam,
            s_cap=end_cap,
            no_vc=no_vc,
            s_min=50.0 * mm,
            torsion=end_t,
        )
    middle = design_stirrups(
        middle_v, geometry.b, d, fc, fyt, mpa, mm, stirrups, lam=lam, torsion=middle_t
    )
    if ends.spacing is None or middle.spacing is None:
        notes.append(
            "shear and torsion over the limit of 22.7.7.1, or no stirrup carries them: the "
            "section is too small"
            if steel
            else "Vs over 0.66 √f'c bw d (22.5.1.2): the section is too small for the shear"
        )
    design = BeamDesign(
        plus_y,
        minus_y,
        ends,
        middle,
        2.0 * geometry.h,
        sorted(set(notes)),
        ve,
        side,
        steel,
    )
    if not design.ok and not design.notes:
        design.notes.append("the design does not reach the demand")
    return design


def _beam_torsion(
    section: RcSection,
    geometry: RectGeometry,
    demand: BeamDemand,
    fyt: float,
    mm: float,
    stirrups: Sequence[Bar],
    lam: float,
    compatibility: bool,
) -> tuple[TorsionSteel, TorsionSteel, TorsionSteel] | None:
    """The torsion steel of each zone, or None when every zone is under the threshold."""
    found = []
    for tu in demand.t:
        design = design_torsion(
            tu, geometry, section.fc, section.mpa, lam=lam, compatibility=compatibility
        )
        found.append(
            torsion_steel(
                design,
                geometry,
                # The thinnest stirrup encloses the smallest Aoh.
                tie=min(b.diameter for b in stirrups),
                fc=section.fc,
                fy=section.fy,
                fyt=fyt,
                mpa=section.mpa,
                mm=mm,
            )
        )
    return (found[0], found[1], found[2]) if any(z.tu > 0.0 for z in found) else None


def side_bars(
    geometry: RectGeometry,
    steel: Sequence[TorsionSteel],
    bars: Sequence[Bar],
    largest: Bar,
    mm: float,
) -> tuple[Bar, int] | None:
    """Torsion bars on each side face: at most 300 mm apart (9.7.5.1), and at least 0.042 of
    the stirrup spacing and 10 mm in diameter (9.7.5.2)."""
    height = geometry.h - 2.0 * geometry.cover - largest.diameter
    count = math.ceil(height / (300.0 * mm) - 1e-9) - 1
    if count <= 0:
        return None
    least = max(10.0 * mm, 0.042 * min(z.spacing_limit for z in steel))
    fitting = [b for b in bars if b.diameter >= least - 1e-9]
    return min(fitting or bars, key=lambda b: b.diameter), count


def _zone_section(
    section: RcSection,
    geometry: RectGeometry,
    plus_y: FaceDesign,
    minus_y: FaceDesign,
    zone: int,
    mm: float,
    side: tuple[Bar, int] | None = None,
) -> RcSection:
    assert plus_y.bar is not None and minus_y.bar is not None
    bars = beam_bars(
        geometry, (plus_y.bar, plus_y.counts[zone]), (minus_y.bar, minus_y.counts[zone]), mm, side
    )
    return with_bars(section, bars)


def _sag_hog(pair: tuple[float, float], top_is_plus_y: bool) -> tuple[float, float]:
    """``(sagging, hogging)`` from ``(Mn with +y compressed, Mn with -y compressed)``."""
    return pair if top_is_plus_y else (pair[1], pair[0])


def _special_moments(
    section: RcSection,
    geometry: RectGeometry,
    plus_y: FaceDesign,
    minus_y: FaceDesign,
    special: SpecialFrame,
    mm: float,
    side: tuple[Bar, int] | None = None,
) -> None:
    """Add bars until 18.6.3.2 holds: Mn+ ≥ Mn-/2 at the faces, Mn ≥ Mn,max/4 anywhere."""
    top, bottom = (plus_y, minus_y) if special.top_is_plus_y else (minus_y, plus_y)
    width = geometry.b - 2.0 * geometry.cover
    for _attempt in range(60):
        strengths = [
            _sag_hog(
                moment_strengths(_zone_section(section, geometry, plus_y, minus_y, z, mm, side)),
                special.top_is_plus_y,
            )
            for z in range(3)
        ]
        largest = max(max(strengths[0]), max(strengths[2]))
        target: tuple[FaceDesign, int] | None = None
        for zone in (0, 2):
            sag, hog = strengths[zone]
            if sag < hog / 2.0:
                target = (bottom, zone)
                break
        if target is None:
            for zone in range(3):
                sag, hog = strengths[zone]
                if sag < largest / 4.0:
                    target = (bottom, zone)
                    break
                if hog < largest / 4.0:
                    target = (top, zone)
                    break
        if target is None:
            return
        face, zone = target
        assert face.bar is not None
        if face.counts[zone] + 1 > 2 * bars_fitting(width, face.bar, mm):
            return
        counts = list(face.counts)
        counts[zone] += 1
        face.counts = (counts[0], counts[1], counts[2])


def _capacity_shear(
    section: RcSection,
    geometry: RectGeometry,
    plus_y: FaceDesign,
    minus_y: FaceDesign,
    special: SpecialFrame,
    mm: float,
    side: tuple[Bar, int] | None = None,
) -> tuple[float, float]:
    """``(Ve, its sway part)`` of 18.6.5.1 from the probable moments at both ends."""
    ends = [
        moment_strengths(
            _zone_section(section, geometry, plus_y, minus_y, z, mm, side), probable=True
        )
        for z in (0, 2)
    ]
    ve = beam_capacity_shear(ends[0], ends[1], special.clear_span, special.gravity_shear)
    return ve, ve - abs(special.gravity_shear)


def _strengthen(
    section: RcSection,
    geometry: RectGeometry,
    demand: BeamDemand,
    plus_y: FaceDesign,
    minus_y: FaceDesign,
    mm: float,
    notes: list[str],
    side: tuple[Bar, int] | None = None,
    torsion: tuple[TorsionSteel, TorsionSteel, TorsionSteel] | None = None,
) -> None:
    """Add bars zone by zone until both senses carry their moment (counts change in place)."""
    assert plus_y.bar is not None and minus_y.bar is not None
    width = geometry.b - 2.0 * geometry.cover
    most = {
        id(f): 2 * bars_fitting(width, f.bar, mm) for f in (plus_y, minus_y) if f.bar is not None
    }
    for zone in range(3):
        for _attempt in range(40):
            counts_p, counts_m = list(plus_y.counts), list(minus_y.counts)
            bars = beam_bars(
                geometry, (plus_y.bar, counts_p[zone]), (minus_y.bar, counts_m[zone]), mm, side
            )
            trial = with_bars(section, bars)
            curve = interaction_curve(trial, "y")
            weak: FaceDesign | None = None
            if demand.m_pos[zone] > design_moment_capacity(curve, 0.0, trial, 1.0)[0]:
                weak = minus_y  # compression on +y: the -y bars are in tension
            elif demand.m_neg[zone] > design_moment_capacity(curve, 0.0, trial, -1.0)[0]:
                weak = plus_y
            else:
                senses = {1.0: demand.m_pos[zone], -1.0: demand.m_neg[zone]}
                for check in beam_checks(trial, "y", curve, senses, geometry):
                    if check.ratio <= 1.0:
                        continue
                    if check.name.endswith("(+)"):  # tension on -y when +y is compressed
                        weak = minus_y
                    elif check.name.endswith("(-)"):
                        weak = plus_y
                    else:
                        strain = min(
                            (p for p in curve if abs(p.pn) < 0.01 * trial.p0 and p.mn != 0.0),
                            key=lambda p: p.eps_t,
                        )
                        # εt < 0.004: more compression steel, on the compressed face.
                        weak = plus_y if strain.mn > 0 else minus_y
                    break
                if weak is None and torsion is not None and torsion[zone].tu > 0.0:
                    weak = _torsion_weak(
                        trial, geometry, curve, senses, torsion[zone], plus_y, minus_y
                    )
            if weak is None:
                break
            counts = list(weak.counts)
            if counts[zone] + 1 > most[id(weak)]:
                notes.append("the bars do not fit in two layers: the section is too small")
                weak.bar = None
                return
            counts[zone] += 1
            weak.counts = (counts[0], counts[1], counts[2])


def _torsion_weak(
    trial: RcSection,
    geometry: RectGeometry,
    curve: list[CurvePoint],
    senses: dict[float, float],
    steel: TorsionSteel,
    plus_y: FaceDesign,
    minus_y: FaceDesign,
) -> FaceDesign | None:
    """The face that needs a bar for ``Al`` besides the bending, as the frame check asks."""
    d = geometry.h - geometry.cover
    for sign, mu in senses.items():
        capacity = design_moment_capacity(curve, 0.0, trial, sign)[0]
        share = mu / capacity if capacity > 0.0 else 0.0

        def ratio(flexure: float, sign: float = sign, mu: float = mu) -> float:
            return torsion_longitudinal_ratio(
                trial, steel, flexure=flexure, m3=sign * mu, d=d, beam=True
            )

        if ratio(share) > 1.0:
            stretched, compressed = (minus_y, plus_y) if sign > 0 else (plus_y, minus_y)
            # The compression half rules when the excess is there without any bending share.
            tension = tension_half(trial, sign)
            return stretched if share + steel.al / 2.0 / tension > 1.0 else compressed
    return None


# ── columns ──────────────────────────────────────────────────────────


@dataclass
class ColumnDesign:
    bar: Bar | None
    n_top: int
    n_side: int
    ratio: float
    """Largest demand / capacity of the bars chosen (or of the strongest tried)."""
    ties: StirrupDesign
    rho: float
    notes: list[str] = field(default_factory=list)
    legs_z: int = 2
    """Tie legs crossing the shear along z (``ties.legs`` cross the one along y)."""
    end_spacing: float | None = None
    """Hoop spacing over ``end_length`` (special frames, 18.7.5)."""
    end_length: float | None = None
    capacity_shear: tuple[float, float] | None = None
    """Ve along y and along z (18.7.6.1, special frames)."""

    @property
    def ok(self) -> bool:
        return self.bar is not None and self.ties.spacing is not None and self.ratio <= 1.0


def column_bars(geometry: RectGeometry, bar: Bar, n_top: int, n_side: int) -> np.ndarray:
    """``(y, z, area)`` of the wizard's layout around the rectangle."""
    yt = geometry.yc + geometry.h / 2.0 - geometry.cover - bar.diameter / 2.0
    zt = geometry.zc + geometry.b / 2.0 - geometry.cover - bar.diameter / 2.0
    y0, z0 = 2.0 * geometry.yc - yt, 2.0 * geometry.zc - zt
    rows: list[tuple[float, float, float]] = []
    for z in np.linspace(z0, zt, n_top):
        rows += [(yt, float(z), bar.area), (y0, float(z), bar.area)]
    for y in np.linspace(y0, yt, n_side + 2)[1:-1]:
        rows += [(float(y), z0, bar.area), (float(y), zt, bar.area)]
    return np.asarray(rows, dtype=float)


def beam_layers(geometry: RectGeometry, bar: Bar, n: int, mm: float) -> list[int]:
    """How ``n`` bars of a face split into layers: as many as fit in the first."""
    per_layer = max(2, bars_fitting(geometry.b - 2.0 * geometry.cover, bar, mm))
    out = []
    while n > 0:
        out.append(min(n, per_layer))
        n -= out[-1]
    # A single bar left over cannot stand alone in a corner-less layer: two at least.
    if len(out) > 1 and out[-1] == 1:
        out[-2] -= 1
        out[-1] = 2
    return out


def beam_bars(
    geometry: RectGeometry,
    plus: tuple[Bar, int],
    minus: tuple[Bar, int],
    mm: float,
    side: tuple[Bar, int] | None = None,
) -> np.ndarray:
    """``(y, z, area)`` of the bars on the +y and the -y face, in layers from the face in.

    ``side``: a bar and how many of it on each side face, evenly between the two.
    """
    rows = []
    if side is not None and side[1] > 0:
        bar, count = side
        half = geometry.b / 2.0 - geometry.cover - bar.diameter / 2.0
        reach = geometry.h / 2.0 - geometry.cover
        for y in np.linspace(-reach, reach, count + 2)[1:-1]:
            rows += [(geometry.yc + float(y), geometry.zc + z, bar.area) for z in (-half, half)]
    for (bar, n), sign in ((plus, 1.0), (minus, -1.0)):
        if n <= 0:
            continue
        half = geometry.b / 2.0 - geometry.cover - bar.diameter / 2.0
        for k, count in enumerate(beam_layers(geometry, bar, n, mm)):
            inset = geometry.cover + bar.diameter / 2.0 + k * (bar.diameter + layer_gap(bar, mm))
            y = geometry.yc + sign * (geometry.h / 2.0 - inset)
            spots = np.linspace(-half, half, count) if count > 1 else np.array([0.0])
            rows += [(y, geometry.zc + z, bar.area) for z in spots]
    return np.asarray(rows, dtype=float)


def with_bars(section: RcSection, bars: np.ndarray) -> RcSection:
    return RcSection(
        concrete=section.concrete,
        bars=bars,
        fc=section.fc,
        fy=section.fy,
        es=section.es,
        mpa=section.mpa,
        transverse=section.transverse,
    )


def column_ratio(section: RcSection, demands: np.ndarray, stop_above: float = math.inf) -> float:
    """Largest ratio of axial force with biaxial bending over ``demands`` rows (pu, m3, m2, Al).

    ``Al`` (0 when the row is three long) is the longitudinal steel the torsion of that
    station needs: its share of the bars adds to the ratio (9.5.4.3).

    ``m3`` bends about local z (curve ``y``), ``m2`` about local y; ``m2`` is taken
    with both signs, as Design → Concrete Frame Check does. Stops as soon as a
    ratio passes ``stop_above``.
    """
    curves = {"y": interaction_curve(section, "y"), "z": interaction_curve(section, "z")}
    worst = 0.0
    for pu, m3, m2, *al in demands:
        share = float(al[0]) / section.steel_area if al else 0.0
        for sign in (1.0, -1.0) if m2 != 0.0 else (1.0,):
            outcome = check_station(
                section,
                curves,
                pu=float(pu),
                m3=float(m3),
                m2=sign * abs(float(m2)),
                v2=0.0,
                v3=0.0,
                t=0.0,
                shear=None,
            )
            governing = outcome.governing
            worst = max(worst, share + (governing.ratio if governing is not None else 0.0))
            if worst > stop_above:
                return worst
    return worst


def column_candidates(
    geometry: RectGeometry, bars: Sequence[Bar], mm: float, rho_max: float
) -> list[tuple[float, Bar, int, int]]:
    """``(As, bar, n_top, n_side)`` of every layout that fits, 1 % ≤ ρ ≤ ``rho_max``, by As."""
    area = geometry.b * geometry.h
    out = []
    for bar in bars:
        across_z = bars_fitting(geometry.b - 2.0 * geometry.cover, bar, mm, column=True)
        across_y = bars_fitting(geometry.h - 2.0 * geometry.cover, bar, mm, column=True)
        for n_top in range(2, across_z + 1):
            for n_side in range(0, max(0, across_y - 2) + 1):
                steel = (2 * n_top + 2 * n_side) * bar.area
                if 0.01 * area <= steel <= rho_max * area:
                    out.append((steel, bar, n_top, n_side))
    # Least steel, with each bar costing 4 % more (fewer, larger bars are cheaper to
    # place); then the bars spread most evenly.
    return sorted(
        out,
        key=lambda c: (c[0] * (1.0 + 0.04 * (2 * c[2] + 2 * c[3])), abs(c[2] - c[3] - 2)),
    )


@dataclass(frozen=True)
class SpecialColumn:
    """What a column of a special moment frame needs to know of its place in the frame."""

    clear_height: float
    min_moment: dict[str, float]
    """The smallest Mn it must have about each curve (``y``, ``z``): 18.7.3.2."""


def bar_spacing(geometry: RectGeometry, bar: Bar, n_top: int, n_side: int) -> float:
    """hx: the largest centre-to-centre distance between adjacent bars around the column."""
    zt = geometry.b - 2.0 * geometry.cover - bar.diameter
    yt = geometry.h - 2.0 * geometry.cover - bar.diameter
    return max(zt / max(1, n_top - 1), yt / (n_side + 1))


def column_torsion(
    section: RcSection,
    geometry: RcGeometry,
    tu: float,
    nu: float,
    fyt: float,
    mm: float,
    stirrups: Sequence[Bar],
    lam: float,
    compatibility: bool,
) -> TorsionSteel | None:
    """What the torsion of a column asks for, None under the threshold."""
    design = design_torsion(
        tu, geometry, section.fc, section.mpa, lam=lam, nu=nu, compatibility=compatibility
    )
    if design <= 0.0:
        return None
    return torsion_steel(
        design,
        geometry,
        tie=min(b.diameter for b in stirrups),
        fc=section.fc,
        fy=section.fy,
        fyt=fyt,
        mpa=section.mpa,
        mm=mm,
    )


def with_torsion_steel(
    section: RcSection,
    geometry: RcGeometry,
    demands: np.ndarray,
    fyt: float,
    mm: float,
    stirrups: Sequence[Bar],
    lam: float,
    compatibility: bool,
) -> np.ndarray:
    """``demands`` rows (pu, m3, m2, T) as (pu, m3, m2, Al), without repeated ones."""
    if demands.shape[1] < 4:
        return demands
    rows = demands.copy()
    for row in rows:
        steel = column_torsion(
            section, geometry, row[3], row[0], fyt, mm, stirrups, lam, compatibility
        )
        row[3] = steel.al if steel is not None else 0.0
    return np.unique(rows, axis=0)


def design_column(
    section: RcSection,
    geometry: RectGeometry,
    demands: np.ndarray,
    shear: tuple[float, float, float],
    *,
    fyt: float,
    mm: float,
    bars: Sequence[Bar],
    stirrups: Sequence[Bar],
    rho_max: float = 0.04,
    lam: float = 1.0,
    special: SpecialColumn | None = None,
    torsion: float = 0.0,
    compatibility: bool = False,
) -> ColumnDesign:
    """The lightest layout carrying ``demands`` (rows pu, m3, m2 and torsion), and the ties.

    ``shear`` is ``(V2, V3, Nu)`` at the worst station: V2 acts along y (depth
    ``h``), V3 along z (width ``b``). With ``special`` the layout also needs hx ≤
    350 mm and the Mn of the strong-column rule, and the ties confine the ends.
    The torsion of a row over the threshold adds its ``Al`` to the bars, and the
    largest one, ``torsion``, adds ``At/s`` to the ties.
    """
    # A tension lowers the threshold: the smallest axial force of the column decides.
    least = float(demands[:, 0].min()) if len(demands) else shear[2]
    steel_t = column_torsion(
        section, geometry, torsion, least, fyt, mm, stirrups, lam, compatibility
    )
    demands = with_torsion_steel(section, geometry, demands, fyt, mm, stirrups, lam, compatibility)
    candidates = column_candidates(geometry, bars, mm, rho_max)
    axial = [float(p) for p in demands[:, 0]] if len(demands) else [0.0]
    if special is not None:
        most = hx_limit(max(axial), geometry.gross_area, section.fc, mpa=section.mpa, mm=mm)
        candidates = [
            c for c in candidates if bar_spacing(geometry, c[1], c[2], c[3]) <= most + 1e-9
        ]
    chosen: tuple[float, Bar, int, int] | None = None
    ratio = math.inf
    for candidate in candidates:
        _steel, bar, n_top, n_side = candidate
        trial = with_bars(section, column_bars(geometry, bar, n_top, n_side))
        found = column_ratio(trial, demands, 1.0)
        if found > 1.0:
            continue
        if special is not None and any(
            smallest_moment_over(trial, axis, axial) < need
            for axis, need in special.min_moment.items()
        ):
            continue
        chosen, ratio = candidate, found
        break
    notes: list[str] = []
    if chosen is None:
        rule = " and the strong-column rule" if special is not None else ""
        notes.append(
            f"no layout with ρ ≤ {rho_max:.0%} carries the demands{rule}: enlarge the section"
        )
        if candidates:
            chosen = candidates[-1]
            _steel, bar, n_top, n_side = chosen
            ratio = column_ratio(
                with_bars(section, column_bars(geometry, bar, n_top, n_side)), demands
            )
    v2, v3, nu = shear
    ag = geometry.b * geometry.h
    least = min(geometry.b, geometry.h)
    bar = chosen[1] if chosen else bars[0]
    n_top, n_side = (chosen[2], chosen[3]) if chosen else (2, 0)
    legs = (n_top, n_side + 2) if special is not None else (2, 2)
    ve: tuple[float, float] | None = None
    if special is not None and chosen is not None:
        trial = with_bars(section, column_bars(geometry, bar, n_top, n_side))
        ve = tuple(  # type: ignore[assignment]
            column_capacity_shear(
                largest_moment_over(trial, axis, axial, probable=True), special.clear_height
            )
            for axis in ("y", "z")
        )
    ties: StirrupDesign | None = None
    end: tuple[float, float] | None = None
    for s_least, tie in [(least_s, t) for least_s in (75.0, 50.0) for t in stirrups]:
        if ties is not None:
            break
        cap = min(16.0 * bar.diameter, 48.0 * tie.diameter, least)
        if special is not None:
            cap = min(cap, 6.0 * bar.diameter, 150.0 * mm)

        def spacing(
            forces: tuple[float, float],
            cap_: float,
            no_vc: bool,
            legs_: tuple[int, int],
            tie: Bar = tie,
        ) -> float | None:
            found = [
                stirrup_spacing(
                    v,
                    width,
                    depth - geometry.cover - bar.diameter / 2.0,
                    section.fc,
                    fyt,
                    section.mpa,
                    mm,
                    tie,
                    n,
                    lam=lam,
                    nu_over_ag=max(0.0, nu) / ag,
                    s_cap=cap_,
                    no_vc=no_vc,
                    torsion=steel_t,
                )
                for v, width, depth, n in (
                    (forces[0], geometry.b, geometry.h, legs_[0]),
                    (forces[1], geometry.h, geometry.b, legs_[1]),
                )
            ]
            if any(f is None for f in found):
                return None
            return min(f for f in found if f is not None)

        middle_forces = (max(v2, ve[0]) if ve else v2, max(v3, ve[1]) if ve else v3)
        s_mid = spacing(middle_forces, cap, False, legs)
        if s_mid is None or s_mid < 75.0 * mm:
            continue
        if special is not None and ve is not None:
            hx = bar_spacing(geometry, bar, n_top, n_side)
            conf = confinement(
                b=geometry.b,
                h=geometry.h,
                cover=geometry.cover,
                tie=tie.diameter,
                bar=bar.diameter,
                hx=hx,
                clear_height=special.clear_height,
                fc=section.fc,
                fyt=fyt,
                pu=max(axial),
                supported=2 * (legs[0] + legs[1]) - 4,
                mpa=section.mpa,
                mm=mm,
            )
            no_vc = min(axial) < ag * section.fc / 20.0
            by_shear = spacing(ve, conf.spacing_limit, no_vc, legs)
            by_area = min(
                legs[0] * tie.area / conf.ash_per_s[0], legs[1] * tie.area / conf.ash_per_s[1]
            )
            if by_shear is None:
                continue
            s_end = math.floor(min(by_shear, by_area) / (25.0 * mm) + 1e-9) * 25.0 * mm
            if s_end < s_least * mm:
                continue
            end = (s_end, conf.length)
        ties = StirrupDesign(tie, legs[0], s_mid)
    if ties is None:
        ties = StirrupDesign(stirrups[-1], legs[0], None)
        notes.append(
            "the ties cannot carry the shear or confine the core: enlarge the section or f'c"
        )
    if chosen is None:
        return ColumnDesign(None, 0, 0, ratio, ties, 0.0, notes)
    steel, bar, n_top, n_side = chosen
    return ColumnDesign(
        bar,
        n_top,
        n_side,
        ratio,
        ties,
        steel / ag,
        notes,
        legs_z=legs[1],
        end_spacing=end[0] if end else None,
        end_length=end[1] if end else None,
        capacity_shear=ve,
    )
