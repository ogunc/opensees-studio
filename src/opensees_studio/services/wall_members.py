"""The members of a wall for its design, and the forces on them.

A wall of the design settings is a stack of frame members (a wide column) or the
shells of a pier label; a coupling beam is one or more frame members or the
shells of a spandrel label. Both become the same thing here: pieces with a
section and the in-plane actions of a load set at the stations of the piece (the
ends of a frame member, every cut of a segment of shells).

No Qt, no OpenSees.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from functools import partial
from typing import Any, NamedTuple

import numpy as np

from opensees_studio.core.design import aci318_walls as walls
from opensees_studio.core.design.aci318 import RcSection, design_moment_capacity, interaction_curve
from opensees_studio.core.design.wall_model import CouplingBeam, WallPier, WallSection
from opensees_studio.core.design.wall_shape import (
    BiaxialStrength,
    WallShape,
    biaxial_strength,
    wall_shape,
)
from opensees_studio.core.geometry.elements import FRAME_ELEMENT_CLASSES
from opensees_studio.core.labels import element_label
from opensees_studio.core.units import UnitSystem
from opensees_studio.core.wall_segments import WallCut, WallSegment, segment_name, wall_segments
from opensees_studio.services.steel_demands import Alternative
from opensees_studio.services.wall_forces import WallField, wall_forces

_VERTICAL = 2
"""Z is the elevation axis of every model."""


class Actions(NamedTuple):
    """The factored forces at one station of a wall: ``pu`` compression positive."""

    pu: float
    mu: float
    vu: float
    out_of_plane: float
    """The moment about the wall's length (M2 of a pier)."""
    v_across: float = 0.0
    """The shear across the wall (V3 of a pier)."""
    vu_earthquake: float = 0.0
    """The part of ``vu`` that the earthquake cases of the load set make."""
    v_across_earthquake: float = 0.0

    @property
    def side(self) -> float:
        """The end of the wall in compression: +1 towards its local axis 2, -1 the other."""
        return -math.copysign(1.0, self.mu) if self.mu else 1.0


Read = Callable[[Alternative], list[Actions]]


@dataclass
class WallMember:
    """One frame member, or one storey of a pier of shells."""

    key: int
    """Element id of a frame member, key of a segment (:class:`WallSegment`)."""
    label: str
    element_ids: tuple[int, ...]
    bottom_node: int
    top_node: int
    bottom: float
    top: float
    spec: WallSection
    section: RcSection
    curve: list[Any]
    read: Read
    """The actions of a load set, the bottom station first."""
    shape: WallShape | None = None
    """The plan of a pier with flanges."""
    surface: BiaxialStrength | None = None

    def read_with_earthquake(
        self, alternative: Alternative, earthquake: Alternative
    ) -> list[Actions]:
        """The actions of a load set with the shear of its earthquake cases apart."""
        total = self.read(alternative)
        if not earthquake:
            return total
        return [
            at._replace(vu_earthquake=part.vu, v_across_earthquake=part.v_across)
            for at, part in zip(total, self.read(earthquake), strict=True)
        ]

    @property
    def acv(self) -> float:
        """The area that carries the shear along the wall: its webs."""
        if self.shape is not None:
            return self.shape.web_area
        return self.spec.length * self.spec.thickness

    @property
    def flanges(self) -> tuple[tuple[float, float], ...]:
        """Width and thickness of each effective overhang."""
        parts = self.shape.parts if self.shape is not None else ()
        return tuple((part.leg.length, part.leg.thickness) for part in parts)

    @property
    def thickest(self) -> float:
        """The thickest of its walls over the web's thickness."""
        if self.shape is None:
            return 1.0
        return max(leg.thickness for leg in (*self.shape.flanges, *self.shape.webs)) / (
            self.spec.thickness
        )

    def flexure(self, at: Actions) -> tuple[float, float]:
        """``(ratio, φMn)`` at ``at.pu``: about both axes at once in a wall with flanges."""
        if self.surface is not None:
            ratio = self.surface.ratio(at.pu, -at.mu, at.out_of_plane)
            return ratio, abs(at.mu) / ratio if 0.0 < ratio < math.inf else 0.0
        phi_mn, _phi = design_moment_capacity(self.curve, at.pu, self.section, at.side)
        ratio = abs(at.mu) / phi_mn if phi_mn > 0.0 else math.inf
        if at.pu > self.section.pn_max:
            ratio = max(ratio, at.pu / self.section.pn_max)
        return ratio, phi_mn

    def extreme_stress(self, at: Actions) -> float:
        """The gross elastic compression at the compressed end (18.10.6.3)."""
        if self.shape is None:
            return walls.extreme_fibre_stress(at.pu, at.mu, self.spec)
        y, area = self.section.concrete[:, 0], self.section.concrete[:, 2]
        inertia = float((area * y**2).sum())
        end = float((y * at.side).max()) + self.spec.length / walls.STRIPS / 2.0
        return at.pu / float(area.sum()) + abs(at.mu) * end / inertia

    def compressed_width(self, side: float, c: float) -> float:
        """The width of the compressed end: the flange there while it holds all of ``c``."""
        if self.shape is not None:
            width, thickness = self.shape.end_flange(side)
            if c <= thickness:
                return width
        return self.spec.thickness


