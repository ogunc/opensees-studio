"""Design → EBF Links: AISC 341-22 F3 of the links of eccentrically braced frames.

Each link of ``DesignSettings.ebf`` is one frame element of the model with an
I-shaped section (an AISC shape, a built-up shape of the design settings, or a
section that carries its plate dimensions). The check reads:

* **The link forces** of the strength load sets (the steel check's own, or the
  default ones): the shear of the strong axis and the axial force, the largest
  of each along the link in every load set, against ``φv Vn`` with the axial
  force of that same load set (F3.5b.2) and the length limit of F3.5b.3.
* **The storey drift** of the design earthquake cases (``EbfSettings.drift_cases``,
  or every static case named as an earthquake): the horizontal movement, along
  the link, of each link end relative to the far end of every brace framing
  into it, over their difference in height. The link rotation is
  ``γp = (L/e)(Cd/Ie - 1) θe`` (Commentary Figure C-F3.4), with ``L`` the beam
  from column to column, found by following the elements in line with the
  link. A response spectrum case gives no relative displacements and is left
  out.
* **The link shear of the earthquake cases**, for the amplification
  ``α = 1.25 Ry Vn / VE`` the capacity design of the braces and the beams
  outside the link takes (F3.3; 0.88 of it for the beam outside the link).

It also gives the stiffeners the link needs (F3.5b.4) and checks its
width-to-thickness ratios (F3.5b.1, D1.1). No Qt.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from opensees_studio.core.aisc import SOURCE_UNITS
from opensees_studio.core.combinations import guess_load_role
from opensees_studio.core.design.aisc341 import alpha_s
from opensees_studio.core.design.aisc360 import IShape
from opensees_studio.core.design.built_up import built_up_ishape
from opensees_studio.core.design.built_up_model import BuiltUpShape
from opensees_studio.core.design.ebf import (
    BEAM_OUTSIDE_FACTOR,
    LinkRotation,
    LinkStrength,
    SlendernessCheck,
    Stiffeners,
    adjusted_shear,
    available_shear,
    length_limit,
    link_rotation,
    link_slenderness,
    link_strength,
    rotation_limit,
    stiffeners,
)
from opensees_studio.core.design.ebf_model import EbfLink, EbfSettings
from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.core.geometry.elements import FRAME_ELEMENT_CLASSES
from opensees_studio.core.labels import element_label
from opensees_studio.core.material_kinds import element_materials, steel_with_fy
from opensees_studio.core.plane import translation_from_dofs
from opensees_studio.core.sections import WideFlangeShape
from opensees_studio.core.units import length_scale, stress_scale
from opensees_studio.services.member_steel import member_steel
from opensees_studio.services.results import ResponseSpectrumResults, StaticResults
from opensees_studio.services.steel_demands import Field
from opensees_studio.services.steel_design import (
    UnsupportedLoadSetError,
    _axes,
    _member_role,
    default_load_sets,
    expand,
    load_set_label,
    shape_family,
    shape_in_units,
    spectrum_field,
    static_field,
)

#: Index of the vertical axis in a joint's global translation.
_UP = 2
#: Two directions closer than this (|cos|) are in line.
_IN_LINE = 0.999


@dataclass
class LinkRow:
    """One link of the report (forces in project units)."""

    element_id: int
    label: str
    shape: str = ""
    e: float = 0.0
    fy: float = 0.0
    strength: LinkStrength | None = None
    pr: float = 0.0
    vr: float = 0.0
    load_set: str = ""
    available: float = 0.0
    """φv Vn (LRFD) or Vn / Ωv (ASD) with the axial force of the governing load set."""
    e_limit: float | None = None
    rotation: LinkRotation | None = None
    rotation_limit: float = 0.0
    drift_case: str = ""
    stiffeners: Stiffeners | None = None
    slenderness: list[SlendernessCheck] = field(default_factory=list)
    v_e: float = 0.0
    """Largest link shear of the earthquake cases."""
    adjusted: float = 0.0
    """Adjusted link shear strength 1.25 Ry Vn (F3.3)."""
    component: str = ""
    """The station field of the link shear (``V2`` or ``V3``)."""
    notes: list[str] = field(default_factory=list)

    @property
    def ratio(self) -> float:
        return self.vr / self.available if self.available > 0.0 else 0.0

    @property
    def length_ratio(self) -> float:
        """``e / (Mp/Vp)``."""
        return self.e / self.strength.ratio_e if self.strength else 0.0

    @property
    def alpha(self) -> float | None:
        """Amplification of the earthquake forces to the adjusted link shear."""
        return self.adjusted / self.v_e if self.v_e > 0.0 else None

    @property
    def rotation_ok(self) -> bool | None:
        if self.rotation is None:
            return None
        return self.rotation.gamma_p <= self.rotation_limit * (1.0 + 1e-9)

    @property
    def status(self) -> str:
        if self.available <= 0.0:
            return "not checked"
        failed = (
            self.ratio > 1.0
            or self.rotation_ok is False
            or (self.e_limit is not None and self.e > self.e_limit * (1.0 + 1e-9))
            or any(not s.ok for s in self.slenderness)
        )
        return "NG" if failed else "OK"


@dataclass
class EbfReport:
    rows: list[LinkRow] = field(default_factory=list)
    method: str = "LRFD"
    load_sets: list[str] = field(default_factory=list)
    drift_cases: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def failing(self) -> list[LinkRow]:
        return [r for r in self.rows if r.status == "NG"]

    def summary(self) -> str:
        checked = [r for r in self.rows if r.available > 0.0]
        if not checked:
            return "No EBF link was checked."
        worst = max(checked, key=lambda r: r.ratio)
        text = (
            f"{len(checked)} link(s) checked, {len(self.failing)} not satisfied; "
            f"largest shear ratio {worst.ratio:.3f} ({worst.label})"
        )
        rotations = [r.rotation.gamma_p for r in checked if r.rotation is not None]
        if rotations:
            text += f", largest link rotation {max(rotations):.3f} rad"
        return text + "."


class _Fields:
    """Station fields of each case, read once."""

    def __init__(self, project: Any, results: Mapping[int, Any]) -> None:
        self._project = project
        self._results = results
        self._cache: dict[int, Field | None] = {}

    def get(self, case_id: int) -> Field | None:
        if case_id not in self._cache:
            found = self._results.get(case_id)
            if isinstance(found, StaticResults):
                self._cache[case_id] = static_field(self._project, found)
            elif isinstance(found, ResponseSpectrumResults):
                self._cache[case_id] = spectrum_field(self._project, found)
            else:
                self._cache[case_id] = None
        return self._cache[case_id]


def link_shape(project: Any, settings: DesignSettings, element: Any) -> IShape | None:
    """The I-shape of a link: AISC, a built-up shape, or the section's plate dimensions."""
    sections = {s.id: s for s in project.sections}
    section = sections.get(getattr(element, "section_id", -1))
    name = settings.member(element.id).shape or (getattr(section, "name", "") or "")
    try:
        shape = shape_in_units(
            name, project.meta.units, settings.built_up_by_name(), settings.double_angles_by_name()
        )
    except (KeyError, ValueError):
        shape = None
    if shape is None:
        plates = getattr(section, "shape", None)
        if isinstance(plates, WideFlangeShape):
            try:
                shape = built_up_ishape(
                    BuiltUpShape(
                        name=name or "I", d=plates.d, bf=plates.bf, tf=plates.tf, tw=plates.tw
                    )
                )
            except ValueError:
                return None
    return shape if isinstance(shape, IShape) else None


