"""Design → Composite Beams: AISC 360-22 Chapter I over the analysis results.

Each beam of ``DesignSettings.composite`` is a physical member
(:func:`core.design.members.design_members`, known by its first element) with a
steel I-shape, carrying a slab of ``CompositeSettings.decks``. What the check
needs from the model:

* **Span and effective width.** The span is the member's length. The distance
  to the next beam on each side is the nearest member parallel to it, at the
  same elevation, that runs alongside it for at least a quarter of the span
  (or the user's value); the effective width follows I3.1a.
* **Strength demands.** The load sets of the steel check (its own or the
  default ones): the largest sagging moment along the member and the largest
  shear. Sagging is compression on the top flange: the diagrams put
  compression on +y negative, so with local y pointing up the sagging moment
  is ``-M3``. A member whose local y is not vertical is not checked.
* **Construction stage** (I3.1b). The construction cases (the dead load cases
  unless the user chose others) are the loads on the steel alone; LRFD takes
  ``max(1.4 D, 1.2 D + 1.6 Lc)`` and ASD ``D + Lc``, with ``Lc`` the
  construction live load per area (25 psf unless set) over the tributary width
  (half the distance to each neighbour, or to the slab edge).
* **Deflections.** The analysis solved the steel section, so the live load
  deflection (the live load cases unless chosen) is measured from the chord
  along the elastic curve and scaled by ``Is / I`` to the composite inertia
  (ILB or Iequiv). The construction cases' deflection gives the camber.

No Qt.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from opensees_studio.core import StaticCase
from opensees_studio.core.aisc import SOURCE_UNITS
from opensees_studio.core.combinations import guess_load_role
from opensees_studio.core.design.aisc360 import IShape, Steel
from opensees_studio.core.design.composite_beam import (
    CompositeBeamInput,
    CompositeBeamResult,
    Slab,
    Studs,
    check_composite_beam,
    concrete_modulus,
    effective_width,
)
from opensees_studio.core.design.composite_model import CompositeBeam, CompositeDeck
from opensees_studio.core.design.members import DesignMember, design_members
from opensees_studio.core.design.settings import DesignLoadSet, DesignSettings
from opensees_studio.core.frame_members import member_layout
from opensees_studio.core.geometry.elements import FRAME_ELEMENT_CLASSES
from opensees_studio.core.labels import element_label
from opensees_studio.core.material_kinds import element_materials, steel_with_fy
from opensees_studio.core.units import length_scale, stress_scale
from opensees_studio.services.deflection_check import _member_field
from opensees_studio.services.live_load_reduction import reduced_fields, reduction_note
from opensees_studio.services.member_steel import member_steel
from opensees_studio.services.results import StaticResults
from opensees_studio.services.steel_demands import Alternative, Field
from opensees_studio.services.steel_design import (
    UnsupportedLoadSetError,
    default_load_sets,
    expand,
    load_set_label,
    shape_family,
    shape_in_units,
    spectrum_field,
    static_field,
)

#: The steel frame check's note on a member of a composite beam.
COMPOSITE_NOTE = "Composite beam: checked by Design → Composite Beams (AISC 360-22 Chapter I)."

#: Members parallel within this sine and this share of the span alongside are neighbours.
_PARALLEL = 0.02
_OVERLAP = 0.25


@dataclass
class CompositeRow:
    """One composite beam of the report."""

    element_id: int
    label: str
    shape: str = ""
    deck: str = ""
    span: float = 0.0
    result: CompositeBeamResult | None = None
    load_set: str = ""
    notes: list[str] = field(default_factory=list)

    @property
    def ratio(self) -> float:
        return self.result.ratio if self.result is not None else 0.0

    @property
    def status(self) -> str:
        if self.result is None:
            return "not checked"
        return "OK" if self.result.ok else "NG"


@dataclass
class CompositeReport:
    rows: list[CompositeRow] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def failing(self) -> list[CompositeRow]:
        return [r for r in self.rows if r.status == "NG"]

    def summary(self) -> str:
        checked = [r for r in self.rows if r.result is not None]
        if not checked:
            return "No composite beam was checked."
        worst = max(checked, key=lambda r: r.ratio)
        return (
            f"{len(checked)} composite beam(s) checked, {len(self.failing)} not satisfied; "
            f"largest ratio {worst.ratio:.3f} ({worst.label})."
        )


# ──────────────────────────── units ────────────────────────────
def code_units(units: Any) -> tuple[float, float]:
    """``(inch, ksi)``: one inch and one ksi in the project's units."""
    return length_scale(SOURCE_UNITS, units), stress_scale(SOURCE_UNITS, units)