@dataclass
class BeamSpan:
    """One coupling beam between two piers."""

    name: str
    element_ids: tuple[int, ...]
    ln: float
    height: float
    width: float
    read: Read


@dataclass
class ShellForces:
    """The pier and spandrel forces of every case, computed the first time each is read."""

    project: Any
    results: Mapping[int, Any]
    segments: list[WallSegment] = field(init=False)
    _fields: dict[int, WallField] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.segments = wall_segments(self.project)

    def of(self, kind: str, label: str) -> list[WallSegment]:
        return [s for s in self.segments if s.kind == kind and s.label == label]

    def _field(self, case_id: int) -> WallField:
        if case_id not in self._fields:
            self._fields[case_id] = wall_forces(
                self.project, self.results.get(case_id), self.segments
            )
        return self._fields[case_id]

    def missing(self, segment: WallSegment, cases: set[int]) -> bool:
        """Whether some case holds no forces of ``segment`` (labelled after the run)."""
        return any(segment.key not in self._field(case) for case in cases)

    def actions(self, segment: WallSegment, alternative: Alternative) -> list[Actions]:
        total = np.zeros((len(segment.cuts), 6))
        for case_id, factor in alternative.items():
            found = self._field(case_id).get(segment.key)
            if found is not None:
                total += factor * np.asarray(found, dtype=float).reshape(-1, 6)
        return [
            Actions(float(r[0]), float(r[5]), float(r[1]), float(r[4]), float(r[2])) for r in total
        ]


def _frame_reader(
    demands: Any, element_id: int, in_plane: str, stations: tuple[int, ...] | None
) -> Read:
    moment, shear, other = ("M3", "V2", "M2") if in_plane == "M3" else ("M2", "V3", "M3")

    def read(alternative: Alternative) -> list[Actions]:
        v = demands.values(alternative, element_id)
        at = range(len(v["N"])) if stations is None else stations
        return [
            # The diagrams' N is tension positive; ``pu`` is compression positive.
            Actions(-float(v["N"][k]), float(v[moment][k]), float(v[shear][k]), float(v[other][k]))
            for k in at
        ]

    return read


def _node_near_centre(project: Any, cut: WallCut) -> int:
    """The joint of a cut nearest its centroid."""
    nodes = {e.id: e.nodes for e in project.elements if e.id in {eid for eid, _ in cut.members}}
    joints = sorted({nodes[eid][i] for eid, at in cut.members for i in at})
    coords = {n.id: np.asarray(n.coords, dtype=float) for n in project.nodes}
    centre = np.asarray(cut.centre)
    nearest: int = min(
        joints, key=lambda n: (round(float(np.linalg.norm(coords[n] - centre)), 9), n)
    )
    return nearest