def _drift_case_ids(project: Any, ebf: EbfSettings, notes: list[str]) -> list[int]:
    cases = list(project.analyses)
    if ebf.drift_cases:
        by_name = {(c.name or "").strip().upper(): c.id for c in cases}
        out = []
        for name in ebf.drift_cases:
            cid = by_name.get(name.strip().upper())
            if cid is None:
                notes.append(f"Drift case {name} is not in the project.")
            else:
                out.append(cid)
        return out
    return [c.id for c in cases if guess_load_role(c.name or "") == "E"]


class LinkFrame:
    """Joints, frame elements and roles of the model."""

    def __init__(self, project: Any, settings: DesignSettings) -> None:
        self.project = project
        self.coords = {n.id: np.asarray(n.coords, dtype=float) for n in project.nodes}
        frames = [e for e in project.elements if isinstance(e, FRAME_ELEMENT_CLASSES)]
        self.roles = {e.id: _member_role(project, e, settings) for e in frames}
        self.at_node: dict[int, list[Any]] = {}
        for element in frames:
            for node_id in element.nodes:
                self.at_node.setdefault(int(node_id), []).append(element)

    def axis(self, element: Any) -> np.ndarray:
        a, b = (self.coords[int(n)] for n in element.nodes)
        v = b - a
        return v / float(np.linalg.norm(v))

    def walk(self, link: Any, start: int) -> tuple[int, list[int]]:
        """From a link end along its beam to a column: the last joint and the beams passed."""
        axis = self.axis(link)
        node, seen, passed = start, {link.id}, []
        while True:
            items = self.at_node.get(node, [])
            if any(self.roles[e.id] == "column" for e in items):
                break
            ahead = [
                e
                for e in items
                if e.id not in seen and abs(float(np.dot(self.axis(e), axis))) > _IN_LINE
            ]
            if not ahead:
                break
            seen.add(ahead[0].id)
            passed.append(ahead[0].id)
            nodes = [int(n) for n in ahead[0].nodes]
            node = nodes[1] if nodes[0] == node else nodes[0]
        return node, passed

    def is_column_joint(self, node: int) -> bool:
        return any(self.roles[e.id] == "column" for e in self.at_node.get(node, []))

    def bay(self, link: Any) -> float:
        """Column to column along the beam the link is part of."""
        ends = [self.coords[self.walk(link, int(n))[0]] for n in link.nodes[:2]]
        return float(np.linalg.norm(ends[1] - ends[0]))

    def braces(self, link: Any) -> list[tuple[int, int]]:
        """``(link end, far end)`` of every brace framing into a link end."""
        out = []
        for node in (int(link.nodes[0]), int(link.nodes[1])):
            for element in self.at_node.get(node, []):
                if element.id == link.id or self.roles[element.id] != "brace":
                    continue
                nodes = [int(n) for n in element.nodes]
                out.append((node, nodes[1] if nodes[0] == node else nodes[0]))
        return out


