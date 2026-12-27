"""Design → Concrete Tank Reinforcement (ACI 350-20): the steel of every shell face.

For every shell with an elastic plate section (the walls, partitions and slabs
of a tank built with Define → Create Concrete Tank, or any other), each face
(``+3`` and ``-3``) and each bar direction (the element's local 1 and 2):

* the demand of each combination: the Wood-Armer design moment of the face
  (:func:`opensees_studio.core.design.wood_armer.wood_armer`) and half the
  membrane tension of the Nielsen rule
  (:func:`~opensees_studio.core.design.wood_armer.orthogonal_demand`);
* a plain sum (LinearAdd) whose terms all have factor 1 is a service one (the
  durability of R9.2.6, :func:`~opensees_studio.core.design.aci350.durability_steel`);
  any other a factored one (strength, ``φ = 0.90``,
  :func:`~opensees_studio.core.design.aci350.strength_steel`);
* the shrinkage and temperature minimum of Table 12.13.2.1, half on each face
  (12.13.2.6 asks at least one third): walls vertically with reduced restraint
  (12.13.2.2(a)), walls horizontally with maximum restraint in the first 6 ft
  above the base when the movement joints are more than 20 ft apart
  (12.13.2.4(a)), everything else normal restraint.

The required steel is the largest of the three; the provided one is the bar
and spacing of the settings, the same on both faces and both directions.
Results are read in the project's units and designed in SI. No Qt.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from typing import Any

import numpy as np

from opensees_studio.core import Project
from opensees_studio.core.design.aci350 import (
    FOOT,
    INCH,
    MAX_SPACING,
    MIN_WALL_THICKNESS,
    MIN_WALL_THICKNESS_HEIGHT,
    Aci350Error,
    Exposure,
    SectionData,
    durability_steel,
    shrinkage_temperature_ratio,
    strength_steel,
)
from opensees_studio.core.design.wood_armer import orthogonal_demand, wood_armer
from opensees_studio.core.sections import ElasticMembranePlateSection
from opensees_studio.core.units import UnitSystem, force_scale, length_scale
from opensees_studio.services.combination import MissingCaseResultsError, combine_results
from opensees_studio.services.results import StaticResults

#: 12.13.2.4(a): the maximum restraint zone of a wall, above its base.
MAX_RESTRAINT_HEIGHT = 6.0 * FOOT
#: 12.13.2.4: maximum restraint only beyond this distance between movement joints.
MAX_RESTRAINT_LENGTH = 20.0 * FOOT


@dataclass(frozen=True)
class TankDesignSettings:
    """Materials and bars, SI (Pa, m)."""

    fc: float = 28e6
    fy: float = 420e6
    cover: float = 2.0 * INCH
    bar_diameter: float = 0.016
    spacing: float = 0.20
    exposure: Exposure = "normal"
    two_way: bool = False
    joint_spacing: float | None = None
    """Distance between movement joints (m); ``None`` takes the tank's longest side."""


@dataclass(frozen=True)
class FaceDesign:
    """One face and direction of one element, m²/m."""

    element_id: int
    face: str
    direction: str
    required: float
    governs: str
    combination: str
    provided: float

    @property
    def ok(self) -> bool:
        return self.required <= self.provided * (1.0 + 1e-9)

    @property
    def ratio(self) -> float:
        return self.required / self.provided if self.provided > 0.0 else math.inf


@dataclass(frozen=True)
class TankDesignRow:
    """The governing element of a section, face and direction."""

    section: str
    thickness: float
    face: str
    direction: str
    worst: FaceDesign


@dataclass
class TankDesignReport:
    rows: list[TankDesignRow] = field(default_factory=list)
    faces: list[FaceDesign] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def failing(self) -> list[FaceDesign]:
        return [f for f in self.faces if not f.ok]

    @property
    def max_ratio(self) -> float:
        return max((f.ratio for f in self.faces), default=0.0)

    def summary(self) -> str:
        elements = {f.element_id for f in self.faces}
        failing = {f.element_id for f in self.failing}
        return (
            f"{len(elements)} shells, {len(failing)} need more steel than provided, "
            f"largest ratio {self.max_ratio:.3g}."
        )