def _segment_section(spec: WallSection, segment: WallSegment) -> WallSection:
    """``spec`` with the length and thickness of the shells (the least along the storey)."""
    thickness = min(cut.thickness for cut in segment.cuts)
    data = spec.model_dump()
    data["length"] = min(cut.length for cut in segment.cuts)
    if thickness > 0.0:
        data["thickness"] = thickness
    return WallSection.model_validate(data)


def _segment_shape(segment: WallSegment, reach: float) -> WallShape:
    """The plan of a pier with flanges at its smallest cut."""
    cut = min(segment.cuts, key=lambda c: sum(math.dist(t[:2], t[2:4]) * t[4] for t in c.traces))
    if any(t[4] <= 0.0 for t in cut.traces):
        raise ValueError("the section of its shells has no thickness.")
    return wall_shape(cut.traces, reach)


def _about_centroid(section: RcSection) -> tuple[RcSection, float, float]:
    """``section`` with its fibres from the centroid of its concrete, and where that was."""
    area = section.concrete[:, 2]
    y, z = (float(v) for v in area @ section.concrete[:, :2] / area.sum())
    shift = np.array([y, z, 0.0])
    moved = replace(section, concrete=section.concrete - shift, bars=section.bars - shift)
    return moved, y, z


def _shifted(read: Read, y: float, z: float, alternative: Alternative) -> list[Actions]:
    """The actions with the moments about the point ``(y, z)`` of the cut."""
    return [
        a._replace(mu=a.mu + a.pu * y, out_of_plane=a.out_of_plane - a.pu * z)
        for a in read(alternative)
    ]


def wall_members(
    project: Any,
    pier: WallPier,
    demands: Any,
    shells: ShellForces,
    *,
    fy: float,
    es: float,
    units: UnitSystem,
    mpa: float,
    limit_phi: bool = False,
) -> tuple[list[WallMember], list[str]]:
    """The pieces of ``pier`` from its base up, and what could not be read.

    ``limit_phi``: φ also held to ACI 318-25 21.2.2.3."""
    notes: list[str] = []

    def section_of(spec: WallSection) -> tuple[RcSection, list[Any]]:
        section = walls.wall_section(
            spec, fc=pier.fc, fy=fy, es=es, units=units, mpa=mpa, limit_phi=limit_phi
        )
        return section, interaction_curve(section, "y")

    out: list[WallMember] = []
    if pier.pier_label:
        cases = {cid for _label, alt in demands.alternatives for cid in alt}
        segments = shells.of("pier", pier.pier_label)
        crown = max((s.end.centre[_VERTICAL] for s in segments), default=0.0)
        for segment in segments:
            name = segment_name(segment)
            if shells.missing(segment, cases):
                notes.append(f"{name}: no forces in some case, run it again.")
                continue
            shape = None
            read: Read = partial(shells.actions, segment)
            try:
                if segment.flat:
                    spec = _segment_section(pier.section, segment)
                else:
                    reach = 0.25 * (crown - segment.start.centre[_VERTICAL])
                    shape = _segment_shape(segment, reach)
                    size = {"length": shape.web.length, "thickness": shape.web.thickness}
                    spec = WallSection.model_validate(pier.section.model_dump() | size)
            except ValueError as exc:
                notes.append(f"{name}: {str(exc).splitlines()[-1].strip()}")
                continue
            if shape is None:
                section, curve = section_of(spec)
                surface = None
            else:
                section, y, z = _about_centroid(
                    walls.flanged_section(
                        spec,
                        shape,
                        fc=pier.fc,
                        fy=fy,
                        es=es,
                        units=units,
                        mpa=mpa,
                        limit_phi=limit_phi,
                    )
                )
                curve = interaction_curve(section, "y")
                surface = biaxial_strength(section)
                read = partial(_shifted, read, y, z)
            low, high = segment.start.centre[_VERTICAL], segment.end.centre[_VERTICAL]
            out.append(
                WallMember(
                    key=segment.key,
                    label=segment.storey or segment.label,
                    element_ids=segment.element_ids,
                    bottom_node=_node_near_centre(project, segment.start),
                    top_node=_node_near_centre(project, segment.end),
                    bottom=low,
                    top=high,
                    spec=spec,
                    section=section,
                    curve=curve,
                    read=read,
                    shape=shape,
                    surface=surface,
                )
            )
        out.sort(key=lambda m: m.bottom)
        return out, notes

    elements = {e.id: e for e in project.elements}
    coords = {n.id: n.coords for n in project.nodes}
    for eid in pier.element_ids:
        element = elements.get(eid)
        if element is None or not isinstance(element, FRAME_ELEMENT_CLASSES):
            continue
        i, j = element.nodes[:2]
        zi, zj = coords[i][_VERTICAL], coords[j][_VERTICAL]
        spec = pier.section_of(eid)
        section, curve = section_of(spec)
        upwards = zi <= zj
        out.append(
            WallMember(
                key=eid,
                label=element_label(element),
                element_ids=(eid,),
                bottom_node=i if upwards else j,
                top_node=j if upwards else i,
                bottom=min(zi, zj),
                top=max(zi, zj),
                spec=spec,
                section=section,
                curve=curve,
                read=_frame_reader(demands, eid, pier.in_plane, (0, -1) if upwards else (-1, 0)),
            )
        )
    out.sort(key=lambda m: m.bottom)
    missing = len(pier.element_ids) - len(out)
    if missing:
        notes.append(f"{missing} member(s) of the wall are not frame members of the model.")
    return out, notes