def _translation(project: Any, results: StaticResults, node_id: int) -> np.ndarray | None:
    found = results.node_disp.get(node_id)
    if found is None:
        return None
    row = np.atleast_2d(np.asarray(found, dtype=float))[-1]
    return translation_from_dofs(row, project.ndm, project.ndf)


def _drift_ratio(frame: LinkFrame, link: Any, results: StaticResults) -> float | None:
    """The largest storey drift ratio, along the link, over the braces at its ends."""
    axis = frame.axis(link).copy()
    axis[_UP] = 0.0
    if float(np.linalg.norm(axis)) <= 0.0:
        return None
    axis /= float(np.linalg.norm(axis))
    worst: float | None = None
    for near, far in frame.braces(link):
        height = float(frame.coords[near][_UP] - frame.coords[far][_UP])
        un = _translation(frame.project, results, near)
        uf = _translation(frame.project, results, far)
        if abs(height) <= 0.0 or un is None or uf is None:
            continue
        ratio = abs(float(np.dot(un - uf, axis)) / height)
        worst = ratio if worst is None else max(worst, ratio)
    return worst


def peak_shear(fields: Any, alt: Mapping[int, float], component: str, eid: int) -> float | None:
    total: np.ndarray | None = None
    for cid, factor in alt.items():
        found = fields.get(cid)
        values = None if found is None or not component else found.get(component, {}).get(eid)
        if values is None:
            return None
        total = factor * values if total is None else total + factor * values
    return None if total is None else float(np.max(np.abs(total), initial=0.0))


