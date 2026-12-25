"""Design → Girder Bridge (AASHTO LRFD): the line-girder check of a girder bridge.

Define → Create Girder Bridge writes one girder line for every girder, its
influence line case and the DC1, DC2 and DW cases in
``DesignSettings.girder_bridge``. With those cases run, this service:

1. reads the moment and shear of the permanent cases and of the influence line
   at stations along the line: every joint (the cross-frames and the
   bearings), the tenth points of every span and the middle of every member
   (for ``Cb``). Inside a member the permanent loads are taken as uniform (what
   the wizard writes) and the unit load of the influence line as the one point
   load, so both follow from the end forces by statics;
2. puts HL-93 on the influence lines (:class:`core.bridges.lanes.Hl93Batch`,
   one lane, IM 33 % on the vehicles); the 90 % of two trucks and the lane of
   3.6.1.3.1 enter the negative moment between the points where the DC1 moment
   changes sign around an interior support;
3. times the distribution factors of 4.6.2.2 (:mod:`core.bridges.distribution`)
   of the interior and of the exterior girder, ``L`` of Table 4.6.2.2.1-2;
4. checks both girders at every station (:mod:`core.bridges.girder_check`),
   the effective deck width of 4.6.2.6.1 (the girder spacing inside, half of it
   plus the overhang outside) and the bars of the design record over it.

No Qt, no OpenSees.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from opensees_studio.core.bridges import aashto_lrfd as lrfd
from opensees_studio.core.bridges import distribution as dist
from opensees_studio.core.bridges import girder_check as gc
from opensees_studio.core.bridges.lanes import Hl93Batch
from opensees_studio.core.design import aashto_girder as ag
from opensees_studio.core.design.aashto6 import AashtoError
from opensees_studio.core.design.girder_bridge_model import GirderBridgeDesign
from opensees_studio.core.units import metres_per_unit, newtons_per_unit
from opensees_studio.services.results import InfluenceLineResults

INCH = lrfd.FOOT / 12.0
KIP_IN = lrfd.KIP * INCH
KSI = lrfd.KIP / INCH**2
GIRDERS = ("interior", "exterior")


class GirderBridgeCheckError(ValueError):
    """The project or its results cannot be checked."""


@dataclass(frozen=True)
class GirderStation:
    """One girder at one station, in the project's units."""

    girder: str
    element_id: int
    x: float
    """From the first bearing along the line."""
    span: int
    """1 for the first span."""
    location: float
    """Fraction of the span."""
    mu_max: float
    mu_min: float
    positive_resistance: float | None
    negative_resistance: float | None
    vu: float
    shear_resistance: float
    check: gc.StationCheck

    @property
    def ratio(self) -> float:
        return self.check.ratio

    @property
    def passes(self) -> bool:
        return self.ratio <= 1.0 + 1e-9


@dataclass(frozen=True)
class GirderFactors:
    """The distribution factors of one girder (lanes, ``m`` included)."""

    moment_positive: tuple[float, ...]
    """Per span."""
    moment_negative: tuple[float, ...]
    """Per interior support (Table 4.6.2.2.1-2: the average of the two spans)."""
    shear: tuple[float, ...]
    moment_source: str
    shear_source: str


@dataclass
class GirderBridgeReport:
    stations: list[GirderStation] = field(default_factory=list)
    factors: dict[str, GirderFactors] = field(default_factory=dict)
    section: str = ""
    notes: list[str] = field(default_factory=list)

    @property
    def governing(self) -> GirderStation | None:
        return max(self.stations, key=lambda s: s.ratio, default=None)

    @property
    def failing(self) -> list[GirderStation]:
        return [s for s in self.stations if not s.passes]


