"""ETABS floors and mass source on the project an ``.e2k`` import made.

A floor of an ETABS model is a slab drawn over the beams. This import does not
model the slab: each floor becomes the :class:`~core.loads.FloorLoad` panels of
the framed bays it covers (found by :func:`core.area_loads.floor_panels`), so
its loads reach the beams by 45° yield lines, as Assign → Area → Floor Load to
Frames does by hand. A wall is a shell the SAP2000 translator already made; it
gets a mesh size (:data:`WALL_MESH_METRES`), so Run divides it like ETABS does.

- A uniform load on the floor goes into its own load pattern, on every panel,
  and into the copies of that pattern a case's scale factor made.
- The slab's own weight (thickness times the material's unit weight) is a
  pattern of its own, ``Slab self weight``, added to each static case with the
  sum of the self-weight multipliers of the case's patterns, which is how much
  self weight ETABS gives that case.
- The mass source counts that pattern too: once when the file's mass source
  counts the elements' mass, plus each of its patterns' factor times that
  pattern's self-weight multiplier. The frames and walls carry their own mass
  from their material, so the project's mass source never adds element mass.

No Qt, no OpenSees.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np

from opensees_studio.core.analysis import StaticCase
from opensees_studio.core.area_loads import floor_panels
from opensees_studio.core.duplicates import default_tolerance
from opensees_studio.core.geometry.elements import ShellMITC4Element
from opensees_studio.core.loads import FloorLoad, PlainLoadPattern
from opensees_studio.core.mass_source import MassSource, MassSourcePattern
from opensees_studio.core.mesh import AUTO_MESH_TOLERANCE_FACTOR, auto_mesh, auto_mesh_ids
from opensees_studio.core.plane import VERTICAL_AXIS
from opensees_studio.core.units import metres_per_unit

if TYPE_CHECKING:
    from opensees_studio.core.project import Project
    from opensees_studio.services.etabs_text import Floor, MassSourceSpec
    from opensees_studio.services.sap2000_text import Sap2000Import

SLAB_PATTERN = "Slab self weight"

#: Largest shell Run meshes an imported wall into, in metres.
WALL_MESH_METRES = 1.0

#: A floor counts as covered when its panels add up to this share of its area.
_COVERED = 1.0 - 1e-6


def _area(outline: np.ndarray) -> float:
    x, y = outline[:, 0], outline[:, 1]
    return 0.5 * abs(float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1))))


def _panel_area(coords: dict[int, np.ndarray], panel: tuple[int, int, int, int]) -> float:
    return _area(np.array([coords[n][:2] for n in panel]))


def floor_panels_of(
    project: Project, floor: Floor, length: float, elevation: float
) -> tuple[list[tuple[int, int, int, int]], float]:
    """The framed bays a floor covers, and the share of its area they make."""
    from opensees_studio.services.etabs_text import inside

    outline = [(x * length, y * length) for x, y in floor.outline]
    tol = floor.tolerance * length
    size = max(abs(elevation), 1.0)
    coords = {n.id: np.asarray(n.coords, dtype=float) for n in project.nodes}
    chosen = [
        nid
        for nid, c in coords.items()
        if abs(c[VERTICAL_AXIS] - elevation) <= 1e-9 * size
        and inside((float(c[0]), float(c[1])), outline, tol)
    ]
    panels = [
        panel
        for panel in floor_panels(project, chosen)
        if inside(
            tuple(np.mean([coords[n][:2] for n in panel], axis=0).tolist()),
            outline,
            tol,
        )
    ]
    total = _area(np.array(outline))
    covered = sum(_panel_area(coords, p) for p in panels) / total if total else 0.0
    return panels, covered


def _as_run_joins(project: Project) -> Project:
    """A copy of ``project`` whose frames are divided where Run will divide them."""
    ids = auto_mesh_ids(project)
    if not ids:
        return project
    plan = auto_mesh(
        project,
        ids,
        target_size=1.0,
        bars=False,
        shells=False,
        tolerance=default_tolerance(project) * AUTO_MESH_TOLERANCE_FACTOR,
    )
    removed = set(plan.removed_element_ids)
    return project.model_copy(
        update={
            "nodes": [*project.nodes, *plan.new_nodes],
            "elements": [e for e in project.elements if e.id not in removed]
            + list(plan.new_elements),
        }
    )


def apply_floors(
    result: Sap2000Import,
    floors: list[Floor],
    elevations: dict[str, float],
    mass: MassSourceSpec | None,
    pattern_self_weight: dict[str, float],
) -> tuple[list[str], dict[str, int]]:
    """Hand every floor to its frames, add the slab weight and set the mass source.

    ``elevations`` are in the file's units, like the floors. Returns notes and
    counts of what could not be placed.
    """
    project = result.project
    length = result.scale.length
    stress = result.scale.force / length**2
    mesh = WALL_MESH_METRES / metres_per_unit(project.meta.units)
    for element in project.elements:
        if isinstance(element, ShellMITC4Element):
            element.mesh_size = mesh
    notes: list[str] = []
    dropped: dict[str, int] = {}
    patterns = {p.name: p for p in project.load_patterns if isinstance(p, PlainLoadPattern)}
    copies: dict[int, list[tuple[PlainLoadPattern, float]]] = {}
    by_id = {p.id: p for p in patterns.values()}
    for clone_id, (source_id, factor) in result.scaled_patterns.items():
        clone = by_id.get(clone_id)
        if clone is not None:
            copies.setdefault(source_id, []).append((clone, factor))

    slab: list[FloorLoad] = []
    partial = 0
    framed = _as_run_joins(project) if floors else project
    added = {node.id: node for node in framed.nodes[len(project.nodes) :]}
    for floor in floors:
        if not floor.loads and not floor.self_weight:
            continue
        panels, covered = floor_panels_of(framed, floor, length, elevations[floor.storey] * length)
        # A bay closed where two beams cross, or where a beam ends on another's
        # span, has a corner Run will put there: the joint is added now.
        for node_id in {n for panel in panels for n in panel if n in added}:
            project.nodes.append(added.pop(node_id))
        if not panels:
            dropped["floor with no bay closed by frames"] = (
                dropped.get("floor with no bay closed by frames", 0) + 1
            )
            continue
        if covered < _COVERED:
            partial += 1
        for name, value in floor.loads:
            pattern = patterns.get(name)
            if pattern is None:
                dropped["floor load in an undefined load pattern"] = (
                    dropped.get("floor load in an undefined load pattern", 0) + 1
                )
                continue
            loads = [FloorLoad(nodes=panel, value=value * stress) for panel in panels]
            pattern.floor_loads.extend(loads)
            for clone, factor in copies.get(pattern.id, []):
                clone.floor_loads.extend(
                    load.model_copy(update={"value": load.value * factor}) for load in loads
                )
        if floor.self_weight:
            slab += [FloorLoad(nodes=panel, value=floor.self_weight * stress) for panel in panels]
    if partial:
        notes.append(
            f"{partial} floor(s) are not covered whole by bays closed by frames: the load on "
            "the rest of their area is not imported."
        )

    slab_ids = _add_slab_pattern(project, slab) if slab else {}
    _set_mass_source(project, mass, pattern_self_weight, slab_ids.get(1.0))
    if slab:
        notes.append(
            f"The slabs' own weight is the load pattern {SLAB_PATTERN!r}, added to every static "
            "case whose load patterns carry self weight."
        )
    return notes, dropped


def _add_slab_pattern(project: Project, slab: list[FloorLoad]) -> dict[float, int]:
    """The slab pattern, and its copies, in each static case that carries self weight."""
    by_id = {p.id: p for p in project.load_patterns}
    next_id = max(by_id, default=0) + 1
    series = next(
        (p.time_series_id for p in project.load_patterns if isinstance(p, PlainLoadPattern)),
        None,
    )
    if series is None:
        return {}
    made: dict[float, int] = {}

    def pattern(factor: float) -> int:
        nonlocal next_id
        if factor not in made:
            name = SLAB_PATTERN if factor == 1.0 else f"{SLAB_PATTERN} x {factor:g}"
            project.load_patterns.append(
                PlainLoadPattern(
                    id=next_id,
                    name=name,
                    time_series_id=series,
                    floor_loads=[
                        load.model_copy(update={"value": load.value * factor}) for load in slab
                    ],
                )
            )
            made[factor] = next_id
            next_id += 1
        return made[factor]

    pattern(1.0)
    for k, case in enumerate(project.analyses):
        if not isinstance(case, StaticCase):
            continue
        factor = sum(
            case.factor_of(n) * (getattr(by_id.get(pid), "self_weight", 0.0) or 0.0)
            for n, pid in enumerate(case.pattern_ids)
        )
        if factor:
            # The slab copy already carries the factor: it enters the case at 1.
            update: dict[str, list[int] | list[float]] = {
                "pattern_ids": [*case.pattern_ids, pattern(round(factor, 12))]
            }
            if case.pattern_factors:
                update["pattern_factors"] = [*case.pattern_factors, 1.0]
            project.analyses[k] = case.model_copy(update=update)
    return made


def _set_mass_source(
    project: Project,
    mass: MassSourceSpec | None,
    pattern_self_weight: dict[str, float],
    slab_id: int | None,
) -> None:
    elements = mass.elements if mass is not None else True
    counted = mass.counted_patterns if mass is not None else []
    ids = {p.name: p.id for p in project.load_patterns}
    entries = [
        MassSourcePattern(pattern_id=ids[name], factor=factor)
        for name, factor in counted
        if name in ids and factor > 0
    ]
    if slab_id is not None:
        factor = (1.0 if elements else 0.0) + sum(
            f * pattern_self_weight.get(name, 0.0) for name, f in counted
        )
        if factor > 0:
            entries.append(MassSourcePattern(pattern_id=slab_id, factor=factor))
    if entries:
        project.mass_source = MassSource(
            element_self_mass=False,
            patterns=entries,
            include_vertical=mass.vertical if mass is not None else False,
        )