@dataclass(frozen=True)
class _Shell:
    element_id: int
    section: ElasticMembranePlateSection
    centroid: np.ndarray
    normal: np.ndarray
    axis_1: np.ndarray
    lowest: float
    highest: float
    wall: bool


def _unit(v: np.ndarray) -> np.ndarray:
    n = float(np.linalg.norm(v))
    return v / n if n > 0.0 else v


def _shells(project: Project, to_m: float) -> list[_Shell]:
    nodes = {n.id: np.asarray(n.coords, dtype=float) * to_m for n in project.nodes}
    sections = {s.id: s for s in project.sections if isinstance(s, ElasticMembranePlateSection)}
    out: list[_Shell] = []
    for el in project.elements:
        section = sections.get(getattr(el, "section_id", -1))
        ids = getattr(el, "nodes", ())
        if section is None or len(ids) != 4 or any(i not in nodes for i in ids):
            continue
        x1, x2, x3, x4 = (nodes[i] for i in ids)
        # ShellMITC4's own basis: 1 along the mid-sides, 3 the right-hand normal.
        v1 = 0.5 * (x2 + x3 - x1 - x4)
        v2 = 0.5 * (x3 + x4 - x1 - x2)
        e1 = _unit(v1)
        e3 = _unit(np.cross(e1, v2))
        out.append(
            _Shell(
                element_id=el.id,
                section=section,
                centroid=(x1 + x2 + x3 + x4) / 4.0,
                normal=e3,
                axis_1=e1,
                lowest=float(min(x1[2], x2[2], x3[2], x4[2])),
                highest=float(max(x1[2], x2[2], x3[2], x4[2])),
                wall=abs(float(e3[2])) < 0.5,
            )
        )
    return out


def _direction_label(shell: _Shell, direction: int) -> str:
    axis = shell.axis_1 if direction == 1 else np.cross(shell.normal, shell.axis_1)
    if shell.wall:
        return "vertical" if abs(float(axis[2])) > 0.7 else "horizontal"
    names = ("X", "Y", "Z")
    return f"along {names[int(np.argmax(np.abs(axis)))]}"


def _face_label(
    shell: _Shell, face: int, low: np.ndarray, high: np.ndarray, rim: float = 0.0
) -> str:
    """``outer``/``inner`` on the perimeter walls (straight or circular), ``top``/``bottom``
    on slabs."""
    n = shell.normal * face
    if not shell.wall:
        return "top" if n[2] > 0.0 else "bottom"
    axis = int(np.argmax(np.abs(shell.normal[:2])))
    tol = 1e-6 * max(float(np.max(high - low)), 1.0)
    c = float(shell.centroid[axis])
    if abs(c - low[axis]) < tol:
        return "outer" if n[axis] < 0.0 else "inner"
    if abs(c - high[axis]) < tol:
        return "outer" if n[axis] > 0.0 else "inner"
    # The wall of a circular tank: as far from the plan's centre as the farthest
    # wall shell (``rim``), its normal along the radius.
    centre = (low[:2] + high[:2]) / 2.0
    radial = shell.centroid[:2] - centre
    r = float(np.linalg.norm(radial))
    if r > 0.0 and abs(r - rim) < 1e-6 * max(rim, 1.0):
        along = float(np.dot(n[:2], radial)) / r
        if abs(along) > 0.99:
            return "outer" if along > 0.0 else "inner"
    return ("+" if n[axis] > 0.0 else "-") + "XY"[axis] + " face"