def _check_link(
    project: Any,
    results: Mapping[int, Any],
    settings: DesignSettings,
    link: EbfLink,
    element: Any,
    *,
    frame: LinkFrame,
    fields: _Fields,
    alternatives: list[tuple[str, dict[int, float]]],
    drift_ids: list[int],
) -> LinkRow:
    row = LinkRow(link.element_id, element_label(element))
    shape = link_shape(project, settings, element)
    if shape is None:
        row.notes.append("No I-shaped section to check: links are rolled or built-up I-shapes.")
        return row
    units = project.meta.units
    row.shape = shape.name
    a, b = (frame.coords[int(n)] for n in element.nodes)
    row.e = link.length or float(np.linalg.norm(b - a))
    materials = element_materials(project, element)
    row.fy = (
        link.fy
        or member_steel(
            settings,
            shape_family(shape),
            settings.member(element.id),
            units,
            steel_with_fy(materials),
        )[0]
    )
    section = next(
        (s for s in project.sections if s.id == getattr(element, "section_id", -1)), None
    )
    elastic = float(getattr(section, "E", 0.0) or 0.0) or 29000.0 * stress_scale(
        SOURCE_UNITS, units
    )
    _m, shear, _mm, _vm, about_major = _axes(project, section, shape)
    if not about_major or not shear:
        row.notes.append("The link is bent about its minor axis in this model: not checked.")
        return row
    row.component = shear

    def strength(pr: float) -> LinkStrength:
        return link_strength(
            d=shape.d,
            tf=shape.tf,
            tw=shape.tw,
            area=shape.A,
            z=shape.Zx,
            fy=row.fy,
            e=row.e,
            pr=pr,
            method=settings.method,
        )

    worst = -1.0
    for label, alt in alternatives:
        vr = peak_shear(fields, alt, shear, element.id)
        pr = peak_shear(fields, alt, "N", element.id)
        if vr is None:
            continue
        found = strength(pr or 0.0)
        ratio = vr / available_shear(found.vn, settings.method)
        if ratio > worst:
            worst = ratio
            row.vr, row.pr, row.load_set, row.strength = vr, pr or 0.0, label, found
    if row.strength is None:
        row.strength = strength(0.0)
        row.notes.append("No strength load set with results: the link shear is not checked.")
    found = row.strength
    row.available = available_shear(found.vn, settings.method) if row.load_set else 0.0
    row.e_limit = length_limit(found, pr=row.pr, vr=row.vr)
    row.rotation_limit = rotation_limit(row.e, found.ratio_e)
    row.adjusted = adjusted_shear(found.vn, settings.ry)
    names = {c.id: c.name or str(c.id) for c in project.analyses}
    bay = link.bay or frame.bay(element)
    for cid in drift_ids:
        found_case = results.get(cid)
        ve = peak_shear(fields, {cid: 1.0}, shear, element.id)
        if ve is not None:
            row.v_e = max(row.v_e, ve)
        if not isinstance(found_case, StaticResults):
            continue
        theta = _drift_ratio(frame, element, found_case)
        if theta is None:
            continue
        rotation = link_rotation(theta, bay=bay, e=row.e, cd=settings.ebf.cd, ie=settings.ebf.ie)  # type: ignore[union-attr]
        if row.rotation is None or rotation.gamma_p > row.rotation.gamma_p:
            row.rotation, row.drift_case = rotation, names.get(cid, str(cid))
    if row.rotation is None:
        row.notes.append(
            "No static design earthquake case with results and braces at the link ends: "
            "the link rotation is not checked."
        )
    inch = length_scale(SOURCE_UNITS, units)
    row.stiffeners = stiffeners(
        d=shape.d,
        bf=shape.bf,
        tw=shape.tw,
        e=row.e,
        ratio_e=found.ratio_e,
        gamma_p=row.rotation.gamma_p if row.rotation else row.rotation_limit,
        inch=inch,
    )
    ca_value = abs(row.pr) / (alpha_s(settings.method) * settings.ry * row.fy * shape.A)
    row.slenderness = link_slenderness(
        flange_ratio=shape.flange_ratio,
        web_ratio=shape.web_ratio,
        e=row.e,
        ratio_e=found.ratio_e,
        elastic=elastic,
        ry=settings.ry,
        fy=row.fy,
        ca_value=ca_value,
    )
    if row.e_limit is not None and row.e > row.e_limit * (1.0 + 1e-9):
        row.notes.append("The link is longer than F3.5b.3 allows with its axial force.")
    if row.rotation_ok is False:
        row.notes.append("The link rotation exceeds the limit of F3.4a.")
    for item in row.slenderness:
        if not item.ok:
            row.notes.append(f"{item.element} too slender for a link (D1.1 case {item.case}).")
    return row


def ebf_check(
    project: Any, results: Mapping[int, Any], settings: DesignSettings | None = None
) -> EbfReport:
    """AISC 341-22 F3 of every link of ``settings.ebf`` over ``results`` (by case id)."""
    settings = settings or getattr(project, "design", None) or DesignSettings()
    report = EbfReport(method=settings.method)
    ebf = settings.ebf
    if ebf is None or not ebf.links:
        return report
    fields = _Fields(project, results)
    alternatives: list[tuple[str, dict[int, float]]] = []
    for load_set in settings.load_sets or default_load_sets(project):
        label = load_set_label(project, load_set)
        try:
            options = expand(project, load_set.source, load_set.ref_id)
        except UnsupportedLoadSetError as exc:
            report.notes.append(f"{label} not used: {exc}.")
            continue
        if any(cid not in results for alt in options for cid in alt):
            report.notes.append(f"{label} not used: run its cases first.")
            continue
        report.load_sets.append(label)
        alternatives += [(label, alt) for alt in options]
    drift_ids = _drift_case_ids(project, ebf, report.notes)
    names = {c.id: c.name or str(c.id) for c in project.analyses}
    report.drift_cases = [names[cid] for cid in drift_ids if cid in results]
    if not report.drift_cases:
        report.notes.append(
            "No design earthquake case with results: run the earthquake cases (ρ = 1) to "
            "check the link rotation."
        )
    report.notes.append(
        "The adjusted link shear 1.25 Ry Vn (F3.3) sets the forces of the braces, the beams "
        f"outside the links ({BEAM_OUTSIDE_FACTOR:g} of it) and the columns: α is the factor "
        "on the earthquake forces that reaches it."
    )
    frame = LinkFrame(project, settings)
    elements = {e.id: e for e in project.elements}
    for link in ebf.links:
        element = elements.get(link.element_id)
        if element is None or len(element.nodes) != 2 or element.id not in frame.roles:
            row = LinkRow(link.element_id, f"{link.element_id}")
            row.notes.append("The element is not a frame member of the model any more.")
            report.rows.append(row)
            continue
        report.rows.append(
            _check_link(
                project,
                results,
                settings,
                link,
                element,
                frame=frame,
                fields=fields,
                alternatives=alternatives,
                drift_ids=drift_ids,
            )
        )
    return report


__all__ = ["EbfReport", "LinkFrame", "LinkRow", "ebf_check", "link_shape", "peak_shear"]
