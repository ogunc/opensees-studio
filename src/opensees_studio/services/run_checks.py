"""What the runner refuses before, and right after, OpenSees solves a case.

A model OpenSees cannot solve does not always make it fail. A frame of zero
length stops the process outright, a static case on a mechanism comes back with
displacements of 1e12, an eigen analysis of a massless model with eigenvalues of
1.8e308, a ground motion on a massless model with a history of zeros. (A mode of
zero frequency is not refused: a free-floating structure has them, and its
period shows as infinite.) Each of those would be stored as a result that looks
valid. The runner asks this module first, and raises with the case and the
cause in plain words instead.

No Qt and no OpenSeesPy here: plain arithmetic on the project and on numbers
the runner has already read.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

import numpy as np

from opensees_studio.core.element_order import order_hint, order_problem
from opensees_studio.core.mass_source import has_mass
from opensees_studio.core.model_check import FRAME_CLASSES, TRUSS_CLASSES, has_body_forces

#: A static solution moving a joint by more than this many times the model's
#: size comes from a singular stiffness matrix: a pivot at round-off level.
UNBOUNDED = 1e6

#: An eigenvalue at least this large is one OpenSees could not determine.
UNDETERMINED = 1e300

#: The pattern types a time history applies as an acceleration of the ground.
_GROUND_MOTIONS = ("UniformExcitation", "MultipleSupport")


def case_label(case: Any) -> str:
    return f"Case '{case.name or case.id}'"


def refuse_case(project: Any, case: Any) -> None:
    """Raise ``ValueError`` when ``case`` cannot give a meaningful result."""
    problems = [
        *zero_length_members(project),
        *joints_out_of_order(project),
        *_empty_static_case(project, case),
        *_ground_motion_without_mass(project, case),
    ]
    if problems:
        raise ValueError(f"{case_label(case)} cannot run: " + " ".join(problems))


def zero_length_members(project: Any) -> list[str]:
    """Frames and bars whose two joints are the same point (OpenSees exits on them)."""
    coords = {n.id: np.asarray(n.coords, dtype=float) for n in project.nodes}
    out = []
    for el in project.elements:
        if not isinstance(el, (*TRUSS_CLASSES, *FRAME_CLASSES)):
            continue
        i, j = el.nodes[0], el.nodes[-1]
        if i in coords and j in coords and not np.any(coords[i] != coords[j]):
            out.append(
                f"Element {el.id} has zero length: joints {i} and {j} are at the same point "
                "(merge them or delete the element)."
            )
    return out


def joints_out_of_order(project: Any) -> list[str]:
    """Plane and solid elements OpenSees would solve with a negative stiffness, unnoticed."""
    points = {n.id: np.asarray(n.coords, dtype=float) for n in project.nodes}
    return [
        f"Element {el.id} {problem}. {order_hint(el)}"
        for el in project.elements
        if (problem := order_problem(el, points)) is not None
    ]


def carries_nothing(pattern: Any) -> bool:
    """A Plain pattern with no load of any kind and no self weight."""
    if getattr(pattern, "type", "") != "Plain" or getattr(pattern, "self_weight", 0.0):
        return False
    return not any(value for _name, value in pattern if isinstance(value, list))


def _empty_static_case(project: Any, case: Any) -> list[str]:
    if getattr(case, "type", "") != "Static" or case.preload_case_ids or case.notional_ratio:
        return []
    if has_body_forces(project):
        return []
    applied = [p for p in project.load_patterns if p.id in set(case.pattern_ids)]
    if applied and all(carries_nothing(p) for p in applied):
        names = ", ".join(p.name or str(p.id) for p in applied)
        return [f"its load patterns ({names}) carry no load, so every result would be zero."]
    return []


#: The message for a model without mass, in a modal case and in the eigen solution.
NO_MASS = (
    "the model has no mass, so it has no modes. Assign joint masses (Assign > Joint > "
    "Masses), a mass per length on the members, or a mass source."
)


def _ground_motion_without_mass(project: Any, case: Any) -> list[str]:
    kind = getattr(case, "type", "")
    if kind in ("Modal", "ResponseSpectrum") and not has_mass(project):
        return [NO_MASS[0].upper() + NO_MASS[1:]]
    if kind != "Transient":
        return []
    ids = set(case.pattern_ids)
    moving = [p for p in project.load_patterns if p.id in ids and p.type in _GROUND_MOTIONS]
    if moving and not has_mass(project):
        return [
            "a ground motion acts through the mass, and the model has none (assign joint "
            "masses, a mass per length on the members, or a mass source)."
        ]
    return []


def refuse_unbounded(project: Any, case: Any, step: int, displacements: Mapping[int, Any]) -> None:
    """Raise ``RuntimeError`` when a static step's displacements are not finite or unbounded."""
    translations = min(project.ndm, project.ndf)
    worst, at = 0.0, None
    for node_id, values in displacements.items():
        moved = np.abs(np.asarray(values, dtype=float)[:translations])
        if not np.all(np.isfinite(moved)):
            worst, at = float("inf"), node_id
            break
        if moved.size and float(moved.max()) > worst:
            worst, at = float(moved.max()), node_id
    if worst > unbounded_limit(project):
        raise RuntimeError(
            UNBOUNDED_MESSAGE.format(case=case_label(case), step=step, at=at, worst=worst)
        )


#: What :func:`refuse_unbounded` says; the exported script says the same words.
UNBOUNDED_MESSAGE = (
    "{case}: the solution of step {step} is unbounded (joint {at} moves {worst:.3g}): the "
    "stiffness matrix is singular, so part of the model can move without deforming (a "
    "mechanism or a missing support). Run Analyze > Check Model."
)


def unbounded_limit(project: Any) -> float:
    """The largest translation a static step may give: :data:`UNBOUNDED` times the model's size."""
    return UNBOUNDED * _size(project)


def _size(project: Any) -> float:
    coords = np.array([n.coords for n in project.nodes], dtype=float)
    if not len(coords):
        return 1.0
    extent = float(np.linalg.norm(coords.max(axis=0) - coords.min(axis=0)))
    return extent if extent > 0.0 else 1.0


def refuse_eigenvalues(case: Any, eigenvalues: Iterable[float], n_free: int) -> None:
    """Raise ``RuntimeError`` when an eigen solution does not give the modes asked for."""
    values = np.asarray(list(eigenvalues), dtype=float)
    label = case_label(case)
    # OpenSees gives DBL_MAX for an eigenvalue it cannot determine (a DOF without mass).
    finite = values[np.isfinite(values) & (np.abs(values) < UNDETERMINED)]
    if values.size and not finite.size:
        raise RuntimeError(f"{label}: {NO_MASS}")
    asked = int(getattr(case, "n_modes", values.size))
    if asked > n_free or finite.size < values.size:
        have = min(n_free, int(finite.size))
        raise RuntimeError(
            f"{label} asks for {asked} modes; the model has {have} (one per degree of "
            f"freedom that is free and carries mass). Ask for {have} or fewer."
        )