def _load_sets(
    project: Project, case_results: Mapping[int, Any]
) -> tuple[list[tuple[str, bool, dict[int, np.ndarray]]], list[str]]:
    """``(name, service, shell resultants)`` of every combination with results."""
    sets: list[tuple[str, bool, dict[int, np.ndarray]]] = []
    notes: list[str] = []
    for combo in project.combinations:
        if combo.combination_type == "Envelope":
            continue
        try:
            combined = combine_results(project, combo.id, case_results)
        except MissingCaseResultsError:
            notes.append(f"Combination '{combo.name}' skipped: run its cases first.")
            continue
        except ValueError as exc:
            notes.append(f"Combination '{combo.name}' skipped: {exc}")
            continue
        # A peak (SRSS, absolute sum) is never a service state (9.2.7: Sd = 1 for E).
        service = combo.combination_type == "LinearAdd" and all(
            abs(t.factor - 1.0) < 1e-12 for t in combo.terms
        )
        bounds = [combined.max] if combined.single_valued else [combined.max, combined.min]
        for bound in bounds:
            sets.append((combo.name, service, dict(bound.element_stresses or {})))
    if not project.combinations:
        names = {c.id: c.name for c in project.analyses}
        for case_id, results in case_results.items():
            if isinstance(results, StaticResults):
                stresses = dict(results.element_stresses or {})
                sets.append((names.get(case_id, str(case_id)), True, stresses))
        if sets:
            notes.append("No combinations: every case is taken as a service load.")
    return sets, notes