# ------------------------------------------------------------------ statics
def _uniform(row: np.ndarray, length: float, x: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Moment (M2) and shear (V3) of a member under end forces and a uniform load.

    The diagram's sign (end j reversed): ``V(x) = Vi + q x``, ``M(x) = Mi + Vi x + q x²/2``.
    """
    mi, vi, vj = row[4], row[2], -row[8]
    q = (vj - vi) / length
    return mi + vi * x + q * x * x / 2.0, vi + q * x


def _point(
    forces: np.ndarray, length: float, x: float, at: np.ndarray, *, load_before: bool = False
) -> tuple[np.ndarray, np.ndarray]:
    """Moment and shear at ``x`` of every row of an influence line run.

    ``at`` is where the unit load stands on this member (NaN when it is
    elsewhere). Between the ends the moment is linear but for a kink under the
    load, whose size the end moments give. The shear jumps when the load stands on
    ``x`` itself: ``load_before`` takes it just before the section, else just after.
    """
    mi, vi, mj = forces[:, 4], forces[:, 2], -forces[:, 10]
    inside = np.isfinite(at) & (at > 1e-12 * length) & (at < length * (1.0 - 1e-12))
    p = np.where(inside, at, 0.0)
    q = np.where(inside, (mj - mi - vi * length) / np.where(inside, length - p, 1.0), 0.0)
    edge = 1e-9 * length
    beyond = inside & (x > p - edge if load_before else x > p + edge)
    moment = mi + vi * x + q * np.where(beyond, x - p, 0.0)
    shear = vi + np.where(beyond, q, 0.0)
    return moment, shear


def _summed(results: Mapping[int, Any], cases: Iterable[int], eid: int) -> np.ndarray | None:
    total: np.ndarray | None = None
    for case_id in cases:
        res = results.get(case_id)
        forces = getattr(res, "element_forces", {}).get(eid) if res is not None else None
        if forces is None:
            return None
        row = np.asarray(forces, dtype=float)[-1]
        total = row if total is None else total + row
    return total


@dataclass
class _Station:
    element_id: int
    member: int
    x: float
    local: float
    span: int
    location: float


def _stations(
    lengths: Sequence[float], starts: Sequence[float], spans: Sequence[float]
) -> list[_Station]:
    supports = np.concatenate([[0.0], np.cumsum(spans)])
    tol = 1e-6 * max(1.0, float(supports[-1]))
    marks = [supports[k] + spans[k] * f / 10.0 for k in range(len(spans)) for f in range(11)]
    out: list[_Station] = []
    for m, (x0, length) in enumerate(zip(starts, lengths, strict=True)):
        local = {0.0, length / 2.0, length}
        for xm in marks:
            if x0 - tol <= xm <= x0 + length + tol:
                local.add(min(max(xm - x0, 0.0), length))
        middle = x0 + length / 2.0
        k = int(np.clip(np.searchsorted(supports, middle, side="right") - 1, 0, len(spans) - 1))
        for s in sorted(local):
            if any(abs(s - t) < tol for t in (o.local for o in out if o.member == m)):
                continue
            x = x0 + s
            out.append(_Station(0, m, x, s, k + 1, (x - supports[k]) / spans[k]))
    return out


# ------------------------------------------------------------------ girders
def _girder_types(
    design: GirderBridgeDesign, section: Any, material: Any, project: Any
) -> dict[str, gc.GirderType]:
    units = project.meta.units
    to_in = metres_per_unit(units) / INCH
    to_ksi = newtons_per_unit(units) / metres_per_unit(units) ** 2 / KSI
    shape = getattr(section, "shape", None)
    if getattr(shape, "kind", None) != "ishape":
        raise GirderBridgeCheckError("The girders must be I-shapes (W, HP, M or S).")
    fy_raw = getattr(material, "Fy", None)
    if fy_raw is None:
        raise GirderBridgeCheckError("The girders' material has no Fy.")
    fy = float(fy_raw) * to_ksi
    d, bf, tw, tf = (float(getattr(shape, k)) * to_in for k in ("d", "bf", "tw", "tf"))
    girder = ag.IGirder(bf, tf, d - 2.0 * tf, tw, bf, tf, fy, fy, fy, rolled=True)
    strong = max(float(section.Iy or 0.0), float(section.Iz or 0.0)) * to_in**4
    steel = ag.ElasticProps(area=float(section.A) * to_in**2, inertia=strong, centroid=d / 2.0)
    widths = {
        "interior": design.spacing,
        "exterior": design.spacing / 2.0 + design.overhang,
    }
    out = {}
    for name, width in widths.items():
        beff = width * to_in
        rebar = []
        for area, depth in (
            (design.rebar_top, design.rebar_top_depth),
            (design.rebar_bottom, design.rebar_bottom_depth),
        ):
            if area > 0.0:
                rebar.append(
                    ag.RebarLayer(area * width * to_in**2, depth * to_in, design.rebar_fy * to_ksi)
                )
        deck = ag.Deck(
            width=beff,
            thickness=design.slab * to_in,
            fc=design.fc * to_ksi,
            gap=design.haunch * to_in,
            rebar=tuple(rebar),
        )
        out[name] = gc.GirderType(
            name=name,
            girder=girder,
            steel=steel,
            deck=deck,
            modular_ratio=design.modular_ratio,
            rebar_fy=design.rebar_fy * to_ksi,
            unbraced_length=design.bracing * to_in,
            continuous=len(design.spans) > 1,
            e=float(section.E) * to_ksi,
        )
    return out


def _factors(
    design: GirderBridgeDesign, t: gc.GirderType, metres: float
) -> tuple[dict[str, GirderFactors], list[str]]:
    eg = (t.girder.depth / 2.0 + t.deck.gap + t.deck.thickness / 2.0) * INCH
    kg = dist.stiffness_parameter(
        design.modular_ratio, t.steel.inertia * INCH**4, t.steel.area * INCH**2, eg
    )
    deck = dist.GirderDeck(
        girders=design.girders,
        spacing=design.spacing * metres,
        de=design.de * metres,
        slab=design.slab * metres,
        kg=kg,
    )
    notes: list[str] = []

    def at(length: float) -> dist.DistributionFactors:
        f = dist.distribution_factors(deck, length * metres)
        notes.extend(f"4.6.2.2: {n}" for n in f.notes)
        return f

    spans = list(design.spans)
    per_span = [at(s) for s in spans]
    per_support = [at((a + b) / 2.0) for a, b in itertools.pairwise(spans)]
    out = {}
    for name in GIRDERS:
        moment = "interior_moment" if name == "interior" else "exterior_moment"
        shear = "interior_shear" if name == "interior" else "exterior_shear"
        out[name] = GirderFactors(
            moment_positive=tuple(getattr(f, moment).governing for f in per_span),
            moment_negative=tuple(getattr(f, moment).governing for f in per_support),
            shear=tuple(getattr(f, shear).governing for f in per_span),
            moment_source=getattr(per_span[0], moment).source,
            shear_source=getattr(per_span[0], shear).source,
        )
    return out, list(dict.fromkeys(notes))


# -------------------------------------------------------------------- check
def girder_bridge_check(project: Any, results: Mapping[int, Any]) -> GirderBridgeReport:
    """Strength I and Service II of the interior and exterior girder at every station.

    ``results`` maps case ids to results: the influence line and the DC1, DC2
    and DW cases of the design record.

    Raises:
        GirderBridgeCheckError: no girder bridge, no results or a girder the
            check does not cover.
    """
    settings = getattr(project, "design", None)
    design: GirderBridgeDesign | None = getattr(settings, "girder_bridge", None)
    if design is None or not design.lines:
        raise GirderBridgeCheckError(
            "No girder bridge: create it with Define → Create Girder Bridge."
        )
    line = design.lines[0]
    il = results.get(line.influence_case) if line.influence_case is not None else None
    if not isinstance(il, InfluenceLineResults):
        raise GirderBridgeCheckError("Run the 'Influence girder' case first.")
    if il.direction != "Z" or il.load >= 0.0:
        raise GirderBridgeCheckError("The influence line's load must act downward along Z.")
    units = project.meta.units
    metres = metres_per_unit(units)
    newtons = newtons_per_unit(units)
    to_kip_in = newtons * metres / KIP_IN
    to_kip = newtons / lrfd.KIP

    elements = {e.id: e for e in project.elements}
    nodes = {n.id: n.coords for n in project.nodes}
    members = [elements[eid] for eid in line.elements if eid in elements]
    if len(members) != len(line.elements):
        raise GirderBridgeCheckError("A member of the girder line is no longer in the model.")
    lengths = [math.dist(nodes[e.nodes[0]], nodes[e.nodes[1]]) for e in members]
    starts = list(np.concatenate([[0.0], np.cumsum(lengths)[:-1]]))
    spans = list(design.spans)
    if abs(sum(spans) - sum(lengths)) > 1e-6 * sum(spans):
        raise GirderBridgeCheckError("The girder line no longer spans the bridge's spans.")

    sections = {s.id: s for s in project.sections}
    materials = {m.id: m for m in project.materials}
    section_ids = {getattr(e, "section_id", None) for e in members}
    if len(section_ids) != 1:
        raise GirderBridgeCheckError("The girder line must have one section along its length.")
    section = sections.get(next(iter(section_ids)))
    if section is None:
        raise GirderBridgeCheckError("The girders' section is not in the project.")
    material = materials.get(getattr(section, "material_id", None))
    types = _girder_types(design, section, material, project)
    report = GirderBridgeReport(section=section.name or f"#{section.id}")
    try:
        props = {name: gc.sections(t) for name, t in types.items()}
        factors, notes = _factors(design, types["interior"], metres)
    except (AashtoError, dist.DistributionError, ZeroDivisionError) as exc:
        raise GirderBridgeCheckError(str(exc)) from exc
    report.factors = factors
    report.notes.extend(notes)
    for problem in ag.proportion_problems(types["interior"].girder):
        report.notes.append(f"6.10.2: {problem}")

    stations = _stations(lengths, starts, spans)
    for st in stations:
        st.element_id = members[st.member].id

    # Permanent effects.
    permanent: dict[str, list[tuple[float, float]]] = {}
    for name, cases in (
        ("dc1", design.dc1_cases),
        ("dc2", design.dc2_cases),
        ("dw", design.dw_cases),
    ):
        values = []
        for st in stations:
            row = _summed(results, cases, st.element_id) if cases else None
            if row is None:
                values.append((0.0, 0.0))
                continue
            m, v = _uniform(row, lengths[st.member], np.asarray(st.local))
            values.append((float(m) * to_kip_in, float(v) * to_kip))
        if not cases:
            report.notes.append(f"No {name.upper()} case in the design record: taken as zero.")
        elif any(_summed(results, cases, eid) is None for eid in line.elements):
            raise GirderBridgeCheckError(f"Run the {name.upper()} case(s) first.")
        permanent[name] = values

    # Influence lines at the stations.
    scale = 1.0 / abs(il.load)
    on = np.asarray(il.element_ids, dtype=int)
    fractions = np.asarray(il.fractions, dtype=float)
    m_lines, v_lines, v_before = [], [], []
    for st in stations:
        eid = st.element_id
        forces = il.element_forces.get(eid)
        if forces is None:
            raise GirderBridgeCheckError("The influence line has no forces of the girder line.")
        f = np.asarray(forces, dtype=float) * scale
        at = np.where(on == eid, fractions * lengths[st.member], np.nan)
        m, v = _point(f, lengths[st.member], st.local, at)
        m_lines.append(m * metres)
        v_lines.append(v)
        v_before.append(_point(f, lengths[st.member], st.local, at, load_before=True)[1])
    distances = np.asarray(il.distances, dtype=float) * metres
    m_rows, v_rows = np.array(m_lines), np.array(v_lines)
    plain = Hl93Batch(distances)
    dual = Hl93Batch(distances, negative_moment=True)
    m_max, m_min_plain, *_ = plain.envelope(m_rows)
    _, m_min_dual, *_ = dual.envelope(m_rows)
    # An axle on the section itself counts on the side that gives more.
    sides = [plain.envelope(rows) for rows in (v_rows, np.array(v_before))]
    v_max = np.maximum(sides[0][0], sides[1][0])
    v_min = np.minimum(sides[0][1], sides[1][1])
    newton_m_to_kip_in = 1.0 / KIP_IN

    # Negative-moment regions: DC1 hogging, nearest interior support.
    supports = np.concatenate([[0.0], np.cumsum(spans)])
    interior = supports[1:-1]
    dc1_m = np.array([m for m, _ in permanent["dc1"]])

    def support_index(x: float) -> int | None:
        if interior.size == 0:
            return None
        return int(np.argmin(np.abs(interior - x)))

    effects: dict[str, list[tuple[gc.Effects, gc.Effects]]] = {g: [] for g in GIRDERS}
    for k, st in enumerate(stations):
        hogging = dc1_m[k] < 0.0
        near = support_index(st.x) if hogging else None
        ll_min_m = m_min_dual[k] if hogging else m_min_plain[k]
        for name in GIRDERS:
            girder_factors = factors[name]
            df_pos = girder_factors.moment_positive[st.span - 1]
            df_neg = girder_factors.moment_negative[near] if near is not None else df_pos
            df_v = girder_factors.shear[st.span - 1]
            moment = gc.Effects(
                dc1=permanent["dc1"][k][0],
                dc2=permanent["dc2"][k][0],
                dw=permanent["dw"][k][0],
                ll_max=df_pos * m_max[k] * newton_m_to_kip_in,
                ll_min=df_neg * ll_min_m * newton_m_to_kip_in,
            )
            shear = gc.Effects(
                dc1=permanent["dc1"][k][1],
                dc2=permanent["dc2"][k][1],
                dw=permanent["dw"][k][1],
                ll_max=df_v * v_max[k] / lrfd.KIP,
                ll_min=df_v * v_min[k] / lrfd.KIP,
            )
            effects[name].append((moment, shear))

    for name in GIRDERS:
        t, s = types[name], props[name]
        # Cb per member (one unbraced length between cross-frames).
        cbs: dict[int, float] = {}
        for member in range(len(members)):
            ks = [k for k, st in enumerate(stations) if st.member == member]
            ends = [ks[0], ks[-1]]
            half = lengths[member] / 2.0
            mid = min(ks, key=lambda k: abs(stations[k].local - half))
            hog = {k: -effects[name][k][0].strength_total(False) for k in (*ends, mid)}
            a, b = hog[ends[0]], hog[ends[1]]
            m2, m0 = (a, b) if a >= b else (b, a)
            tiny = 1e-6 * max(abs(a), abs(b), abs(hog[mid]), 1.0)
            cbs[member] = gc.girder_cb(m2, hog[mid], m0) if m2 > tiny else 1.0
        for k, st in enumerate(stations):
            moment, shear = effects[name][k]
            try:
                check = gc.check_station(t, s, moment, shear, cb=cbs[st.member])
            except AashtoError as exc:
                raise GirderBridgeCheckError(str(exc)) from exc
            report.stations.append(
                GirderStation(
                    girder=name,
                    element_id=st.element_id,
                    x=st.x,
                    span=st.span,
                    location=st.location,
                    mu_max=check.mu_max / to_kip_in,
                    mu_min=check.mu_min / to_kip_in,
                    positive_resistance=None
                    if check.positive_resistance is None
                    else check.positive_resistance / to_kip_in,
                    negative_resistance=None
                    if check.negative_resistance is None
                    else check.negative_resistance / to_kip_in,
                    vu=check.vu / to_kip,
                    shear_resistance=check.shear_resistance / to_kip,
                    check=check,
                )
            )
    report.notes.append(
        "Not checked: constructibility (6.10.3), fatigue (6.6.1), shear connectors, "
        "stiffeners and live-load deflection."
    )
    return report


__all__ = [
    "GIRDERS",
    "GirderBridgeCheckError",
    "GirderBridgeReport",
    "GirderFactors",
    "GirderStation",
    "girder_bridge_check",
]