def unit_weight_pcf(wc: float, units: Any) -> float:
    """A unit weight in project units (force per volume) in lb/ft³."""
    inch, ksi = code_units(units)
    pcf = 0.001 * ksi * inch**2 / (12.0 * inch) ** 3
    return wc / pcf


def deck_slab(deck: CompositeDeck, orientation: str, units: Any) -> Slab:
    """The check's :class:`Slab` of a saved deck; ``Ec = wc^1.5 √f'c`` (I8-1)."""
    _inch, ksi = code_units(units)
    ec = concrete_modulus(unit_weight_pcf(deck.wc, units), deck.fc / ksi) * ksi
    solid = orientation == "solid" or deck.hr <= 0.0
    return Slab(
        tc=deck.tc,
        fc=deck.fc,
        Ec=ec,
        orientation="solid" if solid else orientation,  # type: ignore[arg-type]
        hr=0.0 if solid else deck.hr,
        wr=deck.wr,
        pitch=deck.pitch,
        lightweight=deck.lightweight,
    )


def default_studs(beam: CompositeBeam, slab: Slab, units: Any) -> Studs:
    """¾ in. studs of 65 ksi, 1½ in. above the deck and at least 4 dsa long (⅛ in. steps)."""
    inch, ksi = code_units(units)
    diameter = beam.stud_diameter or 0.75 * inch
    height = beam.stud_height
    if height is None:
        eighth = inch / 8.0
        least = max(4.0 * diameter, (slab.hr if slab.orientation != "solid" else 0.0) + 1.5 * inch)
        height = math.ceil(least / eighth - 1e-6) * eighth
    return Studs(
        diameter=diameter,
        Fu=beam.stud_fu or 65.0 * ksi,
        height=height,
        per_rib=beam.studs_per_rib,
        strong=beam.strong_position,
    )


# ──────────────────────────── geometry ────────────────────────────
def _horizontal(project: Any, member: DesignMember) -> tuple[np.ndarray, np.ndarray] | None:
    coords = {n.id: np.asarray(n.coords, dtype=float) for n in project.nodes}
    a, b = coords[member.node_ids[0]], coords[member.node_ids[-1]]
    axis = b - a
    length = float(np.linalg.norm(axis))
    if length <= 0.0 or abs(axis[2]) > 1e-3 * length:
        return None
    return a, axis / length


def neighbour_spacings(
    project: Any, member: DesignMember, members: list[DesignMember]
) -> tuple[float | None, float | None]:
    """Distance to the nearest parallel member on the left and on the right."""
    found = _horizontal(project, member)
    if found is None:
        return None, None
    origin, x = found
    left_dir = np.cross(np.array([0.0, 0.0, 1.0]), x)
    span = member.length
    left: float | None = None
    right: float | None = None
    for other in members:
        if other.id == member.id:
            continue
        hit = _horizontal(project, other)
        if hit is None or other.length <= 0.0:
            continue
        o, ox = hit
        if abs(float(np.cross(x, ox)[2])) > _PARALLEL or abs(o[2] - origin[2]) > 1e-3 * span:
            continue
        s0 = float(np.dot(o - origin, x))
        s1 = s0 + float(np.dot(ox, x)) * other.length
        overlap = min(max(s0, s1), span) - max(min(s0, s1), 0.0)
        if overlap < _OVERLAP * span:
            continue
        offset = float(np.dot(o - origin, left_dir))
        if offset > 1e-6 * span and (left is None or offset < left):
            left = offset
        elif offset < -1e-6 * span and (right is None or -offset < right):
            right = -offset
    return left, right