def tank_reinforcement(
    project: Project,
    case_results: Mapping[int, Any],
    settings: TankDesignSettings | None = None,
) -> TankDesignReport:
    """Design the steel of every plate-section shell over the combinations' results."""
    settings = settings or TankDesignSettings()
    report = TankDesignReport()
    units = project.meta.units
    to_m = length_scale(units, UnitSystem.SI_M_N)
    to_n = force_scale(units, UnitSystem.SI_M_N)
    shells = _shells(project, to_m)
    if not shells:
        report.notes.append(
            "No shells with an elastic plate section: create the tank with its wizard."
        )
        return report
    sets, notes = _load_sets(project, case_results)
    report.notes.extend(notes)
    if not sets:
        report.notes.append("No results to design with: run the analysis cases first.")
        return report
    if not any(not service for _n, service, _s in sets):
        report.notes.append(
            "No factored combination: only durability and the minimum steel were checked."
        )
    if settings.spacing > MAX_SPACING + 1e-9:
        report.notes.append("The bars are farther apart than 12 in (ACI 350-20 12.13.2.5).")

    corners = np.array([s.centroid for s in shells])
    low, high = corners.min(axis=0), corners.max(axis=0)
    # The outer walls bound the plan along their normal; buttresses and the slab's
    # projection stand outside them.
    for axis in (0, 1):
        facing = [s.centroid[axis] for s in shells if s.wall and abs(s.normal[axis]) > 1.0 - 1e-9]
        if facing:
            low[axis], high[axis] = min(facing), max(facing)
    joints = settings.joint_spacing
    if joints is None:
        joints = float(max(high[0] - low[0], high[1] - low[1]))
    walls = [s for s in shells if s.wall]
    middle = (low[:2] + high[:2]) / 2.0
    rim = max((float(np.linalg.norm(s.centroid[:2] - middle)) for s in walls), default=0.0)
    base = min((s.lowest for s in walls), default=0.0)
    wall_height = max((s.highest for s in walls), default=base) - base
    provided = math.pi * settings.bar_diameter**2 / 4.0 / settings.spacing
    thin: set[str] = set()
    errors: set[str] = set()
    groups: dict[tuple[str, str, str], TankDesignRow] = {}
    for shell in shells:
        h = float(shell.section.h) * to_m
        name = shell.section.name or f"#{shell.section.id}"
        data = SectionData(
            thickness=h,
            fc=settings.fc,
            fy=settings.fy,
            cover=settings.cover,
            bar_diameter=settings.bar_diameter,
            spacing=settings.spacing,
            two_way=settings.two_way,
            exposure=settings.exposure,
        )
        if (
            shell.wall
            and wall_height >= MIN_WALL_THICKNESS_HEIGHT - 1e-9
            and h < MIN_WALL_THICKNESS - 1e-9
        ):
            thin.add(name)
        minimum = {}
        for direction in (1, 2):
            label = _direction_label(shell, direction)
            if shell.wall and label == "vertical":
                rho = shrinkage_temperature_ratio(joints, "reduced")
            elif (
                shell.wall
                and joints > MAX_RESTRAINT_LENGTH
                and shell.lowest < base + MAX_RESTRAINT_HEIGHT - 1e-9
            ):
                rho = shrinkage_temperature_ratio(joints, "maximum")
            else:
                rho = shrinkage_temperature_ratio(joints, "normal")
            minimum[direction] = rho * h / 2.0
        best: dict[tuple[int, int], FaceDesign] = {}
        for sign in (1, -1):
            for direction in (1, 2):
                best[(sign, direction)] = FaceDesign(
                    shell.element_id,
                    _face_label(shell, sign, low, high, rim),
                    _direction_label(shell, direction),
                    minimum[direction],
                    "minimum",
                    "",
                    provided,
                )
        for combo, service, stresses in sets:
            history = stresses.get(shell.element_id)
            if history is None:
                continue
            rows = np.asarray(history, dtype=float)
            if rows.size < 8:
                continue
            row = rows[-1] if rows.ndim > 1 else rows
            values = [float(v) * to_n for v in row[:8]]
            values[:3] = [v / to_m for v in values[:3]]  # N/m
            moments = wood_armer(values)
            membrane = orthogonal_demand(values[0], values[1], values[2])
            for sign, layer in ((1, moments.plus), (-1, moments.minus)):
                for direction in (1, 2):
                    moment = layer.along_1 if direction == 1 else layer.along_2
                    tension = (membrane.along_1 if direction == 1 else membrane.along_2) / 2.0
                    try:
                        need = (durability_steel if service else strength_steel)(
                            data, moment, tension
                        )
                    except Aci350Error as exc:
                        errors.add(f"{name}: {exc}")
                        need = math.inf
                    current = best[(sign, direction)]
                    if need > current.required:
                        best[(sign, direction)] = replace(
                            current,
                            required=need,
                            governs="durability" if service else "strength",
                            combination=combo,
                        )
        for design in best.values():
            report.faces.append(design)
            key = (name, design.face, design.direction)
            row = groups.get(key)
            if row is None or design.ratio > row.worst.ratio:
                groups[key] = TankDesignRow(name, h, design.face, design.direction, design)
    report.rows = sorted(groups.values(), key=lambda r: (r.section, r.face, r.direction))
    for name in sorted(thin):
        report.notes.append(
            f"{name}: walls in contact with liquid at least 10 ft high are at least 12 in "
            "thick (ACI 350-20 15.7.2)."
        )
    report.notes.extend(sorted(errors))
    report.notes.append(
        "Not checked: shear (Vu - φVc and 9.2.6.4), the maximum restraint of suspended "
        "slabs near the walls (12.13.2.4(b)), development and splices."
    )
    return report


def default_fc(project: Project) -> float | None:
    """f'c (Pa) back from the first plate section's ``E = 4700 √f'c`` MPa, when SI-like."""
    units = project.meta.units
    to_pa = force_scale(units, UnitSystem.SI_M_N) / length_scale(units, UnitSystem.SI_M_N) ** 2
    for s in project.sections:
        if isinstance(s, ElasticMembranePlateSection) and s.E > 0.0:
            return float((s.E * to_pa / 1e6 / 4700.0) ** 2 * 1e6)
    return None


__all__ = [
    "FaceDesign",
    "TankDesignReport",
    "TankDesignRow",
    "TankDesignSettings",
    "default_fc",
    "tank_reinforcement",
]
