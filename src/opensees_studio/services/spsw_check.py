"""Design → SPSW Panels: the web plates of special plate shear walls, AISC 341-22 F5.

Each panel of ``DesignSettings.spsw`` is a web plate modelled as tension strips
(AISC Design Guide 20, 3.3.1). The strips' ends lie on the boundary elements,
so their extent gives the panel: the vertical frame members on its left and
right lines are the VBE, the horizontal ones on its bottom and top lines the
HBE. For each panel the check gives:

* **Shear** (F5.5b, F5.7a.3): ``Vn = 0.42 Fy tw Lcf sin 2α``, times
  ``1 - 0.7 D/Sdiag`` for a perforated web, against the shear of the storey
  the panel is in (F5.3a: the web takes 100 % of the frame's shear) over the
  strength load sets. The storey shear is the one the run reports for the
  project's storeys (static cases); without it, the horizontal components of
  the strip forces (what the web takes in the model).
* **Angle** α: given, 45° with perforations (F5.7a), or AISC 341-05 Eq. 17-2
  (Design Guide 20 Eq. 3-17) from the HBE above and the VBE.
* **Stiffness of the boundary elements** (F5.4a): ``Ic ≥ 0.0031 tw h⁴/L`` for
  each VBE and ``Ib ≥ 0.0031 L⁴/h`` times the difference of the webs below and
  above for the HBE on top of the panel.
* **The tension field on the boundary elements** (F5.3b, F5.7a.4, DG20 3.5.2):
  the HBE above takes the net vertical load ``w`` of the webs below and above
  and the axial forces ``P(VBE)`` and ``P(web)``; ``2 w Lh²/8`` against φMp of
  the HBE is F5.5c (a); each VBE takes ``Ry Fy tw sin²α`` inwards (``M(web)``,
  ``V(web)`` of the storey) and the vertical component, summed down the wall.

The capacity design of the HBE and VBE members as a whole (F5.3b with the
hinges ``1.1 Ry Mp`` of the HBE) is not run here. No Qt, no OpenSees.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, cast

import numpy as np

from opensees_studio.core.aisc import SOURCE_UNITS
from opensees_studio.core.combinations import guess_load_role
from opensees_studio.core.design import spsw
from opensees_studio.core.design.aisc360 import IShape
from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.core.design.spsw_model import SpswPanel
from opensees_studio.core.geometry.elements import FRAME_ELEMENT_CLASSES
from opensees_studio.core.number_format import format_number
from opensees_studio.core.plane import VERTICAL_AXIS
from opensees_studio.core.storeys import storey_levels
from opensees_studio.core.units import stress_scale
from opensees_studio.services.ebf_check import link_shape
from opensees_studio.services.results import ResponseSpectrumResults, StaticResults
from opensees_studio.services.steel_design import (
    UnsupportedLoadSetError,
    default_load_sets,
    expand,
    load_set_label,
    spectrum_field,
    static_field,
)

#: Joints within this fraction of the panel size are on its edge.
_EDGE = 1e-3


@dataclass
class SpswRow:
    """One panel of the report (project units)."""

    index: int
    name: str
    length: float = 0.0
    height: float = 0.0
    lcf: float = 0.0
    tw: float = 0.0
    fy: float = 0.0
    ry: float = 0.0
    alpha: float = 0.0
    """Radians from the vertical."""
    alpha_source: str = ""
    perforation: float = 1.0
    """``1 - 0.7 D/Sdiag`` (1 for a solid web)."""
    vn: float = 0.0
    available: float = 0.0
    vu: float = 0.0
    load_set: str = ""
    demand_source: str = ""
    vbe: list[str] = field(default_factory=list)
    hbe_bottom: str = ""
    hbe_top: str = ""
    vbe_inertia: float = 0.0
    vbe_inertia_min: float = 0.0
    hbe_inertia: float | None = None
    hbe_inertia_min: float | None = None
    hbe_w: float = 0.0
    hbe_p_vbe: float = 0.0
    hbe_p_web: float = 0.0
    hbe_simple_moment: float = 0.0
    hbe_phi_mp: float = 0.0
    vbe_horizontal: float = 0.0
    vbe_moment: float = 0.0
    vbe_shear: float = 0.0
    vbe_axial: float = 0.0
    """Sum of the vertical web forces of this storey and those above."""
    strips: int = 0
    strip_angle: float = 0.0
    """Mean angle of the modelled strips from the vertical, radians."""
    notes: list[str] = field(default_factory=list)

    @property
    def ratio(self) -> float:
        return self.vu / self.available if self.available > 0.0 else 0.0

    @property
    def stiffness_ok(self) -> bool:
        ok = self.vbe_inertia >= self.vbe_inertia_min * (1.0 - 1e-9)
        if self.hbe_inertia is not None and self.hbe_inertia_min is not None:
            ok = ok and self.hbe_inertia >= self.hbe_inertia_min * (1.0 - 1e-9)
        return ok

    @property
    def hbe_ratio(self) -> float:
        """F5.5c (a): twice the simple-span moment over φMp of the HBE."""
        return 2.0 * self.hbe_simple_moment / self.hbe_phi_mp if self.hbe_phi_mp > 0.0 else 0.0

    @property
    def status(self) -> str:
        if self.available <= 0.0:
            return "-"
        ok = self.ratio <= 1.0 + 1e-9 and self.stiffness_ok and self.hbe_ratio <= 1.0 + 1e-9
        return "OK" if ok else "NG"


@dataclass
class SpswReport:
    rows: list[SpswRow] = field(default_factory=list)
    load_sets: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    method: str = "LRFD"

    @property
    def failing(self) -> list[SpswRow]:
        return [r for r in self.rows if r.status == "NG"]

    def summary(self) -> str:
        if not self.rows:
            return "No SPSW panels."
        worst = max(self.rows, key=lambda r: r.ratio)
        return (
            f"{len(self.rows)} SPSW panel(s) checked, {len(self.failing)} not satisfied; "
            f"largest web shear ratio {format_number(worst.ratio)} ({worst.name})."
        )


@dataclass
class _Box:
    x0: float
    x1: float
    z0: float
    z1: float


def _coords(project: Any) -> dict[int, np.ndarray]:
    return {n.id: np.asarray(n.coords, dtype=float) for n in project.nodes}


def _box(project: Any, panel: SpswPanel, coords: Mapping[int, np.ndarray]) -> _Box | None:
    elements = {e.id: e for e in project.elements}
    points = [
        coords[int(n)]
        for eid in panel.strip_ids
        if eid in elements
        for n in elements[eid].nodes[:2]
    ]
    if not points:
        return None
    xs = [float(p[0]) for p in points]
    zs = [float(p[VERTICAL_AXIS]) for p in points]
    return _Box(min(xs), max(xs), min(zs), max(zs))


def _edge_members(
    project: Any, box: _Box, coords: Mapping[int, np.ndarray]
) -> dict[str, list[Any]]:
    """Frame members on the four sides of the panel."""
    tol_x = _EDGE * max(box.x1 - box.x0, 1.0)
    tol_z = _EDGE * max(box.z1 - box.z0, 1.0)
    out: dict[str, list[Any]] = {"left": [], "right": [], "bottom": [], "top": []}
    for element in project.elements:
        if not isinstance(element, FRAME_ELEMENT_CLASSES) or len(element.nodes) != 2:
            continue
        a, b = (coords[int(n)] for n in element.nodes)
        xa, xb, za, zb = float(a[0]), float(b[0]), float(a[VERTICAL_AXIS]), float(b[VERTICAL_AXIS])
        vertical = abs(xa - xb) <= tol_x
        horizontal = abs(za - zb) <= tol_z
        if vertical and min(za, zb) < box.z1 - tol_z and max(za, zb) > box.z0 + tol_z:
            for side, x in (("left", box.x0), ("right", box.x1)):
                if abs(xa - x) <= tol_x:
                    out[side].append(element)
        if horizontal and min(xa, xb) < box.x1 - tol_x and max(xa, xb) > box.x0 + tol_x:
            for side, z in (("bottom", box.z0), ("top", box.z1)):
                if abs(za - z) <= tol_z:
                    out[side].append(element)
    return out


def _shape(project: Any, settings: DesignSettings, members: list[Any]) -> tuple[IShape | None, str]:
    for element in members:
        shape = link_shape(project, settings, element)
        if shape is not None:
            return shape, shape.name
    return None, ""


def _storey_of(project: Any, box: _Box) -> int | None:
    middle = 0.5 * (box.z0 + box.z1)
    for level in storey_levels(project):
        if level.below <= middle <= level.storey.elevation:
            return int(level.storey.id)
    return None


def _strip_shear(
    project: Any,
    panel: SpswPanel,
    field_: Any,
    coords: Mapping[int, np.ndarray],
    *,
    peaks: bool = False,
) -> float:
    """Sum of the horizontal components of the strip forces of one field.

    A strip in tension that rises along X and one in compression that falls along it
    carry the same shear, so each force takes the sign of its strip's slope. ``peaks``:
    the forces are the magnitudes of a response spectrum, which only add.
    """
    elements = {e.id: e for e in project.elements}
    total = 0.0
    for eid in panel.strip_ids:
        element = elements.get(eid)
        values = field_.get("N", {}).get(eid)
        if element is None or values is None:
            continue
        a, b = (coords[int(n)] for n in element.nodes[:2])
        run = b - a
        length = float(np.linalg.norm(run))
        if length > 0.0:
            falls = not peaks and float(run[0]) * float(run[VERTICAL_AXIS]) < 0.0
            across = abs(float(run[0])) / length
            total += float(np.mean(values)) * (-across if falls else across)
    return total


def _panel_shear(
    project: Any,
    results: Mapping[int, Any],
    panel: SpswPanel,
    box: _Box,
    alternatives: list[tuple[str, dict[int, float]]],
    coords: Mapping[int, np.ndarray],
) -> tuple[float, str, str]:
    """Largest panel shear over the load sets: (value, load set, source)."""
    storey = _storey_of(project, box)
    fields: dict[int, Any] = {}
    best = (0.0, "", "")
    for label, alt in alternatives:
        total, source = 0.0, "storey shear"
        for cid, factor in alt.items():
            found = results.get(cid)
            shear = getattr(found, "storey_shear", {}) if isinstance(found, StaticResults) else {}
            if storey is not None and storey in shear:
                total += factor * float(np.atleast_2d(shear[storey])[-1][0])
                continue
            if cid not in fields:
                fields[cid] = (
                    spectrum_field(project, found)
                    if isinstance(found, ResponseSpectrumResults)
                    else static_field(project, cast(StaticResults, found))
                )
            peaks = isinstance(found, ResponseSpectrumResults)
            part = _strip_shear(project, panel, fields[cid], coords, peaks=peaks)
            total += abs(factor * part) if peaks else factor * part
            source = "strips"
        if abs(total) > best[0]:
            best = (abs(total), label, source)
    return best


def _check_panel(
    project: Any,
    results: Mapping[int, Any],
    settings: DesignSettings,
    index: int,
    panel: SpswPanel,
    *,
    boxes: list[_Box | None],
    alternatives: list[tuple[str, dict[int, float]]],
    coords: Mapping[int, np.ndarray],
    above: tuple[SpswPanel, tuple[float, float, float, float]] | None = None,
) -> SpswRow:
    row = SpswRow(index=index, name=panel.name or f"Panel {index + 1}", tw=panel.tw, ry=panel.ry)
    box = boxes[index]
    if box is None or box.x1 - box.x0 <= 0.0 or box.z1 - box.z0 <= 0.0:
        row.notes.append("The strips are not elements of the model, or do not span a panel.")
        return row
    ksi = stress_scale(SOURCE_UNITS, project.meta.units)
    row.fy = panel.fy or 36.0 * ksi
    row.length, row.height = box.x1 - box.x0, box.z1 - box.z0
    members = _edge_members(project, box, coords)
    left, left_name = _shape(project, settings, members["left"])
    right, right_name = _shape(project, settings, members["right"])
    top, top_name = _shape(project, settings, members["top"])
    _bottom, bottom_name = _shape(project, settings, members["bottom"])
    row.vbe = [n for n in (left_name, right_name) if n]
    row.hbe_bottom, row.hbe_top = bottom_name, top_name
    if left is None or right is None:
        row.notes.append("No I-shaped VBE on both sides of the strips: the panel is not checked.")
        return row
    row.lcf = row.length - 0.5 * (left.d + right.d)
    row.perforation = (
        1.0 - 0.7 * panel.hole_diameter / panel.hole_spacing if panel.perforated else 1.0
    )
    if panel.alpha is not None:
        row.alpha, row.alpha_source = math.radians(panel.alpha), "given"
    elif panel.perforated:
        row.alpha, row.alpha_source = math.radians(45.0), "45° (F5.7a)"
    elif top is not None:
        column = left if left.Ix <= right.Ix else right
        row.alpha = spsw.tension_field_angle(
            tw=panel.tw, length=row.length, height=row.height, ab=top.A, ac=column.A, ic=column.Ix
        )
        row.alpha_source = "AISC 341-05 Eq. 17-2"
    else:
        row.alpha, row.alpha_source = math.radians(45.0), "45° (no HBE above)"
    row.vn = row.perforation * spsw.web_shear_strength(
        fy=row.fy, tw=panel.tw, lcf=row.lcf, alpha=row.alpha
    )
    row.available = spsw.available_shear(row.vn, settings.method)
    row.vu, row.load_set, row.demand_source = _panel_shear(
        project, results, panel, box, alternatives, coords
    )
    # F5.4a
    row.vbe_inertia = min(left.Ix, right.Ix)
    row.vbe_inertia_min = spsw.vbe_minimum_inertia(
        tw=panel.tw, height=row.height, length=row.length
    )
    tw_above = above[0].tw if above else 0.0
    if top is not None:
        row.hbe_inertia = top.Ix
        row.hbe_inertia_min = spsw.hbe_minimum_inertia(
            tw_below=panel.tw, tw_above=tw_above, height=row.height, length=row.length
        )
    # F5.3b: the tension field on the HBE above and the VBE.
    ry_fy = panel.ry * row.fy * row.perforation
    this = spsw.Panel(tw=panel.tw, alpha=row.alpha, lcf=row.lcf, height=row.height)
    upper: spsw.Panel | None = None
    ry_fy_above = 0.0
    if above is not None:
        plate, (alpha_a, lcf_a, height_a, perforation_a) = above
        upper = spsw.Panel(tw=plate.tw, alpha=alpha_a, lcf=lcf_a, height=height_a)
        ry_fy_above = plate.ry * (plate.fy or 36.0 * ksi) * perforation_a
    loads = _hbe_loads(ry_fy, this, upper, ry_fy_above)
    row.hbe_w, row.hbe_p_vbe, row.hbe_p_web = loads.w, loads.axial_vbe, loads.axial_web
    if top is not None:
        lh = row.length - 0.5 * (left.d + right.d) - top.d
        row.hbe_simple_moment = spsw.hbe_simple_moment(w=abs(loads.w), lh=lh)
        fy_hbe = settings.fy or 50.0 * ksi
        row.hbe_phi_mp = (0.9 if settings.method == "LRFD" else 1.0 / 1.67) * fy_hbe * top.Zx
    vbe = spsw.vbe_loads(ry_fy, this)
    row.vbe_horizontal, row.vbe_moment, row.vbe_shear = vbe.horizontal, vbe.moment, vbe.shear
    row.vbe_axial = vbe.axial
    # The strips as modelled.
    elements = {e.id: e for e in project.elements}
    angles = []
    for eid in panel.strip_ids:
        element = elements.get(eid)
        if element is None:
            continue
        a, b = (coords[int(n)] for n in element.nodes[:2])
        run = b - a
        angles.append(math.atan2(abs(float(run[0])), abs(float(run[VERTICAL_AXIS]))))
    row.strips = len(angles)
    row.strip_angle = float(np.mean(angles)) if angles else 0.0
    if row.strips < spsw.MIN_STRIPS:
        row.notes.append(f"Fewer than {spsw.MIN_STRIPS} strips (Design Guide 20, 3.3.1).")
    if angles and abs(row.strip_angle - row.alpha) > math.radians(5.0):
        row.notes.append(
            "The strips are more than 5° away from the angle α of the check (Design Guide 20)."
        )
    if row.ratio > 1.0 + 1e-9:
        row.notes.append("The web plate shear exceeds φVn (F5.5b).")
    if not row.stiffness_ok:
        row.notes.append("A boundary element is below the stiffness of F5.4a.")
    if row.hbe_ratio > 1.0 + 1e-9:
        row.notes.append(
            "F5.5c (a): twice the simple-span moment of the web yielding exceeds φMp of the HBE."
        )
    return row


def _hbe_loads(
    ry_fy: float, this: spsw.Panel, upper: spsw.Panel | None, ry_fy_above: float
) -> spsw.HbeLoads:
    below = spsw.hbe_loads(ry_fy, this, None)
    if upper is None:
        return below
    above = spsw.hbe_loads(ry_fy_above, None, upper)
    return spsw.HbeLoads(
        w=below.w + above.w,
        axial_vbe=below.axial_vbe + above.axial_vbe,
        axial_web=below.axial_web + above.axial_web,
    )


def spsw_check(
    project: Any, results: Mapping[int, Any], settings: DesignSettings | None = None
) -> SpswReport:
    """AISC 341-22 F5 of every panel of ``settings.spsw`` over ``results`` (by case id)."""
    settings = settings or getattr(project, "design", None) or DesignSettings()
    report = SpswReport(method=settings.method)
    if settings.spsw is None or not settings.spsw.panels:
        return report
    if project.ndm != 2:
        report.notes.append(
            "The SPSW check reads walls in the X-Z plane of a 2D model; this model is 3D."
        )
    coords = _coords(project)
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
    cases = {c.id: c for c in project.analyses}
    seismic = [
        (label, alt)
        for label, alt in alternatives
        if any(guess_load_role(getattr(cases.get(c), "name", "") or "") == "E" for c in alt)
    ]
    panels = settings.spsw.panels
    boxes = [_box(project, p, coords) for p in panels]

    # First pass: the angle of every panel; then again with the panel above each one.
    def run(
        above: Mapping[int, tuple[SpswPanel, tuple[float, float, float, float]]],
    ) -> list[SpswRow]:
        return [
            _check_panel(
                project,
                results,
                settings,
                index,
                panel,
                boxes=boxes,
                alternatives=seismic or alternatives,
                coords=coords,
                above=above.get(index),
            )
            for index, panel in enumerate(panels)
        ]

    rows = run({})
    upper: dict[int, int] = {}
    for index, box in enumerate(boxes):
        for other, candidate in enumerate(boxes):
            if box is None or candidate is None or rows[other].lcf <= 0.0:
                continue
            tol_x, tol_z = _EDGE * max(box.x1 - box.x0, 1.0), _EDGE * max(box.z1 - box.z0, 1.0)
            if (
                abs(candidate.z0 - box.z1) <= tol_z
                and abs(candidate.x0 - box.x0) <= tol_x
                and abs(candidate.x1 - box.x1) <= tol_x
            ):
                upper[index] = other
    if upper:
        geometry = {
            other: (panels[other], (r.alpha, r.lcf, r.height, r.perforation))
            for other, r in enumerate(rows)
        }
        rows = run({index: geometry[other] for index, other in upper.items()})
    # The vertical web force down each wall: this storey and those above.
    storey_axial = [r.vbe_axial for r in rows]
    for index, row in enumerate(rows):
        total, current, seen = storey_axial[index], index, {index}
        while current in upper and upper[current] not in seen:
            current = upper[current]
            seen.add(current)
            total += storey_axial[current]
        row.vbe_axial = total
    report.rows = rows
    if not seismic:
        report.notes.append(
            "No load set with an earthquake case: the web shear is the largest of every load set."
        )
    return report


__all__ = ["SpswReport", "SpswRow", "spsw_check"]