def bending_components(
    project: Any, member: DesignMember, elements: Mapping[int, Any], section: Any
) -> tuple[str, str, float] | None:
    """``(moment, shear, sign)`` of the strong-axis bending in the vertical plane.

    The strong axis is the section's larger of Iy and Iz (Iz in 2D): ``M3``
    bends the member along local y, ``M2`` along local z, and that axis must be
    vertical. ``sign`` turns the diagram's value into sagging (compression on
    the top flange) positive: compression on +y is a negative M3, on +z a
    positive M2.
    """
    if project.ndm == 2:
        moment, shear, toward = "M3", "V2", "y"
    else:
        iy = float(getattr(section, "Iy", 0.0) or 0.0)
        iz = float(getattr(section, "Iz", 0.0) or 0.0)
        moment, shear, toward = ("M2", "V3", "z") if iy >= iz else ("M3", "V2", "y")
    signs: set[float] = set()
    for eid in member.element_ids:
        layout = member_layout(project, elements[eid])
        if layout is None:
            return None
        axis = layout.y if toward == "y" else layout.z
        up = float(axis[2])
        if abs(up) < 0.9:
            return None
        signs.add(1.0 if up > 0.0 else -1.0)
    if len(signs) != 1:
        return None
    up_sign = signs.pop()
    return moment, shear, (-up_sign if moment == "M3" else up_sign)


# ──────────────────────────── demands ────────────────────────────
class _Fields:
    """Station fields of each case, read once; with ``settings``, the live load reduced."""

    def __init__(
        self,
        project: Any,
        results: Mapping[int, Any],
        settings: DesignSettings | None = None,
    ) -> None:
        self._project = project
        self._settings = settings
        self._results = results
        self._cache: dict[int, Field | None] = {}

    def get(self, case_id: int) -> Field | None:
        if case_id not in self._cache:
            found = self._results.get(case_id)
            if found is None:
                self._cache[case_id] = None
            elif isinstance(found, StaticResults):
                read = static_field(self._project, found)
                if self._settings is not None:
                    read = reduced_fields(self._project, self._settings, {case_id: read})[case_id]
                self._cache[case_id] = read
            else:
                self._cache[case_id] = spectrum_field(self._project, found)
        return self._cache[case_id]


def _member_values(
    fields: _Fields, alternative: Alternative, member: DesignMember, component: str
) -> np.ndarray | None:
    """The component summed over ``alternative``, along the member's elements."""
    parts: list[np.ndarray] = []
    for eid in member.element_ids:
        total: np.ndarray | None = None
        for cid, factor in alternative.items():
            found = fields.get(cid)
            if found is None:
                return None
            values = found.get(component, {}).get(eid)
            if values is None:
                return None
            total = factor * values if total is None else total + factor * values
        if total is None:
            return None
        parts.append(total)
    return np.concatenate(parts) if parts else None


def _sagging(values: np.ndarray, sign: float) -> float:
    """Largest sagging moment (compression on top), 0 when none."""
    return max(float(np.max(sign * values, initial=0.0)), 0.0)


def _strength_demands(
    project: Any,
    fields: _Fields,
    load_sets: list[DesignLoadSet],
    member: DesignMember,
    axes: tuple[str, str, float],
    notes: list[str],
) -> tuple[float, float, str]:
    moment, shear, sign = axes
    mu = vu = 0.0
    governing = ""
    for load_set in load_sets:
        label = load_set_label(project, load_set)
        try:
            alternatives = expand(project, load_set.source, load_set.ref_id)
        except UnsupportedLoadSetError as exc:
            notes.append(f"{label} not used: {exc}.")
            continue
        for alt in alternatives:
            moments = _member_values(fields, alt, member, moment)
            shears = _member_values(fields, alt, member, shear)
            if moments is None:
                continue
            m = _sagging(moments, sign)
            if m > mu:
                mu, governing = m, label
            if shears is not None:
                vu = max(vu, float(np.max(np.abs(shears), initial=0.0)))
    return mu, vu, governing


