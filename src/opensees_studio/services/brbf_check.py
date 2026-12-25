"""Design → BRB Braces: AISC 341-22 F4 over the analysis results.

Each brace of ``DesignSettings.brbf`` is one two-node element of the model (a
truss of area ``Keff Asc``, or a pinned frame member) from work point to work
point. The check reads:

* **The brace force** of the strength load sets (the steel check's own, or the
  default ones): the largest axial force of any of them, against ``φ Pysc``.
* **The brace deformation and the storey drift** of the design earthquake
  cases (``BrbfSettings.drift_cases``, or every case named as an earthquake).
  In a static case both come from the joint displacements: the deformation is
  the change of length between the brace ends, the drift is the horizontal
  movement of the upper end relative to the lower one along the brace's plan
  direction. A response spectrum case gives peak magnitudes only, so the
  deformation is ``|N| L / (E A)`` of the analysis and the drift the one that
  stretches the brace by it, ``Δb L / Lh`` (no column shortening).

The core strain at twice the design drift (at least 2 %) is compared with the
strain of the qualification tests ω and β came from. The adjusted strengths
``ω Ry Pysc`` and ``β ω Ry Pysc`` are reported for the connections and for
the capacity design of the beams and columns. No Qt.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from opensees_studio.core.combinations import guess_load_role
from opensees_studio.core.design.brbf import (
    BETA_DISTRIBUTION_LIMIT,
    CoreDeformation,
    adjusted_strengths,
    available_strength,
    core_deformation,
    yield_strength,
)
from opensees_studio.core.design.brbf_model import BrbBrace, BrbfSettings
from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.core.labels import element_label
from opensees_studio.core.plane import translation_from_dofs
from opensees_studio.services.results import ResponseSpectrumResults, StaticResults
from opensees_studio.services.steel_demands import Field
from opensees_studio.services.steel_design import (
    UnsupportedLoadSetError,
    default_load_sets,
    expand,
    load_set_label,
    spectrum_field,
    static_field,
)

#: Index of the vertical axis in a joint's global translation.
_UP = 2


@dataclass
class BrbRow:
    """One brace of the report (forces in project units)."""

    element_id: int
    label: str
    asc: float = 0.0
    length: float = 0.0
    """Length between work points, Lwp."""
    lysc: float = 0.0
    pu: float = 0.0
    load_set: str = ""
    pysc: float = 0.0
    strength: float = 0.0
    """φ Pysc (LRFD) or Pysc / Ω (ASD)."""
    tension: float = 0.0
    """Adjusted strength in tension, ω Ry Pysc."""
    compression: float = 0.0
    """Adjusted strength in compression, β ω Ry Pysc."""
    deformation: CoreDeformation | None = None
    drift_case: str = ""
    tested_strain: float | None = None
    notes: list[str] = field(default_factory=list)

    @property
    def ratio(self) -> float:
        return self.pu / self.strength if self.strength > 0.0 else 0.0

    @property
    def strain_ok(self) -> bool | None:
        """The expected strain within the tested one; None when either is missing."""
        if self.deformation is None or self.tested_strain is None:
            return None
        return self.deformation.strain <= self.tested_strain * (1.0 + 1e-9)

    @property
    def status(self) -> str:
        if self.strength <= 0.0:
            return "not checked"
        return "OK" if self.ratio <= 1.0 and self.strain_ok is not False else "NG"


@dataclass
class BrbfReport:
    rows: list[BrbRow] = field(default_factory=list)
    method: str = "LRFD"
    load_sets: list[str] = field(default_factory=list)
    drift_cases: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def failing(self) -> list[BrbRow]:
        return [r for r in self.rows if r.status == "NG"]

    def summary(self) -> str:
        checked = [r for r in self.rows if r.strength > 0.0]
        if not checked:
            return "No buckling-restrained brace was checked."
        worst = max(checked, key=lambda r: r.ratio)
        strains = [r.deformation.strain for r in checked if r.deformation is not None]
        text = (
            f"{len(checked)} brace(s) checked, {len(self.failing)} not satisfied; "
            f"largest ratio {worst.ratio:.3f} ({worst.label})"
        )
        if strains:
            text += f", largest core strain {100.0 * max(strains):.2f} %"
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


def _axial_stiffness(project: Any, element: Any) -> float | None:
    """``E A`` of the element in the analysis, None when it is not elastic."""
    area = getattr(element, "area", None)
    material_id = getattr(element, "material_id", None)
    if area is not None and material_id is not None:
        material = next((m for m in project.materials if m.id == material_id), None)
        e = getattr(material, "E", None)
        return float(e) * float(area) if e else None
    section = next(
        (s for s in project.sections if s.id == getattr(element, "section_id", -1)), None
    )
    e, a = getattr(section, "E", None), getattr(section, "A", None)
    return float(e) * float(a) if e and a else None


def _translation(project: Any, results: StaticResults, node_id: int) -> np.ndarray | None:
    found = results.node_disp.get(node_id)
    if found is None:
        return None
    row = np.atleast_2d(np.asarray(found, dtype=float))[-1]
    return translation_from_dofs(row, project.ndm, project.ndf)


def brace_geometry(project: Any, element: Any) -> tuple[np.ndarray, np.ndarray, float, float]:
    """``(lower end, upper end, length, height)`` of a brace in global coordinates."""
    coords = {n.id: np.asarray(n.coords, dtype=float) for n in project.nodes}
    a, b = (coords[int(n)] for n in element.nodes)
    if a[_UP] > b[_UP]:
        a, b = b, a
    return a, b, float(np.linalg.norm(b - a)), float(b[_UP] - a[_UP])


def _static_deformation(
    project: Any, element: Any, results: StaticResults
) -> tuple[float, float] | None:
    """``(Δb, storey drift)`` of a brace in a static case, from the joint displacements."""
    i, j = (int(n) for n in element.nodes)
    ui, uj = _translation(project, results, i), _translation(project, results, j)
    if ui is None or uj is None:
        return None
    coords = {n.id: np.asarray(n.coords, dtype=float) for n in project.nodes}
    axis = coords[j] - coords[i]
    length = float(np.linalg.norm(axis))
    if length <= 0.0:
        return None
    delta_b = float(np.dot(uj - ui, axis / length))
    lower, upper = (i, j) if coords[i][_UP] <= coords[j][_UP] else (j, i)
    plan = coords[upper] - coords[lower]
    plan[_UP] = 0.0
    run = float(np.linalg.norm(plan))
    if run <= 0.0:
        return delta_b, 0.0
    relative = (uj - ui) if lower == i else (ui - uj)
    return delta_b, float(np.dot(relative, plan / run))


def _spectrum_deformation(
    project: Any, element: Any, fields: _Fields, case_id: int
) -> tuple[float, float] | None:
    """``(Δb, storey drift)`` of a brace from the peak axial force of a spectrum case."""
    found = fields.get(case_id)
    values = None if found is None else found.get("N", {}).get(element.id)
    stiffness = _axial_stiffness(project, element)
    if values is None or not stiffness:
        return None
    _lower, _upper, length, height = brace_geometry(project, element)
    run = math.sqrt(max(length**2 - height**2, 0.0))
    delta_b = float(np.max(np.abs(values))) * length / stiffness
    return delta_b, (delta_b * length / run if run > 0.0 else 0.0)


def _drift_case_ids(project: Any, brbf: BrbfSettings, notes: list[str]) -> list[int]:
    cases = [c for c in project.analyses]
    if brbf.drift_cases:
        by_name = {(c.name or "").strip().upper(): c.id for c in cases}
        out = []
        for name in brbf.drift_cases:
            cid = by_name.get(name.strip().upper())
            if cid is None:
                notes.append(f"Drift case {name} is not in the project.")
            else:
                out.append(cid)
        return out
    return [c.id for c in cases if guess_load_role(c.name or "") == "E"]


def _brace_force(
    project: Any, fields: _Fields, alternatives: list[tuple[str, dict[int, float]]], eid: int
) -> tuple[float, str]:
    pu, governing = 0.0, ""
    for label, alt in alternatives:
        total: np.ndarray | None = None
        for cid, factor in alt.items():
            found = fields.get(cid)
            values = None if found is None else found.get("N", {}).get(eid)
            if values is None:
                total = None
                break
            total = factor * values if total is None else total + factor * values
        if total is None:
            continue
        value = float(np.max(np.abs(total), initial=0.0))
        if value > pu:
            pu, governing = value, label
    return pu, governing


def _check_brace(
    project: Any,
    results: Mapping[int, Any],
    settings: DesignSettings,
    brbf: BrbfSettings,
    brace: BrbBrace,
    element: Any,
    *,
    fields: _Fields,
    alternatives: list[tuple[str, dict[int, float]]],
    drift_ids: list[int],
) -> BrbRow:
    row = BrbRow(brace.element_id, element_label(element), asc=brace.asc)
    _lower, _upper, length, height = brace_geometry(project, element)
    row.length = length
    row.lysc = brace.yield_ratio * length
    row.tested_strain = brace.tested_strain
    row.pysc = yield_strength(brace.asc, brace.fysc)
    row.strength = available_strength(row.pysc, settings.method)
    expected = brace.fysc_max if brace.fysc_max is not None else settings.ry * brace.fysc
    row.tension, row.compression = adjusted_strengths(brace.asc, expected, brace.omega, brace.beta)
    if brace.beta > BETA_DISTRIBUTION_LIMIT:
        row.notes.append(
            f"β = {brace.beta:g} > {BETA_DISTRIBUTION_LIMIT:g}: along each line the braces in "
            "tension must take 30 % to 70 % of the force (F4.4c)."
        )
    row.pu, row.load_set = _brace_force(project, fields, alternatives, element.id)
    if height <= 0.0:
        row.notes.append("Horizontal: no storey drift to read the deformation at.")
        return row
    names = {c.id: c.name or str(c.id) for c in project.analyses}
    for cid in drift_ids:
        found = results.get(cid)
        if isinstance(found, StaticResults):
            pair = _static_deformation(project, element, found)
        elif isinstance(found, ResponseSpectrumResults):
            pair = _spectrum_deformation(project, element, fields, cid)
        else:
            continue
        if pair is None:
            continue
        deformation = core_deformation(
            pair[0],
            pair[1],
            height,
            row.lysc,
            cd=brbf.cd,
            ie=brbf.ie,
            min_drift=brbf.min_drift,
        )
        before = row.deformation
        # The least drift of F4.2 gives several cases one strain: the largest drift is told.
        if (
            before is None
            or deformation.strain > before.strain * (1.0 + 1e-9)
            or (
                deformation.strain >= before.strain * (1.0 - 1e-9)
                and deformation.drift_ratio > before.drift_ratio
            )
        ):
            row.deformation, row.drift_case = deformation, names.get(cid, str(cid))
    if row.deformation is None:
        row.notes.append("No design earthquake case with results: the strain is not checked.")
    elif row.strain_ok is False:
        row.notes.append(
            f"Core strain {100.0 * row.deformation.strain:.2f} % beyond the "
            f"{100.0 * (brace.tested_strain or 0.0):.2f} % of the tests: ω and β must be "
            "taken from tests at this strain (F4.2b)."
        )
    return row


def brbf_check(
    project: Any, results: Mapping[int, Any], settings: DesignSettings | None = None
) -> BrbfReport:
    """AISC 341-22 F4 of every brace of ``settings.brbf`` over ``results`` (by case id)."""
    settings = settings or getattr(project, "design", None) or DesignSettings()
    report = BrbfReport(method=settings.method)
    brbf = settings.brbf
    if brbf is None or not brbf.braces:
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
    drift_ids = _drift_case_ids(project, brbf, report.notes)
    names = {c.id: c.name or str(c.id) for c in project.analyses}
    report.drift_cases = [names[cid] for cid in drift_ids if cid in results]
    if not report.drift_cases:
        report.notes.append(
            "No design earthquake case with results: run the earthquake cases (ρ = 1) to "
            "check the core strain."
        )
    elements = {e.id: e for e in project.elements}
    for brace in brbf.braces:
        element = elements.get(brace.element_id)
        if element is None or len(element.nodes) != 2:
            row = BrbRow(brace.element_id, f"{brace.element_id}")
            row.notes.append("The element is not in the model any more.")
            report.rows.append(row)
            continue
        report.rows.append(
            _check_brace(
                project,
                results,
                settings,
                brbf,
                brace,
                element,
                fields=fields,
                alternatives=alternatives,
                drift_ids=drift_ids,
            )
        )
    return report


__all__ = ["BrbRow", "BrbfReport", "brace_geometry", "brbf_check"]