def beam_spans(
    project: Any, beam: CouplingBeam, demands: Any, shells: ShellForces
) -> tuple[list[BeamSpan], list[str]]:
    """The beams ``beam`` stands for: one of frame members, or one per spandrel of its label."""
    notes: list[str] = []
    if beam.spandrel_label:
        cases = {cid for _label, alt in demands.alternatives for cid in alt}
        spans = []
        for segment in shells.of("spandrel", beam.spandrel_label):
            if shells.missing(segment, cases):
                notes.append(f"{segment_name(segment)}: no forces in some case, run it again.")
                continue
            spans.append(
                BeamSpan(
                    name=f"{beam.name}, {segment.storey}" if segment.storey else beam.name,
                    element_ids=segment.element_ids,
                    ln=segment.span,
                    height=min(cut.length for cut in segment.cuts),
                    width=min(cut.thickness for cut in segment.cuts) or beam.width,
                    read=partial(shells.actions, segment),
                )
            )
        return spans, notes
    elements = {e.id: e for e in project.elements}
    members = [
        elements[e]
        for e in beam.element_ids
        if e in elements and isinstance(elements[e], FRAME_ELEMENT_CLASSES)
    ]
    if not members:
        return [], notes
    coords = {n.id: np.asarray(n.coords, dtype=float) for n in project.nodes}
    length = sum(float(np.linalg.norm(coords[e.nodes[1]] - coords[e.nodes[0]])) for e in members)
    readers = [_frame_reader(demands, e.id, beam.in_plane, None) for e in members]

    def read(alternative: Alternative) -> list[Actions]:
        return [actions for reader in readers for actions in reader(alternative)]

    return [
        BeamSpan(
            name=beam.name,
            element_ids=tuple(e.id for e in members),
            ln=beam.clear_length or length,
            height=beam.height,
            width=beam.width,
            read=read,
        )
    ], notes


__all__ = ["Actions", "BeamSpan", "ShellForces", "WallMember", "beam_spans", "wall_members"]