def _case_sagging(
    fields: _Fields, case_ids: list[int], member: DesignMember, axes: tuple[str, str, float]
) -> float:
    moment, _shear, sign = axes
    total: np.ndarray | None = None
    for cid in case_ids:
        values = _member_values(fields, {cid: 1.0}, member, moment)
        if values is None:
            continue
        total = values if total is None else total + values
    return _sagging(total, sign) if total is not None else 0.0


def _deflection(
    project: Any,
    results: Mapping[int, Any],
    case_ids: list[int],
    member: DesignMember,
    elements: Mapping[int, Any],
) -> float | None:
    """Largest vertical deflection from the chord under the sum of ``case_ids``."""
    total: np.ndarray | None = None
    s: np.ndarray | None = None
    for cid in case_ids:
        found = results.get(cid)
        if not isinstance(found, StaticResults):
            return None
        field_ = _member_field(project, member, found, elements)
        if field_ is None:
            return None
        s, u = field_
        total = u if total is None else total + u
    if total is None or s is None or member.length <= 0.0:
        return None
    t = (s / member.length)[:, None]
    relative = total - ((1.0 - t) * total[0] + t * total[-1])
    return float(np.max(np.abs(relative[:, 2]), initial=0.0))


def _cases_of_role(project: Any, role: str) -> list[int]:
    return [
        c.id
        for c in project.analyses
        if isinstance(c, StaticCase) and guess_load_role(c.name or "") == role
    ]


def _case_ids(project: Any, chosen: list[DesignLoadSet] | None, role: str) -> list[int]:
    if chosen is None:
        return _cases_of_role(project, role)
    return [s.ref_id for s in chosen if s.source == "case"]


# ──────────────────────────── the check ────────────────────────────
def composite_beam_check(
    project: Any, results: Mapping[int, Any], settings: DesignSettings | None = None
) -> CompositeReport:
    """Check every composite beam of ``settings`` (the project's when None)."""
    settings = settings or project.design or DesignSettings()
    report = CompositeReport()
    composite = settings.composite
    if composite is None or not composite.beams:
        report.notes.append("No composite beam: assign beams in Design → Composite Beams.")
        return report
    units = project.meta.units
    inch, ksi = code_units(units)
    elements = {e.id: e for e in project.elements}
    sections = {s.id: s for s in project.sections}
    members = [
        m
        for m in design_members(project)
        if all(isinstance(elements.get(eid), FRAME_ELEMENT_CLASSES) for eid in m.element_ids)
    ]
    by_id = {m.id: m for m in members}
    load_sets = settings.load_sets or default_load_sets(project)
    fields = _Fields(project, results)
    strength_fields = _Fields(project, results, settings)
    if note := reduction_note(settings):
        report.notes.append(note)
    construction = _case_ids(project, composite.construction_cases, "D")
    live = _case_ids(project, composite.live_cases, "L")
    if not results:
        report.notes.append("No results: run the analysis to get the demands.")
    psf = 0.001 * ksi * inch**2 / (12.0 * inch) ** 2
    construction_live = (
        composite.construction_live if composite.construction_live is not None else 25.0 * psf
    )
    for beam in composite.beams:
        element = elements.get(beam.element_id)
        row = CompositeRow(
            beam.element_id,
            element_label(element) if element is not None else f"B{beam.element_id}",
            deck=beam.deck,
        )
        report.rows.append(row)
        member = by_id.get(beam.element_id)
        if element is None or member is None:
            row.notes.append("The member is not in the model any more.")
            continue
        row.span = member.length
        deck = composite.deck(beam.deck)
        if deck is None:
            row.notes.append(f"Slab {beam.deck} is not defined.")
            continue
        section = sections.get(getattr(element, "section_id", -1))
        axes = bending_components(project, member, elements, section)
        if axes is None or _horizontal(project, member) is None:
            row.notes.append("Not a horizontal beam bending in the vertical plane.")
            continue
        overrides = settings.member(beam.element_id)
        name = overrides.shape or (getattr(section, "name", "") or "")
        try:
            shape = shape_in_units(name, units, settings.built_up_by_name())
        except (KeyError, ValueError) as exc:
            row.notes.append(f"No AISC shape: {exc.args[0] if exc.args else exc}")
            continue
        if not isinstance(shape, IShape):
            row.notes.append(f"{shape.name} is not an I-shape.")
            continue
        row.shape = shape.name
        fy, fu, _grade = member_steel(
            settings,
            shape_family(shape),
            overrides,
            units,
            steel_with_fy(element_materials(project, element)),
        )
        e = float(getattr(section, "E", 0.0) or 0.0) or 29000.0 * ksi
        steel = Steel(Fy=fy, E=e, G=e / 2.6, Fu=fu)
        slab = deck_slab(deck, beam.orientation, units)
        studs = default_studs(beam, slab, units)
        auto_left, auto_right = neighbour_spacings(project, member, members)
        left = beam.spacing_left if beam.spacing_left is not None else auto_left
        right = beam.spacing_right if beam.spacing_right is not None else auto_right
        b, width_steps = effective_width(
            member.length, (left, right), (beam.edge_left, beam.edge_right)
        )
        if b <= 0.0:
            row.notes.append("No slab width: no neighbouring beam and no slab edge given.")
            continue
        tributary = sum(
            (s / 2.0 if s is not None else (edge or 0.0))
            for s, edge in ((left, beam.edge_left), (right, beam.edge_right))
        )
        mu, vu, row.load_set = _strength_demands(
            project, strength_fields, load_sets, member, axes, row.notes
        )
        m_dead = _case_sagging(fields, construction, member, axes)
        m_live = construction_live * tributary * member.length**2 / 8.0
        if settings.method == "LRFD":
            mu_c = max(1.4 * m_dead, 1.2 * m_dead + 1.6 * m_live)
        else:
            mu_c = m_dead + m_live
        if beam.construction_unbraced is not None:
            unbraced = beam.construction_unbraced
        else:
            unbraced = 0.0 if slab.orientation == "perpendicular" else member.length
        inp = CompositeBeamInput(
            name=row.label,
            shape=shape,
            steel=steel,
            slab=slab,
            studs=studs,
            span=member.length,
            b=b,
            mu=mu,
            vu=vu,
            mu_construction=mu_c if construction else 0.0,
            construction_unbraced=unbraced,
            shored=beam.shored,
            method=settings.method,
            studs_per_half=beam.studs,
            live_deflection=_deflection(project, results, live, member, elements) if live else None,
            live_limit=composite.live_limit,
            construction_deflection=(
                _deflection(project, results, construction, member, elements)
                if construction
                else None
            ),
            deflection_method=composite.deflection_method,
            inch=inch,
            ksi=ksi,
            width_steps=width_steps,
            over_web=studs.per_rib == 1,
        )
        row.result = check_composite_beam(inp)
        row.notes.extend(row.result.notes)
    if not construction:
        report.notes.append(
            "No construction (dead load) case: the strength before the concrete hardens "
            "is not checked."
        )
    if not live:
        report.notes.append("No live load case: the live load deflection is not checked.")
    return report


def composite_element_ids(project: Any, settings: DesignSettings | None) -> set[int]:
    """Every element of the members designed as composite beams."""
    if settings is None or settings.composite is None or not settings.composite.beams:
        return set()
    wanted = {b.element_id for b in settings.composite.beams}
    return {eid for m in design_members(project) if m.id in wanted for eid in m.element_ids}


__all__ = [
    "COMPOSITE_NOTE",
    "CompositeReport",
    "CompositeRow",
    "code_units",
    "composite_beam_check",
    "composite_element_ids",
    "deck_slab",
    "default_studs",
    "neighbour_spacings",
    "unit_weight_pcf",
]
